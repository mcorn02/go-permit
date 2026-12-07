"""Source URLs, resolved from the dataset pages:
- https://data.sandiego.gov/datasets/development-permits/
- https://data.sandiego.gov/datasets/gis-zoning/
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "permits.duckdb"

APPROVALS_BASE = "https://seshat.datasd.org/development_permits"
YEARS = [2024, 2025, 2026]
KINDS = ["created", "issued", "closed"]

APPROVAL_FILES = {
    f"approvals_{kind}_{year}_datasd.csv": f"{APPROVALS_BASE}/approvals_{kind}_{year}_datasd.csv"
    for year in YEARS
    for kind in KINDS
}

ZONING_FILES = {
    "Zoning_Base_SD.geojson": "https://geo.sandag.org/server/rest/directories/downloads/Zoning_Base_SD.geojson",
}

ALL_FILES = {**APPROVAL_FILES, **ZONING_FILES}
