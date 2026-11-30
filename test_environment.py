"""Check local dependencies, configured credential sources and NASA CMR."""

import importlib
import sys

import requests

from icesat2_tool import auth, catalog, search


def main():
    available = True
    print(sys.version)
    for name in ("earthaccess", "icepyx", "harmony", "shapely"):
        try:
            importlib.import_module(name)
            print(f"{name}: OK")
        except ImportError as exc:
            available = False
            print(f"{name}: {exc}")
    products = catalog.load_catalog()
    print(f"离线目录: {len(products)} 产品")
    for source in auth.credential_sources():
        print(f'{source["label"]}: {"可用" if source["available"] else "未配置"}')
    try:
        response = requests.get(search.CMR, params={"short_name": "ATL06", "page_size": 1}, timeout=15)
        response.raise_for_status()
        print("NASA CMR: OK")
    except requests.RequestException as exc:
        available = False
        print(f"NASA CMR: {exc}")
    return 0 if available and products else 1


if __name__ == "__main__":
    raise SystemExit(main())
