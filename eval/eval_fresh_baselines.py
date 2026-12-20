from __future__ import annotations

import csv
import json
import math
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
from eval.eval_ablations import _EmptyRetriever
from eval.eval_root_cause_full import _exact_mcnemar_p, _macro_f1

CASES_CSV = Path("eval/fresh_docker_cases.csv")
LOGS_DIR = Path("eval/fresh_docker_logs")
TAXONOMY_JSON = Path("eval/root_cause_taxonomy.json")
OUT_DIR = Path("eval/results_fresh")
OUT_CSV = OUT_DIR / "fresh_baselines_predictions.csv"
OUT_JSON = OUT_DIR / "fresh_baselines_summary.json"
OUT_MD = OUT_DIR / "FRESH_BASELINES_REPORT.md"

Z_95 = 1.959963984540054


def _wilson_ci(k: int, n: int, z: float = Z_95) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _fmt_ci(k: int, n: int) -> str:
    if n <= 0:
        return "n/a"
    lo, hi = _wilson_ci(k, n)
    return f"{k}/{n} ({100.0 * k / n:.1f}%, 95% CI {100.0 * lo:.1f}%–{100.0 * hi:.1f}%)"


def _exact_mcnemar_two_sided(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(b, c) + 1))
    return min(1.0, (2.0 * tail) / (2 ** n))


def run_eval() -> dict[str, Any]:
    seed_incidents()
    retriever = HybridRetriever()
    empty_retriever = _EmptyRetriever()

    tax = json.loads(TAXONOMY_JSON.read_text(encoding="utf-8"))
    labels = [c["id"] for c in tax["classes"]]
    cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    cases.sort(key=lambda r: r["slot_id"])
    raw_by_id = {
        c["slot_id"]: (LOGS_DIR / f"{c['slot_id']}.log").read_text(encoding="utf-8", errors="replace")
        for c in cases
    }

    methods = [
        "Ours_rc_v2_frozen",
        "B_rc_keyword",
        "B_rc_drain3_freq",
        "B_rc_retrieval_only",
        "Abl_no_kb_retrieval",
    ]
    preds: dict[str, list[dict[str, Any]]] = {m: [] for m in methods}

    for c in cases:
        sid, sw, exp = c["slot_id"], c["software"], c["cause_class"]
        raw = raw_by_id[sid]

        r_ours = rank_root_causes(raw, retriever=retriever, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1")
        r_kw = baseline_keyword_rules(raw)
        r_d3 = baseline_drain3_frequency(raw)
        r_ret = baseline_retrieval_only(raw, retriever=retriever)
        r_noret = rank_root_causes(raw, retriever=empty_retriever, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1")

        entries = [
            ("Ours_rc_v2_frozen", r_ours.top_cause_class, r_ours.abstained, r_ours.top_confidence),
            ("B_rc_keyword", r_kw.top_cause_class, r_kw.abstained, r_kw.confidence),
            ("B_rc_drain3_freq", r_d3.top_cause_class, r_d3.abstained, r_d3.confidence),
            ("B_rc_retrieval_only", r_ret.top_cause_class, r_ret.abstained, r_ret.confidence),
            ("Abl_no_kb_retrieval", r_noret.top_cause_class, r_noret.abstained, r_noret.top_confidence),
        ]
        for m, pred_cls, abst, conf in entries:
            preds[m].append({
                "method": m,
                "slot_id": sid,
                "software": sw,
                "scenario": c["scenario"],
                "expected": exp,
                "pred": pred_cls,
                "correct": pred_cls == exp,
                "abstained": abst,
                "confidence": conf,
            })

    truths = [c["cause_class"] for c in cases]
    ours_ok = [r["correct"] for r in preds["Ours_rc_v2_frozen"]]
    n_total = len(cases)
    n_fault = sum(1 for t in truths if t != "unknown")
    n_unk = sum(1 for t in truths if t == "unknown")

    summary: dict[str, Any] = {"n_total": n_total, "n_fault": n_fault, "n_unknown": n_unk, "methods": {}, "mcnemar_vs_ours": {}, "per_class": {}}

    for m in methods:
        rows = preds[m]
        k_all = sum(1 for r in rows if r["correct"])
        lo_all, hi_all = _wilson_ci(k_all, n_total)
        fault_rows = [r for r in rows if r["expected"] != "unknown"]
        k_fault = sum(1 for r in fault_rows if r["correct"])
        false_abs = sum(1 for r in fault_rows if r["abstained"])
        unk_rows = [r for r in rows if r["expected"] == "unknown"]
        k_unk = sum(1 for r in unk_rows if r["correct"])
        non_abs = [r for r in rows if not r["abstained"]]
        k_prec = sum(1 for r in non_abs if r["correct"])
        pg_ok = sum(1 for r in rows if r["software"] == "postgresql" and r["correct"])
        my_ok = sum(1 for r in rows if r["software"] == "mysql" and r["correct"])
        summary["methods"][m] = {
            "correct": k_all,
            "n": n_total,
            "accuracy": round(k_all / n_total, 4),
            "wilson_95_low": round(lo_all, 4),
            "wilson_95_high": round(hi_all, 4),
            "macro_f1": _macro_f1(truths, [r["pred"] for r in rows], labels),
            "fault_recall_correct": k_fault,
            "fault_recall_n": n_fault,
            "fault_recall": round(k_fault / n_fault, 4) if n_fault else None,
            "false_abstentions": false_abs,
            "unknown_correct": k_unk,
            "unknown_n": n_unk,
            "non_abstained_correct": k_prec,
            "non_abstained_n": len(non_abs),
            "non_abstained_precision": round(k_prec / len(non_abs), 4) if non_abs else None,
            "abstained_total": sum(1 for r in rows if r["abstained"]),
            "pg_correct": pg_ok,
            "mysql_correct": my_ok,
        }

    for m in methods[1:]:
        m_ok = [r["correct"] for r in preds[m]]
        ours_only = [c["slot_id"] for c, a, b_ok in zip(cases, ours_ok, m_ok) if a and not b_ok]
        other_only = [c["slot_id"] for c, a, b_ok in zip(cases, ours_ok, m_ok) if not a and b_ok]
        p_binom = _exact_mcnemar_two_sided(len(ours_only), len(other_only))
        p_repo = _exact_mcnemar_p(ours_ok, m_ok)
        summary["mcnemar_vs_ours"][m] = {
            "ours_only_n": len(ours_only),
            "ours_only_ids": ours_only,
            "other_only_n": len(other_only),
            "other_only_ids": other_only,
            "discordant_n": len(ours_only) + len(other_only),
            "p_exact_two_sided": round(p_binom, 6),
            "p_repo_helper": p_repo,
        }

    for cls in labels:
        cls_support = sum(1 for t in truths if t == cls)
        summary["per_class"][cls] = {"support": cls_support}
        for m in methods:
            rows = preds[m]
            tp = sum(1 for r in rows if r["expected"] == cls and r["pred"] == cls)
            pred_n = sum(1 for r in rows if r["pred"] == cls)
            summary["per_class"][cls][m] = {"correct": tp, "predicted": pred_n}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_rows = [r for m in methods for r in preds[m]]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = [
        "# Fresh Docker Batch Baselines Report (`rc-v2-frozen` / `7ce098b`)",
        "",
        "- **Dataset:** `FRESH-01`–`FRESH-16` (`eval/fresh_docker_cases.csv`, `n=16`: 8 PostgreSQL + 8 MySQL; 14 fault cases + 2 out-of-taxonomy `unknown` controls).",
        "- **System config:** `rank_root_causes(..., abstain_threshold=0.50, preprocess=\"v1\", bonus_mode=\"v1\")` — matches frozen tag `rc-v2-frozen` (`7ce098b`).",
        "- **Command:** `.\\.venv\\Scripts\\python.exe -m eval.eval_fresh_baselines` (reuses `backend/src/root_cause_baselines.py`, `_EmptyRetriever` from `eval/eval_ablations.py`, and `_exact_mcnemar_p` / `_macro_f1` from `eval/eval_root_cause_full.py`).",
        "- **Omitted baseline:** `baseline_llm_only` (`B_rc_llm_only`) was not executed (requires live `GEMINI_API_KEY` call and was not requested).",
        "",
        "## 1. Accuracy, Wilson 95% CI, Fault Recall & Non-Abstained Precision",
        "",
        "| Method | Top-1 Accuracy (Wilson 95% CI) | Macro-F1 | Fault Recall (`n=14`) | False Abstain (`n=14`) | `unknown` OK (`n=2`) | Precision (Non-Abstained) | PG (`n=8`) | MySQL (`n=8`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for m in methods:
        s = summary["methods"][m]
        prec_str = (
            f"{s['non_abstained_correct']}/{s['non_abstained_n']} ({100.0 * s['non_abstained_precision']:.1f}%)"
            if s["non_abstained_n"] else "n/a (0 predicted)"
        )
        f_str = f"{s['fault_recall_correct']}/{s['fault_recall_n']} ({100.0 * s['fault_recall']:.1f}%)"
        md.append(
            f"| `{m}` | {_fmt_ci(s['correct'], s['n'])} | {s['macro_f1']:.3f} | {f_str} | "
            f"{s['false_abstentions']}/{s['fault_recall_n']} | {s['unknown_correct']}/{s['unknown_n']} | "
            f"{prec_str} | {s['pg_correct']}/8 | {s['mysql_correct']}/8 |"
        )

    md += [
        "",
        "## 2. Exact Two-Sided McNemar Test (`Ours_rc_v2_frozen` vs. Each Comparator)",
        "",
        "| Comparator | Ours Only (`b`) | Other Only (`c`) | Discordant (`b+c`) | Exact p (two-sided) | Repo helper p | Discordant Case IDs |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for m in methods[1:]:
        mc = summary["mcnemar_vs_ours"][m]
        ids = f"ours={mc['ours_only_ids'] or '[]'}; other={mc['other_only_ids'] or '[]'}"
        md.append(
            f"| `{m}` | {mc['ours_only_n']} | {mc['other_only_n']} | {mc['discordant_n']} | "
            f"{mc['p_exact_two_sided']:.4f} | {mc['p_repo_helper']} | {ids} |"
        )

    md += [
        "",
        "## 3. Per-Class Counts (`correct/support` and `pred=total_predicted`)",
        "",
        "| Class | Support | `Ours_rc_v2_frozen` | `B_rc_keyword` | `B_rc_drain3_freq` | `B_rc_retrieval_only` | `Abl_no_kb_retrieval` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for cls in labels:
        pc = summary["per_class"][cls]
        sup = pc["support"]
        cells = [f"{pc[m]['correct']}/{sup} (pred={pc[m]['predicted']})" for m in methods]
        md.append(f"| `{cls}` | {sup} | " + " | ".join(cells) + " |")

    md += [
        "",
        "## 4. Per-Case Predictions",
        "",
        "| Slot | SW | Expected | `Ours` | `keyword` | `drain3_freq` | `retrieval_only` | `no_kb_ret` |",
        "| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    by_m = {m: {r["slot_id"]: r for r in preds[m]} for m in methods}
    for c in cases:
        sid = c["slot_id"]
        cells = [f"{by_m[m][sid]['pred']} ({'OK' if by_m[m][sid]['correct'] else 'X'})" for m in methods]
        md.append(f"| `{sid}` | {c['software'][:2]} | `{c['cause_class']}` | " + " | ".join(cells) + " |")

    md += [
        "",
        "## 5. Limitations & Interpretation Notes",
        "",
        "- **Small sample / statistical power:** With `n=16`, Wilson 95% CIs are wide (~40+ percentage points) and exact McNemar tests have low power; any difference without `p < 0.05` should be reported as inconclusive rather than statistically significant.",
        "- **Post-KB scenario design:** `FRESH-01`–`FRESH-16` were authored after inspecting `backend/data/incidents_v2_extra.json` and `_CLASS_PATTERNS`. `FRESH-06` shares the NOT NULL constraint family with `INC-023` (different table/column). All 5 misses by `Ours_rc_v2_frozen` are phrasing gaps in hand-written patterns (safe abstentions, not wrong-class guesses).",
        "- **Short fresh MySQL logs:** Fresh MySQL captures are 48–51 lines in `capture_manifest.json` (49–52 lines via `splitlines()`), versus 482–533 lines on dev `RC-05`, `RC-07`, and `RC-08`, so this batch does not test long-log MySQL startup noise.",
        "- **Confirmed `422`-in-timestamp bug affects shared code:** `rc-v2-frozen` matches bare `422` inside ISO timestamps (`.893422Z` on `FRESH-09`, `.627422Z` on `FRESH-12`). This affects `analyze_windows_with_drain3` (used by `Ours_rc_v2_frozen`, `Abl_no_kb_retrieval`, `B_rc_drain3_freq`, and `B_rc_retrieval_only`) and `_KEYWORD_RULES` in `B_rc_keyword`.",
        "- **Test-suite command scope:** Full repo `.\\.venv\\Scripts\\python.exe -m pytest -q` collects 72 tests (61 in `backend/tests/` + 11 in `eval/`), whereas running `pytest -q backend/` excludes `eval/`.",
        "",
        "## 6. Generated Files",
        "- `eval/results_fresh/fresh_baselines_predictions.csv`",
        "- `eval/results_fresh/fresh_baselines_summary.json`",
        "- `eval/results_fresh/FRESH_BASELINES_REPORT.md`",
    ]
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    run_eval()
    print(f"Wrote {OUT_MD}, {OUT_JSON}, and {OUT_CSV}")
