# ICESat-2 数据检索与下载工具（`ICESat2-Downloader`）项目规划方案

> 基于 [`SWOT-Downloader`](https://github.com/airspacewrz/SWOT-Downloader) 架构演化设计 · 以 **`icepyx >= 2.0`** 与 **`earthaccess >= 0.19`** 为基础 · 面向全量 NASA NSIDC ICESat-2（ATLAS）产品

---

## 一、项目定位与核心目标

### 1.1 基本约束与工程边界
* **独立工程目录**：`D:\09_Code\tools\ICESat2-Downloader`（独立 Git 仓库与虚拟环境，与 `D:\09_Code\tools\SWOT` 解耦，避免把 `icepyx` / `harmony-py` / `geopandas` / `shapely` / `h5py` 等地理空间科学计算依赖引入轻量级的 SWOT 工具）。
* **核心包名与运行默认项**：
  * Python 包名：`icesat2_tool`（命令行入口 `python -m icesat2_tool` 与网页入口 `python run.py`）
  * 默认端口：`http://127.0.0.1:8731/`（错开 `SWOT-Downloader` 默认的 `8730` 端口，两套工具可同时开在同一台电脑上并行使用）
  * 默认数据目录：`./ICESat2_data`
* **数据范围（全量覆盖 ICESat-2 / ATLAS）**：
  * 专注新一代 **ICESat-2（ATLAS 仪器）**，不包含早期 2003–2009 年 ICESat-1（GLAS）历史任务。
  * 目标覆盖 NASA **NSIDC Earthdata Cloud（`NSIDC_CPRD`）** 下的**全部在线 ICESat-2 数据集合**（2026-11-28 实测 CMR 共收录 **39 个唯一产品短名 / 42 个集合版本**，旧库 `NSIDC_ECS` 已清零迁移完毕），并支持一键从 CMR 实时刷新自动收录后续新增数据集与新版产品。

### 1.2 设计目标
1. **一个工具下载全家族 ICESat-2 数据**：不仅覆盖核心沿轨标准产品（`ATL03`、`ATL06`、`ATL08`、`ATL10`、`ATL12`、`ATL13`、`ATL24` 等），同时囊括 **Quick Look（`*QL`）**、**低延迟（`ATL03LL`）**、**格网地形/冰盖变化（`ATL14`–`ATL23`、`ATL28`）** 以及 **非 `ATL*` 命名的 L4 衍生产品（`IS2*`、`NSIDC-0773/0782`）**。
2. **双引擎按需切换**：既支持通过 `icepyx v2` 调 **NASA Harmony 云端裁剪（空间/时间裁切 HDF5）**（对单文件动辄数 GB 的 `ATL03` 光子数据极为关键），也支持 **直链并发 HTTP Range 断点续传**（对 `services=2` 不支持 Harmony 裁剪的格网、L4、Quick Look 产品以及少量 `ATL06/08/13` 文件更高速可控）。
3. **高复用安全桌面控制台体验**：完整继承 `SWOT-Downloader` 的四栏联动控制台、地图选区、断点恢复、安全校验（Host/Origin/CSRF）及独立 OTA 自升级能力。

---

## 二、NSIDC 全量 ICESat-2 数据目录与能力分级

> 以下清单基于 2026-11-28 对 `https://cmr.earthdata.nasa.gov/search/collections.umm_json?provider=NSIDC_CPRD&platform=ICESat-2` 的实时探测结果整理（共 **39 个唯一产品 / 42 个版本**）。

### 2.1 核心沿轨科学产品（10 个短名 / 11 版本，CMR 关联 `services=4`）

该组产品在 CMR 中原生绑定 Harmony 云端裁剪服务，**同时支持「`icepyx` Harmony 空间/时间裁剪」与「`earthaccess` 整文件直链断点续传」**双模式：

| 短名 | 最新版本 | 官方 DOI | 几何类型 | 主要用途与学科 |
| :--- | :---: | :--- | :---: | :--- |
| `ATL03` | `007` | `10.5067/ATLAS/ATL03.007` | 沿轨 RGT | L2A 全球定位光子高程（所有高级产品基础；体积巨大，推荐默认开启 Harmony 空间裁剪） |
| `ATL04` | `007` | `10.5067/ATLAS/ATL04.007` | 沿轨 RGT | L2A 归一化相对后向散射剖面（大气基准） |
| `ATL06` | `007` | `10.5067/ATLAS/ATL06.007` | 沿轨 RGT | L3A 陆冰/冰川表面高程与坡度（20 m 分段） |
| `ATL07` | `007` | `10.5067/ATLAS/ATL07.007` | 沿轨 RGT | L3A 海冰与冰间水道表面高程 |
| `ATL08` | `007` | `10.5067/ATLAS/ATL08.007` | 沿轨 RGT | L3A 陆地地形高程与森林植被冠层高度 |
| `ATL09` | `007` | `10.5067/ATLAS/ATL09.007` | 沿轨 RGT | L3A 校准大气后向散射剖面与云层参数 |
| `ATL10` | `007` | `10.5067/ATLAS/ATL10.007` | 沿轨 RGT | L3A 海冰干舷高度（Freeboard） |
| `ATL12` | `007` | `10.5067/ATLAS/ATL12.007` | 沿轨 RGT | L3A 开阔海域海面高度剖面 |
| `ATL13` | `007` | `10.5067/ATLAS/ATL13.007` | 沿轨 RGT | L3A 内陆湖泊、河流与近岸水体高程 |
| `ATL24` | `003` / `002` | `10.5067/ATLAS/ATL24.003` | 沿轨 RGT | L3A 沿轨近岸浅水光学折射改正测深（Bathymetry） |

### 2.2 低延迟、快速预览、遥测与跨轨道序列（9 个短名，CMR `services=2`）

该组产品**仅支持整文件下载（直链并发断点续传或 `icepyx subset=False`）**；若用户勾选这些产品，界面自动引导走直连队列：

| 短名 | 最新版本 | 官方 DOI | 几何类型 | 主要用途 |
| :--- | :---: | :--- | :---: | :--- |
| `ATL02` | `007` | `10.5067/ATLAS/ATL02.007` | 沿轨 RGT | L1B 转换遥测数据 |
| `ATL03LL` | `007` | `10.5067/ATLAS/ATL03LL.007` | 沿轨 RGT | L2A 低延迟定位光子数据 |
| `ATL07QL` | `007` | `10.5067/ATLAS/ATL07QL.007` | 沿轨 RGT | 海冰高程 Quick Look 快速预览产品 |
| `ATL08QL` | `007` | `10.5067/ATLAS/ATL08QL.007` | 沿轨 RGT | 陆地与植被冠层 Quick Look 快速预览 |
| `ATL09QL` | `007` | `10.5067/ATLAS/ATL09QL.007` | 沿轨 RGT | 大气层剖面 Quick Look 快速预览 |
| `ATL10QL` | `007` | `10.5067/ATLAS/ATL10QL.007` | 沿轨 RGT | 海冰干舷 Quick Look 快速预览 |
| `ATL13QL` | `007` | `10.5067/ATLAS/ATL13QL.007` | 沿轨 RGT | 内陆水体高程 Quick Look 快速预览 |
| `ATL11` | `007` | `10.5067/ATLAS/ATL11.007` | 沿轨时间序列 | L3B 坡度校正陆冰高程多周期时间序列 |
| `ATL11XO` | `007` | `10.5067/2FOFV9ZZNKTX` | 交叉点 | ATL11 轨道交叉点（Crossing-Track）数据集 |

### 2.3 格网与时间合成产品（12 个短名 / 14 版本，CMR `services=2`）

格网产品覆盖极地或全球区域分块（非单次 91 天 RGT 沿轨条带），支持直链断点续传并在前端自动切换为**格网分片卡片视图**：

| 短名 | 版本 | 官方 DOI | 覆盖与说明 |
| :--- | :---: | :--- | :--- |
| `ATL14` | `006` / `005` | `10.5067/ATLAS/ATL14.006` | 南北极陆冰高分辨率格网 DEM |
| `ATL15` | `006` / `005` | `10.5067/ATLAS/ATL15.006` | 南北极陆冰格网高程变化时间序列（$\Delta h$） |
| `ATL16` | `006` | `10.5067/ATLAS/ATL16.006` | 周尺度格网大气产品 |
| `ATL17` | `006` | `10.5067/ATLAS/ATL17.006` | 月尺度格网大气产品 |
| `ATL18` | `001` | `10.5067/ATLAS/ATL18.001` | 任务合成格网地形与植被冠层参数 |
| `ATL19` | `004` | `10.5067/ATLAS/ATL19.004` | 月尺度格网动力海洋地形（DOT） |
| `ATL20` | `005` | `10.5067/ATLAS/ATL20.005` | 日/月尺度格网海冰干舷高度 |
| `ATL20QL` | `005` | `10.5067/ATLAS/ATL20QL.005` | 格网海冰干舷 Quick Look 快速预览 |
| `ATL21` | `004` | `10.5067/ATLAS/ATL21.004` | 日/月尺度极地格网海面高度异常（SSHA） |
| `ATL22` | `004` | `10.5067/ATLAS/ATL22.004` | 内陆水体平均高程格网合成产品 |
| `ATL23` | `002` | `10.5067/ATLAS/ATL23.002` | 月尺度 3 个月滑动平均格网 DOT |
| `ATL28` | `001` | `10.5067/ATLAS/ATL28.001` | 月尺度格网地形与植被冠层参数 |

### 2.4 L4 与非 `ATL*` 衍生高阶产品（8 个短名，CMR `services=2`）

该组产品同样归属 `NSIDC_CPRD`（`platform=ICESat-2`），但短名不以 `ATL` 开头；部分较新数据集尚未进入 `icepyx` 硬编码产品白名单，本系统通过 **CMR 集合发现 + `earthaccess` 直链通道** 实现 100% 检索与下载支持：

| 短名 | 版本 | 官方 DOI | 产品说明 |
| :--- | :---: | :--- | :--- |
| `IS2ATBABD` | `1` | `10.5067/D2E2L5GK7ER3` | 30 m 沿轨北方森林地上生物量密度 |
| `IS2CHM` | `1` | `10.5067/J8DMNXTBZ22J` | ICESat-2 衍生冠层高度模型（CHM） |
| `IS2GZANT` | `1` | `10.5067/RI67B92708M9` | 南极冰架接地带（Grounding Zone）L4 数据 |
| `IS2MPDDA` | `3` | `10.5067/LLRQ29WG4MZH` | 海冰融池特征（DDA 算法衍生） |
| `IS2SITDAT4` | `001` | `10.5067/JTI5YG3S6VAJ` | L4 沿轨海冰厚度产品 |
| `IS2SITMOGR4` | `4` | `10.5067/TXDHDJ1JT0CG` | L4 月尺度格网海冰厚度 |
| `NSIDC-0773` | `1` | `10.5067/04YYIKXW0GJS` | ICESat-2 与 CryoSat-2 北极积雪深度和海冰厚度 |
| `NSIDC-0782` | `1` | `10.5067/L3LSVDZS15ZV` | MEaSUREs ITS_LIVE 南极接地冰盖高程变化 |

---

## 三、`SWOT-Downloader` 框架复用与重构映射

### 3.1 模块复用对照表

| 所属层面 | `SWOT-Downloader` 参考模块 | `ICESat2-Downloader` 新模块策略 | 复用程度 |
| :--- | :--- | :--- | :---: |
| **启动器与环境** | `run.py` / `test_environment.py` | **迁移改造**：端口默认 `8731`；保留 `.venv` 自动切换与端口占用检测；新增 `icepyx` / `harmony-py` / `shapely` / NSIDC CMR 连通性自检 | ~85% |
| **HTTP 安全底座** | `swot_tool/server.py` | **直接复用 + 扩展路由**：保留 `Host` / `Origin` / `Sec-Fetch-Site` 防御、20 MiB JSON 上限、`.server.lock`、SSE `/api/events`；新增 `/api/orders/*` Harmony 订单接口 | ~85% |
| **NASA 登录认证** | `swot_tool/auth.py` | **直接复用**：NSIDC 与 PO.DAAC 同属 NASA URS，复用环境变量 → `~/_netrc` / `~/.netrc` → 网页会话登录与 401 自动失效重试 | ~95% |
| **空间选区与底图** | `swot_tool/regions.py` + `web/geo/basemap.json` | **复用 + 增强**：保留 KML/GeoJSON 上传管理与离线矢量底图；新增**逆时针绕序（CCW）修复**及输出临时简化 `.geojson` 供 `icepyx.Query(spatial_extent=...)` 直接调用 | ~90% |
| **OTA 远程自升级** | `swot_tool/ota/*` + `scripts/ota_apply_helper.py` + `build_ota_release.py` | **直接复用**：修改受管包名 `icesat2_tool`、默认数据目录 `ICESat2_data` 与目标 GitHub 仓库 | ~95% |
| **产品目录引擎** | `swot_tool/catalog.py` | **重写**：内置上述 39 产品/42 版本快照 `nsidc_collections.json`；标记 `geometry_mode`（`track` / `grid` / `time_series`）与 `supports_harmony_subset`（依据 UMM `services`） | 重写 |
| **文件名与周期** | `swot_tool/granule.py` | **重写**：计算 ICESat-2 **91 天重复周期**（起算日 `2018-10-14`）与相位；解析 `RGT (0001–1387)`、`Cycle`、`Segment (01–14)` 及非标准格网/L4 命名 | 重写 |
| **检索核心引擎** | `swot_tool/search.py` | **重写**：以 `icepyx.Query` 为主入口完成参数校验与检索，并用 CMR `granules.json` 按 91 天切窗并行补充体积、直链与轨线几何（突破 `icepyx` 静态产品列表限制） | 重写 |
| **双引擎下载器** | `swot_tool/download.py` | **扩展 + 新增 `harmony_orders.py`**：保留直链并发 + HTTP Range `.part` 断点续传引擎；新增基于 `icepyx v2 Order` 的异步 Harmony 裁剪订单持久化管理器 | 扩展 |
| **Web 四栏界面** | `web/index.html` / `styles.css` / `app.js` | **保留交互骨架，升级视觉与业务视图**：ATLAS 532nm 激光翠绿主色（`#34D399`）；`RGT × 91 天周期` 矩阵（格网产品自适应分片卡片）；激光轨迹绘图；队列 + 订单双面板 | ~70% |
| **CLI 命令行** | `swot_tool/cli.py` | **复用框架**：保留 `catalog / search / download / serve / auth / update`，新增 `orders` 子命令与 `--rgt / --cycle / --version / --subset / --skip-preview` | ~80% |

### 3.2 目标仓库目录树

```text
D:\09_Code\tools\ICESat2-Downloader\
├── docs/
│   └── PLAN_ICESAT2_DOWNLOADER.md    # 本文档
├── icesat2_tool/
│   ├── __init__.py                   # 版本号、导出与默认数据目录常量
│   ├── __main__.py                   # python -m icesat2_tool
│   ├── catalog.py                    # NSIDC 全量 39 产品目录 + CMR 在线刷新
│   ├── granule.py                    # ATL*/IS2* 文件名解析 + 91 天周期 & RGT 计算
│   ├── auth.py                       # NASA Earthdata 凭据管理（env / netrc / Web 会话）
│   ├── regions.py                    # KML/GeoJSON 解析、CCW 多边形修正与简化导出
│   ├── search.py                     # icepyx.Query + CMR 双通道检索与矩阵统计
│   ├── download.py                   # 直链并发下载队列（HTTP Range 断点续传 + .part）
│   ├── harmony_orders.py             # icepyx v2 Harmony Order 异步提交、轮询、恢复与 .h5 拉取
│   ├── server.py                     # 安全 HTTP API + SSE 推送 + 静态前端托管
│   ├── cli.py                        # CLI 子命令入口
│   ├── data/
│   │   ├── nsidc_collections.json    # 39 个 ICESat-2 集合离线基线快照
│   │   └── basemap_fallback.json     # 可选轻量说明
│   └── ota/                          # 独立 OTA 自升级模块
├── regions/                          # 内置典型 ICESat-2 研究区（青藏高原湖泊/冰川、格陵兰、南极冰架、珠峰、亚马逊森林等）
├── web/
│   ├── index.html                    # 四栏控制台 + 双标签下载抽屉/队列视图
│   ├── styles.css                    # 深海极地暗色舱 + 532nm 激光翠绿默认主题 + 浅色/6 套配色
│   ├── app.js                        # 检索控制器、RGT×周期矩阵、轨道地图板、直链/订单联动
│   └── geo/basemap.json              # Natural Earth 离线矢量底图（直接复用）
├── scripts/
│   ├── build_catalog_snapshot.py     # 一键拉取 CMR 生成 nsidc_collections.json 快照
│   ├── ota_apply_helper.py           # 独立脱钩 OTA 替换与健康检查辅助脚本
│   └── build_ota_release.py          # OTA 发版 ZIP + SHA-256 + Manifest 打包器
├── tests/                            # 全离线单测 + E2E 测试集
├── assets/readme/                    # README SVG 视觉资产
├── run.py
├── test_environment.py
├── requirements.txt
└── README.md
```

---

## 四、核心技术架构设计

### 4.1 双路径检索与下载数据流

```mermaid
flowchart LR
    U["用户选区 (BBox / KML / GeoJSON) + 产品 + 时间 / RGT / Cycle"] --> R["regions.py: CCW 绕序规范化 + 顶点数保护"]
    R --> S["search.py: icepyx.Query 校验 + CMR 91天切窗并行检索"]
    S --> M["聚合 RGT × 91天周期矩阵 + 激光轨迹线 + 精确文件体积"]
    M -->|模式 A: 空间/时间裁剪（services=4 产品，如 ATL03）| H["harmony_orders.py: icepyx.order_granules + 持久化 order_id"]
    H -->|>300 条触发 previewing| P{"前端确认 skip_preview 或分批?"}
    P -->|确认继续| D1["轮询 Harmony 状态并下载裁剪后 .h5 至 ICESat2_data"]
    M -->|模式 B: 整文件直连（全部 39 产品通用）| D2["download.py: earthaccess 直链并发 + HTTP Range 断点续传"]
    D1 --> SSE["EventBus (SSE) 实时刷新前端进度条与文件目录"]
    D2 --> SSE
```

### 4.2 `icepyx` v2.x 集成关键策略（规避真实坑点）

1. **绕开 `icepyx` 静态白名单滞后限制**：
   * `icepyx` 内置了已认知的短名列表；当用户选择最新上线或非 `ATL*` 集合（例如 `ATL24` 旧版本环境、`ATL28`、`IS2ATBABD`、`IS2CHM`、`IS2SITMOGR4`、`NSIDC-0773/0782`）时，`ipx.Query()` 可能抛出不支持提示。
   * **解决**：`search.py` 在捕获 `icepyx` 白名单拒绝异常或识别到 `harmony_capable=False` 时，自动无缝切换由本项目的 **CMR `granules.json` 检索路径 + `earthaccess` 直链下载引擎** 承接；既保留了 `icepyx` 的标准能力，又确保 **100% 所有 39 个 ICESat-2 数据集可查可下**。
2. **明确 Harmony v2 裁剪能力边界**：
   * 实测验证 `icepyx v2.x` 对接 NASA Harmony 后，支持按 **BBox / 多边形（空间）** 与 **起止日期时刻（时间）** 裁剪并加速下载（对 `ATL03` 可减少 80%–98% 无关数据量）；
   * Harmony 当前对 ICESat-2 **暂不支持服务端变量子集裁剪与格式转码**，下发文件均为标准 **HDF5（`.h5`）**；因此前端与 CLI 需诚实标注「仅空间/时间裁剪（输出 HDF5）」，不提供会误导用户的无效变量勾选或 GeoTIFF 转码假开关（后续若用户需要导出 CSV/GeoJSON，可另加本地轻量解析命令，本版先聚焦检索与稳定下载）。
3. **Harmony 大单（>300 Granules）与重启恢复**：
   * 当订单包含 >300 个 granule 时，`icepyx v2` 默认进入 `previewing` 暂停态，防止用户误触发海量云端计算。
   * 计划方案：检索阶段即给出精确命中数与估算总大小；在提交 `POST /api/orders` 前，若预计数量 >300，前端弹窗提示「超过 300 条将触发云端预览限制」，提供 **「仅提交首个周期试跑」** 或 **「确认跳过预览全量提交（`skip_preview=True`）」** 两个清晰选项。
   * 每个订单持久化记录到 `ICESat2_data/orders-state.json`（含 `order_id`、产品、版本、区域、状态、已下载文件数、目标路径），后台守护线程重启服务后自动恢复尚未处于终态（`complete / failed / cancelled`）的 Harmony 订单轮询与拉取。
4. **文件名解析与 91 天周期（`granule.py`）**：
   * ICESat-2 周期计算常量：`IS2_CYCLE_EPOCH = date(2018, 10, 14)`，`IS2_CYCLE_DAYS = 91`，`RGT_COUNT = 1387`。
   * 标准沿轨正则提取：`^(?P<prod>ATL\d{2}(?:LL|QL|XO)?)_(?P<ts>\d{14})_(?P<rgt>\d{4})(?P<cycle>\d{2})(?P<seg>\d{2})_(?P<ver>\d{3})_(?P<rev>\d{2})`。
   * 跨周期 / 格网产品（`ATL11`、`ATL14–23`、`ATL28`、`IS2*`、`NSIDC-*`）使用日期/区域字段提取与 `geometry_mode` 分发，缺省 `rgt` / `cycle` 时由时间范围按 91 天周期兜底或标记为格网分片，不强行拼假轨道号。

### 4.3 HTTP 接口契约

沿用 `SWOT-Downloader` 安全中间层（严格 `Host`、同源 `Origin` / `Sec-Fetch-Site`、`application/json` 与 20 MiB 限额），接口清单如下：

| 方法与路由 | 用途 | 关键返回 / 状态码 |
| :--- | :--- | :--- |
| `GET /api/state` | 系统初始快照 | 当前可用后端（`icepyx` / `earthaccess`）、数据目录、磁盘空间、凭据状态 |
| `GET /api/catalog` | 获取 ICESat-2 集合目录 | 全量 39 产品 / 42 版本分组、版本号列表、`geometry_mode`、`supports_harmony_subset` |
| `POST /api/catalog/refresh` | 在线从 CMR 刷新集合 | 拉取最新 `NSIDC_CPRD` `platform=ICESat-2` 目录与版本 |
| `POST /api/search` | 执行时空与轨道检索 | 命中列表（≤3000 条预览上限）、`RGT × 91 天周期` 矩阵、估算总大小、轨线几何 |
| `POST /api/download` | 直连文件批量入队 | 防路径穿越与去重，返回入队条数与 `queued_mb`（400/200） |
| `GET /api/queue` 与 `/api/queue/*` | 直连下载队列控制 | 暂停/继续/重试/删除/清空/打开本地目录 |
| `POST /api/orders` | 创建 `icepyx` Harmony 裁剪订单 | 返回 `order_id`；超 300 条且未传 `skip_preview` 返回 `409 preview_required` |
| `GET /api/orders` 与 `/api/orders/{cancel,retry,delete}` | 查询与管理云端裁剪订单 | 实时阶段、已就绪文件数、下载目标路径 |
| `GET /api/regions` / `upload` / `delete` | 内置与上传研究区管理 | `.kml` / `.geojson` / `.json`（保留 `regions/uploads/` 隔离） |
| `GET/POST /api/auth/*` | NASA Earthdata 凭据校验 | 内存登录校验或可选写入 `netrc` |
| `GET/POST /api/ota/*` | 软件检查更新、应用与回滚 | 完全沿用 `SWOT-Downloader` 已加固接口 |
| `GET /api/events` | SSE 实时事件流 | 同步直连任务进度、Harmony 订单状态变更与 OTA 状态 |

### 4.4 Web 四栏控制台视觉与交互调整

1. **视觉身份**：沿用深海极地暗色面板基调（`#0A0F14` / `#111922`），将默认主题强调色设定为 **ICESat-2 ATLAS 532nm 绿光激光翠绿（`#34D399`）**，已勾选/高亮轨迹保持高识别度 **琥珀金（`#F0A93B`）**，继续支持浅色模式与 6 套配色一键切换。
2. **左侧参数栏**：
   * 产品选择器支持**按学科分类筛选**（陆冰冰川 / 海冰 / 陆地植被 / 内陆水体 / 海洋与测深 / 大气云 / 格网与 L4），并显示各产品是否支持「云端裁剪」。
   * 新增 **版本号下拉**（默认追踪最新如 `007`，支持切回旧版）与可折叠的 **`RGT`（`0001–1387`）/ `Cycle` / `Segment` 精确过滤**。
3. **矩阵与地图自适应**：
   * 选中沿轨产品（如 `ATL03/06/07/08/10/12/13/24`）时：左上呈现 **`RGT × 91 天周期`** 覆盖矩阵，右栏显示 **91 天周期相位环**；地图板渲染斜向 **ICESat-2 轨道轨迹线**（点击轨道线可直接勾选/反选文件）。
   * 选中格网/L4 产品（如 `ATL14/15/18/19/20/28`、`IS2*`）时：自动切换为按区域/时间周期聚合的分片矩阵或清单，避免出现空白无意义矩阵。
4. **下载操作与双通道视图**：
   * 当命中 `services=4` 产品时，结果栏同时提供 **「直连整文件下载」** 与 **「Harmony 云端裁剪下单」** 两个主动作（`ATL03` 单文件体积较大时重点提示推荐裁剪）；下载视图顶部提供「直连文件」与「云端裁剪订单」双视图切换或分栏展示。

### 4.5 CLI 命令行规划

```bash
# 查看/刷新全量 ICESat-2 集合目录（含版本与 Harmony 支持标记）
python -m icesat2_tool catalog
python -m icesat2_tool catalog --refresh

# 检索指定区域与 RGT / 周期（支持内置区域名或 KML/GeoJSON 文件或 BBox）
python -m icesat2_tool search -c ATL06 --version 007 \
    --bbox -55 68 -48 71 --start 2024-01-01 --end 2024-06-30 --rgt 0394 --csv hits.csv

# 模式 A：使用 icepyx Harmony 云端空间/时间裁剪下载（推荐 ATL03）
python -m icesat2_tool download -c ATL03 --subset \
    --region regions/everest_glacier.geojson --start 2024-01-01 --end 2024-03-31 \
    --skip-preview -o ./ICESat2_data

# 模式 B：直链多线程断点续传下载（支持全部 39 个产品，含格网与 L4）
python -m icesat2_tool download -c ATL15 --no-subset --start 2020-01-01 --end 2024-12-31 -o ./ICESat2_data

# 查看/续追/取消历史 Harmony 裁剪订单
python -m icesat2_tool orders list
python -m icesat2_tool orders resume <order_id> -o ./ICESat2_data

# 启动 Web 控制台（默认端口 8731）
python run.py
```

---

## 五、分阶段实施路线与验收标准

| 阶段 | 核心交付物 | 预计工作量 | 明确验收标准 |
| :--- | :--- | :---: | :--- |
| **Phase 0<br>独立工程与基建迁移** | 建立 `D:\09_Code\tools\ICESat2-Downloader`；编写 `requirements.txt`（`icepyx>=2.0.0`, `earthaccess>=0.19.0`）；完成依赖安装与环境自检；迁入 `auth.py`、`regions.py`、`server.py` 安全框架、`ota/`、`run.py`、`web/geo/basemap.json` | 0.5 天 | 1. Windows 虚拟环境 `.venv` 干净导入 `icepyx` 与 `earthaccess`<br>2. `python test_environment.py` 可验证 Python、依赖、`netrc`/环境变量与 NSIDC CMR 连通性<br>3. `python run.py` 正常在 `8731` 端口启动空壳服务 |
| **Phase 1<br>全量目录与轨道周期解析** | 编写 `scripts/build_catalog_snapshot.py` 生成 39 产品/42 版本 `nsidc_collections.json`；实现 `catalog.py`（在线刷新+分类+能力识别）与 `granule.py`（91 天周期、1387 RGT、全家族文件名解析） | 1 天 | 1. 离线单测覆盖全部 4 类共 39 种短名格式（含 `ATL03`、`ATL03LL`、`ATL08QL`、`ATL11/11XO`、`ATL14/15`、`ATL24/28`、`IS2*`、`NSIDC-*`）<br>2. 早于 `2018-10-14` 窗口裁剪与跨日界线边界测试全部通过 |
| **Phase 2<br>`icepyx` + CMR 混合检索引擎** | 实现 `search.py`：参数归一化、`icepyx.Query` 集成、非白名单集合 CMR 自动兜底、91 天切窗并行查询、`RGT × 91 天周期` 矩阵汇总、多边形 CCW 自动规范化 | 1.5 天 | 1. 离线 mock 单测验证 `icepyx.Query` 参数传递、白名单外集合回退、限额与 4xx/5xx 重试<br>2. 实网抽测验证青藏高原纳木错 `ATL13`、格陵兰 `ATL06` 与北极 `ATL14`/`IS2CHM` 可正常返回结果 |
| **Phase 3<br>双引擎下载与 Harmony 订单系统** | 迁移优化 `download.py`（直链多线程 + HTTP Range 断点续传）；新建 `harmony_orders.py`（`icepyx.order_granules` 异步提交、>300 门禁、状态机轮询、重启持久化恢复、.h5 下载） | 2 天 | 1. 离线 mock 验证 Harmony 状态机（`submitting → previewing → running → done/failed/cancelled`）与重启续追<br>2. 实测下载单条 `ATL06`（直连）与小范围 `ATL03`（Harmony 空间裁剪）写入 `ICESat2_data` 成功 |
| **Phase 4<br>Web 四栏控制台与 CLI 完善** | 改造 `web/` 前端：ATLAS 532nm 翠绿主题、`RGT × 91 天周期` 矩阵、91 天相位环、激光轨迹绘制与点击选中、直连/订单双队列视图、格网产品自适应卡片；补齐 `cli.py` 与 `regions/*.kml` 内置研究区 | 2 天 | 1. `node --check web/app.js` 退出码 0，Node VM 逻辑单测全绿<br>2. 真实浏览器下端到端验证：选区 → 检索 → 矩阵/地图三处联动 → 直连/Harmony 下单 → OTA 弹窗交互正常 |
| **Phase 5<br>全量离线测试与安全回归** | 补齐 HTTP 安全测试（Host / CSRF / 路径穿越）、目录/命名/检索/双下载引擎/CLI/OTA 多进程 E2E 测试，并在系统 Python 与 `.venv` 双环境下全量跑通 | 1 天 | 双 Python 运行时全量测试 100% 通过且零 `ResourceWarning` / 安全漏洞 |
| **Phase 6<br>README 与仓库发布** | 使用已安装的 `beautify-github-readme` Skill 制作面向用户的简洁 README 与极地/激光主题 SVG 主图，按需初始化 Git 仓库并发布至 GitHub | 0.5 天 | `audit_readme.py` 通过且桌面/移动端 SVG 渲染无裁切重叠 |

---

## 六、关键风险与应对预案

| 风险项 | 影响 | 工程应对方案 |
| :--- | :--- | :--- |
| **Windows 下 `icepyx` 重依赖安装失败或包体积大** | 影响首次环境搭建成功率 | 采用 Python 3.12+ 生态预编译 wheel（`icepyx>=2.0.0`, `shapely>=2.0`, `pyogrio`）；在 `test_environment.py` 与 README 中同时给出 `pip` 与 `conda-forge` 两条清晰路径 |
| **Harmony >300 条触发 `previewing` 或云端排队较慢** | 大单阻塞甚至超时 | 提交前前端显示预估体积与条数；超 300 条弹窗让用户选择「跳过预览继续」或「按周期拆分」；订单状态全部持久化至磁盘，随时重启可断点续追 |
| **`ATL03` 光子数据整文件直连下载过大（单条可达 2–6 GB）** | 占满本地磁盘与带宽 | 对 `ATL03` 勾选并点击直连下载且总预估体积较大时，弹窗提示「建议使用 Harmony 云端裁剪下载以节省 80%+ 流量」，仍允许用户手动坚持直连 |
| **`icepyx` 内部静态数据集名单落后于 NSIDC 上新（如 `IS2*` / 新 `ATL*`）** | 若只走 `icepyx` 校验会报错无法下载 | 目录以 CMR 为准；当 `icepyx` 抛出产品名不支持或无 Harmony 服务绑定时，自动走 CMR + `earthaccess` 直链通道完成检索与下载 |
| **用户上传复杂多边形顺时针绕序或顶点数过多** | CMR / Harmony 返回 HTTP 400 几何错误 | `regions.py` 写入前执行 Shoelace 有向面积检测并反转为逆时针（CCW），超过顶点阈值时做库/算法简化并向用户给出明确提示 |
| **格网与时间合成产品（`ATL14–23`、`ATL28`、`IS2SITMOGR4`）无 RGT 轨道概念** | 硬套沿轨矩阵会导致 UI 空列错乱 | 在 `catalog.py` 通过 `geometry_mode` 显式区分 `along_track` / `gridded` / `time_series`，前端自动隐藏无效 RGT 过滤项并切换展示模式 |

---

*本规划书由现有 `SWOT-Downloader` 工程实践与 2026-11-28 实时 NASA CMR（`NSIDC_CPRD`）接口探测结果生成。确认方案后即可在 `D:\09_Code\tools\ICESat2-Downloader` 按 Phase 0 启动实施。*
