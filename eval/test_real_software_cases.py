import csv
import json
from pathlib import Path


def test_real_software_cases_match_pre_registered_split():
    split = json.loads(Path("eval/root_cause_split.json").read_text(encoding="utf-8"))
    expected_slots = {
        r["slot_id"]: (s, r["software"], r["cause_class"])
        for s in ("dev", "test")
        for r in split[s]
    }
    rows = list(csv.DictReader(Path("eval/real_software_cases.csv").open(encoding="utf-8")))
    assert len(rows) == 30
    assert sum(1 for r in rows if r["software"] in ("postgresql", "mysql")) == 23
    for r in rows:
        assert expected_slots[r["slot_id"]] == (r["split"], r["software"], r["cause_class"])
