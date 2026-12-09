import csv
import json
import random
from pathlib import Path

GROUND_TRUTH_PATH = Path("eval/ground_truth.csv")
SPLIT_PATH = Path("eval/split.json")
SEED = 42
DEV_SIZE = 12  # 40% of 30 cases


def make_split() -> dict:
    with GROUND_TRUTH_PATH.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    true_ids = [r["case_id"] for r in rows if r["recovered"] == "True"]
    false_ids = [r["case_id"] for r in rows if r["recovered"] == "False"]

    rng = random.Random(SEED)
    rng.shuffle(true_ids)
    rng.shuffle(false_ids)

    n_false_dev = round(len(false_ids) * (DEV_SIZE / len(rows)))
    n_true_dev = DEV_SIZE - n_false_dev

    dev_ids = sorted(true_ids[:n_true_dev] + false_ids[:n_false_dev])
    test_ids = sorted(true_ids[n_true_dev:] + false_ids[n_false_dev:])

    split = {
        "seed": SEED,
        "total_cases": len(rows),
        "dev_ratio": round(len(dev_ids) / len(rows), 2),
        "test_ratio": round(len(test_ids) / len(rows), 2),
        "dev_count": len(dev_ids),
        "test_count": len(test_ids),
        "dev": dev_ids,
        "test": test_ids,
    }

    SPLIT_PATH.write_text(json.dumps(split, indent=2) + "\n", encoding="utf-8")
    return split


if __name__ == "__main__":
    result = make_split()
    print(f"Wrote sealed split to {SPLIT_PATH}:")
    print(f"  Dev  ({result['dev_count']}): {result['dev']}")
    print(f"  Test ({result['test_count']}): {result['test']}")