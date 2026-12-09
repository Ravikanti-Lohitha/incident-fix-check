import csv
import json
from pathlib import Path

GROUND_TRUTH_PATH = Path("eval/ground_truth.csv")
SPLIT_PATH = Path("eval/split.json")


def test_split_is_sealed_disjoint_and_stratified():
    assert SPLIT_PATH.exists(), "Run `python -m eval.make_split` first"
    split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))

    with GROUND_TRUTH_PATH.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    by_id = {r["case_id"]: r["recovered"] for r in rows}

    dev = set(split["dev"])
    test = set(split["test"])

    assert len(dev) == 12
    assert len(test) == 18
    assert dev.isdisjoint(test), "Dev and test splits must not overlap"
    assert (dev | test) == set(by_id.keys()), "Split must cover all 30 ground-truth cases"

    # Both splits must contain both recovered=True and recovered=False cases
    assert {by_id[cid] for cid in dev} == {"True", "False"}
    assert {by_id[cid] for cid in test} == {"True", "False"}