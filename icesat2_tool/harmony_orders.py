"""Persist Harmony job IDs independently of the console process."""

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from requests import HTTPError

from . import auth, search

THRESHOLD = 300
ACTIVE = {"submitting", "running", "previewing"}
DOWNLOAD_TIMEOUT = (15, 30)
NO_OUTPUT = "裁剪没有输出文件；请核对该产品在所选区域和日期是否有数据"


class OrderError(RuntimeError):
    def __init__(self, message, status=502, code="harmony_error", **details):
        super().__init__(message)
        self.status = status
        self.payload = dict(error=message, code=code, **details)


def client():
    from harmony import Client

    class TimedClient(Client):
        def _session(self):
            configure = self.session is None
            session = super()._session()
            if configure:
                send = session.send

                def send_with_timeout(request, **kwargs):
                    if kwargs.get("timeout") is None:
                        kwargs["timeout"] = (15, 90)
                    return send(request, **kwargs)

                session.send = send_with_timeout
            return session

    result = auth.login()
    if not result.ok:
        raise OrderError(result.message, 401, "auth_required")
    if result.auth.username and result.auth.password:
        return TimedClient(auth=(result.auth.username, result.auth.password), download_timeout=DOWNLOAD_TIMEOUT)
    token = (result.auth.token or {}).get("access_token")
    if not token:
        raise OrderError("缺少可用于 Harmony 的 Earthdata 凭据", 401, "auth_required")
    return TimedClient(token=token, download_timeout=DOWNLOAD_TIMEOUT)


class Orders:
    def __init__(self, root, publish=lambda event: None):
        self.root = Path(root).resolve()
        self.path = self.root / "orders-state.json"
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.publish = publish
        self.pending_actions = set()
        self.items = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        for item in list(self.items.values()):
            if item["status"] == "complete" and item.get("downloaded") == item.get("ready") == 0:
                self._update(item, status="failed", stage="无输出", message=NO_OUTPUT)
            elif item["status"] in ACTIVE:
                if item["order_id"]:
                    self._start(item["id"])
                else:
                    self._update(item, status="failed", stage="提交中断", message="提交过程中退出，请核对远端订单后重试")

    def _save(self):
        self.root.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.items, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.path)

    def _update(self, item, **changes):
        with self.lock:
            item.update(changes, updated_at=time.time())
            self._save()
            public = self._public(item)
        self.publish(dict(type="order", order=public))

    @staticmethod
    def _public(item):
        return {key: value for key, value in item.items() if key != "query"}

    def snapshot(self):
        with self.lock:
            return {"orders": [self._public(item) for item in reversed(list(self.items.values()))]}

    def submit(self, payload, collections=None):
        query, product, concept, polygon = search.normalize(
            payload, collections if collections is not None else search.catalog.load_catalog())
        if not product.supports_harmony_subset:
            raise OrderError("该产品不支持云端裁剪；如需整文件，请显式选择直连（CLI：--no-subset）",
                             400, "unsupported_collection")
        if query["bbox"] and query["bbox"][0] > query["bbox"][2]:
            raise OrderError("跨日界线的裁剪请分成两个订单", 400, "invalid_bbox")
        selected = payload.get("granule_urs", [])
        if (not isinstance(selected, list) or len(selected) > search.MAX_PREVIEW
                or any(not isinstance(name, str) or not name.strip() for name in selected)):
            raise OrderError("所选文件列表无效", 400, "invalid_granules")
        selected = set(selected)
        if selected:
            query["granule_urs"] = sorted(selected)
        filtered = bool(selected) or any(query[k] for k in ("rgt", "cycle", "segment", "granule_pattern"))
        skip = payload.get("skip_preview") is True
        # 预览门槛只需要知道命中数是否超过阈值：数到阈值 +1 就停，
        # 避免全球 / 长时段查询为了一条拒绝消息把 CMR 全量翻完。
        # 有客户端过滤（RGT / 周期 / 分段 / 选中文件）时不能提前停，否则可能漏计。
        cap = 0 if (skip or filtered) else THRESHOLD + 1
        result = search.search(query, collections, collect_names=filtered, granule_urs=selected,
                               count_limit=cap)
        if selected and selected != set(result["names"]):
            raise OrderError("部分所选文件不在当前检索范围内，请重新检索并选择", 400, "invalid_granules")
        count = result["total_matched"]
        if not count:
            raise OrderError("当前条件没有命中文件", 400, "empty_order")
        if count > THRESHOLD and not skip:
            raise OrderError("订单超过预览阈值", 409, "preview_required",
                             granule_count=count, threshold=THRESHOLD)
        try:
            from harmony import BBox, Collection, Request, WKT
            from shapely.geometry import Polygon
        except ImportError as exc:
            raise OrderError("Harmony 依赖缺失，请使用项目虚拟环境", 503) from exc
        if polygon:
            spatial = WKT(Polygon(search.spatial_polygon(polygon)).wkt)
        else:
            spatial = BBox(*query["bbox"]) if query["bbox"] else None
        temporal = {
            "start": datetime.fromisoformat(query["start"]).replace(tzinfo=timezone.utc),
            "stop": datetime.fromisoformat(query["end"]).replace(hour=23, minute=59, second=59,
                                                                 microsecond=999000, tzinfo=timezone.utc),
        }
        request = Request(Collection(concept), spatial=spatial, temporal=temporal,
                          granule_name=result.get("names"), skip_preview=True if skip else None)
        if not request.is_valid():
            raise OrderError(str(request.error_messages()), 400, "invalid_order")
        query["skip_preview"] = skip
        key = uuid.uuid4().hex
        base = Path(payload.get("target_dir") or self.root / product.short_name / "harmony")
        if not base.is_absolute():
            base = self.root / base
        target = (base / key).resolve()
        if not target.is_relative_to(self.root):
            raise OrderError("订单目录须位于下载目录内", 400, "invalid_target")
        query["target_dir"] = str(base)
        with self.lock:
            if any(i["query"] == query and i["status"] in ACTIVE for i in self.items.values()):
                raise OrderError("同一查询已有进行中的订单", 409, "order_exists")
            item = dict(id=key, order_id="", collection=product.short_name, version=query["version"],
                        status="submitting", stage="提交中", created_at=time.time(), granule_count=count,
                        downloaded=0, ready=0, failed=0, total_bytes=0, target_dir=str(target),
                        bbox=query["bbox"], start=query["start"], end=query["end"], message="", query=query)
            self.items[key] = item
            self._save()
            public = self._public(item)
        self.publish(dict(type="order", order=public))
        try:
            session = client()
            job = session.submit(request)
            if isinstance(job, dict):
                job = job.get("jobID")
            if not isinstance(job, str) or not job:
                raise RuntimeError("Harmony 未返回订单 ID")
        except Exception as exc:
            with self.lock:
                if item["status"] == "cancelled":
                    return self._public(item)
                self._update(item, status="failed", stage="提交失败", message=str(exc))
            if isinstance(exc, OrderError):
                raise
            raise OrderError(str(exc)) from exc
        with self.lock:
            if item["status"] != "cancelled":
                self._update(item, order_id=job, status="running", stage="等待云端处理")
                self._start(key)
                return self._public(item)
            if key in self.items:
                self._update(item, order_id=job)
        try:
            session.cancel(job)
        except Exception:
            with self.lock:
                if key in self.items:
                    self._update(item, message="已停止本地追踪；请核对远端订单状态")
        return self._public(item)

    def _start(self, key):
        threading.Thread(target=self._poll, args=(key,), daemon=True).start()

    def _poll(self, key):
        item = self.items[key]
        session = None
        failures = 0
        while not self.stop.is_set() and item["status"] in ACTIVE:
            try:
                session = session or client()
                status = session.status(item["order_id"])
                stage = status["status"].lower()
                message = status.get("message") or ""
                with self.lock:
                    if item["status"] not in ACTIVE or self.stop.is_set():
                        return
                    if stage in {"failed", "canceled", "cancelled"}:
                        self._update(item, status="failed" if stage == "failed" else "cancelled",
                                     stage=stage, message=message)
                        return
                    self._update(item, status="previewing" if stage in {"previewing", "paused"} else "running",
                                 stage=stage, message=message)
                if stage == "successful":
                    self._download(item, session)
                    return
                failures = 0
            except Exception as exc:
                session = None
                failures += 1
                with self.lock:
                    if item["status"] not in ACTIVE:
                        return
                    self._update(item, status="failed" if failures >= 3 else item["status"],
                                 message=str(exc))
            self.stop.wait(8)

    def _download(self, item, session):
        target = Path(item["target_dir"]).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError("订单下载路径越界")
        target.mkdir(parents=True, exist_ok=True)
        with self.lock:
            if item["status"] not in ACTIVE or self.stop.is_set():
                return
            self._update(item, stage="下载裁剪结果", downloaded=0, total_bytes=0)
        futures = list(session.download_all(item["order_id"], str(target), overwrite=True))
        with self.lock:
            if item["status"] not in ACTIVE or self.stop.is_set():
                return
            if not futures:
                detail = item.get("message") or ""
                self._update(item, status="failed", stage="无输出", ready=0,
                             message=NO_OUTPUT + (f"（云端：{detail}）" if detail else ""))
                return
            self._update(item, ready=len(futures))
        for future in futures:
            path = Path(future.result())
            with self.lock:
                if item["status"] not in ACTIVE or self.stop.is_set():
                    return
                self._update(item, downloaded=item["downloaded"] + 1,
                             total_bytes=item["total_bytes"] + path.stat().st_size)
        with self.lock:
            if item["status"] in ACTIVE and not self.stop.is_set():
                self._update(item, status="complete", stage="完成", message="")

    def action(self, key, action, collections=None):
        with self.lock:
            item = self.items.get(key)
            if item is None:
                item = next((i for i in self.items.values() if i["order_id"] == key), None)
            if item is None:
                raise OrderError("订单不存在", 404, "not_found")
            key, job = item["id"], item["order_id"]
            if key in self.pending_actions:
                raise OrderError("订单正在执行另一项操作，请稍候", 409, "order_busy")
            active = item["status"] in ACTIVE
            if action == "delete" and not active:
                del self.items[item["id"]]
                self._save()
                return
            if action == "cancel" and active and not job:
                self._update(item, status="cancelled", stage="已取消", message="已停止本地追踪")
                return self._public(item)
            if action == "resume" and item["status"] == "running":
                return self._public(item)
            if action in {"retry", "resume"} and item["status"] == "failed" and job:
                self._update(item, status="running", stage="重新追踪")
                self._start(item["id"])
                return self._public(item)
            if (action == "cancel" and active or action == "resume" and item["status"] == "previewing") and job:
                self.pending_actions.add(key)
            elif action == "retry" and not active and item["status"] != "complete":
                query = dict(item["query"])
                job = None
            else:
                raise OrderError("当前订单状态不允许此操作", 400, "invalid_status")
        if not job:
            return self.submit(query, collections)

        try:
            session = client()
            try:
                (session.cancel if action == "cancel" else session.resume)(job)
                message = ""
            except Exception as exc:
                conflict = (isinstance(exc, HTTPError) and exc.response is not None
                            and exc.response.status_code == 409) or exc.args[:1] == ("Conflict",)
                if not conflict:
                    raise
                remote = session.status(job)["status"].lower()
                if action != "cancel" or remote not in {"successful", "failed", "canceled", "cancelled"}:
                    raise OrderError("云端订单状态已变化，请刷新后重试", 409, "order_conflict") from exc
                message = "云端处理已结束，已停止本地追踪；已下载文件会保留"
            with self.lock:
                if item["status"] in ACTIVE:
                    if action == "cancel":
                        self._update(item, status="cancelled", stage="已取消", message=message)
                    else:
                        self._update(item, status="running", stage="继续处理", message="")
                return self._public(item)
        except OrderError:
            raise
        except Exception as exc:
            raise OrderError(f"Harmony 订单操作失败：{exc}") from exc
        finally:
            with self.lock:
                self.pending_actions.discard(key)

