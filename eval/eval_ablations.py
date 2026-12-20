from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from backend.src.database import seed_incidents
from backend.src.log_adapters import preprocess_logs
from backend.src.retriever import HybridRetriever
from backend.src.root_cause import rank_root_causes
from eval.eval_root_cause_full import _exact_mcnemar_p, _macro_f1

CASES_CSV = Path("eval/real_software_cases.csv")
TAXONOMY_JSON = Path("eval/root_cause_taxonomy.json")
RESULTS_DIR = Path("eval/results")


class _EmptyRetriever:
    def search(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return []


def run_root_cause_ablations(split_filter: str = "all", save: bool = True) -> dict[str, Any]:
    seed_incidents()
    retriever = HybridRetriever()
    empty_retriever = _EmptyRetriever()

    tax = json.loads(TAXONOMY_JSON.read_text(encoding="utf-8"))
    all_labels = [c["id"] for c in tax["classes"]]

    all_cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    cases = [c for c in all_cases if split_filter == "all" or c["split"] == split_filter]
    truths = [c["cause_class"] for c in cases]

    variants = [
        "Ours_full",
        "Abl_no_drain3_lift",
        "Abl_no_kb_retrieval",
        "Abl_no_abstention",
    ]
    preds: dict[str, list[str]] = {v: [] for v in variants}

    for c in cases:
        raw_log = Path(c["log_file"]).read_text(encoding="utf-8", errors="replace")

        # 1. Full system
        r_full = rank_root_causes(raw_log, retriever=retriever, abstain_threshold=0.50)
        preds["Ours_full"].append(r_full.top_cause_class)

        # 2. Ablate Drain3 template frequency lift (zero out surging templates)
        with patch(
            "backend.src.root_cause.analyze_windows_with_drain3",
            side_effect=lambda txt, preprocess="v1": {
                "healthy_lines": [],
                "error_lines": [ln.strip() for ln in preprocess_logs(txt, preprocess=preprocess).splitlines() if ln.strip()],
                "surging_templates": [],
            },
        ):
            r_nod3 = rank_root_causes(raw_log, retriever=retriever, abstain_threshold=0.50)
            preds["Abl_no_drain3_lift"].append(r_nod3.top_cause_class)

        # 3. Ablate hybrid KB retrieval signal
        r_noret = rank_root_causes(raw_log, retriever=empty_retriever, abstain_threshold=0.50)
        preds["Abl_no_kb_retrieval"].append(r_noret.top_cause_class)

        # 4. Ablate abstention threshold (force prediction even on low-confidence unknown logs)
        r_noabs = rank_root_causes(raw_log, retriever=retriever, abstain_threshold=0.0)
        preds["Abl_no_abstention"].append(r_noabs.top_cause_class)

    full_ok = [p == t for p, t in zip(preds["Ours_full"], truths)]
    n = len(truths)
    unk_total = sum(1 for t in truths if t == "unknown")
    fault_total = n - unk_total

    summary: dict[str, Any] = {
        "split": split_filter,
        "n_cases": n,
        "variants": {},
    }
    for v in variants:
        ok_list = [p == t for p, t in zip(preds[v], truths)]
        unk_ok = sum(1 for t, p in zip(truths, preds[v]) if t == "unknown" and p == "unknown")
        false_abs = sum(1 for t, p in zip(truths, preds[v]) if t != "unknown" and p == "unknown")
        summary["variants"][v] = {
            "top1_accuracy": round(sum(ok_list) / n, 4) if n else 0.0,
            "top1_correct": sum(ok_list),
            "macro_f1": _macro_f1(truths, preds[v], all_labels),
            "unknown_abstention_recall": round(unk_ok / unk_total, 4) if unk_total else 1.0,
            "false_abstention_rate": round(false_abs / fault_total, 4) if fault_total else 0.0,
            "mcnemar_p_vs_full": None if v == "Ours_full" else _exact_mcnemar_p(full_ok, ok_list),
        }

    if save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / f"ablations_{split_filter}_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test", "all"], default="all")
    args = parser.parse_args()
    res = run_root_cause_ablations(split_filter=args.split, save=True)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
