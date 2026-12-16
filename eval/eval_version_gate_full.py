from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any

from backend.src.version_gate_v2 import evaluate_version_gate

CASES_CSV = Path("eval/real_software_cases.csv")
GT_CSV = Path("eval/real_software_ground_truth.csv")
RESULTS_DIR = Path("eval/results")


def _exact_mcnemar_p(ours_ok: list[bool], base_ok: list[bool]) -> float:
    b = sum(1 for o, r in zip(ours_ok, base_ok) if o and not r)
    c = sum(1 for o, r in zip(ours_ok, base_ok) if not o and r)
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) * (0.5 ** n)
    return round(min(1.0, 2.0 * tail), 6)


def evaluate_version_gate_full(split_filter: str = "all", save: bool = False) -> dict[str, Any]:
    cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    gt_map = {
        r["slot_id"]: (r["recovered"].strip().lower() == "true")
        for r in csv.DictReader(GT_CSV.open(encoding="utf-8"))
    }

    actionable = [
        c for c in cases
        if (split_filter == "all" or c["split"] == split_filter)
        and c["matched_incident_id"] != "NONE"
        and c["fix_dependency"].strip()
    ]

    methods = ["B0_no_gate", "B_same_version_only", "Ours_unified_gate"]
    rows: list[dict[str, Any]] = []
    ok_by_method: dict[str, list[bool]] = {m: [] for m in methods}
    apply_by_method: dict[str, list[bool]] = {m: [] for m in methods}
    truths: list[bool] = []

    for c in actionable:
        sid = c["slot_id"]
        gt_ok = gt_map[sid]
        truths.append(gt_ok)

        res = evaluate_version_gate(
            software=c["software"],
            from_version=c["source_version"],
            to_version=c["target_version"],
            dependencies=[c["fix_dependency"]],
        )
        verdicts = {
            "B0_no_gate": "VALID",
            "B_same_version_only": "VALID" if c["source_version"] == c["target_version"] else "OBSOLETE",
            "Ours_unified_gate": res.verdict,
        }

        row = {
            "slot_id": sid,
            "split": c["split"],
            "software": c["software"],
            "versions": f"{c['source_version']}->{c['target_version']}",
            "dependency": c["fix_dependency"],
            "ground_truth_recovered": gt_ok,
            "gate_method": res.method,
        }
        for m in methods:
            pred_apply = verdicts[m] == "VALID"
            apply_by_method[m].append(pred_apply)
            ok_by_method[m].append(pred_apply == gt_ok)
            row[f"{m}_verdict"] = verdicts[m]
        rows.append(row)

    n = len(truths)
    total_valid = sum(1 for t in truths if t)
    total_invalid = n - total_valid
    ours_ok = ok_by_method["Ours_unified_gate"]

    summary: dict[str, Any] = {
        "split": split_filter,
        "n_cases": n,
        "valid_fixes": total_valid,
        "invalid_fixes": total_invalid,
        "methods": {},
        "by_software": {},
    }

    for m in methods:
        unsafe = sum(1 for t, a in zip(truths, apply_by_method[m]) if (not t) and a)
        fblock = sum(1 for t, a in zip(truths, apply_by_method[m]) if t and (not a))
        summary["methods"][m] = {
            "accuracy": round(sum(ok_by_method[m]) / n, 4) if n else 0.0,
            "correct": sum(ok_by_method[m]),
            "unsafe_apply_count": unsafe,
            "unsafe_apply_rate": round(unsafe / total_invalid, 4) if total_invalid else 0.0,
            "false_block_count": fblock,
            "false_block_rate": round(fblock / total_valid, 4) if total_valid else 0.0,
            "mcnemar_p_vs_ours": None if m == "Ours_unified_gate" else _exact_mcnemar_p(ours_ok, ok_by_method[m]),
        }

    for sw in ("postgresql", "mysql", "demo_app"):
        idxs = [i for i, r in enumerate(rows) if r["software"] == sw]
        if not idxs:
            continue
        summary["by_software"][sw] = {
            "n_cases": len(idxs),
            **{
                m: round(sum(1 for i in idxs if ok_by_method[m][i]) / len(idxs), 4)
                for m in methods
            },
        }

    if save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / f"version_gate_{split_filter}_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        csv_path = RESULTS_DIR / f"version_gate_{split_filter}_per_case.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    return {"summary": summary, "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()

    out = evaluate_version_gate_full(split_filter=args.split, save=args.save)
    print(json.dumps(out["summary"], indent=2))


if __name__ == "__main__":
    main()
