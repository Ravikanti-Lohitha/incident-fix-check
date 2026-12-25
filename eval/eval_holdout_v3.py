from __future__ import annotations

import csv, json, math, shutil, subprocess, sys, tempfile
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

CASES_CSV = Path("eval/fresh_holdout_v3_cases.csv")
LOG_DIR = Path("eval/fresh_holdout_v3_logs")
OUT_DIR = Path("eval/results_holdout_v3")
OUT_CSV = OUT_DIR / "holdout_v3_cases.csv"
OUT_JSON = OUT_DIR / "holdout_v3_summary.json"
OUT_MD = OUT_DIR / "HOLDOUT_V3_REPORT.md"
METHODS = ["rc_v3", "rc_v2_frozen", "keyword", "drain3_freq", "retrieval_only", "no_retrieval"]
Z95 = 1.959963984540054


def _wilson(k: int, n: int) -> tuple[float, float] | None:
    if n <= 0:
        return None
    p = k / n
    d = 1.0 + (Z95 * Z95) / n
    c = (p + (Z95 * Z95) / (2.0 * n)) / d
    h = (Z95 * math.sqrt((p * (1.0 - p) + (Z95 * Z95) / (4.0 * n)) / n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def _fmt_pct_ci(k: int, n: int) -> str:
    ci = _wilson(k, n)
    if ci is None:
        return "n/a (0/0)"
    return f"{k}/{n} ({100.0 * k / n:.1f}%, CI {100.0 * ci[0]:.1f}%-{100.0 * ci[1]:.1f}%)"


def _fmt_ratio(k: int, n: int) -> str:
    return "n/a (0/0)" if n <= 0 else f"{k}/{n} ({100.0 * k / n:.1f}%)"


def _exact_mcnemar(a_ok: list[bool], b_ok: list[bool]) -> dict[str, Any]:
    b = sum(1 for x, y in zip(a_ok, b_ok) if x and not y)
    c = sum(1 for x, y in zip(a_ok, b_ok) if (not x) and y)
    n = b + c
    if n == 0:
        p = 1.0
    else:
        k = min(b, c)
        p = min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n))
    return {"a_only": b, "b_only": c, "discordant": n, "p_exact_two_sided": round(p, 4)}


def _run_rc_v2_frozen(cases: list[dict[str, str]]) -> dict[str, dict[str, Any]]:
    repo_root = Path.cwd().resolve()
    tmp_dir = Path(tempfile.mkdtemp(prefix="rc_v2_frozen_wt_"))
    try:
        subprocess.run(
            ["git", "worktree", "add", "--detach", str(tmp_dir), "rc-v2-frozen"],
            check=True, capture_output=True, text=True,
        )
        payload = json.dumps([
            {"slot_id": c["slot_id"], "log_file": str((repo_root / LOG_DIR / f"{c['slot_id']}.log").resolve())}
            for c in cases
        ])
        helper = (
            "import json, sys\n"
            "from pathlib import Path\n"
            "from backend.src.database import seed_incidents\n"
            "from backend.src.retriever import HybridRetriever\n"
            "from backend.src.root_cause import rank_root_causes\n"
            "seed_incidents()\n"
            "ret = HybridRetriever()\n"
            "cases = json.loads(sys.argv[1])\n"
            "out = {}\n"
            "for c in cases:\n"
            "    raw = Path(c['log_file']).read_text(encoding='utf-8', errors='replace')\n"
            "    r = rank_root_causes(raw, retriever=ret, abstain_threshold=0.50, preprocess='v1', bonus_mode='v1')\n"
            "    out[c['slot_id']] = {'pred': r.top_cause_class, 'abstained': bool(r.abstained), 'conf': float(r.top_confidence)}\n"
            "print(json.dumps(out))\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", helper, payload],
            cwd=str(tmp_dir), check=True, capture_output=True, text=True,
        )
        return json.loads(proc.stdout.strip().splitlines()[-1])
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tmp_dir)], capture_output=True, text=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)

def _method_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    ok = sum(1 for r in rows if r["correct"])
    faults = [r for r in rows if r["expected"] != "unknown"]
    unks = [r for r in rows if r["expected"] == "unknown"]
    ans = [r for r in rows if r["pred"] != "unknown"]
    ans_ok = sum(1 for r in ans if r["correct"])
    wrong_ids = [r["slot_id"] for r in ans if not r["correct"]]
    acc_ci = _wilson(ok, n)
    prec_ci = _wilson(ans_ok, len(ans))
    return {
        "n_total": n, "correct": ok,
        "accuracy": round(ok / n, 4) if n else None,
        "accuracy_wilson_95": [round(acc_ci[0], 4), round(acc_ci[1], 4)] if acc_ci else None,
        "n_fault": len(faults), "fault_correct": sum(1 for r in faults if r["correct"]),
        "n_unknown": len(unks), "unknown_correct": sum(1 for r in unks if r["correct"]),
        "answered": len(ans), "answered_correct": ans_ok,
        "precision_when_answering": round(ans_ok / len(ans), 4) if ans else None,
        "precision_wilson_95": [round(prec_ci[0], 4), round(prec_ci[1], 4)] if prec_ci else None,
        "wrong_answers": len(wrong_ids), "wrong_ids": wrong_ids,
    }


def _conf_bucket(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    ok = sum(1 for r in rows if r["correct"])
    ans = [r for r in rows if r["pred"] != "unknown"]
    ans_ok = sum(1 for r in ans if r["correct"])
    ci = _wilson(ok, n)
    return {
        "n": n, "overall_correct": ok,
        "overall_wilson_95": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
        "answered": len(ans), "answered_correct": ans_ok,
        "wrong_answers": len(ans) - ans_ok,
        "true_unknown": sum(1 for r in rows if r["expected"] == "unknown" and r["pred"] == "unknown"),
        "false_abstain": sum(1 for r in rows if r["expected"] != "unknown" and r["pred"] == "unknown"),
    }


def run_eval() -> None:
    cases = sorted(list(csv.DictReader(CASES_CSV.open(encoding="utf-8"))), key=lambda r: r["slot_id"])
    assert len(cases) == 16, f"Expected 16 holdout cases, got {len(cases)}"

    print("Running rc-v2-frozen (7ce098b) via detached git worktree...")
    v2_map = _run_rc_v2_frozen(cases)

    print("Running rc-v3 + baselines on FRESH-17..FRESH-32...")
    seed_incidents()
    ret, empty_ret = HybridRetriever(), _EmptyRetriever()
    by_m: dict[str, list[dict[str, Any]]] = {m: [] for m in METHODS}
    all_rows: list[dict[str, Any]] = []

    for c in cases:
        sid, exp = c["slot_id"], c["cause_class"]
        raw = (LOG_DIR / f"{sid}.log").read_text(encoding="utf-8", errors="replace")
        r3 = rank_root_causes(raw, retriever=ret, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1", header_strip="v2")
        r2 = v2_map[sid]
        rk = baseline_keyword_rules(raw)
        rd = baseline_drain3_frequency(raw)
        rr = baseline_retrieval_only(raw, retriever=ret)
        rn = rank_root_causes(raw, retriever=empty_ret, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1", header_strip="v2")

        for m, pred, abst, conf in [
            ("rc_v3", r3.top_cause_class, r3.abstained, float(r3.top_confidence)),
            ("rc_v2_frozen", r2["pred"], r2["abstained"], float(r2["conf"])),
            ("keyword", rk.top_cause_class, rk.abstained, float(rk.confidence)),
            ("drain3_freq", rd.top_cause_class, rd.abstained, float(rd.confidence)),
            ("retrieval_only", rr.top_cause_class, rr.abstained, float(rr.confidence)),
            ("no_retrieval", rn.top_cause_class, rn.abstained, float(rn.top_confidence)),
        ]:
            row = {
                "slot_id": sid, "software": c["software"], "expected": exp,
                "method": m, "pred": pred, "correct": pred == exp,
                "abstained": bool(abst), "confidence": conf,
            }
            by_m[m].append(row)
            all_rows.append(row)

    stats = {m: _method_stats(by_m[m]) for m in METHODS}
    mcnemar = {
        f"rc_v3_vs_{m}": _exact_mcnemar([r["correct"] for r in by_m["rc_v3"]], [r["correct"] for r in by_m[m]])
        for m in METHODS if m != "rc_v3"
    }
    conf_split = {
        "ge_0_65": _conf_bucket([r for r in by_m["rc_v3"] if r["confidence"] >= 0.65]),
        "lt_0_65": _conf_bucket([r for r in by_m["rc_v3"] if r["confidence"] < 0.65]),
    }
    summary = {
        "holdout": "FRESH-17..FRESH-32 (pre-registered from official PostgreSQL & MySQL docs)",
        "methods": stats,
        "mcnemar_exact": mcnemar,
        "rc_v3_confidence_split": conf_split,
    }

    md = [
        "# Holdout v3 Evaluation Report (`FRESH-17`..`FRESH-32`)",
        "",
        "- **Holdout integrity:** Pre-registered from official PostgreSQL Appendix A & MySQL 8.0 Error Reference (`4771977`) before Docker log capture; `backend/src/` was not modified after pre-registration.",
        "- **Comparison:** `rc_v3` (current `rc-v3` HEAD) vs. exact `rc_v2_frozen` (`7ce098b` via detached git worktree) and `rc-v3` baselines (`abstain_threshold=0.50`, `preprocess=\"v1\"`, `bonus_mode=\"v1\"`).",
        "- **Dataset:** `n=16` (8 PostgreSQL + 8 MySQL: 14 real faults + 2 out-of-taxonomy `unknown` foreign-key controls).",
        "",
        "## Method Summary (`FRESH-17`..`FRESH-32`)",
        "",
        "| Method | Top-1 Accuracy (Wilson 95% CI) | Coverage | Precision When Answering (Wilson 95% CI) | Fault Recall | `unknown` OK | Wrong Answers |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for m in METHODS:
        s = stats[m]
        w_str = f"{s['wrong_answers']}" + (f" ({', '.join(s['wrong_ids'])})" if s["wrong_ids"] else "")
        md.append(
            f"| `{m}` | {_fmt_pct_ci(s['correct'], s['n_total'])} | {_fmt_ratio(s['answered'], s['n_total'])} | "
            f"{_fmt_pct_ci(s['answered_correct'], s['answered'])} | {_fmt_ratio(s['fault_correct'], s['n_fault'])} | "
            f"{_fmt_ratio(s['unknown_correct'], s['n_unknown'])} | {w_str} |"
        )

    md += [
        "",
        "## Exact Two-Sided McNemar Tests (`rc_v3` vs. Comparator)",
        "",
        "| Comparator | `rc_v3` Only Correct | Comparator Only Correct | Discordant (`b+c`) | Exact Two-Sided `p` |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for m in METHODS:
        if m == "rc_v3":
            continue
        mc = mcnemar[f"rc_v3_vs_{m}"]
        md.append(f"| `{m}` | {mc['a_only']} | {mc['b_only']} | {mc['discordant']} | {mc['p_exact_two_sided']:.4f} |")

    md += [
        "",
        "## `rc_v3` Accuracy Split by Confidence (`>= 0.65` vs `< 0.65`)",
        "",
        "| Bucket | Cases (`n`) | Overall Accuracy (Wilson 95% CI) | Answered Correct / Answered | Wrong | True `unknown` / False Abstain |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for bkey, blab in [("ge_0_65", "`>= 0.65`"), ("lt_0_65", "`< 0.65`")]:
        b = conf_split[bkey]
        md.append(
            f"| {blab} | {b['n']} | {_fmt_pct_ci(b['overall_correct'], b['n'])} | "
            f"{_fmt_ratio(b['answered_correct'], b['answered'])} | {b['wrong_answers']} | "
            f"{b['true_unknown']} / {b['false_abstain']} |"
        )

    md += [
        "",
        "## Per-Case Side-by-Side (`rc_v2_frozen` vs `rc_v3`)",
        "",
        "| Slot | SW | Expected | `rc_v2_frozen` (conf) | `rc_v3` (conf) | Delta |",
        "| :--- | :---: | :--- | :--- | :--- | :---: |",
    ]
    for r2, r3 in zip(by_m["rc_v2_frozen"], by_m["rc_v3"]):
        if r2["correct"] == r3["correct"]:
            delta = "same (OK)" if r3["correct"] else "same (MISS)"
        elif r3["correct"]:
            delta = "GAIN"
        else:
            delta = "REGRESSION"
        md.append(
            f"| `{r3['slot_id']}` | `{r3['software'][:2]}` | `{r3['expected']}` | `{r2['pred']}` ({r2['confidence']}) | `{r3['pred']}` ({r3['confidence']}) | {delta} |"
        )

    md += [
        "",
        "## Generated Files",
        "- `eval/results_holdout_v3/holdout_v3_cases.csv`",
        "- `eval/results_holdout_v3/holdout_v3_summary.json`",
        "- `eval/results_holdout_v3/HOLDOUT_V3_REPORT.md`",
    ]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")


if __name__ == "__main__":
    run_eval()
    print(f"Wrote {OUT_MD}, {OUT_JSON}, and {OUT_CSV}")
