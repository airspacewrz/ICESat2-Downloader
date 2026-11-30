# ICESat-2 控制台 · HTTP API 契约（v1）

> 本文件是 `icesat2_tool/server.py`（后端）与 `web/app.js`（前端）之间的**唯一接口约定**。
> 两者都必须严格遵守本文件；任何一方改动字段都必须同步另一方。
>
> 安全基座沿用 `SWOT-Downloader`：严格 `Host` 校验、同源 `Origin` / `Sec-Fetch-Site` 校验、
> 仅接受 `application/json`、请求体上限 20 MiB、静态资源路径穿越防护。

---

## 一、全局约定

| 项 | 值 |
| :--- | :--- |
| 监听地址 | `http://127.0.0.1:8731/` |
| 数据目录 | `./ICESat2_data` |
| 响应编码 | UTF-8 JSON，`application/json; charset=utf-8` |
| 错误格式 | `{"error": "<人类可读的中文说明>"}`，HTTP 状态码见各接口 |
| 事件流 | `GET /api/events` → `text/event-stream`，每条 `data: {json}\n\n` |

---

## 二、目录与元数据模型

### 2.1 `Collection`（产品/集合）

```jsonc
{
  "short_name": "ATL06",          // 短名（ATL03 / ATL06 / IS2CHM / NSIDC-0773 …）
  "version": "007",               // 最新版本号（CMR UMM Version）
  "versions": ["007", "006"],     // 该短名的全部在线版本（降序）
  "concept_id": "C1234-NSIDC-EEDTEST", // CMR concept-id
  "title": "ATLAS L3A Land Ice Surface Elevation",
  "time_start": "2018-10-14",
  "time_end": "2026-11-01",
  "ongoing": true,
  "doi": "10.5067/ATLAS/ATL06.007",
  "landing_page": "https://nsidc.org/data/atl06",
  "level": "L3",
  "group": "陆冰与冰川",           // 见 §2.3 分组键
  "name_cn": "陆冰表面高程与坡度",
  "fmt": "HDF5",
  "coverage": "沿轨 RGT 条带",
  "summary": "……中文说明……",
  "best_for": "冰盖质量变化、冰川表面高程",
  "note": "",
  "geometry_mode": "along_track", // along_track | gridded | time_series
  "supports_harmony_subset": true,// 是否支持 Harmony 云端空间/时间裁剪
  "harmony_services": [4],
  "status": "现行",
  "has_curated": true,
  "search_url": "https://search.earthdata.nasa.gov/search?dataset_concept_id=…"
}
```

### 2.2 `geometry_mode` 语义

| 值 | 含义 | 典型产品 | 前端表现 |
| :--- | :--- | :--- | :--- |
| `along_track` | 沿轨条带，含 RGT 概念 | ATL03/04/06/07/08/09/10/11/12/13/24、*QL、*LL、ATL11XO | 显示 **RGT × 91 天周期** 矩阵 + 轨道线 |
| `gridded` | 极地/全球格网分片 | ATL14/15/16/17/18/19/20/21/22/23/28、ATL20QL | 显示 **格网分片清单**（按区域+周期聚合），隐藏 RGT 过滤 |
| `time_series` | 多周期合成序列 | ATL11（多周期）、IS2SITMOGR4、NSIDC-0773 | 显示 **时间序列视图**，无 RGT 概念 |

### 2.3 目录分组键（`group`）

当前目录按以下顺序展示非空分组：

1. `沿轨核心产品`
2. `低延迟与快速预览`
3. `格网与时间合成`
4. `L4 与衍生产品`
5. `辅助与遥测`

> `ATL11` / `ATL11XO` 归入 `沿轨核心产品`（虽有 time_series 几何）；
> 其余格网产品归 `格网与时间合成`。

---

## 三、读取接口

### 3.1 `GET /api/state`

系统初始快照。

```jsonc
{
  "catalog": { "total": 42, "current": 42, "by_level": {"L3": 12}, "groups": {...} },
  "regions": [ { "id","label","hint","bbox":[w,s,e,n],"builtin":true,"source":"regions/x.kml" } ],
  "patterns": [ { "id","label","pattern" } ],
  "queue": { /* 同 §3.6 */ },
  "orders": { /* 同 §3.7 */ },
  "disk_free_gb": 214.5,
  "download_root": "D:\\09_Code\\tools\\ICESat2-Downloader\\ICESat2_data",
  "backends": { "icepyx": true, "earthaccess": true, "harmony": true },
  "auth_sources": [ { "id","label","available","detail" } ],
  "harmony": { "available": true, "preview_threshold": 300 }
}
```

### 3.2 `GET /api/catalog`

可选查询参数 `?refresh=1` 触发 CMR 实时刷新。

```jsonc
{
  "summary": { "total": 42, "current": 42, "by_level": {...}, "groups": {...} },
  "groups": { "沿轨核心产品": [ /* Collection */ ] },
  "versions": ["007", "006", "005"],
  "refreshed": false
}
```

### 3.3 `GET /api/auth`

```jsonc
{ "auth": { "ok": true, "strategy": "netrc", "username": "me", "message": "已连接 NASA Earthdata", "kind": "" },
  "sources": [ { "id":"environment", "label":"环境变量 EARTHDATA_USERNAME / EARTHDATA_PASSWORD", "available":false, "detail":"未设置" } ] }
```

### 3.4 `GET /api/regions`

```jsonc
{ "regions": [ { "id","label","hint","bbox":[w,s,e,n],"builtin","source" } ] }
```

### 3.5 `GET /api/orders` — Harmony 裁剪订单列表

```jsonc
{
  "orders": [
    {
      "id": "h7f3a…",
      "order_id": "12345678-90ab-…",     // NASA Harmony order id
      "collection": "ATL03",
      "version": "007",
      "status": "running",               // submitting | previewing | running | complete | failed | cancelled
      "stage": "subsetting",             // 人类可读的阶段说明
      "created_at": 1764000000.0,
      "updated_at": 1764000600.0,
      "granule_count": 42,
      "downloaded": 0,
      "ready": 42,
      "failed": 0,
      "total_bytes": 123456789,
      "target_dir": "D:\\…\\ICESat2_data\\ATL03\\harmony",
      "bbox": [88.0, 30.0, 92.0, 31.5],
      "start": "2024-01-01",
      "end": "2024-03-31",
      "message": ""
    }
  ]
}
```

### 3.6 `GET /api/queue` — 直连下载队列快照

```jsonc
{
  "tasks": [
    { "id":"t0001", "granule_ur":"…", "title":"ATL06…h5", "collection":"ATL06",
      "size_mb": 812.3, "status":"running", "received_mb": 120.5, "speed_mbps": 8.1,
      "pause_requested": false, "progress": 0.148, "message":"下载中",
      "path":"…", "backend":"earthaccess", "checksum":"…", "checksum_algo":"MD5",
      "verified": false, "url":"https://…", "queued_at":…, "started_at":…, "finished_at":… }
  ],
  "counts": { "queued": 3, "running": 1, "done": 10, "error": 0, "paused": 0, "cancelled": 0 },
  "total": 14, "total_mb": 8123.4, "done_mb": 5120.0,
  "root": "D:\\…\\ICESat2_data"
}
```

### 3.7 `GET /api/events`（SSE）

事件对象统一形如 `{"type": "<event>", ...}`：

| `type` | 载荷 | 触发时机 |
| :--- | :--- | :--- |
| `task` | `{"task": {...}}` | 单个下载任务状态/进度变化 |
| `enqueued` | `{"ids": [...], "count": N}` | 批量入队 |
| `paused_all` / `resumed_all` / `cancelled` / `cleared` / `deleted` | 计数或 id 列表 | 队列批量操作 |
| `order` | `{"order": {...}}` | Harmony 订单状态变化 |
| `ota` | `{"status": {...}}` | OTA 状态变化 |

---

## 四、写入接口

### 4.1 `POST /api/search`

请求体：

```jsonc
{
  "collection": "ATL06",          // 短名或 "ATL06_007"（可带版本后缀）
  "version": "007",               // 可选，指定版本；空 = 最新
  "bbox": [88.0, 30.0, 92.0, 31.5],  // [西, 南, 东, 北]，可省略
  "region_id": "nam_co",          // 可选，引用已保存区域（优先于 bbox）
  "start": "2024-01-01",
  "end": "2024-06-30",
  "rgt": "0394",                  // 可选，4 位 RGT 号（沿轨产品）
  "cycle": "103",                 // 可选，3 位周期号
  "segment": "01",                // 可选，2 位分段号
  "granule_pattern": "",          // 可选，CMR readable_granule_name 通配符
  "limit": 2000
}
```

响应体（`SearchResult`）：

```jsonc
{
  "query": { /* 回显的归一化查询 */ },
  "collection": "ATL06",
  "resolved_collection": "ATL06",
  "resolved_version": "007",
  "granules": [
    { "granule_ur":"…", "title":"ATL06…h5", "collection":"ATL06", "size_mb": 812.3,
      "start":"20240101T…", "end":"20240101T…",
      "rgt":"0394", "cycle": 103, "phase": 12, "segment":"01",
      "bbox":[88.1,30.2,91.9,31.4],
      "url":"https://…", "checksum":"…", "checksum_algo":"MD5",
      "provider":"nsidc", "geometry_mode":"along_track" }
  ],
  "total_matched": 128,
  "truncated": false,
  "message": "",
  "error": "",
  "took_seconds": 3.4,
  "rgts": ["0393","0394","0395"],       // 矩阵行轴（有命中的 RGT）
  "axis_rgts": ["0393","0394","0395"],   // 矩阵行轴（时间窗内全部）
  "cycles": [103,104],                   // 有命中的周期
  "axis_cycles": [103,104,105],          // 周期轴（时间窗内全部）
  "matrix": { "0394": { "103": 12, "104": 8 } },   // RGT → 周期 → 文件数
  "cycle_totals": { "103": 40, "104": 38 },
  "rgt_totals": { "0394": 20 },
  "total_size_mb": 51234.5,
  "windows": [ { "cycle":103, "hits":40, "loaded":40 } ],
  "scope_note": "周期轴 103–105，按 3 个 91 天周期窗口查询",
  "supports_harmony": true,
  "harmony_recommended": true,
  "harmony_note": "该产品支持 Harmony 云端空间/时间裁剪，ATL03 单文件可达数 GB，建议优先使用裁剪下载"
}
```

> `matrix` 的行键是 **RGT**，列键是 **91 天周期号**。格网 / 时间序列产品（`geometry_mode != "along_track"`）
> 的 `matrix` 为空对象，由前端改用分片清单视图。

### 4.2 `POST /api/download` — 直连整文件入队

```jsonc
{ "granules": [ { "url":"…", "granule_ur":"…", "title":"…", "size_mb":812.3, "checksum":"…", "checksum_algo":"MD5" } ],
  "collection": "ATL06",
  "force": false }
```

响应：`{"ok":true,"ids":["t0001"],"count":1,"skipped":0,"queued_mb":812.3}`
错误：400（集合名非法 / 无选中文件 / 后端不支持）、404（集合不存在）。

### 4.3 `POST /api/orders` — 创建 Harmony 裁剪订单

```jsonc
{ "collection": "ATL03", "version": "007",
  "bbox": [88.0,30.0,92.0,31.5],
  "region_id": "nam_co",
  "start": "2024-01-01", "end": "2024-03-31",
  "rgt": "0394", "cycle": "",
  "granule_urs": [], // 可选：仅裁剪本次查询中明确勾选的 granule_ur
  "skip_preview": false,
  "target_dir": "" }
```

响应 `202`：

```jsonc
{ "ok": true, "order": { /* 同 §3.5 的订单对象 */ }, "order_id": "1234-…" }
```

错误：

| 状态 | `error` / `code` | 场景 |
| :---: | :--- | :--- |
| 400 | `不支持云端裁剪的产品` | 该产品 `supports_harmony_subset=false` |
| 409 | `preview_required` + `{"granule_count": 812, "threshold": 300}` | 超过 300 条且未传 `skip_preview=true` |
| 409 | `order_exists` | 同一组合已有未终结订单 |
| 502 | `harmony_error` | Harmony 服务不可达 |

### 4.4 `POST /api/orders/{action}` — 订单管理

| 路由 | 请求体 | 语义 |
| :--- | :--- | :--- |
| `/api/orders/cancel` | `{"id":"…"}` | 取消提交或云端作业；若云端已结束，停止本地追踪并保留已下载文件 |
| `/api/orders/resume` | `{"id":"…"}` | 继续云端预览订单，或继续追踪已有云端 ID 的订单 |
| `/api/orders/retry` | `{"id":"…"}` | 重新追踪有云端 ID 的失败订单，否则重新提交可重试订单 |
| `/api/orders/delete` | `{"id":"…"}` | 删除本地订单记录（不删已下载文件） |

响应统一 `{"ok": true, "orders": [...]}`；找不到 id → 404。

### 4.5 队列控制（与 SWOT 一致）

| 路由 | 请求体 | 响应 |
| :--- | :--- | :--- |
| `/api/queue/clear` | `{"all":false}` | `{"ok":true,"removed":N}` |
| `/api/queue/delete` | `{"id":"t0001"}` 或 `{"ids":[...]}` | `{"ok":true,"removed":N}` / 404 |
| `/api/queue/reveal` | `{"id":"t0001"}` | `{"ok":true,"path":"…"}` |
| `/api/queue/cancel` | `{"id":"t0001"}`（省略 = 全部） | `{"ok":true}` |
| `/api/queue/pause` / `resume` / `retry` | `{"id":"t0001"}` | `{"ok":true,"id":"t0001","message":"…"}` / 404 / 400 |
| `/api/queue/pause-all` / `resume-all` | `{"ids":[...]}`（省略 = 全部） | `{"ok":true,"count":N,"pending":N}` |

### 4.6 `POST /api/auth/login`

```jsonc
{ "username":"me", "password":"…", "persist": false }
```
响应：`{"auth": {...}, "sources": [...]}`。

### 4.7 `POST /api/regions/upload` / `/api/regions/delete`

```jsonc
{ "filename":"nam_co.geojson", "content":"{ … }" }   // upload
{ "id":"nam_co-a1b2c3" }                              // delete
```
响应：`{"ok":true,"region":{…},"regions":[…]}`；解析失败 400。

### 4.8 `POST /api/ota/*`

沿用 `SWOT-Downloader`：`config` / `check` / `prepare` / `apply` / `rollback` / `ack`。

---

## 五、前端硬性要求

1. **双下载通道并排**：命中 `supports_harmony_subset=true` 的产品时，结果区必须同时给出
   「直连整文件下载」与「Harmony 云端裁剪下单」两个主动作。
2. **矩阵双轴**：行 = RGT（4 位，如 `0394`），列 = 91 天周期号（3 位）。点击格 / 行 / 列三处联动。
3. **格网与时间序列产品**：`geometry_mode != "along_track"` 时隐藏 RGT 过滤控件，改用分片清单。
4. **主题**：默认强调色 ATLAS 532nm 翠绿 `#34D399`；高亮轨迹琥珀金 `#F0A93B`。
5. **订单视图**：下载抽屉支持「直连文件」/「云端裁剪订单」双视图切换。
6. **诚实标注**：Harmony 仅支持空间/时间裁剪、输出 HDF5；界面**不得**提供变量子集或格式转码开关。
