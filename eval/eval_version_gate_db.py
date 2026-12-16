from __future__ import annotations

import csv
import json
from pathlib import Path

from backend.src.version_gate_v2 import evaluate_version_gate

CASES_CSV = Path("eval/real_software_cases.csv")
GT_CSV = Path("eval/real_software_ground_truth.csv")


def run_db_gate_verification() -> dict:
    cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    gt_map = {
        r["slot_id"]: (r["recovered"].strip().lower() == "true")
        for r in csv.DictReader(GT_CSV.open(encoding="utf-8"))
    }

    rows = []
    correct = 0
    unsafe_apply = 0
    false_block = 0
    total_invalid = 0
    total_valid = 0

    for c in cases:
        if c["software"] not in ("postgresql", "mysql"):
            continue
        if c["matched_incident_id"] == "NONE" or not c["fix_dependency"].strip():
            continue

        sid = c["slot_id"]
        recovered = gt_map[sid]
        res = evaluate_version_gate(
            software=c["software"],
            from_version=c["source_version"],
            to_version=c["target_version"],
            dependencies=[c["fix_dependency"]],
        )
        predicted_apply = res.verdict == "VALID"
        is_correct = predicted_apply == recovered
        if is_correct:
            correct += 1
        if recovered:
            total_valid += 1
            if not predicted_apply:
                false_block += 1
        else:
            total_invalid += 1
            if predicted_apply:
                unsafe_apply += 1

        rows.append({
            "slot_id": sid,
            "split": c["split"],
            "software": c["software"],
            "versions": f"{c['source_version']}->{c['target_version']}",
            "dependency": c["fix_dependency"],
            "ground_truth_recovered": recovered,
            "gate_verdict": res.verdict,
            "correct": is_correct,
        })

    n = len(rows)
    return {
        "n_cases": n,
        "correct": correct,
        "accuracy": round(correct / n, 4) if n else 0.0,
        "unsafe_apply_rate": round(unsafe_apply / total_invalid, 4) if total_invalid else 0.0,
        "false_block_rate": round(false_block / total_valid, 4) if total_valid else 0.0,
        "rows": rows,
    }


if __name__ == "__main__":
    summary = run_db_gate_verification()
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
    for r in summary["rows"]:
        mark = "OK" if r["correct"] else "MISS"
        print(f"  [{mark}] {r['slot_id']} ({r['split']}) {r['software']} {r['versions']} | {r['dependency']} -> {r['gate_verdict']} (gt={r['ground_truth_recovered']})")
