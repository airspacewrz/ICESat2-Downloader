"""ICESat-2 granule 文件名解析与 91 天重复周期计算。

ICESat-2（ATLAS）的文件名把轨道几何编码进文件名，但**不同产品家族的字段位置
并不一样**，硬套一个正则只会解析出一半。因此这里按「家族规则 + 容错回退」
两段式处理。

实测（2026-11-29 抽样 NASA CMR ``granules.json``）得到的真实命名：

沿轨标准族（ATL02 / ATL03 / ATL03LL / ATL04 / ATL06 / ATL09 / ATL12 / ATL13 等）::

    ATL06_20181014001049_02350102_007_01.h5
    └产品 └起始时刻(UTC)  └RGT/周期/分段 └版本 └修订

带子产品编号的沿轨族（ATL07 / ATL10 / ATL20 / ATL20QL / ATL21）::

    ATL07-01_20181014000347_02350101_007_02.h5
    └──产品-子组

多周期时序族（ATL11）::

    ATL11_000103_0333_007_06.h5
    └产品 └RGT/分段 └周期范围 └版本 └修订

近岸测深族（ATL24，在沿轨字段后多两组）::

    ATL24_20181014001049_02350102_007_01_003_01.h5

极地格网族（ATL14 / ATL15）::

    ATL14_A1_0328_100m_005_01.nc
    └产品 └格网区 └格网号 └分辨率 └版本 └分段

栅格 tif 族（ATL18 / ATL28）::

    ATL18-np_te_20num_all_1000m_20181001-20251101_001_01.tif

L4 衍生族（IS2* / NSIDC-*）::

    IS2CHM_CONUS_tile0_20190101-20211231_V1.0.tif
    IS2SITMOGR4_01_201811_007_004.nc
    NSIDC-0773_SD-THK_25km_IS2-CS2_ArcticGrowthSeasons2018-2021_v01.nc

早期 V1/V2 命名（历史文件，现网仍有残留）::

    ATL03-006__A2018289_110719_110800_007_01.h5

解析不出来的字段一律留空，**绝不臆造**——调用方据此判断「这个 granule 没有
轨道几何信息」，而不是拿到一个看似合理的假值。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

#: ICESat-2 的 91 天重复周期：第 1 周期自 2018-10-14（科学轨道首日）起算。
#: 该常量用于文件名兜底推算；CMR 返回的官方值优先。
CYCLE_EPOCH = date(2018, 10, 14)
CYCLE_DAYS = 91

#: 重复地面轨迹（RGT）编号范围。
RGT_MIN = 1
RGT_MAX = 1387

#: 几何模式：沿轨条带 / 格网 / 时间序列。
MODE_ALONG_TRACK = "along_track"
MODE_GRIDDED = "gridded"
MODE_TIME_SERIES = "time_series"

# ── 正则 ────────────────────────────────────────────────────────────────

# 沿轨标准族：{产品}_{UTC}_{RGT 4 位 + 周期 2 位 + 分段 2 位}_{版本}_{修订}
_ALONG_RE = re.compile(
    r"^(?P<prod>[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)?)"
    r"_(?P<ts>\d{14})_(?P<rgt>\d{4})(?P<cycle>\d{2})(?P<seg>\d{2})_(?P<ver>\d{3})_\d{2}"
    r"(?:_(?P<grp>\d{3})_(?P<sub>\d{2}))?"
    r"(?:\.(?P<ext>[A-Za-z0-9]+))?$"
)

# 早期 V1/V2 命名：ATL03-006__A2018289_110719_110800_007_01.h5
_LEGACY_RE = re.compile(
    r"^(?P<prod>ATL\d{2})-(?P<ver>\d{3})__A(?P<yyyyddd>\d{7})"
    r"_(?P<t1>\d{6})_(?P<t2>\d{6})_(?P<rgt>\d{3,4})_(?P<seg>\d{2})\.h5$"
)

# ATL11 多周期时序：ATL11_000103_0333_007_06.h5
_ATL11_RE = re.compile(
    r"^(?P<prod>ATL11)_(?P<rgt>\d{4})(?P<seg>\d{2})_(?P<part>\d{4})_(?P<ver>\d{3})_\d{2}\.h5$"
)

# 极地格网：ATL14_A1_0328_100m_005_01.nc
_GRID_RE = re.compile(
    r"^(?P<prod>ATL\d{2}(?:QL)?)_(?P<region>[A-Z]\d+)_(?P<tile>\d{4})"
    r"_(?P<res>\d+(?:km|m))_(?P<ver>\d{3})_(?P<seg>\d{2})\.(?P<ext>nc|h5)$"
)

# 栅格 tif：ATL18-np_te_20num_all_1000m_20181001-20251101_001_01.tif
_TIF_RE = re.compile(
    r"^(?P<prod>ATL\d{2})-(?P<domain>[a-z]{2})_(?P<rest>.+?)"
    r"_(?P<res>\d+(?:km|m))_(?P<span>\d{8}(?:-\d{8})?)_(?P<ver>\d{3})_(?P<seg>\d{2})\.tif$"
)

# ATL23 月尺度 3 个月滑动平均 DOT：ATL23_20181101_00360105_002_02.h5（无 RGT）
_ATL23_RE = re.compile(
    r"^(?P<prod>ATL23)_(?P<date>\d{8})_(?P<clock>\d{6,8})_(?P<ver>\d{3})_(?P<seg>\d{2})\.h5$"
)

# IS2* / NSIDC-*：产品名 + 若干描述性字段 + 可选日期与版本
_L4_RE = re.compile(
    r"^(?P<prod>IS2[A-Z0-9]*|NSIDC-\d{4})_(?P<rest>.+)$"
)

# 通用日期：YYYYMMDD 或 YYYYMMDD-HHMMSS
_DATE_RE = re.compile(r"(?<!\d)(\d{8})(?:-(\d{8}))?(?!\d)")
_TIME_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_VER_RE = re.compile(r"(?:^|[_-])[vV]?(?P<ver>\d{1,3})(?:\.\d+)?(?=[._-]|$)")


@dataclass
class GranuleMeta:
    """从 granule 名里解析出来的轨道几何信息。"""

    granule_ur: str = ""
    title: str = ""
    product: str = ""          # ATL06 / IS2CHM / NSIDC-0773 …
    sub_product: str = ""      # ATL07 的「01」子组
    version: str = ""          # 文件名里带的版本（格网 / L4 才有）
    start: str = ""            # 紧凑起始时刻 YYYYMMDDTHHMMSS
    end: str = ""
    rgt: str = ""              # 重复地面轨迹号（4 位补零）
    segment: str = ""          # 沿轨分段号（01–14）
    cycle: int = 0             # 91 天周期序号
    phase: int = 0             # 周期内相位 0–90
    grid_region: str = ""      # 格网区（A1 / A2 …）
    grid_tile: str = ""        # 格网号
    resolution: str = ""       # 10km / 100m …
    span: str = ""             # 时间跨度标签，如 20181001-20251101
    bbox: list[float] = field(default_factory=list)  # [west, south, east, north]
    size_mb: float = 0.0
    collection: str = ""
    geometry_mode: str = MODE_ALONG_TRACK

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ────────────────────────────── 周期计算 ──────────────────────────────


def cycle_from_date(d: date | None) -> tuple[int, int]:
    """返回 ``(周期序号, 周期内相位)``。

    周期序号自 1 起；早于首个周期起点的日期返回 ``(0, 0)``——那不是「第 0 个
    周期」，而是「早于本工具能解释的纪元」，调用方据此标记为未知。
    """
    if d is None:
        return 0, 0
    delta = (d - CYCLE_EPOCH).days
    if delta < 0:
        return 0, 0
    return delta // CYCLE_DAYS + 1, delta % CYCLE_DAYS


def parse_ts(value: str | None) -> date | None:
    """解析紧凑时间戳 ``YYYYMMDDTHHMMSS`` 或 ``YYYYMMDD``。"""
    if not value:
        return None
    text = value.strip()
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%d%H%M%S", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _fmt_ts(d: date, hh: str = "", mm: str = "", ss: str = "") -> str:
    return f"{d.strftime('%Y%m%d')}T{hh or '00'}{mm or '00'}{ss or '00'}"


def _norm_rgt(raw: str | None) -> str:
    """RGT 统一成 4 位补零（``007`` → ``0007``）；越界值原样丢弃。"""
    if not raw:
        return ""
    if not raw.isdigit():
        return ""
    value = int(raw)
    if not (RGT_MIN <= value <= RGT_MAX):
        return ""
    return f"{value:04d}"


def _norm_segment(raw: str | None) -> str:
    if not raw or not raw.isdigit():
        return ""
    value = int(raw)
    if not (1 <= value <= 14):
        return ""
    return f"{value:02d}"


# ────────────────────────────── 解析入口 ──────────────────────────────


def parse_granule_name(
    granule_ur: str,
    collection: str = "",
    geometry_mode: str = MODE_ALONG_TRACK,
) -> GranuleMeta:
    """解析 granule 文件名。

    只依赖文件名本身。解析不出来的字段留空，调用方据此判断「这个 granule
    没有几何信息」，而不是静默出错。
    """
    meta = GranuleMeta(
        granule_ur=granule_ur,
        collection=collection,
        geometry_mode=geometry_mode,
    )
    if not granule_ur:
        return meta

    stem = granule_ur.replace("\\", "/").rsplit("/", 1)[-1]
    meta.title = stem

    # ① 早期 V1/V2 命名先试——它的字段布局与现行命名不同
    legacy = _LEGACY_RE.match(stem)
    if legacy:
        g = legacy.groupdict()
        meta.product = g["prod"]
        meta.version = g["ver"]
        meta.rgt = _norm_rgt(g["rgt"])
        meta.segment = _norm_segment(g["seg"])
        d = _doy_to_date(g["yyyyddd"])
        if d is not None:
            meta.start = _fmt_ts(d, g["t1"][:2], g["t1"][2:4], g["t1"][4:6])
            meta.end = _fmt_ts(d, g["t2"][:2], g["t2"][2:4], g["t2"][4:6])
            meta.cycle, meta.phase = cycle_from_date(d)
        return meta

    # ② ATL11 多周期时序
    atl11 = _ATL11_RE.match(stem)
    if atl11:
        g = atl11.groupdict()
        meta.product = g["prod"]
        meta.rgt = _norm_rgt(g["rgt"])
        meta.segment = _norm_segment(g["seg"])
        meta.geometry_mode = MODE_TIME_SERIES
        meta.version = g["ver"]
        return meta

    # ③ 极地格网（ATL14 / ATL15）
    grid = _GRID_RE.match(stem)
    if grid:
        g = grid.groupdict()
        meta.product = g["prod"]
        meta.grid_region = g["region"]
        meta.grid_tile = g["tile"]
        meta.resolution = g["res"]
        meta.version = g["ver"]
        meta.segment = _norm_segment(g["seg"])
        meta.geometry_mode = MODE_GRIDDED
        return meta

    # ④ 栅格 tif（ATL18 / ATL28）
    tif = _TIF_RE.match(stem)
    if tif:
        g = tif.groupdict()
        meta.product = g["prod"]
        meta.resolution = g["res"]
        meta.span = g["span"]
        meta.version = g["ver"]
        meta.segment = _norm_segment(g["seg"])
        meta.geometry_mode = MODE_GRIDDED
        d = parse_ts(g["span"].split("-")[0])
        if d is not None:
            meta.start = _fmt_ts(d)
            meta.cycle, meta.phase = cycle_from_date(d)
        return meta

    # ⑤ ATL23 月尺度滑动平均（无 RGT）
    atl23 = _ATL23_RE.match(stem)
    if atl23:
        g = atl23.groupdict()
        meta.product = g["prod"]
        meta.version = g["ver"]
        meta.segment = _norm_segment(g["seg"])
        meta.geometry_mode = MODE_GRIDDED
        d = parse_ts(g["date"])
        if d is not None:
            meta.start = _fmt_ts(d, g["clock"][:2], g["clock"][2:4], g["clock"][4:6])
            meta.cycle, meta.phase = cycle_from_date(d)
        return meta

    # ⑥ 沿轨标准族（也可能带子产品后缀）
    along = _ALONG_RE.match(stem)
    if along:
        g = along.groupdict()
        meta.product = g["prod"]
        if "-" in g["prod"]:
            base, _, sub = g["prod"].partition("-")
            meta.product = base
            meta.sub_product = sub
        meta.rgt = _norm_rgt(g["rgt"])
        meta.segment = _norm_segment(g["seg"])
        d = parse_ts(g["ts"])
        if d is not None:
            meta.start = g["ts"][:8] + "T" + g["ts"][8:]
            meta.phase = cycle_from_date(d)[1]
        meta.version = g["grp"] or g["ver"]
        meta.cycle = int(g["cycle"])
        return meta

    # ⑦ L4 衍生族（IS2* / NSIDC-*）：尽力抽取日期与版本，其余留空
    l4 = _L4_RE.match(stem)
    if l4:
        meta.product = l4.group("prod")
        rest = l4.group("rest")
        meta.geometry_mode = MODE_TIME_SERIES
        span = _DATE_RE.search(rest)
        if span:
            d = parse_ts(span.group(1))
            if d is not None:
                meta.start = _fmt_ts(d)
                meta.cycle, meta.phase = cycle_from_date(d)
            meta.span = span.group(0)
        else:
            # IS2SITMOGR4_01_201811_007_004.nc 只有年月
            ym = re.search(r"(?<!\d)(\d{6})(?!\d)", rest)
            if ym:
                try:
                    d = datetime.strptime(ym.group(1), "%Y%m").date()
                except ValueError:
                    d = None
                if d is not None:
                    meta.start = _fmt_ts(d)
                    meta.cycle, meta.phase = cycle_from_date(d)
        ver = _VER_RE.search(stem)
        if ver:
            meta.version = ver.group("ver")
        # IS2SITDAT4 / IS2SITMOGR4 的文件名里也带 RGT 与分段
        tail = re.search(r"_(\d{3,4})_(\d{2})(?:\.|_|$)", rest)
        if tail:
            meta.rgt = _norm_rgt(tail.group(1))
            meta.segment = _norm_segment(tail.group(2))
        return meta

    # ⑧ 兜底：至少把产品名与版本抽出来
    head = stem.split("_", 1)[0]
    meta.product = head
    ver = _VER_RE.search(stem)
    if ver:
        meta.version = ver.group("ver")
    return meta


def _doy_to_date(yyyyddd: str) -> date | None:
    """``2018289``（年 + 年内第几天）→ :class:`datetime.date`。"""
    if not yyyyddd or len(yyyyddd) != 7 or not yyyyddd.isdigit():
        return None
    try:
        year = int(yyyyddd[:4])
        doy = int(yyyyddd[4:])
        return date(year, 1, 1) + __import__("datetime").timedelta(days=doy - 1)
    except (ValueError, OverflowError):
        return None


# ────────────────────────────── 空间范围 ──────────────────────────────


def parse_cmr_polygon(spatial: Any) -> list[float]:
    """从 CMR 的 ``polygons`` / ``boxes`` 字段提取 bbox。

    CMR 返回的 ICESat-2 多边形是 **纬度在前、经度在后** 的空格分隔串::

        "59.54686 -134.1913 59.53544 -134.41035 ... "

    这一点与 PO.DAAC 的 ``boxes``（同样是「南 西 北 东」）一致，但与 GeoJSON
    的「经度在前」**相反**——搞错会让整个研究区落到地球另一侧，
    而且不会报错，只会静悄悄地检索不到东西。
    """
    if not spatial:
        return []
    if isinstance(spatial, str):
        spatial = [spatial]
    if isinstance(spatial, dict):
        spatial = spatial.get("points") or spatial.get("polygons") or []
    if not isinstance(spatial, (list, tuple)):
        return []

    best: list[float] = []
    for poly in spatial:
        if not isinstance(poly, str):
            continue
        nums: list[float] = []
        for part in poly.replace("M", " ").replace("Z", " ").split():
            try:
                nums.append(float(part))
            except ValueError:
                continue
        if len(nums) < 4:
            continue
        lats = nums[0::2]
        lons = nums[1::2]
        bbox = [min(lons), min(lats), max(lons), max(lats)]
        area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
        best_area = (best[2] - best[0]) * (best[3] - best[1]) if best else -1.0
        if area > best_area:
            best = bbox
    return best
