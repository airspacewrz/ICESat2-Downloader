"""Search the NSIDC collection selected by its exact CMR concept ID."""

import math
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from time import monotonic
from urllib.parse import unquote, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import catalog, regions
from .granule import CYCLE_DAYS, CYCLE_EPOCH, GranuleMeta, cycle_from_date, parse_granule_name

Granule = GranuleMeta
CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
MAX_PREVIEW = 3000


def valid_data_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    try:
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https" and port in (None, 443)
        and not parsed.username and not parsed.password
        and (host == "nsidc.org" or host.endswith((".nsidc.org", ".earthdata.nasa.gov", ".nsidc.earthdatacloud.nasa.gov")))
    )


def normalize(payload, collections):
    name = str(payload.get("collection") or "").strip().upper()
    name, _, suffix = name.partition("_")
    product = catalog.find(collections, name)
    if product is None:
        raise LookupError(f"未知数据集：{name}")
    version = str(payload.get("version") or suffix or product.version).lstrip("vV")
    concept = product.concept_ids.get(version)
    if not concept:
        raise ValueError(f"{name} 没有在线版本 {version}")
    start = date.fromisoformat(payload.get("start") or product.time_start[:10])
    end = date.fromisoformat(payload.get("end") or date.today().isoformat())
    if end < start:
        raise ValueError("结束日期须晚于或等于开始日期")
    bbox = payload.get("bbox") or []
    polygon = []
    region_id = str(payload.get("region_id") or "")
    if region_id or payload.get("region_geometry"):
        region = regions.region_by_id(region_id) if region_id else payload["region_geometry"]
        if not region:
            raise ValueError("研究区不存在")
        bbox, polygon = region["bbox"], region.get("polygon") or []
    if bbox:
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            raise ValueError("空间范围须包含四个坐标")
        bbox = list(map(float, bbox))
        w, s, e, n = bbox
        if not (-180 <= w <= 180 and -180 <= e <= 180 and w != e and -90 <= s < n <= 90):
            raise ValueError("空间范围无效")
    query = dict(collection=name, version=version, bbox=bbox, region_id=region_id,
                 start=start.isoformat(), end=end.isoformat(),
                 limit=max(1, min(MAX_PREVIEW, int(payload.get("limit") or MAX_PREVIEW))),
                 granule_pattern=str(payload.get("granule_pattern") or "").strip())
    if payload.get("region_geometry") and not region_id:
        query["region_geometry"] = payload["region_geometry"]
    for key, maximum, width in (("rgt", 1387, 4), ("cycle", 999, 2), ("segment", 14, 2)):
        value = str(payload.get(key) or "").strip()
        if value and (not value.isascii() or not value.isdecimal() or not 1 <= int(value) <= maximum):
            raise ValueError(f"{key} 须为 1–{maximum} 的整数")
        if value and product.geometry_mode != "along_track":
            raise ValueError("轨道筛选仅适用于沿轨产品")
        query[key] = str(int(value)).zfill(width) if value else ""
    return query, product, concept, polygon


def spatial_polygon(polygon):
    from shapely.geometry import Polygon
    from shapely.geometry.polygon import orient

    shape = Polygon(polygon)
    if not shape.is_valid or shape.is_empty:
        raise ValueError("研究区多边形无效")
    return list(orient(shape, sign=1).simplify(0.001, preserve_topology=True).exterior.coords)


def _spatial(entry):
    geometry, kinds = [], []
    for field, kind, minimum in (("polygons", "polygon", 3), ("lines", "line", 2)):
        for group in entry.get(field) or []:
            for raw in group if isinstance(group, list) else [group]:
                try:
                    numbers = list(map(float, raw.split()))
                    points = list(zip(numbers[1::2], numbers[::2]))
                    if len(numbers) % 2 == 0 and len(points) >= minimum and all(
                            -180 <= x <= 180 and -90 <= y <= 90 for x, y in points):
                        geometry.append(points)
                        kinds.append(kind)
                except (ValueError, AttributeError):
                    continue
    if geometry:
        points = [point for line in geometry for point in line]
        x, y = zip(*points)
        return [min(x), min(y), max(x), max(y)], geometry, kinds
    for box in entry.get("boxes") or []:
        try:
            s, w, n, e = map(float, box.split())
            return [w, s, e, n], [], []
        except (ValueError, AttributeError):
            continue
    return [], [], []


def granule_from_entry(entry, product):
    ur = entry.get("producer_granule_id") or entry.get("title") or entry["id"]
    urls = [link["href"] for link in entry.get("links", []) if link.get("href")
            and link.get("rel", "").endswith("/data#") and not link.get("inherited")
            and valid_data_url(link["href"])]
    url = next((u for u in urls if unquote(urlsplit(u).path.rsplit("/", 1)[-1]) == ur), urls[0] if urls else "")
    filename = unquote(urlsplit(url).path.rsplit("/", 1)[-1]) if url else ur
    meta = parse_granule_name(filename, product.short_name, product.geometry_mode)
    def compact(raw):
        return re.sub(r"[-:]", "", raw.split(".")[0].removesuffix("Z"))[:15]
    bbox, geometry, geometry_types = _spatial(entry)
    size = float(entry.get("granule_size") or 0)
    return dict(meta.to_dict(), title=filename, granule_ur=ur, bbox=bbox, geometry=geometry,
                geometry_types=geometry_types,
                start=compact(entry.get("time_start") or "") or meta.start,
                end=compact(entry.get("time_end") or "") or meta.end,
                size_mb=size if math.isfinite(size) and size >= 0 else 0,
                provider="nsidc", geometry_mode=product.geometry_mode, url=url,
                checksum=entry.get("checksum") or "", checksum_algo=entry.get("checksum_type") or "")


def _entries(params):
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504))))
        headers = {"Client-Id": "icesat2-downloader"}
        while True:
            response = session.get(CMR, params=params, headers=headers, timeout=(10, 45))
            response.raise_for_status()
            yield from response.json()["feed"]["entry"]
            cursor = response.headers.get("CMR-Search-After")
            if not cursor or cursor == headers.get("CMR-Search-After"):
                return
            headers["CMR-Search-After"] = cursor


def parameters(query, concept, polygon):
    params = {"collection_concept_id": concept, "page_size": 2000,
              "temporal": f'{query["start"]}T00:00:00Z,{query["end"]}T23:59:59.999Z'}
    if polygon:
        params["polygon"] = ",".join(str(v) for pt in spatial_polygon(polygon) for v in pt)
    elif query["bbox"]:
        params["bounding_box"] = ",".join(map(str, query["bbox"]))
    if query["granule_pattern"]:
        params.update(producer_granule_id=query["granule_pattern"])
        params["options[producer_granule_id][pattern]"] = "true"
    return params


def _search_entries(query, concept, polygon, along_track, count_limit=0):
    params = parameters(query, concept, polygon)
    if count_limit:
        # 只要计数：直接按 CMR 分页读取，数够就停，不按周期窗口物化全部结果。
        for entry in _entries(params):
            yield entry
            count_limit -= 1
            if count_limit <= 0:
                return
        return
    start, end = (date.fromisoformat(query[key]) for key in ("start", "end"))
    if not along_track or cycle_from_date(start)[0] == cycle_from_date(end)[0]:
        yield from _entries(params)
        return
    from concurrent.futures import ThreadPoolExecutor

    windows = []
    while start <= end:
        boundary = CYCLE_EPOCH + timedelta(days=((start - CYCLE_EPOCH).days // CYCLE_DAYS + 1) * CYCLE_DAYS)
        stop = min(end, boundary - timedelta(days=1))
        windows.append(dict(params, temporal=f"{start}T00:00:00Z,{stop}T23:59:59.999Z"))
        start = boundary
    seen = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for index in range(0, len(windows), 4):
            for entries in pool.map(lambda window: list(_entries(window)), windows[index:index + 4]):
                for entry in entries:
                    if entry["id"] not in seen:
                        seen.add(entry["id"])
                        yield entry


def search(payload, collections=None, *, collect_names=False, all_files=False, granule_urs=(),
           count_limit=0):
    started = monotonic()
    query, product, concept, polygon = normalize(payload, collections if collections is not None else catalog.load_catalog())
    granules, names = [], []
    matrix = defaultdict(Counter)
    cycles, rgts, loaded = Counter(), Counter(), Counter()
    count, size = 0, 0.0
    for entry in _search_entries(query, concept, polygon, product.geometry_mode == "along_track",
                                 count_limit):
        item = granule_from_entry(entry, product)
        if granule_urs and item["granule_ur"] not in granule_urs:
            continue
        if any(query[k] and int(query[k]) != int(item[k] or 0) for k in ("rgt", "cycle", "segment")):
            continue
        count += 1
        size += item["size_mb"]
        if collect_names:
            names.append(item["granule_ur"])
        if all_files or len(granules) < query["limit"]:
            granules.append(item)
            loaded[item["cycle"]] += 1
        if product.geometry_mode == "along_track" and item["rgt"] and item["cycle"]:
            matrix[item["rgt"]][item["cycle"]] += 1
            cycles[item["cycle"]] += 1
            rgts[item["rgt"]] += 1
        if count_limit and count >= count_limit:
            break
    begin = cycle_from_date(date.fromisoformat(query["start"]))[0]
    end = cycle_from_date(date.fromisoformat(query["end"]))[0]
    axis = sorted(set(range(max(1, begin), end + 1)) | cycles.keys()) if cycles else []
    return dict(query=query, collection=product.short_name, resolved_collection=product.short_name,
                resolved_version=query["version"], granules=granules, total_matched=count,
                truncated=count > len(granules), message="", error="", took_seconds=round(monotonic() - started, 2),
                rgts=sorted(rgts), axis_rgts=sorted(rgts), cycles=sorted(cycles), axis_cycles=axis,
                matrix=dict(matrix), cycle_totals=dict(cycles), rgt_totals=dict(rgts),
                total_size_mb=round(size, 2), windows=[dict(cycle=c, hits=cycles[c],
                    loaded=loaded[c]) for c in sorted(cycles)],
                scope_note=f"CMR 命中 {count} 条，预览 {len(granules)} 条",
                geometry_mode=product.geometry_mode, supports_harmony=product.supports_harmony_subset,
                harmony_recommended=product.short_name == "ATL03",
                harmony_note=("支持 Harmony 云端裁剪（HDF5）；命中体量为原始文件大小"
                              if product.supports_harmony_subset else ""),
                **({"names": names} if collect_names else {}))
def download_items(items):
    if not isinstance(items, list) or not items:
        raise ValueError("请选择要下载的文件")
    for item in items:
        if not isinstance(item, dict) or not valid_data_url(str(item.get("url") or "")):
            raise ValueError("仅接受 NSIDC Earthdata HTTPS 下载链接")
        name = urlsplit(item["url"]).path.rsplit("/", 1)[-1]
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+%-]*", name) or ".." in name:
            raise ValueError("下载文件名无效")
        if re.search(r"%(?:2f|5c|3a|00)", name, re.I):
            raise ValueError("下载文件名包含非法字符")
        size = float(item.get("size_mb") or 0)
        if not math.isfinite(size) or size < 0:
            raise ValueError("文件体积无效")
    return items
