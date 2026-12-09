import csv
from pathlib import Path

CASE_DESIGN_PATH = Path("eval/case_design.csv")
REQUIRED_COLUMNS = {
    "case_id",
    "incident_id",
    "source_version",
    "target_version",
    "fix_id",
    "category",
    "expected_reason",
    "origin",
}


def test_case_design_has_30_valid_cases():
    assert CASE_DESIGN_PATH.exists(), "eval/case_design.csv is missing"
    with CASE_DESIGN_PATH.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 30, f"Expected 30 cases, found {len(rows)}"
    assert REQUIRED_COLUMNS.issubset(rows[0].keys())

    case_ids = [r["case_id"] for r in rows]
    assert len(set(case_ids)) == 30, "Duplicate case_id found"

    versions = {r["target_version"] for r in rows}
    assert versions == {"v1.0", "v2.0"}

    categories = {r["category"] for r in rows}
    assert {"renamed_setting", "cap_added", "harmless_file_change"}.issubset(categories)