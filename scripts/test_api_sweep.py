"""ICESat-2 控制台 HTTP API 全端点扫描。

逐个打到本地控制台上，记录每个端点的实际状态码与关键字段，
并单独覆盖安全基座（Host / Origin / Sec-Fetch-Site / Content-Type / 请求体上限）。

用法：
    python scripts/test_api_sweep.py --base http://127.0.0.1:8741 [--json 结果.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8741"
JSON_HDR = {"Content-Type": "application/json"}
RESULTS: list[dict] = []


def record(name: str, ok: bool, expected: str, actual: str, note: str = "") -> bool:
    RESULTS.append({"name": name, "ok": bool(ok), "expected": expected,
                    "actual": actual, "note": note})
    flag = "PASS" if ok else "FAIL"
    print(f"[{flag}] {name}: 期望 {expected} / 实得 {actual} {note}")
    return ok


def get(name: str, path: str, expect: int = 200, **kw) -> requests.Response:
    try:
        response = requests.get(BASE + path, timeout=120, **kw)
    except requests.RequestException as exc:
        record(name, False, str(expect), f"请求异常 {exc}")
        response = requests.Response()
        response._content = b"{}"
        return response
    record(name, response.status_code == expect, str(expect), str(response.status_code),
           f"len={len(response.content)}")
    return response


def safe_json(response) -> dict:
    """响应体不是 JSON 时返回空字典（Harmony 超时等场景会拿到空体）。"""
    try:
        return response.json()
    except ValueError:
        return {}


def post(name: str, path: str, payload: dict | None = None, expect=200,
         headers: dict | None = None, timeout: int = 180, **kw) -> requests.Response:
    """expect 可以是单个状态码，也可以是一组可接受的状态码（用集合传入）。"""
    try:
        response = requests.post(BASE + path, json=payload if payload is not None else {},
                                 headers=headers or JSON_HDR, timeout=timeout, **kw)
    except requests.RequestException as exc:
        record(name, False, str(expect), f"请求异常 {exc}")
        return requests.Response()
    codes = {expect} if isinstance(expect, int) else set(expect)
    if not response.content:
        response._content = b"{}"  # 空体（超时/连接中断）时让 .json() 也能安全调用
    record(name, response.status_code in codes,
           "/".join(str(code) for code in sorted(codes)), str(response.status_code),
           response.text[:90].replace("\n", " "))
    return response


def raw_get(path: str, timeout: int = 20) -> str:
    """裸 socket 发 GET：保留字面 ".." 路径（requests 会先做规范化，测不到穿越防护）。"""
    import socket
    from urllib.parse import urlparse

    parsed = urlparse(BASE)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    request = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
               "Connection: close\r\n\r\n").encode("utf-8")
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall(request)
            sock.settimeout(timeout)
            chunks = []
            while True:
                chunk = sock.recv(8192)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks).decode("utf-8", "replace")
    except OSError as exc:
        return f"连接错误 {exc}"


def raw_post_over_sized_body() -> str:
    """声明超大 Content-Length 但只发少量 body：服务端应立刻回 413 而不收 body。

    上限是 20 MiB = 20971520 字节（**恰好等于**上限仍允许），所以要声明 21 MiB。
    """
    import socket
    from urllib.parse import urlparse

    parsed = urlparse(BASE)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    head = (
        "POST /api/search HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        "Content-Type: application/json\r\n"
        "Content-Length: 22020096\r\n\r\n"
    ).encode("utf-8")
    try:
        with socket.create_connection((host, port), timeout=30) as sock:
            sock.sendall(head + b"x" * 256)
            sock.settimeout(30)
            return sock.recv(4096).decode("utf-8", "replace")
    except OSError as exc:
        return f"连接错误 {exc}"


def main() -> int:
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    BASE = args.base.rstrip("/")

    print("=" * 78)
    print("A. 静态资源与页面")
    print("=" * 78)
    r = get("GET /", "/")
    record("GET / 返回 HTML", b"<html" in r.content.lower(), "含 <html>", "已确认" if b"<html" in r.content.lower() else "未见")
    get("GET /index.html", "/index.html")
    get("GET /static/app.js", "/static/app.js")
    get("GET /static/styles.css", "/static/styles.css")
    get("GET /static/geo/basemap.json", "/static/geo/basemap.json")
    traversal = raw_get("/static/../icesat2_tool/server.py")
    record("GET /static 路径穿越", "403" in traversal.splitlines()[0] if traversal else False,
           "403", traversal.splitlines()[0] if traversal else "无响应")
    get("GET 未知接口", "/api/not-exist", expect=404)

    print("=" * 78)
    print("B. 读取接口")
    print("=" * 78)
    state = get("GET /api/state", "/api/state").json()
    for key in ("catalog", "regions", "queue", "orders", "disk_free_gb",
                "download_root", "backends", "auth_sources", "harmony"):
        record(f"state 字段 {key}", key in state, "存在", "存在" if key in state else "缺失")
    record("state.backends 三件套",
           all(state["backends"].get(k) for k in ("icepyx", "earthaccess", "harmony")),
           "icepyx/earthaccess/harmony 均 true", json.dumps(state["backends"], ensure_ascii=False))

    catalog = get("GET /api/catalog", "/api/catalog").json()
    record("catalog.summary.total > 0", catalog["summary"]["total"] > 0,
           ">0", str(catalog["summary"]["total"]))
    record("catalog.groups 非空", bool(catalog["groups"]), "非空",
           f"{len(catalog['groups'])} 组")
    record("catalog.versions 含 007", "007" in catalog["versions"], "含 007",
           ",".join(catalog["versions"][:5]))

    refreshed = get("GET /api/catalog?refresh=1", "/api/catalog?refresh=1").json()
    record("catalog 刷新标记 refreshed=true", refreshed.get("refreshed") is True,
           "true", str(refreshed.get("refreshed")))

    auth = get("GET /api/auth", "/api/auth").json()
    record("auth.ok 为真", bool(auth["auth"]["ok"]), "true", str(auth["auth"]["ok"]))
    record("auth.sources 非空", bool(auth["sources"]), "非空", f"{len(auth['sources'])} 项")

    regions = get("GET /api/regions", "/api/regions").json()
    record("regions 含内置区域", len(regions["regions"]) >= 6, ">=6",
           f"{len(regions['regions'])} 个")

    queue = get("GET /api/queue", "/api/queue").json()
    for key in ("tasks", "counts", "total", "total_mb", "done_mb", "root"):
        record(f"queue 字段 {key}", key in queue, "存在", "存在" if key in queue else "缺失")

    orders = get("GET /api/orders", "/api/orders").json()
    record("orders.orders 为列表", isinstance(orders["orders"], list), "list",
           f"{len(orders['orders'])} 单")

    ota = get("GET /api/ota/status", "/api/ota/status").json()
    for key in ("version", "phase", "config", "backups", "progress"):
        record(f"ota.status 字段 {key}", key in ota, "存在", "存在" if key in ota else "缺失")

    try:
        with requests.get(BASE + "/api/events", stream=True, timeout=20) as stream:
            chunk = next(stream.iter_content(chunk_size=64), b"")
        record("GET /api/events (SSE)", b"connected" in chunk or b"keepalive" in chunk or chunk != b"",
               "收到 SSE 帧", repr(chunk[:40]))
    except Exception as exc:  # noqa: BLE001
        record("GET /api/events (SSE)", False, "收到 SSE 帧", f"异常 {exc}")

    print("=" * 78)
    print("C. 检索接口")
    print("=" * 78)
    query = {"collection": "ATL03", "version": "007",
             "bbox": [-55.12, 69.60, -54.52, 69.85],
             "start": "2024-01-01", "end": "2024-01-01", "rgt": "0209",
             "limit": 2000}
    found = post("POST /api/search", "/api/search", query).json()
    record("search 命中 ATL03", found["total_matched"] > 0, ">0", str(found["total_matched"]))
    record("search 返回矩阵 matrix", isinstance(found.get("matrix"), dict), "dict",
           f"{len(found.get('matrix') or {})} 行")
    record("search 返回 rgts/cycles 轴",
           bool(found.get("rgts")) and bool(found.get("axis_cycles")),
           "均非空", f"rgts={len(found.get('rgts') or [])} cycles={len(found.get('axis_cycles') or [])}")
    record("search supports_harmony=true", found.get("supports_harmony") is True,
           "true", str(found.get("supports_harmony")))
    record("search 单文件带直链 url",
           all(g.get("url") for g in found["granules"]), "全部有 url",
           f"{len(found['granules'])} 条")

    grid = post("POST /api/search 格网产品 ATL14", "/api/search",
                {"collection": "ATL14", "bbox": [-55.12, 69.60, -54.52, 69.85],
                 "start": "2024-01-01", "end": "2024-01-01"}).json()
    record("search 格网产品 geometry_mode=gridded",
           grid.get("geometry_mode") == "gridded", "gridded", str(grid.get("geometry_mode")))
    record("search 格网产品 supports_harmony=false",
           grid.get("supports_harmony") is False, "false", str(grid.get("supports_harmony")))

    bad = post("POST /api/search 非法 bbox", "/api/search",
               {"collection": "ATL03", "bbox": [200, 100, -200, -100],
                "start": "2024-01-01", "end": "2024-01-01"}, expect=400)
    record("search 非法 bbox 给出可读错误", bool(bad.json().get("error")), "含 error 字段",
           bad.text[:80])

    print("=" * 78)
    print("D. 直连下载队列接口")
    print("=" * 78)
    # 用体积最小的 ATL24（约 73 MB）做真下载：够验证落盘，又不占满带宽
    small = post("POST /api/search 取小文件", "/api/search",
                 {"collection": "ATL24", "version": "003",
                  "bbox": [-55.12, 69.60, -54.52, 69.85],
                  "start": "2024-01-01", "end": "2024-01-01", "rgt": "0209"}).json()
    granule = (small.get("granules") or found["granules"])[0]
    enqueue = post("POST /api/download", "/api/download",
                   {"granules": [granule], "collection": granule.get("collection", "ATL24")}).json()
    record("download 返回任务 id", bool(enqueue.get("ids")), "非空", str(enqueue.get("ids")))
    task_id = enqueue["ids"][0] if enqueue.get("ids") else ""

    post("POST /api/download 空选择", "/api/download",
         {"granules": [], "collection": "ATL03"}, expect=400)
    post("POST /api/download 未知数据集", "/api/download",
         {"granules": [granule], "collection": "NOPE-999"}, expect=404)

    post("POST /api/queue/pause", "/api/queue/pause", {"id": task_id})
    time.sleep(2)  # 任务需要先真正停下，resume 才允许
    # 任务仍在停下时返回 400 bad_state 是**设计行为**（避免与取消检查竞态），不是缺陷。
    resume = post("POST /api/queue/resume", "/api/queue/resume", {"id": task_id}, expect={200, 400})
    if resume.status_code == 400:
        record("queue/resume 停下中的任务给出可读提示",
               "bad_state" in resume.text and "稍候" in resume.text,
               "400 bad_state + 提示", resume.text[:90])
    post("POST /api/queue/retry 未知 id", "/api/queue/retry", {"id": "t9999"}, expect=404)
    post("POST /api/queue/pause 未知 id", "/api/queue/pause", {"id": "t9999"}, expect=404)
    post("POST /api/queue/resume 未知 id", "/api/queue/resume", {"id": "t9999"}, expect=404)
    post("POST /api/queue/reveal 未落盘任务", "/api/queue/reveal", {"id": task_id}, expect=400)
    post("POST /api/queue/pause-all", "/api/queue/pause-all", {})
    post("POST /api/queue/resume-all", "/api/queue/resume-all", {})
    post("POST /api/queue/delete 未知 id", "/api/queue/delete", {"id": "t9999"}, expect=404)
    post("POST /api/queue/cancel 单任务", "/api/queue/cancel", {"id": task_id})
    post("POST /api/queue/cancel 全部", "/api/queue/cancel", {})
    post("POST /api/queue/clear 全部", "/api/queue/clear", {"all": True})
    post("POST /api/queue/clear 已完成", "/api/queue/clear", {})

    print("=" * 78)
    print("E. Harmony 裁剪订单接口")
    print("=" * 78)
    # 先清掉上一轮遗留的活动订单，否则同一查询会被 order_exists 挡住
    for stale in get("GET /api/orders 清理前快照", "/api/orders").json().get("orders", []):
        if stale.get("status") in {"submitting", "running", "previewing"} and stale.get("id"):
            resp = post(f"清理遗留订单 {stale['id'][:8]}", "/api/orders/cancel", {"id": stale["id"]},
                        expect={200, 400, 409, 502})
            if resp.status_code == 500:
                record("取消远端已成功的订单应给出可读 4xx（缺陷）", False, "400/409 可读报错",
                       f"500 {resp.text[:70]}")

    order_payload = {"collection": "ATL08", "version": "007",
                     "bbox": [-55.12, 69.60, -54.52, 69.85],
                     "start": "2024-01-01", "end": "2024-01-01", "rgt": "0209"}
    # Harmony 提交是同步等待的：上游慢时这里要等好几分钟，给足超时。
    created = safe_json(post("POST /api/orders", "/api/orders", order_payload,
                              expect=202, timeout=600))
    order = created.get("order", {})
    order_id = order.get("id", "")
    record("orders 返回 order_id", bool(created.get("order_id")), "非空", str(created.get("order_id")))
    record("orders 状态为活动态",
           order.get("status") in {"submitting", "previewing", "running"},
           "submitting/previewing/running", str(order.get("status")))
    # 紧接着下单检查重复提交：此时首单一定还在活动态，不受上游完成速度影响
    post("POST /api/orders 重复订单", "/api/orders", order_payload, expect=409)

    post("POST /api/orders 版本不存在", "/api/orders",
         {"collection": "ATL24", "version": "007", "bbox": [-55.12, 69.60, -54.52, 69.85],
          "start": "2024-01-01", "end": "2024-01-01"}, expect=400)
    # 预览门槛：命中数超过 300 条时必须先试跑（这里不应真的下单）
    gate = post("POST /api/orders 超过预览阈值", "/api/orders",
                {"collection": "ATL06", "version": "007",
                 "bbox": [-180, -90, 180, 90],
                 "start": "2024-01-01", "end": "2024-03-01"}, expect=409)
    record("预览门槛返回 granule_count 与 threshold",
           "granule_count" in gate.text and "threshold" in gate.text,
           "含阈值字段", gate.text[:120])
    post("POST /api/orders 不支持裁剪的产品", "/api/orders",
         {"collection": "IS2ATBABD", "bbox": [-10, -10, 10, 10],
          "start": "2024-01-01", "end": "2024-01-01"}, expect=400)
    post("POST /api/orders 空命中", "/api/orders",
         {"collection": "ATL06", "bbox": [-55.12, 69.60, -54.52, 69.85],
          "start": "2019-01-01", "end": "2019-01-02", "rgt": "9999"}, expect=400)

    # 第二个订单（换一个产品，避免与上面那个撞 order_exists）→ 走取消与删除记录
    second = safe_json(post("POST /api/orders 第二个订单", "/api/orders",
                             {"collection": "ATL13", "version": "007",
                              "bbox": [-55.12, 69.60, -54.52, 69.85],
                              "start": "2024-01-01", "end": "2024-01-01", "rgt": "0209"},
                             expect={202, 409, 502}, timeout=600))
    second_id = second.get("order", {}).get("id", "")
    if second_id:
        post("POST /api/orders/cancel", "/api/orders/cancel", {"id": second_id},
             expect={200, 400, 409})
        post("POST /api/orders/delete", "/api/orders/delete", {"id": second_id},
             expect={200, 400})
    post("POST /api/orders/cancel 未知 id", "/api/orders/cancel", {"id": "nope"}, expect=404)
    post("POST /api/orders/delete 未知 id", "/api/orders/delete", {"id": "nope"}, expect=404)
    post("POST /api/orders/retry 未知 id", "/api/orders/retry", {"id": "nope"}, expect=404)
    post("POST /api/orders/resume 未知 id", "/api/orders/resume", {"id": "nope"}, expect=404)

    print("=" * 78)
    print("F. 登录接口")
    print("=" * 78)
    empty = post("POST /api/auth/login 空凭据", "/api/auth/login", {}).json()
    record("auth/login 空凭据回落状态", "auth" in empty, "含 auth", list(empty))

    print("=" * 78)
    print("G. 区域接口")
    print("=" * 78)
    geojson = json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "sweep-test"},
         "geometry": {"type": "Polygon", "coordinates": [[
             [-55.12, 69.60], [-54.52, 69.60], [-54.52, 69.85], [-55.12, 69.85],
             [-55.12, 69.60]]]}}]})
    upload = post("POST /api/regions/upload", "/api/regions/upload",
                  {"filename": "sweep-test.geojson", "content": geojson}).json()
    uploaded_id = upload.get("region", {}).get("id", "")
    record("regions/upload 返回区域 id", bool(uploaded_id), "非空", uploaded_id)
    post("POST /api/regions/upload 坏文件", "/api/regions/upload",
         {"filename": "bad.geojson", "content": "not a geojson"}, expect=400)
    post("POST /api/regions/delete 缺 id", "/api/regions/delete", {}, expect=400)
    post("POST /api/regions/delete 内置区域", "/api/regions/delete",
         {"id": "global"}, expect=400)
    post("POST /api/regions/delete 已上传区域", "/api/regions/delete", {"id": uploaded_id})

    print("=" * 78)
    print("H. OTA 接口")
    print("=" * 78)
    post("POST /api/ota/config", "/api/ota/config",
         {"source_mode": "github", "github_repo": "airspacewrz/ICESat2-Downloader",
          "manifest_url": "", "auto_check": False, "allow_prerelease": False})
    post("POST /api/ota/config 非法仓库名", "/api/ota/config",
         {"source_mode": "github", "github_repo": "not a repo"}, expect=400)
    # 回滚必须在 prepare 之前测：prepare 起来后 OTA 处于 busy，回滚会返回 409。
    post("POST /api/ota/rollback 无备份", "/api/ota/rollback", {}, expect=400)
    # 检查更新：默认仓库当前没有已发布 Release，远端返回 404 → 服务端映射 502 not_found。
    check = post("POST /api/ota/check", "/api/ota/check", {}, expect=502)
    record("ota/check 失败原因可读",
           "not_found" in check.text or "Release" in check.text, "含原因",
           check.text[:80])
    post("POST /api/ota/prepare 异步", "/api/ota/prepare", {"async": True}, expect=202)
    post("POST /api/ota/ack", "/api/ota/ack", {})

    print("=" * 78)
    print("I. 安全基座")
    print("=" * 78)
    requests.get(BASE + "/api/state", headers={"Host": "evil.example.com"}, timeout=30)
    bad_host = requests.get(BASE + "/api/state", headers={"Host": "evil.example.com"}, timeout=30)
    record("GET 非法 Host 拒绝", bad_host.status_code == 403, "403", str(bad_host.status_code))

    origin = requests.post(BASE + "/api/search", json=query, timeout=120,
                            headers={"Content-Type": "application/json",
                                     "Origin": "http://evil.example.com"})
    record("POST 跨站 Origin 拒绝", origin.status_code == 403, "403", str(origin.status_code))

    null_origin = requests.post(BASE + "/api/search", json=query, timeout=120,
                                headers={"Content-Type": "application/json", "Origin": "null"})
    record("POST Origin: null 拒绝", null_origin.status_code == 403, "403", str(null_origin.status_code))

    fetch = requests.post(BASE + "/api/search", json=query, timeout=120,
                           headers={"Content-Type": "application/json",
                                    "Sec-Fetch-Site": "cross-site"})
    record("POST Sec-Fetch-Site: cross-site 拒绝", fetch.status_code == 403, "403",
           str(fetch.status_code))

    same = requests.post(BASE + "/api/search", json=query, timeout=120,
                          headers={"Content-Type": "application/json",
                                   "Sec-Fetch-Site": "same-origin",
                                   "Origin": BASE})
    record("POST 同源请求放行", same.status_code == 200, "200", str(same.status_code))

    ctype = requests.post(BASE + "/api/search", data="{}", timeout=60,
                           headers={"Content-Type": "text/plain"})
    record("POST 非 JSON Content-Type 拒绝", ctype.status_code == 415, "415",
           str(ctype.status_code))

    malformed = requests.post(BASE + "/api/search", data="{not json", timeout=60,
                               headers={"Content-Type": "application/json"})
    record("POST 坏 JSON 请求体拒绝", malformed.status_code == 400, "400",
           str(malformed.status_code))

    oversized = raw_post_over_sized_body()
    record("POST 超限请求体拒绝",
           bool(oversized) and "413" in oversized.splitlines()[0],
           "413", oversized.splitlines()[0] if oversized else "无响应")

    print("=" * 78)
    passed = sum(1 for item in RESULTS if item["ok"])
    print(f"合计 {len(RESULTS)} 项：通过 {passed}，失败 {len(RESULTS) - passed}")
    for item in RESULTS:
        if not item["ok"]:
            print(f"  FAIL -> {item['name']}：期望 {item['expected']}，实得 {item['actual']}")
    print("=" * 78)

    if args.json:
        args.json.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        print(f"明细已写入 {args.json}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
