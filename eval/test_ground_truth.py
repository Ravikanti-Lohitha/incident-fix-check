import csv
from pathlib import Path

GROUND_TRUTH_PATH = Path("eval/ground_truth.csv")
REQUIRED_COLS = {
    "case_id",
    "incident_id",
    "target_version",
    "fix_id",
    "recovered",
    "runs",
    "notes",
}


def test_ground_truth_csv_is_complete_and_reproducible():
    assert GROUND_TRUTH_PATH.exists(), "Run `python -m eval.run_ground_truth` first"
    with GROUND_TRUTH_PATH.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 30
    assert REQUIRED_COLS.issubset(rows[0].keys())
    assert all(int(r["runs"]) >= 3 for r in rows)
    assert all(r["recovered"] in {"True", "False"} for r in rows)

    by_id = {r["case_id"]: r for r in rows}
    # Key hypotheses from the demo app design:
    assert by_id["CASE-01"]["recovered"] == "False"  # INC-001 DB_TIMEOUT removed in v2.0
    assert by_id["CASE-02"]["recovered"] == "True"   # INC-001 DB_TIMEOUT works on v1.0
    assert by_id["CASE-03"]["recovered"] == "False"  # INC-002 POOL_SIZE capped by MAX_POOL_CAP=8
    assert by_id["CASE-07"]["recovered"] == "True"   # INC-004 harmless config.py edit in v2.0