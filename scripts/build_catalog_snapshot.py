#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从 NASA CMR 实时抓取 ICESat-2 集合目录，生成离线快照。

    python scripts/build_catalog_snapshot.py            # 写入 icesat2_tool/data/nsidc_collections.json
    python scripts/build_catalog_snapshot.py --print    # 只打印摘要，不落盘

快照是「目录能被离线使用」的唯一依据：联网时实时刷新，联网失败时回落快照，
界面照常能开。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from icesat2_tool import catalog as catalog_mod  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="刷新 ICESat-2 集合目录快照")
    parser.add_argument("--print", dest="show", action="store_true", help="只打印摘要，不写文件")
    parser.add_argument("--timeout", type=float, default=60.0, help="CMR 请求超时（秒）")
    args = parser.parse_args()

    print(f"查询 CMR：{catalog_mod.CMR_COLLECTIONS_URL}")
    try:
        records = catalog_mod.fetch_live_collections(timeout=args.timeout)
    except Exception as exc:  # noqa: BLE001 - 网络异常种类很多
        print(f"✗ CMR 查询失败：{exc}", file=sys.stderr)
        return 1

    if not records:
        print("✗ CMR 返回空结果，未覆盖本地快照。", file=sys.stderr)
        return 1

    collections = catalog_mod._build(records)  # noqa: SLF001 - 与目录模块同源
    summary = catalog_mod.summarize(collections)

    print(f"\n唯一产品 {summary['total']} 个 · 集合版本 {summary['version_count']} 个 · "
          f"支持云端裁剪 {summary['harmony_capable']} 个")
    for group, items in catalog_mod.group_collections(collections).items():
        print(f"\n── {group} ({len(items)}) ──")
        for c in items:
            versions = "/".join(c.versions)
            mark = "✂" if c.supports_harmony_subset else " "
            print(f" {mark} {c.short_name:<12} v{versions:<12} {c.geometry_mode:<12} {c.name_cn}")

    if args.show:
        print("\n--print 模式，未写入快照。")
        return 0

    catalog_mod._write_snapshot(records)  # noqa: SLF001
    print(f"\n✓ 已写入 {catalog_mod.SNAPSHOT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
