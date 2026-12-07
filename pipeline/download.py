"""Download raw approvals CSVs + zoning, community and neighborhood GeoJSON into data/raw/.

Skips files that already exist unless --refresh is passed.
"""

import argparse
import sys

import httpx

from pipeline.sources import ALL_FILES, RAW_DIR


def download(name: str, url: str, refresh: bool) -> None:
    dest = RAW_DIR / name
    if dest.exists() and dest.stat().st_size > 0 and not refresh:
        print(f"  skip  {name} (exists)")
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"  get   {name}")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    tmp.rename(dest)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="re-download even if present")
    args = ap.parse_args()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in ALL_FILES.items():
        download(name, url, args.refresh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
