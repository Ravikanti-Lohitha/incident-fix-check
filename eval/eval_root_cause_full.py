from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever
from backend.src.root_cause import rank_root_causes
from backend.src.root_cause_baselines import (
    baseline_drain3_frequency,
    baseline_keyword_rules,
    baseline_retrieval_only,
)

CASES_CSV = Path("eval/real_software_cases.csv")
TAXONOMY_JSON = Path("eval/root_cause_taxonomy.json")
RESULTS_DIR = Path("eval/results")


def _extract_top_k(res: Any, k: int = 3) -> list[str]:
    top = str(getattr(res, "top_cause_class", "unknown"))
    cands = getattr(res, "ranked_candidates", None) or getattr(res, "candidates", None) or []
    ordered: list[str] = [top]
    for c in cands:
        cid = getattr(c, "cause_class", None) or (c.get("cause_class") if isinstance(c, dict) else None)
        if cid and cid not in ordered:
            ordered.append(str(cid))
    return ordered[:k]


def _macro_f1(y_true: list[str], y_pred: list[str], labels: list[str]) -> float:
    present = [lbl for lbl in labels if lbl in set(y_true) or lbl in set(y_pred)]
    if not present:
        return 0.0
    f1s = []
    for lbl in present:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lbl and p == lbl)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lbl and p == lbl)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lbl and p != lbl)
        denom = 2 * tp + fp + fn
        f1s.append((2 * tp / denom) if denom else 0.0)
    return round(sum(f1s) / len(f1s), 4)


def _exact_mcnemar_p(ours_correct: list[bool], base_correct: list[bool]) -> float:
    """Two-sided exact binomial McNemar's test on discordant pairs (b, c)."""
    b = sum(1 for o, r in zip(ours_correct, base_correct) if o and not r)
    c = sum(1 for o, r in zip(ours_correct, base_correct) if not o and r)
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) * (0.5 ** n)
    return round(min(1.0, 2.0 * tail), 6)


def evaluate_root_cause(split_filter: str = "dev", save: bool = False) -> dict[str, Any]:
    seed_incidents()
    retriever = HybridRetriever()

    tax = json.loads(TAXONOMY_JSON.read_text(encoding="utf-8"))
    all_labels = [c["id"] for c in tax["classes"]]

    all_cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    cases = [c for c in all_cases if split_filter == "all" or c["split"] == split_filter]

    methods = ["B_rc_keyword", "B_rc_drain3_freq", "B_rc_retrieval_only", "Ours_rc_evidence"]
    per_case_rows: list[dict[str, Any]] = []

    preds_top1: dict[str, list[str]] = {m: [] for m in methods}
    hits_top3: dict[str, list[bool]] = {m: [] for m in methods}
    truths: list[str] = []

    for c in cases:
        sid = c["slot_id"]
        expected = c["cause_class"]
        raw_log = Path(c["log_file"]).read_text(encoding="utf-8", errors="replace")

        res_map = {
            "B_rc_keyword": baseline_keyword_rules(raw_log),
            "B_rc_drain3_freq": baseline_drain3_frequency(raw_log),
            "B_rc_retrieval_only": baseline_retrieval_only(raw_log, retriever=retriever),
            "Ours_rc_evidence": rank_root_causes(raw_log, retriever=retriever),
        }

        truths.append(expected)
        row: dict[str, Any] = {
            "slot_id": sid,
            "split": c["split"],
            "software": c["software"],
            "fault_scenario": c["fault_scenario"],
            "expected": expected,
        }
        for m in methods:
            top_list = _extract_top_k(res_map[m], k=3)
            top1 = top_list[0]
            in_top3 = expected in top_list
            preds_top1[m].append(top1)
            hits_top3[m].append(in_top3)
            row[f"{m}_top1"] = top1
            row[f"{m}_top3_hit"] = in_top3
        per_case_rows.append(row)

    ours_ok = [p == t for p, t in zip(preds_top1["Ours_rc_evidence"], truths)]
    summary: dict[str, Any] = {
        "split": split_filter,
        "n_cases": len(cases),
        "methods": {},
        "by_software": {},
    }

    for m in methods:
        ok_list = [p == t for p, t in zip(preds_top1[m], truths)]
        n = len(truths)
        unk_total = sum(1 for t in truths if t == "unknown")
        unk_correct = sum(1 for t, p in zip(truths, preds_top1[m]) if t == "unknown" and p == "unknown")
        fault_total = n - unk_total
        false_abstain = sum(1 for t, p in zip(truths, preds_top1[m]) if t != "unknown" and p == "unknown")

        summary["methods"][m] = {
            "top1_accuracy": round(sum(ok_list) / n, 4) if n else 0.0,
            "top1_correct": sum(ok_list),
            "top3_accuracy": round(sum(hits_top3[m]) / n, 4) if n else 0.0,
            "macro_f1": _macro_f1(truths, preds_top1[m], all_labels),
            "unknown_abstention_recall": round(unk_correct / unk_total, 4) if unk_total else 1.0,
            "false_abstention_rate": round(false_abstain / fault_total, 4) if fault_total else 0.0,
            "mcnemar_p_vs_ours": None if m == "Ours_rc_evidence" else _exact_mcnemar_p(ours_ok, ok_list),
        }

    for sw in ("postgresql", "mysql", "demo_app"):
        idxs = [i for i, r in enumerate(per_case_rows) if r["software"] == sw]
        if not idxs:
            continue
        summary["by_software"][sw] = {
            "n_cases": len(idxs),
            **{
                m: round(sum(1 for i in idxs if preds_top1[m][i] == truths[i]) / len(idxs), 4)
                for m in methods
            },
        }

    if save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / f"root_cause_{split_filter}_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        csv_path = RESULTS_DIR / f"root_cause_{split_filter}_per_case.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(per_case_rows[0].keys()))
            w.writeheader()
            w.writerows(per_case_rows)

    return {"summary": summary, "rows": per_case_rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()

    out = evaluate_root_cause(split_filter=args.split, save=args.save)
    print(json.dumps(out["summary"], indent=2))
    print("\n--- Per-case predictions ---")
    for r in out["rows"]:
        ours = r["Ours_rc_evidence_top1"]
        mark = "OK" if ours == r["expected"] else "MISS"
        print(
            f"  [{mark}] {r['slot_id']} ({r['software']:10s}) expected={r['expected']:18s} | "
            f"Ours={ours:18s} | kw={r['B_rc_keyword_top1']:18s} | d3={r['B_rc_drain3_freq_top1']:18s} | ret={r['B_rc_retrieval_only_top1']}"
        )


if __name__ == "__main__":
    main()
