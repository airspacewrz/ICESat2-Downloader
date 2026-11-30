import json
import tempfile
import threading
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from icesat2_tool import catalog, cli, search
from icesat2_tool.download import _stream_fetch
from icesat2_tool.granule import parse_granule_name
from icesat2_tool.harmony_orders import OrderError, Orders
from icesat2_tool.server import create_server


class DownloaderTests(unittest.TestCase):
    def test_catalog(self):
        summary = catalog.summarize(catalog.load_catalog())
        self.assertGreaterEqual(summary["total"], 39)
        self.assertGreaterEqual(summary["version_count"], 42)

    def test_track_fields(self):
        track = parse_granule_name("ATL07-01_20181014000347_02350101_007_02.h5")
        self.assertEqual((track.rgt, track.cycle, track.segment, track.version, track.start),
                         ("0235", 1, "01", "007", "20181014T000347"))

    def test_search_filters_and_counts_beyond_preview(self):
        def entry(num):
            name = f"ATL06_20240101{num:06d}_02092205_007_01.h5"
            return dict(id=str(num), producer_granule_id=name, granule_size="3",
                        links=[{"rel": "example/data#", "href":
                                f"https://data.nsidc.earthdatacloud.nasa.gov/path/{name}"}])

        with patch.object(search, "_entries", return_value=map(entry, (1, 2))):
            result = search.search(dict(collection="ATL06_007", rgt=209, cycle="022",
                                        start="2024-01-01", end="2024-01-02", limit=1))
        self.assertTrue(result["granules"][0]["url"])
        self.assertTrue(result["truncated"])
        self.assertEqual(result["matrix"]["0209"][22], 2)
        self.assertEqual(result["total_size_mb"], 6)

    def test_range_appends_at_exact_offset(self):
        class Response:
            status_code = 206
            headers = {"content-range": "bytes 3-5/6"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_content(self, chunk_size):
                yield b"def"

        with tempfile.TemporaryDirectory() as root:
            part = Path(root) / "test.part"
            part.write_bytes(b"abc")
            with patch.object(requests.Session, "get", return_value=Response()) as get:
                with requests.Session() as session:
                    self.assertEqual(_stream_fetch(session, "https://example.org/test", part,
                                                   3, None, None, 3), (6, 6, 3))
                self.assertEqual(get.call_args.kwargs["headers"]["Range"], "bytes=3-")
            self.assertEqual(part.read_bytes(), b"abcdef")

    def test_harmony_preview_gate(self):
        with tempfile.TemporaryDirectory() as root:
            orders = Orders(root)
            with patch.object(search, "search", return_value={"total_matched": 301}):
                with self.assertRaises(OrderError) as ctx:
                    orders.submit(dict(collection="ATL06", start="2024-01-01", end="2024-01-03"))
            self.assertEqual(ctx.exception.payload["code"], "preview_required")
            self.assertEqual(orders.snapshot(), {"orders": []})

    @unittest.skipUnless(find_spec("harmony") and find_spec("shapely"), "requires Harmony and Shapely")
    def test_harmony_order_limits_search_to_selected_granules(self):
        def name(number):
            return f"ATL03_20240101{number:06d}_02092205_007_01.h5"

        entries = [dict(id=str(number), producer_granule_id=name(number)) for number in (1, 2)]
        payload = dict(collection="ATL03", bbox=[-55.12, 69.60, -54.52, 69.85],
                       start="2024-01-01", end="2024-01-01", granule_urs=[name(2)])
        fake = Mock()
        fake.submit.return_value = "remote"
        with tempfile.TemporaryDirectory() as root:
            orders = Orders(root)
            with (patch.object(search, "_entries", return_value=entries),
                  patch("icesat2_tool.harmony_orders.client", return_value=fake),
                  patch.object(orders, "_start")):
                order = orders.submit(payload)
                self.assertEqual(order["granule_count"], 1)
                request = fake.submit.call_args.args[0]
                self.assertEqual(request.granule_name, [name(2)])
                self.assertEqual([request.spatial.w, request.spatial.s, request.spatial.e, request.spatial.n],
                                 payload["bbox"])
                with self.assertRaises(OrderError) as ctx:
                    orders.submit(dict(payload, granule_urs=[name(3)]))
                self.assertEqual(ctx.exception.payload["code"], "invalid_granules")
                self.assertEqual(fake.submit.call_count, 1)

    def test_cli_bbox_defaults_to_subset_unless_disabled(self):
        argv = ["icesat2_tool", "download", "-c", "ATL03", "--bbox", "-55", "68", "-48", "71"]
        with (patch.object(cli, "Orders") as orders,
              patch.object(cli, "wait_order", return_value=0),
              patch("builtins.print"),
              patch.object(cli.search, "search", return_value={"granules": [], "collection": "ATL03"}) as cmr):
            orders.return_value.submit.return_value = {"id": "local"}
            with patch("sys.argv", argv):
                self.assertEqual(cli.main(), 0)
            self.assertEqual(orders.return_value.submit.call_args.args[0]["bbox"], [-55, 68, -48, 71])
            cmr.assert_not_called()
            with (patch("sys.argv", argv + ["--no-subset"]),
                  patch.object(cli.search, "download_items"),
                  patch.object(cli, "DownloadManager") as direct):
                direct.return_value.snapshot.return_value = {"tasks": []}
                self.assertEqual(cli.main(), 0)
            self.assertEqual(orders.call_count, 1)
            cmr.assert_called_once()

    def test_harmony_restart_tracks_existing_order(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path / "orders-state.json").write_text(json.dumps({"local": {
                "id": "local", "order_id": "remote", "status": "running",
                "target_dir": str(path / "results"),
            }}), encoding="utf-8")
            fake = Mock()
            fake.status.return_value = {"status": "successful"}
            data = path / "result.h5"
            data.write_bytes(b"test")
            future = Mock()
            future.result.return_value = str(data)
            fake.download_all.return_value = [future]
            done = threading.Event()

            def publish(event):
                if event["order"]["status"] == "complete":
                    done.set()

            with patch("icesat2_tool.harmony_orders.client", return_value=fake):
                orders = Orders(path, publish)
                try:
                    self.assertTrue(done.wait(5))
                    self.assertEqual(orders.snapshot()["orders"][0]["downloaded"], 1)
                    fake.status.assert_called_once_with("remote")
                    fake.submit.assert_not_called()
                finally:
                    orders.stop.set()

    def test_harmony_success_without_files_is_not_reported_as_complete(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path / "orders-state.json").write_text(json.dumps({"local": {
                "id": "local", "order_id": "remote", "status": "running",
                "target_dir": str(path / "results"),
            }}), encoding="utf-8")
            fake = Mock()
            fake.status.return_value = {"status": "successful", "message": "No data found to process"}
            fake.download_all.return_value = []
            done = threading.Event()

            with patch("icesat2_tool.harmony_orders.client", return_value=fake):
                orders = Orders(path, lambda event: done.set()
                                if event["order"]["status"] == "failed" else None)
                try:
                    self.assertTrue(done.wait(5))
                    order = orders.snapshot()["orders"][0]
                    self.assertEqual(order["status"], "failed")
                    self.assertEqual(order["stage"], "无输出")
                    self.assertEqual(order["ready"], 0)
                    self.assertIn("No data found to process", order["message"])
                finally:
                    orders.stop.set()

    def test_harmony_reclassifies_old_empty_orders_on_load(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root) / "orders-state.json"
            state.write_text(json.dumps({
                "empty": dict(id="empty", status="complete", downloaded=0, ready=0),
                "full": dict(id="full", status="complete", downloaded=1, ready=1),
            }), encoding="utf-8")
            orders = Orders(root)
            items = {item["id"]: item for item in orders.snapshot()["orders"]}
            self.assertEqual(items["empty"]["stage"], "无输出")
            self.assertEqual(items["full"]["status"], "complete")
            self.assertEqual(json.loads(state.read_text(encoding="utf-8"))["empty"]["status"], "failed")

    def test_harmony_cancel_conflict_does_not_block_console(self):
        with tempfile.TemporaryDirectory() as root:
            server = create_server(port=0, data_root=root)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            orders = server.state.orders
            orders.items["local"] = dict(id="local", order_id="remote", status="running")
            started, release = threading.Event(), threading.Event()
            responses = []

            def conflict(job):
                started.set()
                if not release.wait(10):
                    raise TimeoutError("test cancellation did not release")
                raise Exception("Conflict", "Cannot cancel a successful job")

            fake = Mock()
            fake.cancel.side_effect = conflict
            fake.status.return_value = {"status": "successful"}
            worker = threading.Thread(target=lambda: responses.append(
                requests.post(base + "/api/orders/cancel", json={"id": "local"}, timeout=12)))
            try:
                with patch("icesat2_tool.harmony_orders.client", return_value=fake):
                    worker.start()
                    try:
                        self.assertTrue(started.wait(5))
                        for route in ("/api/state", "/api/orders"):
                            self.assertEqual(requests.get(base + route, timeout=2).status_code, 200)
                    finally:
                        release.set()
                        worker.join()
                    self.assertEqual(responses[0].status_code, 200)
                    self.assertEqual(orders.snapshot()["orders"][0]["status"], "cancelled")
            finally:
                orders.stop.set()
                server.state.downloads.shutdown()
                server.shutdown()
                server.server_close()
                thread.join()

    @unittest.skipUnless(find_spec("harmony") and find_spec("shapely"), "requires Harmony and Shapely")
    def test_harmony_cancel_during_submission_cancels_late_job(self):
        with tempfile.TemporaryDirectory() as root:
            orders = Orders(root)
            fake = Mock()

            def submit(request):
                item, = orders.snapshot()["orders"]
                self.assertEqual(orders.action(item["id"], "cancel")["status"], "cancelled")
                return {"jobID": "late-job"}

            fake.submit.side_effect = submit
            with (patch.object(search, "search", return_value={"total_matched": 1}),
                  patch("icesat2_tool.harmony_orders.client", return_value=fake),
                  patch.object(orders, "_start") as start):
                item = orders.submit(dict(collection="ATL06", start="2024-01-01", end="2024-01-01"))
                self.assertEqual((item["status"], item["order_id"]), ("cancelled", "late-job"))
                start.assert_not_called()
                fake.cancel.assert_called_once_with("late-job")

    def test_harmony_resume_running_order_uses_existing_tracker(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root) / "orders-state.json"
            state.write_text(json.dumps({"local": dict(id="local", status="running", order_id="remote")}),
                             encoding="utf-8")
            with patch.object(Orders, "_start") as start:
                orders = Orders(root)
                self.assertEqual(orders.action("remote", "resume")["id"], "local")
                start.assert_called_once_with("local")

    def test_console_and_request_checks(self):
        with tempfile.TemporaryDirectory() as root:
            server = create_server(port=0, data_root=root)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                self.assertEqual(requests.get(base, timeout=5).status_code, 200)
                self.assertEqual(requests.get(base + "/static/app.js", timeout=5).status_code, 200)
                state = requests.get(base + "/api/state", timeout=5).json()
                self.assertGreaterEqual(state["catalog"]["total"], 39)
                self.assertIn("groups", requests.get(base + "/api/catalog", timeout=5).json())
                self.assertEqual(requests.get(base + "/api/state", timeout=5,
                                              headers={"Host": "example.org"}).status_code, 403)
                self.assertEqual(requests.post(base + "/api/download", json={}, timeout=5,
                                               headers={"Origin": "https://example.org"}).status_code, 403)
                self.assertEqual(requests.post(base + "/api/download", json={
                    "collection": "ATL06", "granules": [{"url": "http://localhost/test"}]
                }, timeout=5).status_code, 400)
            finally:
                server.state.orders.stop.set()
                server.state.downloads.shutdown()
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()

