import csv
import json
from pathlib import Path

CASE_DESIGN_PATH = Path("eval/case_design.csv")
SEED_KB_PATH = Path("kb/seed_incidents.json")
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


def test_all_case_incidents_exist_in_kb():
    kb_items = json.loads(SEED_KB_PATH.read_text(encoding="utf-8"))
    kb_ids = {item["incident_id"] for item in kb_items}
    kb_versions = {item["app_version"] for item in kb_items}

    assert {"v1.0", "v2.0"}.issubset(kb_versions), "KB should contain both v1.0 and v2.0 incidents"

    with CASE_DESIGN_PATH.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    missing = {r["incident_id"] for r in rows} - kb_ids
    assert not missing, f"Missing incident_ids in kb/seed_incidents.json: {missing}"