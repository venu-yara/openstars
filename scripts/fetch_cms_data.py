"""Download the official CMS Star Ratings data tables and lay them out under data/cms/<year>/.

    python scripts/fetch_cms_data.py 2027

The repository already contains the 2027 files (US government works, public domain);
this script documents their provenance and makes adding a new year a one-liner.
Source page: https://www.cms.gov/medicare/health-drug-plans/part-c-d-performance-data
"""

from __future__ import annotations

import hashlib
import io
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

SOURCES = {
    2027: "https://www.cms.gov/files/zip/2027-star-ratings-data-tables-oct-8-2026.zip",
}
KEEP = re.compile(r"Star Ratings Data Table - (.+?) \(.*\)\.csv$")


def main(year: int, out_root: Path) -> None:
    url = SOURCES[year]
    print(f"downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "openstars-data-fetch"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        blob = resp.read()
    print(f"sha256 {hashlib.sha256(blob).hexdigest()}  ({len(blob):,} bytes)")
    out = out_root / str(year)
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        for name in zf.namelist():
            m = KEEP.search(name.replace("\\", "/").split("/")[-1])
            if not m:
                continue
            target = out / (m.group(1).lower().replace(" ", "_") + ".csv")
            target.write_bytes(zf.read(name))
            print(f"  {target.relative_to(out_root.parent)}")


if __name__ == "__main__":
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2027
    root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "data" / "cms"
    main(year, root)
