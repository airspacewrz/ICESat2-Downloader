"""Command-line access to the same search and download engines as the console."""

import argparse
import csv
import json
import time
from pathlib import Path

from . import auth, catalog, regions, search
from .download import DownloadManager
from .harmony_orders import ACTIVE, Orders
from .ota.manager import OtaManager
from .server import serve


def main():
    parser = argparse.ArgumentParser(prog="icesat2_tool")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog").add_argument("--refresh", action="store_true")
    commands.add_parser("auth").add_argument("--persist", action="store_true")
    for command in ("search", "download"):
        options = commands.add_parser(command)
        options.add_argument("-c", "--collection", required=True)
        for key in ("version", "start", "end", "rgt", "cycle", "segment", "region", "granule-pattern"):
            options.add_argument("--" + key)
        options.add_argument("--bbox", nargs=4, type=float)
        options.add_argument("--limit", type=int, default=3000)
        options.add_argument("--csv", type=Path)
        if command == "download":
            options.add_argument("--subset", action=argparse.BooleanOptionalAction,
                                 help="带研究区时默认云端裁剪；用 --no-subset 下载整文件")
            options.add_argument("--skip-preview", action="store_true")
            options.add_argument("--force", action="store_true")
    server = commands.add_parser("serve")
    server.add_argument("--port", type=int, default=8731)
    server.add_argument("--no-browser", action="store_true")
    order = commands.add_parser("orders")
    order.add_argument("action", choices=("list", "resume", "cancel", "retry", "delete"))
    order.add_argument("id", nargs="?")
    update = commands.add_parser("update")
    update.add_argument("action", choices=("status", "check"), default="status", nargs="?")
    for command in ("download", "serve", "orders", "update"):
        commands.choices[command].add_argument("-o", "--output", type=Path, default=Path("ICESat2_data"))
    args = parser.parse_args()
    try:
        return execute(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        parser.exit(1, f"{exc}\n")


def execute(args):
    def display(value):
        print(json.dumps(value, ensure_ascii=False, indent=2))

    command = args.command
    if command == "catalog":
        display([item.to_dict() for item in catalog.load_catalog(args.refresh)])
    elif command == "auth":
        result = auth.login(interactive=True, persist=args.persist)
        display(result.to_dict())
        return 0 if result.ok else 1
    elif command == "serve":
        serve(port=args.port, data_root=args.output, open_browser=not args.no_browser)
    elif command == "orders":
        orders = Orders(args.output)
        try:
            if args.action != "list":
                if not args.id:
                    raise ValueError("缺少订单 ID")
                item = orders.action(args.id, args.action)
                if args.action in {"resume", "retry"}:
                    return wait_order(orders, item["id"], display)
            display(orders.snapshot())
        finally:
            orders.stop.set()
    elif command == "update":
        ota = OtaManager(args.output)
        if args.action == "check":
            ota.check_for_updates()
        display(ota.status())
    else:
        payload = vars(args).copy()
        if args.region:
            region_file = Path(args.region)
            if region_file.is_file():
                payload.update(bbox=None, region_geometry=regions.parse_region(
                    region_file.read_text(encoding="utf-8-sig"), region_file.name))
            else:
                payload["region_id"] = args.region
        if command == "download" and (args.subset is True or
                                      (args.subset is None and (args.bbox or args.region))):
            orders = Orders(args.output)
            try:
                item = orders.submit(payload)
                display(item)
                return wait_order(orders, item["id"], display)
            finally:
                orders.stop.set()
        result = search.search(payload, all_files=command == "download")
        if args.csv:
            fields = ("granule_ur", "title", "collection", "rgt", "cycle", "segment",
                      "start", "end", "size_mb", "url")
            with args.csv.open("w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.DictWriter(stream, fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(result["granules"])
        if command == "search":
            display(result)
        else:
            granules = search.download_items(result["granules"])
            manager = DownloadManager(args.output)
            try:
                ids = set(manager.enqueue(granules, result["collection"], force=args.force))
                while True:
                    tasks = [t for t in manager.snapshot()["tasks"] if t["id"] in ids]
                    if not any(t["status"] in {"running", "queued"} for t in tasks):
                        display(tasks)
                        return 0 if all(t["status"] == "done" for t in tasks) else 1
                    time.sleep(0.5)
            finally:
                manager.shutdown()
    return 0


def wait_order(orders, key, display):
    while True:
        items = orders.snapshot()["orders"]
        item = next(i for i in items if key is None or key in (i["id"], i["order_id"]))
        if item["status"] not in ACTIVE or item["status"] == "previewing":
            display(item)
            return 0 if item["status"] == "complete" else 1
        time.sleep(1)

