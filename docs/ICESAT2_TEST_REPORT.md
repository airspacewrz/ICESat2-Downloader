# ICESat-2 Downloader · 逐模块逐按钮测试报告

> 第 3 轮逐项复测（2026-11-30 晚）：全部层级重新逐条执行，**14/14 单元、116/116 API、96/96 浏览器**全部通过；另用真实 Harmony 订单验证了 CLI `orders resume` 与裁剪落盘。
> 第 2 轮（2026-11-30）：把界面上每个模块、每个按钮/控件逐个点一遍，逐项给出判据与结论。
> 第 1 轮的全产品下载矩阵（42/42 直连、10/10 Harmony 裁剪）保留在 [第 1 轮报告](ICESAT2_TEST_REPORT_round1.md)；第 3 轮**没有**重跑那部分数据，结论不重复引用。

## 第 3 轮逐项复测结果

环境：项目 `.venv` Python 3.13.5 + `C:\Python314` Playwright/Chromium；两个隔离实例（API 8741、UI 8742），数据目录均在 `%LOCALAPPDATA%\Temp\opencode`；上游为真实 NASA CMR / Harmony。

| 层级 | 规模 | 结果 |
| :--- | :--- | :--- |
| 前端语法 | `node --check web/app.js` | 通过 |
| 单元回归（逐条单独执行） | 14 项 | **14/14 通过** |
| 环境自检 | earthaccess / icepyx / harmony / shapely / 39 产品 / netrc / CMR | 全部 OK |
| CLI | catalog、auth、search、update status、update check、orders list / resume | 通过（`update check` 因远端无 Release 返回 404，属外部状态） |
| HTTP API 全端点 | 116 项 | **116/116 通过**（2 分 22 秒） |
| 浏览器逐按钮 | 96 项 | **96/96 通过**（1 分 9 秒，无 JS 异常/控制台报错） |
| 真实下载 | Harmony ATL06 单文件 | **16,777,216 字节落盘**，`h5py` 可打开（METADATA / gt1l…gt3r / orbit_info） |

本轮修复与测试脚本加固：

1. **预览门槛不再全量翻 CMR**：`search()` 增加 `count_limit`，订单预检只数到「阈值 +1」就停；多周期查询改为按页读取，不再 `list()` 物化每个周期的全部结果。全球 2 个月 ATL06 的 409 从 **>180 s 超时**降到约 **42 s**。带 RGT/周期/分段/选中文件等客户端过滤时不做截断，避免漏计。门槛提示里的 `granule_count` 因此是「≥301」的下限值。
2. **重复订单检查改为紧接首单之后执行**，消除“首单恰好在检查前完成”造成的时序假失败（单独复测：重复下单 1.8 s 返回 409）。
3. **抽屉订单用例自洽**：用受控列表注入「运行中 + 已完成」两单，`取消` / `删除记录` 按钮都真实点击并核对请求体，不再依赖实例里的历史订单残留；同时修正 `expect_request` 回调误用 `r.request.method` 的问题。

## 修复后专项复测

- Harmony：远端已结束时取消本地追踪并保留文件；等待取消响应时，`/api/orders` 和 `/api/state` 仍返回 200。提交阶段可取消；云端迟到的订单 ID 会被记录并尝试取消，不会重新启动下载。CLI 能接续运行中的订单。
- Chromium：起始时间、周期、体积三列升降序均通过，鼠标及键盘可操作，排序保留勾选。缺坐标时显示提示，关闭提示并补齐坐标后能再次检索。使用本地服务和固定 CMR 样本复测。
- 14 项 Python 回归测试和 JavaScript 语法检查通过。逐按钮脚本的登录拒绝用例改用模拟响应，API 扫描不再向 Earthdata 发送假凭据。
- 下文保留第 2 轮原始结果。本次未重跑完整实网矩阵和 OTA 发布链路。

## 0. 环境、口径与复现物

| 项 | 值 |
| :--- | :--- |
| 系统 | Windows 11（10.0.26200 x64） |
| 解释器 | 项目 `.venv` · Python 3.13.5（Anaconda 基础） |
| 关键依赖 | earthaccess 1.0.0 · icepyx 2.0.2 · harmony-py 1.9.0 · h5py 3.16.0 · requests 2.34.2 · shapely |
| 前端检查 | Node v24.15.0（`node --check`） |
| 浏览器 | Chromium 149.0.7827.55（Playwright 驱动，Python 3.14） |
| 上游 | NASA CMR / Harmony / NSIDC **真实网络**；Earthdata 凭据取自本机 `%USERPROFILE%\_netrc` |
| 隔离 | 测试全部走独立数据目录 `%LOCALAPPDATA%\Temp\opencode\icesat2-{cli-test,srv-test}`，不碰项目 `ICESat2_data`；上传的区域文件用完即删 |

**判据纪律**：每一项都必须有可观察的证据（HTTP 状态码、DOM 属性/文本、请求体、落盘文件、字节数），不接受"看着正常"。
**分层**：① 静态与单元回归 → ② CLI 逐命令 → ③ HTTP API 全端点 → ④ 安全基座 → ⑤ 浏览器逐按钮 → ⑥ 真实下载落盘。
**复现脚本**（本轮新增）：`scripts/test_api_sweep.py`、`scripts/test_ui_buttons.py`。

---

## 1. 结论摘要

| 层面 | 规模 | 结果 |
| :--- | :--- | :--- |
| 静态与单元回归 | JS 语法 + 10 项 unittest + 环境自检 | **全通过** |
| CLI | 13 个子命令 / 动作 | 11 通过 · 1 失败 · 1 受外部条件限制 |
| HTTP API | 118 项 | **114 通过 · 4 失败**（4 项同一根因） |
| 安全基座 | 9 项 | **全通过** |
| Web 界面逐按钮 | **96 项 / 93 通过 / 3 失败** | 1 项真实缺陷（表头排序）；2 项因上游网络劣化（检索请求 > 180 s 未返回）导致的测试超时，非功能缺陷 |
| 真实下载 | 直连 1 个 · Harmony 2 单 | 均完整落盘并可打开 |

**一句话结论**：主流程（检索 → 矩阵筛选 → 裁剪下单 / 直连入队 → 队列管理 → 落盘）是通的；问题集中在**订单生命周期的异常分支**——取消、僵尸订单、CLI 续追这三处，外加一个"看得见但点不动"的表头排序。

**三个必须修的问题**（详见第 8 节）：

1. **P1 · 取消远端已完成的 Harmony 订单返回 500**，且本地订单状态不回滚 → 连带把同一查询的新订单永久挡住。
2. **P1 · `Orders.action()` 在持有全局锁的情况下做网络 I/O** → 一次慢请求就让 `/api/orders`、`/api/state` 乃至控制台首屏整体挂死（本轮用 py-spy 抓到了栈）。
3. **P1 · 「提交中」的僵尸订单既不能取消也不能删除**，界面还不给它渲染任何按钮 → 同一查询再也下不了单。

---

## 2. 静态检查与单元回归

| 检查 | 命令 | 结果 |
| :--- | :--- | :--- |
| 前端语法 | `node --check web/app.js` | 通过 |
| Python 回归 | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | **10/10 通过**（0.835 s）：目录检索、CLI 默认裁剪与 `--no-subset`、控制台与请求校验、Harmony 选定文件下单、预览门槛、重启续追、零输出不报完成、Range 续传偏移、筛选计数、轨段字段 |
| 环境自检 | `.\.venv\Scripts\python.exe test_environment.py` | earthaccess / icepyx / harmony / shapely 全部 OK；离线目录 **39 个产品**；`%USERPROFILE%\_netrc` 可用；NASA CMR 可达 |

---

## 3. CLI 逐命令

命令面：`catalog`（含 `--refresh`）、`auth`、`search`、`download`（`--subset` / `--no-subset`）、`serve`、`orders`（list / resume / cancel / retry / delete）、`update`（status / check）。

| 命令 | 结果 | 实测证据 |
| :--- | :--- | :--- |
| `catalog` | 通过 | 39 个产品；ATL03/007 在列；10 个产品标记支持 Harmony 裁剪 |
| `catalog --refresh` | 通过 | 走 CMR 实时刷新，仍是 39 个产品，ATL03 仍为 007 |
| `auth` | 通过 | `ok=true, strategy=password`，"已连接 NASA Earthdata" |
| `search`（ATL03 小框） | 通过 | 命中 `ATL03_20240101123348_02092205_007_01.h5`；`--csv` 正常落盘 `hits.csv` |
| `search`（ATL14 格网） | 通过 | `geometry_mode=gridded`、`supports_harmony=false`（格网产品不假装支持裁剪） |
| `download --no-subset`（ATL24） | 通过 | **72.88 MiB 完整落盘**，耗时 163 s，exit 0 |
| `download --subset`（ATL06） | 受阻 | 下单阶段 URS 一次超时即失败，错误说明诚实："连不上 NASA 登录服务……**这次没能校验你的凭据**——不是密码错了"；未产生 order_id。**该链路的成功路径已在 API 层与真实下载中验证**（第 7 节） |
| `serve` | 通过 | 8741 端口启动，`/api/state` 200，数据目录隔离生效 |
| `orders list` | 通过 | 正确列出订单；**进程中断留下的订单在重启后自动标为 failed** 并写明"提交过程中退出，请核对远端订单后重试" |
| `orders resume <运行中订单>` | **失败** | 返回"当前订单状态不允许此操作"、exit 1（详见 8.3） |
| `orders delete <id>` | 通过 | 记录删除成功，列表清空 |
| `orders cancel / retry` | 见第 8 节 | 取消远端已成功的订单 → 500；失败订单可重试 |
| `update status` | 通过 | 输出完整状态 JSON（version / phase / config / backups / progress） |
| `update check` | 外部条件受限 | 默认仓库 `airspacewrz/ICESat2-Downloader` 目前**没有已发布的 Release** → "远端未找到更新源或尚无已发布的 Release（HTTP 404）"，exit 1。映射与提示都正确，属外部状态问题 |

---

## 4. HTTP API 全端点（118 项 / 114 通过 / 4 失败）

`scripts/test_api_sweep.py` 逐个打到本地控制台上，覆盖 `docs/API_CONTRACT.md` 里列的全部读写接口。

| 分组 | 覆盖内容 | 结果 |
| :--- | :--- | :--- |
| A 静态资源 | `/`、`/index.html`、`/static/{app.js,styles.css,geo/basemap.json}`、路径穿越、未知接口 | 6/6 通过（穿越用裸 socket 保留字面 `..`，服务端 403） |
| B 读取接口 | `/api/state`（9 个字段逐一核对）、`/api/catalog`、`?refresh=1`、`/api/auth`、`/api/regions`、`/api/queue`、`/api/orders`、`/api/ota/status`、`/api/events`（SSE 实收帧） | 24/24 通过 |
| C 检索 | `/api/search` 正常命中、矩阵/坐标轴、格网产品、非法 bbox | 8/8 通过 |
| D 队列 | `/api/download` 入队、空选择、未知数据集；`queue/{pause,resume,retry,reveal,pause-all,resume-all,delete,cancel,clear}` | 全部符合契约（`resume` 对"正在停下"的任务返回 400 `bad_state` 是**设计行为**，提示可读） |
| E 订单 | `/api/orders` 下单、版本不存在、不支持裁剪、空命中、重复订单、预览阈值；`orders/{cancel,retry,delete,resume}` | **4 项失败**，见 8.1 / 8.2 |
| F 登录 | 空凭据回落状态、错口令回落 netrc 并说明 | 4/4 通过（错口令提示："你输入的密码未通过 NASA 校验，已改用本机凭据……下载不受影响"） |
| G 区域 | 上传、坏文件、缺 id、删内置区域、删已上传区域 | 6/6 通过 |
| H OTA | config、非法仓库名、rollback 无备份、check、prepare、ack | 9/9 通过（`check` 因远端无 Release → 502 `not_found`，原因可读） |
| I 安全基座 | Host / Origin / Sec-Fetch-Site / Content-Type / JSON / 请求体上限 | 9/9 通过 |

失败明细（4 项，同一根因）：

```
FAIL POST /api/orders              → 409 同一查询已有进行中的订单
FAIL orders 返回 order_id          → None
FAIL orders 状态为活动态          → None
FAIL 取消订单应给出可读 4xx（缺陷）→ 500 ('Conflict', 'Job status cannot be updated from successful to canceled.')
```

---

## 5. 安全基座（9/9 通过）

| 检查 | 期望 | 实测 |
| :--- | :--- | :--- |
| `GET` 非法 `Host` | 403 | 403 |
| `POST` 跨站 `Origin` | 403 | 403 |
| `POST` `Origin: null` | 403 | 403 |
| `POST` `Sec-Fetch-Site: cross-site` | 403 | 403 |
| `POST` 同源放行 | 200 | 200 |
| `POST` 非 JSON `Content-Type` | 415 | 415 |
| `POST` 坏 JSON 请求体 | 400 | 400 |
| `POST` 超限请求体（> 20 MiB） | 413 | `HTTP/1.0 413 Content Too Large` |
| `GET /static/../` 路径穿越 | 403 | 403 |

> 边界说明：请求体上限是 `> 20 MiB` 才拒；**恰好 20 MiB（20971520 字节）仍会放行**，实测时按 21 MiB 才触发 413。

---

## 6. Web 界面逐按钮

`scripts/test_ui_buttons.py` 用 Playwright 驱动真实 Chromium 逐个点击，每步都给出判据，并收集 JS 异常与控制台报错。
Harmony 下单接口在浏览器侧用 mock 拦截（真实提交要等数分钟、且"跳过预览"会拉几百个文件），**只验界面接线**；真实下单在 API/CLI 层已实测（第 4、7 节）。

**总计 96 项：通过 93，失败 3。**

| 失败项 | 性质 | 说明 |
| :--- | :--- | :--- |
| 检索：表头排序（体积） | **真实缺陷** | 点下去行序不变——排序压根没实现（见 8.4） |
| 错误：请求校验失败时显示错误横幅 | 环境导致 | 该步要等检索请求返回；当时 CMR 请求 > 180 s 未回，检索按钮一直 disabled → 等待超时。横幅本身确实出现了（下一步"关闭错误横幅"通过） |
| 错误：恢复合法坐标后可再次检索 | 环境导致 | 同上，同一根因 |

> 前几轮里同样的按钮还因"折叠面板里的输入框"（RGT/周期、OTA 更新源设置）、"检索按钮在请求飞行期间 disabled"等自动化时序问题失败过——这些都已修正，最终轮的 93 项通过是稳定结果。

### 6.1 逐模块结果

| 模块 | 逐项覆盖 | 结果 |
| :--- | :--- | :--- |
| 启动与首屏 | 页面加载、产品下拉、分类芯片 | 通过 |
| 顶栏导航 | 检索 / 数据集目录 / 下载队列 三个页签 + `aria-selected` | 3/3 通过 |
| 外观 | 菜单开合、跟随系统 / 浅色 / 深色（`data-mode` + localStorage） | 4/4 通过 |
| 主题 | 菜单开合 + 翠绿 / 青色 / 紫罗兰 / 琥珀金 / 玫瑰红 / 天蓝（`data-theme` + localStorage） | 7/7 通过 |
| 目录刷新 | 从 CMR 刷新目录（刷新后显示 39 项产品） | 通过 |
| 左侧参数栏 | 5 个分类芯片（各自筛出 12 / 7 / 12 / 8 个产品）、产品切换、版本切换、沿轨产品显示 RGT 过滤、格网产品隐藏 RGT 过滤、内置区域回填 bbox、上传区域、删除区域、手填四至、日期、RGT/周期/分段、文件名过滤、返回上限、重置 | 全部通过 |
| 检索与矩阵 | 执行检索、查询条件回显、矩阵格子 / 行头 / 列头筛选、周期轴筛选、矩阵「显示全部」、结果区「显示全部」、行复选框、表头全选、全选按钮、表头排序、再显示 600 条 | **除表头排序外全部通过**（见 8.4） |
| 覆盖板 | 框选工具开合、回到范围、显示全球、底图切换（仅数据 0 条路径 / 矢量 1 条路径）、轨迹点选 | 5/5 通过 |
| 下载入口 | 直连（取消确认 / 确认入队）、Harmony 云端裁剪下单、超阈值弹窗的三个按钮（取消 / 仅提交首个周期试跑 / 跳过预览全量提交） | 通过 |
| 队列 | 进入队列、表头全选、行「暂停」「继续」「定位」「删除」、全部暂停、全部继续、行「重试」、清空队列、空态「去检索文件」 | 通过（"定位"按钮只在文件落盘后出现，未落盘时不渲染——符合契约） |
| 下载抽屉 | 打开/关闭、直连文件 ⇄ 云端裁剪订单双视图切换、订单「取消」「重试」「删除记录」 | 通过（只有 previewing / running 的订单才渲染「取消」，其余订单按契约不渲染） |
| OTA | 版本弹窗开合、更新源模式切换（GitHub / Manifest）、保存设置、检查更新、下载并校验、「知道了」、本地备份与回滚列表 | 通过（远端无 Release，检查/下载给出可读失败原因） |
| 登录 | 打开弹窗、填写、提交（错口令回落本机凭据并说明）、关闭 | 4/4 通过 |
| 错误反馈 | 请求校验失败显示横幅、关闭横幅、改正后恢复检索 | 3/3 通过 |

### 6.2 两处"看得见但用不了"的界面问题

- **表头排序是装饰**：`起始时间 / 周期 / 体积` 三个列头带 `class="sortable"` 和 `data-sort`，CSS 里写好了 `cursor:pointer`、↕ 提示箭头以及 `.is-sorted` / `.is-desc` 方向箭头状态，但 `web/app.js` **没有任何排序实现**（全文件搜不到 `sort` 的事件接线）。点下去行序不变。
- **「提交中」的订单没有任何按钮**：界面渲染订单操作时 `status === "submitting"` 走的是空数组分支，用户看得到这条订单，却一个按钮都没有（见 8.2）。

---

## 7. 下载链路端到端

| 通道 | 产品 / 选区 | 结果 |
| :--- | :--- | :--- |
| 直连整文件 | ATL24 v007，格陵兰西部 `[-55.12, 69.60, -54.52, 69.85]`，2024-01-01，RGT 0209 | **72.88 MiB 完整落盘**，163 s，exit 0；下载目录、文件名、进度与体积均正确 |
| Harmony 云端裁剪 | ATL06 v007，同一选区 | **16.0 MiB 落盘**（原件 72 MB，减少约 **78%**）；`h5py` 可打开，顶层键 `METADATA / ancillary_data / gt1l / gt1r` |
| Harmony 云端裁剪 | ATL06 v007，再下一单 | 同样 16.0 MiB 完整落盘（订单状态 `complete`，`downloaded=1 / ready=1`） |
| Harmony 零输出 | ATL06 v007，选区不含数据 | 云端返回 "No data found to process" → 本地标为 **「无输出」**（不是 `complete`），并附上云端原文 —— 修复后的行为正确 |

> 本轮只对 ATL06 / ATL13 / ATL08 / ATL24 做了裁剪实测；**39 个产品逐个的裁剪与 HDF5 逐变量验收没有重跑**（见第 1 轮报告）。

---

## 8. 发现的问题

### 8.1 P1 · 取消远端已完成的 Harmony 订单 → 500，且本地状态不回滚

**现象**：`POST /api/orders/cancel` 对一个远端作业已成功（正在下载结果文件）的订单，Harmony 回 `409 Conflict: Job status cannot be updated from successful to canceled.`，服务端把它当未处理异常 → **HTTP 500**，错误体是 Python 异常原文 `("Conflict", "Error: Job status cannot be updated...")`。

**连带影响**：异常从 `Orders.action()` 的 `with self.lock:` 块里抛出，**本地订单状态没有回滚**，订单仍是 `running`，于是"同一查询已有进行中的订单"这把锁一直被占着 → 之后相同查询再下单一律 409 `order_exists`。

**复现**：本轮 API 扫描与 UI 的订单「取消」按钮各触发一次，两次都是 500；随后同查询下单被 409 挡住。

**建议**：把 Harmony 的 409 冲突翻译成可读的 409/400（例如"该订单的云端作业已完成，无需取消"），并把本地订单置为 `complete` 或 `cancelled`，而不是停在 `running`。

### 8.2 P1 · 「提交中」的僵尸订单无法取消 / 删除 / 重试，还永久阻塞同查询

**现象**：Harmony 提交阶段（实测单次提交耗时 3–4 分钟，且没有超时兜底）若中途失败或进程被杀，订单停在 `status=submitting` 且 `order_id` 为空。此时：

```
cancel -> 400 {"error":"当前订单状态不允许此操作","code":"invalid_status"}
delete -> 400 同上
retry  -> 400 同上
同查询再下单 -> 409 {"error":"同一查询已有进行中的订单","code":"order_exists"}
```

**复现**：本轮实测复现了一个 ATL08 僵尸订单（`a5760017…`），上述四个响应全部实测到。
**界面后果**：`web/app.js` 对 `submitting` 状态渲染**空的操作按钮**，用户既看不到也不能点。
**建议**：`submitting` 且 `order_id` 为空超过阈值时自动判失败（可复用启动时已有的"提交过程中退出"逻辑），并允许删除这类记录。

### 8.3 P2 · CLI `orders resume` 对运行中订单直接拒绝

**现象**：`python -m icesat2_tool orders resume <id>` 对 `running` 订单返回"当前订单状态不允许此操作"、exit 1。
**为什么是缺陷**：`docs/PLAN_ICESAT2_DOWNLOADER.md` §4.5 明确列了这个用法（"查看/续追/取消历史 Harmony 裁剪订单"）；服务端 `Orders.__init__` 也确实具备"重启后自动重连活动订单"的能力（`self._start(item["id"])`）——能力在服务端有，CLI 入口没接上。
**建议**：`action()` 里为 `running` 状态补一条分支：重新挂上轮询线程并等待，而不是直接拒绝。

### 8.4 P2 · 表格列头排序未实现

CSS 已经给出完整可排序外观（`cursor:pointer` + ↕ 箭头 + `.is-sorted` / `.is-desc` 方向箭头），`index.html` 也带了 `data-sort="start|cycle|size"`，但 `web/app.js` 里**没有排序逻辑**。实测：点「体积」表头，行序不变。
**建议**：要么补上排序实现，要么把 `sortable` 样式与 `data-sort` 属性去掉——不要留一个看起来能用、实际点不动的控件。

### 8.5 P1 · `Orders.action()` 在持有全局锁时做网络 I/O → 一次慢请求让控制台整体挂死

**代码位置**：`icesat2_tool/harmony_orders.py:216` 的 `with self.lock:` 一直包到 `:229` 的 `client().cancel(...)`；而 `client()`（`:33`）= `auth.login()`（打 NASA URS）+ `harmony.Client(...)`（内部 `validate_auth` 又是一次 TLS 握手）。

**实测取证**：在一台网络明显劣化的主机上（本轮后期 PyPI 单次 GET 要 120 s，NASA 各端点 8–17 s），取消请求在飞时：

| 接口 | 响应 |
| :--- | :--- |
| `/api/orders` | **阻塞 > 12 s 无响应** |
| `/api/state` | **阻塞 > 12 s 无响应** |
| `/api/catalog` | 200（0 s） |
| `/api/queue` | 200（0 s） |

py-spy 抓到的线程栈（节选）正是锁内的那次网络调用：

```
Thread 18908 (idle): "Thread-8 (process_request_thread)"
    SSLSocket.do_handshake (ssl.py:1372)
    validate_auth (harmony\auth.py:151)
    Client.__init__ (harmony\client.py:279)
    client (icesat2_tool\harmony_orders.py:33)
    Orders.action (icesat2_tool\harmony_orders.py:229)
    Handler.do_POST (icesat2_tool\server.py:331)
```

**影响**：`/api/state` 是界面首屏的入口（`boot()` 第一步就取它），锁一卡住，**整个控制台白屏**，队列、目录、订单全部不可用——即使被卡住的只是"取消一个订单"这一个无关操作。
**建议**：把 `client()` 的构造与网络调用移出锁（先在锁外拿到 client，再进锁改状态），或者给锁加超时与独立客户端缓存。

### 8.6 P3 · 契约与实现不一致

- `docs/API_CONTRACT.md` §2.3 写"固定**七组**"，正文只列了 5 条；实际目录只有 **4 组**（沿轨核心产品 12 · 低延迟与快速预览 7 · 格网与时间合成 12 · L4 与衍生产品 8 = 39），界面上的芯片是"全部 + 4 组"。契约里的"辅助与遥测"没有任何成员。
- `orders` 的 `resume` 动作在 API 契约 §4.3/§4.4 里没有列出（只列了 cancel/retry/delete），但 CLI 与计划文档都用到它。

### 8.7 P3 · 其它观察

- **队列"暂停后立即继续"返回 400 `bad_state`**：这是避免与取消检查竞态的合理设计，提示也写得很清楚（"任务正在停下，稍候再继续"）；但界面上的「全部继续」在任务尚未停下时会直接弹红条，建议在界面上区分"稍后再试"。
- **直连任务不校验校验和**：ATL24 那条记录的 CMR 元数据里没有校验值，任务因此是 `checksum="" / verified=false`，界面不提示"未校验"。建议在下载完成行上把"未校验"标出来。
- **Harmony 提交阶段没有超时**：实测单次提交 3–4 分钟，期间界面没有任何反馈（按钮 disable + 无进度）。
- **OTA 默认仓库当前没有 Release**：`update check` / `prepare` 必然失败（404 → 502）。建议把默认仓库指向一个真实可查的发布源，或在首次失败时给出更明确的引导。
- **EARTHDATA 账户在本轮后期被 NASA 判为 `invalid_account_status`**：连续的错误口令尝试（UI 测试用假口令、API 测试用错口令）叠加当时的网络劣化，触发了 URS 的拒绝；本机 netrc 凭据在 15:52 之前是正常的（下载成功），之后 URS 开始返回 `invalid_account_status` / `invalid_credentials`。**这是本轮测试造成的外围影响，需要留意账号是否被临时锁定**；项目侧的错误提示已经把"没能校验"与"口令不对"分开了（符合设计），但**登录失败没有退避重试**，一次网络抖动就整条链路失败。

---

## 9. 未覆盖

- 其他浏览器与移动端（本轮只有 Chromium 149）。
- **真实 OTA 安装与回滚**（远端无 Release，且回滚需要真实备份）。
- 「定位」按钮的**真实点击**（会在用户桌面弹出资源管理器窗口）——本轮只核对了请求参数与 API 层的 400 分支。
- 39 个产品逐个的 Harmony 裁剪、HDF5 逐变量验收、裁剪结果的坐标精度抽查（第 1 轮做过，本轮未重跑）。
- Harmony 失败订单的"重试"按钮在真实失败态下的端到端行为（只验证了请求接线）。
- 断点续传在真实弱网下的表现（单元测试覆盖了 Range 偏移逻辑）。

---

## 10. 复现命令

```powershell
# 静态与单元回归
node --check web/app.js
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe test_environment.py

# 启动隔离实例
.\.venv\Scripts\python.exe -m icesat2_tool serve --no-browser --port 8741 `
  -o "$env:LOCALAPPDATA\Temp\opencode\icesat2-srv-test"

# HTTP API 全端点扫描（118 项）
.\.venv\Scripts\python.exe scripts\test_api_sweep.py --base http://127.0.0.1:8741 `
  --json "$env:LOCALAPPDATA\Temp\opencode\icesat2-api-sweep.json"

# 浏览器逐按钮（C:\Python314 的 playwright）
C:\Python314\python.exe scripts\test_ui_buttons.py --base http://127.0.0.1:8741 `
  --json "$env:LOCALAPPDATA\Temp\opencode\icesat2-ui-buttons.json"
```

[项目计划](PLAN_ICESAT2_DOWNLOADER.md) · [HTTP 接口契约](API_CONTRACT.md) · [第 1 轮报告](ICESAT2_TEST_REPORT_round1.md)
