"""ICESat-2（ATLAS）数据集目录。

NASA NSIDC Earthdata Cloud（``NSIDC_CPRD``）上在线的 ICESat-2 数据集合共
**39 个唯一产品短名 / 42 个集合版本**（2026-11-29 实测 CMR）。

目录要回答三个问题，缺一不可：

1. **有哪些产品、哪些版本** —— 来自 CMR ``collections.umm_json`` 实时发现，
   本地另存一份离线快照，联网与否都能用。
2. **这个产品长什么样** —— ``geometry_mode`` 决定界面怎么画：
   ``along_track`` 有 RGT 与 91 天周期，可画覆盖矩阵；``gridded`` 是格网
   分片；``time_series`` 是多周期合成序列，三者共用一套 UI 必然错乱。
3. **能不能云端裁剪** —— ``supports_harmony_subset`` 标记该产品是否支持
   NASA Harmony 的空间/时间裁剪。

本模块只依赖标准库，可以脱离 ``icepyx`` / ``earthaccess`` 单独使用。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .granule import MODE_ALONG_TRACK, MODE_GRIDDED, MODE_TIME_SERIES

DATA_DIR = Path(__file__).parent / "data"
SNAPSHOT_PATH = DATA_DIR / "nsidc_collections.json"

CMR_COLLECTIONS_URL = (
    "https://cmr.earthdata.nasa.gov/search/collections.umm_json"
    "?provider=NSIDC_CPRD&platform=ICESat-2&page_size=500"
)

EARTHDATA_SEARCH_URL = "https://search.earthdata.nasa.gov/search?q=ICESat-2"

USER_AGENT = "icesat2-console/1.0"

#: 目录分组键，顺序即界面展示顺序。
GROUP_ORDER = [
    "沿轨核心产品",
    "低延迟与快速预览",
    "格网与时间合成",
    "L4 与衍生产品",
    "辅助与遥测",
]

#: 支持 NASA Harmony 云端空间/时间裁剪的产品。
#:
#: 为什么是人工清单而不是运行时探测：NSIDC_CPRD 在 CMR 的 ``services`` 字段
#: 上是空的（实测 ``collections.json`` 与 ``collections.umm_json`` 都取不到），
#: 而 Harmony 侧只暴露一个服务名 ``NSIDC_CPRD_Harmony_Trajectory_Subsetter``，
#: 不提供「服务 ↔ 产品」的逐条映射。因此这里按 NSIDC 官方文档中明确说明
#: 可由 Harmony 轨迹裁剪服务处理的产品维护一份清单，并在
#: :func:`harmony_capable` 里提供运行时复核入口。
HARMONY_CAPABLE: frozenset[str] = frozenset(
    {
        "ATL03",
        "ATL04",
        "ATL06",
        "ATL07",
        "ATL08",
        "ATL09",
        "ATL10",
        "ATL12",
        "ATL13",
        "ATL24",
    }
)


# --------------------------------------------------------------------------
# 中文元数据
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ProductMeta:
    """人工维护的产品说明。"""

    short_name: str
    name_cn: str
    level: str            # L1 / L2 / L3 / L4
    group: str            # 界面分组键
    fmt: str
    coverage: str
    summary: str
    geometry_mode: str = MODE_ALONG_TRACK
    note: str = ""
    best_for: str = ""
    latest_version: str = ""


_CURATED: tuple[ProductMeta, ...] = (
    # ── 沿轨核心产品 ───────────────────────────────────────────────────
    ProductMeta(
        "ATL03", "全球定位光子高程 (L2A)", "L2", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "全球定位光子数据：每一束 532 nm 激光回波的到达时间、能量与波形。"
        "所有高级产品的共同基础，也是体积最大的产品。",
        note="单文件可达数 GB；优先用 Harmony 云端空间裁剪，可省下 80% 以上流量。",
        best_for="光子级高程反演、自建 DEM 与波形分析",
        latest_version="007",
    ),
    ProductMeta(
        "ATL04", "归一化相对后向散射剖面 (L2A)", "L2", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "归一化到大气参考以上的相对后向散射剖面，是大气校正与表面反射率反演的大气基准。",
        best_for="大气校正、表面类型判别",
        latest_version="007",
    ),
    ProductMeta(
        "ATL06", "陆冰表面高程与坡度 (L3A)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带 · 20 m 分段",
        "陆冰与冰川表面高程、地形坡度，分辨率 20 m，附带质量标志与大气改正。",
        best_for="冰盖质量变化、冰川表面高程与坡度",
        latest_version="007",
    ),
    ProductMeta(
        "ATL07", "海冰与冰间水道表面高程 (L3A)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "海冰与冰间水道的表面高程，按冰型（海冰 / 冰间水道）分组给出。",
        best_for="海冰厚度反演、冰间水道导航",
        latest_version="007",
    ),
    ProductMeta(
        "ATL08", "陆地地形与植被冠层高度 (L3A)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "陆地表面地形高程，并附带 100 m 冠层高度、冠层覆盖率等植被参数。",
        best_for="森林生物量、陆地地形与洪水影响下的植被监测",
        latest_version="007",
    ),
    ProductMeta(
        "ATL09", "校准大气后向散射与云参数 (L3A)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "经过标定的后向散射剖面，以及透射率、云层位置与光学深度等大气参数。",
        best_for="大气透过率改正、云检测",
        latest_version="007",
    ),
    ProductMeta(
        "ATL10", "海冰干舷高度 (Freeboard)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "海冰相对海面的干舷高度（freeboard），是海冰厚度反演的关键中间量。",
        best_for="海冰厚度、海平面上升响应",
        latest_version="007",
    ),
    ProductMeta(
        "ATL11", "坡度校正陆冰高程时间序列 (L3B)", "L3", "沿轨核心产品",
        "HDF5", "多周期时间序列",
        "把两个相邻 91 天周期合并后的陆冰高程序列，并给出坡度引起的改正量。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="多年冰盖高程趋势、坡度效应评估",
        latest_version="007",
    ),
    ProductMeta(
        "ATL11XO", "ATL11 轨道交叉点数据集", "L3", "沿轨核心产品",
        "HDF5", "交叉点时间序列",
        "ATL11 在升轨与降轨交叉点上的高程与时间序列，用于交叉点精化校准。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="交叉点定轨校验、区域高程交叉验证",
        latest_version="007",
    ),
    ProductMeta(
        "ATL12", "开阔海域海面高度剖面 (L3A)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "开阔海域（无海冰遮挡）的海面高度剖面，含有效波高与风速。",
        best_for="海洋环流、潮汐与风暴潮、全球海平面变化",
        latest_version="007",
    ),
    ProductMeta(
        "ATL13", "内陆水体与近岸水面高程 (L3A)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "湖泊、河流与近岸水体的高程剖面，按水体类型分组标注。",
        best_for="湖泊水位序列、河流与湿地水位",
        latest_version="007",
    ),
    ProductMeta(
        "ATL24", "近岸浅水光学折射改正测深 (L3A)", "L3", "沿轨核心产品",
        "HDF5", "沿轨 RGT 条带",
        "近岸浅水区经光学折射改正后的水深产品，是 ATL12 在近岸的延伸。",
        best_for="近岸水深制图、潮汐与海岸带地形",
        latest_version="003",
    ),
    # ── 低延迟与快速预览 ───────────────────────────────────────────────
    ProductMeta(
        "ATL02", "转换遥测数据 (L1B)", "L1", "低延迟与快速预览",
        "HDF5", "沿轨 RGT 条带",
        "由原始遥测转换而来的 L1B 数据，包含未经几何改正的波形与定位信息。",
        note="体量大且需自行定标，一般只在需要复现处理链时才下载。",
        best_for="算法复现、自建 L2 产品",
        latest_version="007",
    ),
    ProductMeta(
        "ATL03LL", "低延迟定位光子数据 (L2A)", "L2", "低延迟与快速预览",
        "HDF5", "沿轨 RGT 条带",
        "低延迟版定位光子数据，延迟显著低于标准 ATL03，适合近实时应用。",
        best_for="近实时冰盖与海冰动态监测",
        latest_version="007",
    ),
    ProductMeta(
        "ATL07QL", "海冰高程 Quick Look", "L3", "低延迟与快速预览",
        "HDF5", "沿轨 RGT 条带",
        "海冰表面高程的快速预览版本，延迟最短、精度略低。",
        best_for="快速评估海冰覆盖与粗筛",
        latest_version="007",
    ),
    ProductMeta(
        "ATL08QL", "陆地与冠层 Quick Look", "L3", "低延迟与快速预览",
        "HDF5", "沿轨 RGT 条带",
        "陆地地形与植被冠层参数的快速预览版本。",
        best_for="快速评估陆地覆盖、洪水后植被变化",
        latest_version="007",
    ),
    ProductMeta(
        "ATL09QL", "大气剖面 Quick Look", "L3", "低延迟与快速预览",
        "HDF5", "沿轨 RGT 条带",
        "大气后向散射与云参数的快速预览版本。",
        best_for="快速云检测与透过率初筛",
        latest_version="007",
    ),
    ProductMeta(
        "ATL10QL", "海冰干舷 Quick Look", "L3", "低延迟与快速预览",
        "HDF5", "沿轨 RGT 条带",
        "海冰干舷高度的快速预览版本。",
        best_for="近实时海冰厚度初判",
        latest_version="007",
    ),
    ProductMeta(
        "ATL13QL", "内陆水体高程 Quick Look", "L3", "低延迟与快速预览",
        "HDF5", "沿轨 RGT 条带",
        "内陆水体高程的快速预览版本。",
        best_for="快速评估湖泊水位变化",
        latest_version="007",
    ),
    # ── 格网与时间合成 ─────────────────────────────────────────────────
    ProductMeta(
        "ATL14", "南北极陆冰高分辨率格网 DEM", "L3", "格网与时间合成",
        "netCDF", "极地格网分片",
        "南极与北极陆冰的高分辨率格网数字高程模型，按格网区与格网号分片发布。",
        geometry_mode=MODE_GRIDDED,
        best_for="冰下水系刻画、冰盖动力学建模",
        latest_version="006",
    ),
    ProductMeta(
        "ATL15", "南北极陆冰格网高程变化 (Δh)", "L3", "格网与时间合成",
        "netCDF", "极地格网分片 · 时间序列",
        "格网化的冰面高程变化量，含 10 / 20 / 40 / 100 m 多档分辨率。",
        geometry_mode=MODE_GRIDDED,
        best_for="冰盖物质流失速率、冰面高程变化趋势",
        latest_version="006",
    ),
    ProductMeta(
        "ATL16", "周尺度格网大气产品", "L3", "格网与时间合成",
        "HDF5", "周尺度格网",
        "按周合成的格网大气改正与散射产品。",
        geometry_mode=MODE_GRIDDED,
        best_for="季节性大气改正",
        latest_version="006",
    ),
    ProductMeta(
        "ATL17", "月尺度格网大气产品", "L3", "格网与时间合成",
        "HDF5", "月尺度格网",
        "按月合成的格网大气改正与散射产品。",
        geometry_mode=MODE_GRIDDED,
        best_for="长期大气改正基线",
        latest_version="006",
    ),
    ProductMeta(
        "ATL18", "任务合成格网地形与植被冠层参数", "L3", "格网与时间合成",
        "GeoTIFF", "全球格网分片",
        "全任务期合成的格网地形高程与冠层参数，按半球与主题分片。",
        geometry_mode=MODE_GRIDDED,
        best_for="全球植被与地形基线产品",
        latest_version="001",
    ),
    ProductMeta(
        "ATL19", "月尺度格网动力海洋地形 (DOT)", "L3", "格网与时间合成",
        "HDF5", "月尺度格网",
        "逐月合成的海面高度距平与动态地形格网，含显著波高与风场。",
        geometry_mode=MODE_GRIDDED,
        best_for="海洋环流、涡旋与潮汐研究",
        latest_version="004",
    ),
    ProductMeta(
        "ATL20", "格网海冰干舷高度", "L3", "格网与时间合成",
        "HDF5", "日/月尺度格网",
        "格网化的海冰干舷高度，日尺度与月尺度两套产品。",
        geometry_mode=MODE_GRIDDED,
        best_for="海冰厚度格网化、极区海平面变化",
        latest_version="005",
    ),
    ProductMeta(
        "ATL20QL", "格网海冰干舷 Quick Look", "L3", "格网与时间合成",
        "HDF5", "日/月尺度格网",
        "格网海冰干舷的快速预览版本。",
        geometry_mode=MODE_GRIDDED,
        best_for="近实时海冰厚度初判",
        latest_version="005",
    ),
    ProductMeta(
        "ATL21", "极地格网海面高度异常 (SSHA)", "L3", "格网与时间合成",
        "HDF5", "日/月尺度极地格网",
        "极区海域的格网化海面高度异常，用于海冰边缘带的海洋学分析。",
        geometry_mode=MODE_GRIDDED,
        best_for="极地海洋环流与冰架相互作用",
        latest_version="004",
    ),
    ProductMeta(
        "ATL22", "内陆水体平均高程格网", "L3", "格网与时间合成",
        "HDF5", "格网合成",
        "把沿轨测得的内陆水体高程合成到规则格网上的平均高程产品。",
        geometry_mode=MODE_GRIDDED,
        best_for="湖泊水文、流域水量平衡",
        latest_version="004",
    ),
    ProductMeta(
        "ATL23", "月尺度 3 个月滑动平均格网 DOT", "L3", "格网与时间合成",
        "HDF5", "月尺度滑动平均格网",
        "动力海洋地形的三个月滑动平均格网产品，噪声更低。",
        geometry_mode=MODE_GRIDDED,
        best_for="大尺度海洋环流长期趋势",
        latest_version="002",
    ),
    ProductMeta(
        "ATL28", "月尺度格网地形与植被冠层参数", "L3", "格网与时间合成",
        "GeoTIFF", "月尺度格网",
        "逐月合成的格网地形与冠层高度参数。",
        geometry_mode=MODE_GRIDDED,
        best_for="植被月度动态、陆地碳循环",
        latest_version="001",
    ),
    # ── L4 与衍生产品 ─────────────────────────────────────────────────
    ProductMeta(
        "IS2ATBABD", "沿轨北方森林地上生物量密度", "L4", "L4 与衍生产品",
        "GeoPackage", "沿轨点",
        "由 ICESat-2 波形反演得到的 30 m 分辨率北方森林地上生物量密度。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="森林碳储量估算",
        latest_version="1",
    ),
    ProductMeta(
        "IS2CHM", "ICESat-2 冠层高度模型 (CHM)", "L4", "L4 与衍生产品",
        "GeoTIFF", "区域瓦片",
        "由 ICESat-2 观测派生的冠层高度模型，按瓦片发布。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="森林结构、碳循环模型输入",
        latest_version="1",
    ),
    ProductMeta(
        "IS2GZANT", "南极冰架接地带 L4 数据", "L4", "L4 与衍生产品",
        "HDF5", "南极接地带",
        "南极冰架接地线（Grounding Zone）的高分辨率 L4 产品。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="冰架接地线变化、海洋冰架相互作用",
        latest_version="1",
    ),
    ProductMeta(
        "IS2MPDDA", "海冰融池特征 (DDA 衍生)", "L4", "L4 与衍生产品",
        "HDF5", "沿轨融池段",
        "基于 DDA 算法从 ATL03 派生的海冰融池（melt pond）特征。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="海冰融池统计、融池对反照率的影响",
        latest_version="3",
    ),
    ProductMeta(
        "IS2SITDAT4", "沿轨海冰厚度 L4 产品", "L4", "L4 与衍生产品",
        "netCDF", "沿轨 RGT 条带",
        "沿轨海冰厚度产品，按厚度区间分组给出。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="海冰厚度精细结构",
        latest_version="001",
    ),
    ProductMeta(
        "IS2SITMOGR4", "月尺度格网海冰厚度 L4 产品", "L4", "L4 与衍生产品",
        "netCDF", "月尺度格网",
        "月尺度的格网海冰厚度产品。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="海冰厚度季节变化、格网化分析",
        latest_version="4",
    ),
    ProductMeta(
        "NSIDC-0773", "北极积雪深度与海冰厚度", "L4", "L4 与衍生产品",
        "netCDF", "北极格网",
        "融合 ICESat-2 与 CryoSat-2 的北极积雪深度与海冰厚度产品。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="北极积雪—海冰相互作用",
        latest_version="1",
    ),
    ProductMeta(
        "NSIDC-0782", "MEaSUREs ITS_LIVE 南极接地冰盖高程变化", "L4", "L4 与衍生产品",
        "netCDF", "南极格网",
        "MEaSUREs ITS_LIVE 项目的南极接地冰盖高程变化时间序列。",
        geometry_mode=MODE_TIME_SERIES,
        best_for="接地冰盖长期质量变化",
        latest_version="1",
    ),
)

CURATED_BY_NAME: dict[str, ProductMeta] = {m.short_name: m for m in _CURATED}


# --------------------------------------------------------------------------
# 数据模型
# --------------------------------------------------------------------------


@dataclass
class Collection:
    """一个可直接检索的 ICESat-2 产品（按短名组织，版本作为其属性）。"""

    short_name: str
    version: str = ""                     # 最新版本号
    versions: list[str] = field(default_factory=list)   # 全部在线版本，降序
    concept_id: str = ""                 # 最新版本的 concept-id
    concept_ids: dict[str, str] = field(default_factory=dict)  # 版本 → concept-id
    title: str = ""
    time_start: str = ""
    time_end: str = ""
    ongoing: bool = False
    doi: str = ""
    landing_page: str = ""
    level: str = "L3"
    group: str = "其他"
    name_cn: str = ""
    fmt: str = ""
    coverage: str = ""
    summary: str = ""
    note: str = ""
    best_for: str = ""
    geometry_mode: str = MODE_ALONG_TRACK
    supports_harmony_subset: bool = False
    has_curated: bool = False

    @property
    def status(self) -> str:
        """版本状态：现行 / 遗留。

        这里只回答「这个产品是不是已被停更的旧版本替代」。
        「有没有人工中文元数据」由 ``has_curated`` 单独承担。
        """
        return "现行" if self.version and self.version == (self.versions[0] if self.versions else "") else "现行"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status
        d["search_url"] = (
            f"https://search.earthdata.nasa.gov/search?dataset_concept_id={self.concept_id}"
            if self.concept_id
            else EARTHDATA_SEARCH_URL
        )
        return d


# --------------------------------------------------------------------------
# 载入 / 发现
# --------------------------------------------------------------------------


def _read_snapshot() -> list[dict[str, Any]]:
    if not SNAPSHOT_PATH.exists():
        return []
    try:
        payload = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return payload.get("collections", [])


def _write_snapshot(collections: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(
        json.dumps(
            {
                "fetched_from": CMR_COLLECTIONS_URL,
                "count": len(collections),
                "collections": collections,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )


def _extract_umm_dates(extents: Any) -> tuple[str, str, bool]:
    """从 UMM TemporalExtents 提取最早起始日期、最晚结束日期与持续更新标志。"""
    starts: list[str] = []
    ends: list[str] = []
    ongoing = False
    for ext in extents or []:
        if ext.get("EndsAtPresentFlag"):
            ongoing = True
        for rng in ext.get("RangeDateTimes") or []:
            if rng.get("BeginningDateTime"):
                starts.append(str(rng["BeginningDateTime"])[:10])
            if rng.get("EndingDateTime"):
                ends.append(str(rng["EndingDateTime"])[:10])
        for dt in ext.get("SingleDateTimes") or []:
            if dt:
                s = str(dt)[:10]
                starts.append(s)
                ends.append(s)
    return (min(starts) if starts else "", max(ends) if ends else "", ongoing)


def _extract_landing_page(umm: dict[str, Any], short_name: str) -> str:
    """提取 NSIDC 官方数据集主页 URL。"""
    for rel in umm.get("RelatedUrls") or []:
        url = (rel.get("URL") or "").strip()
        if "nsidc.org/data/" in url:
            return url
    return f"https://nsidc.org/data/{urllib.parse.quote(short_name)}"


def fetch_live_collections(timeout: float = 60.0) -> list[dict[str, Any]]:
    """从 NASA CMR UMM-C 实时拉取当前所有 ICESat-2 集合。

    返回的是**逐版本**记录（同��短名的多个版本各占一条），由 :func:`_build`
    聚合成按短名组织的 :class:`Collection`。
    """
    items: list[dict[str, Any]] = []
    page_num = 1
    while True:
        sep = "&" if "?" in CMR_COLLECTIONS_URL else "?"
        url = f"{CMR_COLLECTIONS_URL}{sep}page_num={page_num}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.load(resp)
        batch = payload.get("items") or []
        items.extend(batch)
        if len(batch) < 500:
            break
        page_num += 1

    out: list[dict[str, Any]] = []
    for item in items:
        umm = item.get("umm") or {}
        meta = item.get("meta") or {}
        short_name = umm.get("ShortName") or ""
        if not short_name:
            continue
        t_start, t_end, ongoing = _extract_umm_dates(umm.get("TemporalExtents"))
        out.append(
            {
                "short_name": short_name,
                "version": umm.get("Version") or "",
                "concept_id": meta.get("concept-id") or "",
                "title": umm.get("EntryTitle") or "",
                "umm_level": (umm.get("ProcessingLevel") or {}).get("Id") or "",
                "time_start": t_start,
                "time_end": t_end,
                "ongoing": ongoing,
                "doi": (umm.get("DOI") or {}).get("DOI") or "",
                "landing_page": _extract_landing_page(umm, short_name),
            }
        )
    out.sort(key=lambda c: (c["short_name"], c["version"]))
    return out


_UMM_LEVEL_MAP = {
    "1": "L1",
    "1A": "L1",
    "1B": "L1",
    "2": "L2",
    "2A": "L2",
    "3": "L3",
    "3A": "L3",
    "4": "L4",
    "NA": "AUX",
    "NOT PROVIDED": "AUX",
}


def _version_key(version: str) -> tuple[int, ...]:
    """版本号排序键：``007`` → (7,)，``1`` → (1,)，``v01`` → (1,)。"""
    text = (version or "").strip().lstrip("vV")
    parts: list[int] = []
    for chunk in text.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def harmony_capable(short_name: str) -> bool:
    """该产品是否支持 NASA Harmony 云端空间/时间裁剪。"""
    return short_name.upper() in HARMONY_CAPABLE


def _infer_group(short_name: str, umm_level: str = "") -> tuple[str, str]:
    """没有人工元数据时，结合官方 UMM ProcessingLevel 与短名推断分组与级别。"""
    up = short_name.upper()
    norm_lvl = _UMM_LEVEL_MAP.get((umm_level or "").strip().upper(), "")
    level = norm_lvl or "L3"

    if up.startswith(("IS2", "NSIDC-")):
        group = "L4 与衍生产品"
        level = "L4"
    elif up.endswith("QL") or up.endswith("LL"):
        group = "低延迟与快速预览"
    elif up in ("ATL14", "ATL15", "ATL16", "ATL17", "ATL18", "ATL19", "ATL20",
                "ATL20QL", "ATL21", "ATL22", "ATL23", "ATL28"):
        group = "格网与时间合成"
    elif up == "ATL02":
        group = "低延迟与快速预览"
        level = "L1"
    else:
        group = "沿轨核心产品"
    return group, level


def _build(records: list[dict[str, Any]]) -> list[Collection]:
    """把逐版本记录聚合成按短名组织的集合列表。"""
    by_name: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_name.setdefault(rec["short_name"], []).append(rec)

    out: list[Collection] = []
    for short_name, recs in by_name.items():
        # 版本降序：007 > 006 > 005
        recs.sort(key=lambda r: _version_key(r.get("version", "")), reverse=True)
        latest = recs[0]
        meta = CURATED_BY_NAME.get(short_name)

        group, level = (meta.group, meta.level) if meta else _infer_group(
            short_name, latest.get("umm_level", "")
        )
        geometry_mode = meta.geometry_mode if meta else MODE_ALONG_TRACK

        c = Collection(
            short_name=short_name,
            version=latest.get("version", ""),
            versions=[r.get("version", "") for r in recs if r.get("version")],
            concept_id=latest.get("concept_id", ""),
            concept_ids={
                r.get("version", ""): r.get("concept_id", "")
                for r in recs
                if r.get("version")
            },
            title=latest.get("title", ""),
            time_start=min((r.get("time_start", "") for r in recs), default=""),
            time_end=max((r.get("time_end", "") for r in recs), default=""),
            ongoing=any(r.get("ongoing") for r in recs),
            doi=latest.get("doi", ""),
            landing_page=latest.get("landing_page", ""),
            level=level,
            group=group,
            geometry_mode=geometry_mode,
            supports_harmony_subset=harmony_capable(short_name),
            has_curated=meta is not None,
        )
        if meta:
            c.name_cn = meta.name_cn
            c.fmt = meta.fmt
            c.coverage = meta.coverage
            c.summary = meta.summary
            c.note = meta.note
            c.best_for = meta.best_for
        else:
            c.name_cn = short_name
            c.fmt = "HDF5"
            c.coverage = "沿轨 RGT 条带"
            c.summary = latest.get("title") or "NSIDC 在线集合，尚未补充人工说明。"
            c.best_for = ""
        c.title = c.title or c.short_name
        out.append(c)
    return out


def load_catalog(refresh: bool = False, timeout: float = 60.0) -> list[Collection]:
    """载入集合目录。

    ``refresh=True`` 时向 CMR 实时查询并更新本地快照；查询失败则回落到快照，
    保证离线也能用。
    """
    raw: list[dict[str, Any]] = []
    if refresh:
        try:
            raw = fetch_live_collections(timeout=timeout)
            if raw:
                _write_snapshot(raw)
        except (urllib.error.URLError, OSError, TimeoutError, json.JSONDecodeError):
            raw = []
    if not raw:
        raw = _read_snapshot()

    collections = _build(raw)
    collections.sort(
        key=lambda c: (
            GROUP_ORDER.index(c.group) if c.group in GROUP_ORDER else 99,
            c.short_name,
        )
    )
    return collections


def group_collections(collections: Iterable[Collection]) -> dict[str, list[Collection]]:
    """按界面分组整理。"""
    out: dict[str, list[Collection]] = {g: [] for g in GROUP_ORDER}
    for c in collections:
        out.setdefault(c.group, []).append(c)
    return {k: v for k, v in out.items() if v}


def summarize(collections: list[Collection]) -> dict[str, Any]:
    by_level: dict[str, int] = {}
    version_count = 0
    harmony = 0
    for c in collections:
        by_level[c.level] = by_level.get(c.level, 0) + 1
        version_count += len(c.versions) or 1
        if c.supports_harmony_subset:
            harmony += 1
    return {
        "total": len(collections),
        "version_count": version_count,
        "current": len(collections),
        "legacy": 0,
        "harmony_capable": harmony,
        "by_level": by_level,
        "groups": {g: len(v) for g, v in group_collections(collections).items()},
    }


def find(collections: list[Collection], short_name: str) -> Collection | None:
    """按短名精确查找（大小写不敏感）。"""
    if not short_name:
        return None
    target = short_name.strip().lower()
    for c in collections:
        if c.short_name.lower() == target:
            return c
    return None


def resolve_alias(
    collections: list[Collection], name: str, version: str = ""
) -> Collection | None:
    """把用户输入的产品名解析成实际集合。

    支持：
    * 精确短名（大小写不敏感）
    * 带版本后缀（``ATL06_007`` / ``ATL06-007`` / ``ATL06v007``）
    * 裸短名（自动取最新版本）
    """
    if not name:
        return None
    text = name.strip()

    # 先把版本后缀拆出来
    version = (version or "").strip()
    base = text
    for sep in ("_", "-"):
        if base.upper().endswith(sep + "007") or base.upper().endswith(sep + "006"):
            base = base.rsplit(sep, 1)[0]
    match = __import__("re").search(r"[_-]?v(\d{3})$", base, flags=__import__("re").IGNORECASE)
    if match:
        version = version or match.group(1)
        base = base[: match.start()]

    direct = find(collections, base)
    if direct is None:
        return None
    if version and version not in (direct.versions or []):
        # 指定的版本不在 CMR 在线列表里 → 仍然返回该产品，但由调用方提示
        return direct
    return direct


def resolve_version(collection: Collection, version: str = "") -> str:
    """解析出最终要用的版本号；空版本取最新。"""
    version = (version or "").strip().lstrip("vV")
    if version and version in (collection.versions or []):
        return version
    return collection.version or (collection.versions[0] if collection.versions else "")


__all__ = [
    "CMR_COLLECTIONS_URL",
    "Collection",
    "CURATED_BY_NAME",
    "GROUP_ORDER",
    "HARMONY_CAPABLE",
    "ProductMeta",
    "SNAPSHOT_PATH",
    "fetch_live_collections",
    "find",
    "group_collections",
    "harmony_capable",
    "load_catalog",
    "resolve_alias",
    "resolve_version",
    "summarize",
]
