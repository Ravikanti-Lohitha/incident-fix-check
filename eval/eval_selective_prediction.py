from __future__ import annotations

import csv, json, math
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

OUT_DIR = Path("eval/results_selective")
OUT_CSV = OUT_DIR / "selective_prediction_cases.csv"
OUT_JSON = OUT_DIR / "selective_prediction_summary.json"
OUT_MD = OUT_DIR / "SELECTIVE_PREDICTION_REPORT.md"
METHODS = ["ours", "keyword", "drain3_freq", "retrieval_only", "no_retrieval"]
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


def _load_sets() -> list[tuple[str, str, list[dict[str, str]]]]:
    rs = list(csv.DictReader(Path("eval/real_software_cases.csv").open(encoding="utf-8")))
    dev = sorted([r for r in rs if r["split"] == "dev"], key=lambda r: r["slot_id"])
    test = sorted([r for r in rs if r["split"] == "test"], key=lambda r: r["slot_id"])
    fresh = sorted(list(csv.DictReader(Path("eval/fresh_docker_cases.csv").open(encoding="utf-8"))), key=lambda r: r["slot_id"])
    for r in fresh:
        r["log_file"] = str(Path("eval/fresh_docker_logs") / f"{r['slot_id']}.log")
    return [
        ("dev", "dev (RC-01..RC-12; tuned on dev, optimistic)", dev),
        ("test", "test (RC-13..RC-30; sealed)", test),
        ("fresh", "fresh (FRESH-01..FRESH-16; post-KB Docker batch)", fresh),
    ]


def _method_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    faults = [r for r in rows if r["expected"] != "unknown"]
    unks = [r for r in rows if r["expected"] == "unknown"]
    ans = [r for r in rows if r["pred"] != "unknown"]
    ans_ok = sum(1 for r in ans if r["pred"] == r["expected"])
    wrong_ids = [r["slot_id"] for r in ans if r["pred"] != r["expected"]]
    fault_ok = sum(1 for r in faults if r["pred"] == r["expected"])
    unk_ok = sum(1 for r in unks if r["pred"] == "unknown")
    ci = _wilson(ans_ok, len(ans))
    return {
        "n_total": n, "n_fault": len(faults), "n_unknown": len(unks),
        "answered": len(ans), "coverage": round(len(ans) / n, 4) if n else None,
        "answered_correct": ans_ok,
        "precision_when_answering": round(ans_ok / len(ans), 4) if ans else None,
        "precision_wilson_95": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
        "fault_correct": fault_ok,
        "fault_recall": round(fault_ok / len(faults), 4) if faults else None,
        "unknown_correct": unk_ok,
        "wrong_answers": len(wrong_ids), "wrong_ids": wrong_ids,
    }


def _conf_bucket(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    ok = sum(1 for r in rows if r["pred"] == r["expected"])
    ans = [r for r in rows if r["pred"] != "unknown"]
    ans_ok = sum(1 for r in ans if r["pred"] == r["expected"])
    true_unk = sum(1 for r in rows if r["expected"] == "unknown" and r["pred"] == "unknown")
    false_abs = sum(1 for r in rows if r["expected"] != "unknown" and r["pred"] == "unknown")
    ci = _wilson(ok, n)
    return {
        "n": n, "overall_correct": ok,
        "overall_accuracy": round(ok / n, 4) if n else None,
        "overall_wilson_95": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
        "answered": len(ans), "answered_correct": ans_ok,
        "wrong_answers": len(ans) - ans_ok,
        "true_unknown": true_unk, "false_abstain": false_abs,
    }

def _build_report(sets: list[tuple[str, str, list[dict[str, str]]]], summary: dict[str, Any]) -> str:
    md = [
        "# Selective Prediction Report (`rc-v2-frozen` / `7ce098b`)",
        "",
        "- **Mode:** Read-only re-run of frozen code (`preprocess=\"v1\"`, `bonus_mode=\"v1\"`, `abstain_threshold=0.50`).",
        "- **Reporting rule:** `dev`, `test`, and `fresh` are reported strictly separately (not pooled).",
        "- **Optimism note:** `dev` (`RC-01`..`RC-12`) numbers are optimistic because tuning was done on `dev`.",
        "- **Definitions:** Coverage = share of cases where predicted class != `\"unknown\"`. Precision when answering = `correct / answered` with Wilson 95% CI.",
        "",
    ]
    for key, _, _ in sets:
        sd = summary["sets"][key]
        m0 = sd["methods"]["ours"]
        md += [
            f"## {sd['label']} (`n={m0['n_total']}`: {m0['n_fault']} faults, {m0['n_unknown']} unknown)",
            "",
            "| Method | Coverage (Answered/Total) | Precision When Answering (Wilson 95% CI) | Fault Recall | Out-of-Taxonomy (`unknown` OK) | Wrong Answers |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
        for m in METHODS:
            ms = sd["methods"][m]
            w_str = f"{ms['wrong_answers']}" + (f" ({', '.join(ms['wrong_ids'])})" if ms["wrong_ids"] else "")
            md.append(
                f"| `{m}` | {_fmt_ratio(ms['answered'], ms['n_total'])} | "
                f"{_fmt_pct_ci(ms['answered_correct'], ms['answered'])} | "
                f"{_fmt_ratio(ms['fault_correct'], ms['n_fault'])} | "
                f"{_fmt_ratio(ms['unknown_correct'], ms['n_unknown'])} | {w_str} |"
            )
        md.append("")

    md += [
        "## `ours` Accuracy Split by Confidence (`>= 0.65` vs `< 0.65`)",
        "",
        "> Note: `dev` is optimistic because the system was tuned on `dev`. Overall accuracy counts true `unknown` abstentions as correct; answered precision and wrong counts are shown alongside.",
        "",
        "| Set | Bucket | Cases (`n`) | Overall Accuracy (Wilson 95% CI) | Answered Correct / Answered | Wrong | True `unknown` / False Abstain |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for key, _, _ in sets:
        cs = summary["sets"][key]["ours_confidence_split"]
        for bkey, blab in [("ge_0_65", "`>= 0.65`"), ("lt_0_65", "`< 0.65`")]:
            b = cs[bkey]
            md.append(
                f"| `{key}` | {blab} | {b['n']} | {_fmt_pct_ci(b['overall_correct'], b['n'])} | "
                f"{_fmt_ratio(b['answered_correct'], b['answered'])} | {b['wrong_answers']} | "
                f"{b['true_unknown']} / {b['false_abstain']} |"
            )

    sd_m = summary["sets"]["dev"]["methods"]
    st_m = summary["sets"]["test"]["methods"]
    sf_m = summary["sets"]["fresh"]["methods"]
    cd = summary["sets"]["dev"]["ours_confidence_split"]
    ct = summary["sets"]["test"]["ours_confidence_split"]
    cf = summary["sets"]["fresh"]["ours_confidence_split"]

    md += [
        "",
        "## What the Numbers Show",
        "",
        f"1. `ours` answers {sd_m['ours']['answered']}/{sd_m['ours']['n_total']} cases on `dev` (optimistic, tuned here), {st_m['ours']['answered']}/{st_m['ours']['n_total']} on sealed `test`, and {sf_m['ours']['answered']}/{sf_m['ours']['n_total']} on `fresh`, achieving answered precision of {sd_m['ours']['answered_correct']}/{sd_m['ours']['answered']}, {st_m['ours']['answered_correct']}/{st_m['ours']['answered']}, and {sf_m['ours']['answered_correct']}/{sf_m['ours']['answered']} with {sd_m['ours']['wrong_answers']}, {st_m['ours']['wrong_answers']}, and {sf_m['ours']['wrong_answers']} wrong answer(s).",
        f"2. That selectivity lowers fault recall on real faults: `ours` gets {sd_m['ours']['fault_correct']}/{sd_m['ours']['n_fault']} on `dev`, {st_m['ours']['fault_correct']}/{st_m['ours']['n_fault']} on `test`, and {sf_m['ours']['fault_correct']}/{sf_m['ours']['n_fault']} on `fresh`, while keeping {sd_m['ours']['unknown_correct']}/{sd_m['ours']['n_unknown']}, {st_m['ours']['unknown_correct']}/{st_m['ours']['n_unknown']}, and {sf_m['ours']['unknown_correct']}/{sf_m['ours']['n_unknown']} out-of-taxonomy cases as `unknown`.",
        f"3. `retrieval_only` answers every case on all three sets ({sd_m['retrieval_only']['answered']}/{sd_m['retrieval_only']['n_total']}, {st_m['retrieval_only']['answered']}/{st_m['retrieval_only']['n_total']}, {sf_m['retrieval_only']['answered']}/{sf_m['retrieval_only']['n_total']}) and reaches fault recall of {sd_m['retrieval_only']['fault_correct']}/{sd_m['retrieval_only']['n_fault']}, {st_m['retrieval_only']['fault_correct']}/{st_m['retrieval_only']['n_fault']}, and {sf_m['retrieval_only']['fault_correct']}/{sf_m['retrieval_only']['n_fault']}, at the cost of {sd_m['retrieval_only']['wrong_answers']}, {st_m['retrieval_only']['wrong_answers']}, and {sf_m['retrieval_only']['wrong_answers']} wrong answers and {sd_m['retrieval_only']['unknown_correct']}/{sd_m['retrieval_only']['n_unknown']}, {st_m['retrieval_only']['unknown_correct']}/{st_m['retrieval_only']['n_unknown']}, and {sf_m['retrieval_only']['unknown_correct']}/{sf_m['retrieval_only']['n_unknown']} `unknown` controls caught.",
        f"4. Compared with the other abstaining methods (`dev`/`test`/`fresh`), `ours` makes {sd_m['ours']['wrong_answers']}/{st_m['ours']['wrong_answers']}/{sf_m['ours']['wrong_answers']} wrong answers versus {sd_m['keyword']['wrong_answers']}/{st_m['keyword']['wrong_answers']}/{sf_m['keyword']['wrong_answers']} for `keyword`, {sd_m['drain3_freq']['wrong_answers']}/{st_m['drain3_freq']['wrong_answers']}/{sf_m['drain3_freq']['wrong_answers']} for `drain3_freq`, and {sd_m['no_retrieval']['wrong_answers']}/{st_m['no_retrieval']['wrong_answers']}/{sf_m['no_retrieval']['wrong_answers']} for `no_retrieval`, with fault recalls of {sd_m['keyword']['fault_correct']}/{st_m['keyword']['fault_correct']}/{sf_m['keyword']['fault_correct']}, {sd_m['drain3_freq']['fault_correct']}/{st_m['drain3_freq']['fault_correct']}/{sf_m['drain3_freq']['fault_correct']}, and {sd_m['no_retrieval']['fault_correct']}/{st_m['no_retrieval']['fault_correct']}/{sf_m['no_retrieval']['fault_correct']}.",
        f"5. Splitting `ours` by confidence shows overall accuracy at `>= 0.65` of {cd['ge_0_65']['overall_correct']}/{cd['ge_0_65']['n']} ({cd['ge_0_65']['wrong_answers']} wrong) on `dev`, {ct['ge_0_65']['overall_correct']}/{ct['ge_0_65']['n']} ({ct['ge_0_65']['wrong_answers']} wrong) on `test`, and {cf['ge_0_65']['overall_correct']}/{cf['ge_0_65']['n']} ({cf['ge_0_65']['wrong_answers']} wrong) on `fresh`, versus {cd['lt_0_65']['overall_correct']}/{cd['lt_0_65']['n']}, {ct['lt_0_65']['overall_correct']}/{ct['lt_0_65']['n']}, and {cf['lt_0_65']['overall_correct']}/{cf['lt_0_65']['n']} below `0.65`, with wide Wilson intervals due to small set sizes.",
        "",
        "## Generated Files",
        "- `eval/results_selective/selective_prediction_cases.csv`",
        "- `eval/results_selective/selective_prediction_summary.json`",
        "- `eval/results_selective/SELECTIVE_PREDICTION_REPORT.md`",
    ]
    return "\n".join(md) + "\n"


def run_eval() -> None:
    seed_incidents()
    ret, empty_ret = HybridRetriever(), _EmptyRetriever()
    sets = _load_sets()
    all_rows: list[dict[str, Any]] = []
    summary: dict[str, Any] = {"system": "rc-v2-frozen (7ce098b), preprocess=v1, bonus_mode=v1, abstain_threshold=0.50", "sets": {}}

    for key, label, cases in sets:
        print(f"Running {key}: n={len(cases)} ({cases[0]['slot_id']}..{cases[-1]['slot_id']})")
        by_m: dict[str, list[dict[str, Any]]] = {m: [] for m in METHODS}
        for c in cases:
            raw = Path(c["log_file"]).read_text(encoding="utf-8", errors="replace")
            ro = rank_root_causes(raw, retriever=ret, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1")
            rk = baseline_keyword_rules(raw)
            rd = baseline_drain3_frequency(raw)
            rr = baseline_retrieval_only(raw, retriever=ret)
            rn = rank_root_causes(raw, retriever=empty_ret, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1")
            for m, pred, abst, conf in [
                ("ours", ro.top_cause_class, ro.abstained, float(ro.top_confidence)),
                ("keyword", rk.top_cause_class, rk.abstained, float(rk.confidence)),
                ("drain3_freq", rd.top_cause_class, rd.abstained, float(rd.confidence)),
                ("retrieval_only", rr.top_cause_class, rr.abstained, float(rr.confidence)),
                ("no_retrieval", rn.top_cause_class, rn.abstained, float(rn.top_confidence)),
            ]:
                row = {
                    "dataset": key, "slot_id": c["slot_id"], "expected": c["cause_class"],
                    "method": m, "pred": pred, "answered": pred != "unknown",
                    "correct": pred == c["cause_class"], "abstained": bool(abst), "confidence": conf,
                }
                by_m[m].append(row)
                all_rows.append(row)
        ours_rows = by_m["ours"]
        summary["sets"][key] = {
            "label": label,
            "methods": {m: _method_stats(by_m[m]) for m in METHODS},
            "ours_confidence_split": {
                "ge_0_65": _conf_bucket([r for r in ours_rows if r["confidence"] >= 0.65]),
                "lt_0_65": _conf_bucket([r for r in ours_rows if r["confidence"] < 0.65]),
            },
        }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    OUT_MD.write_text(_build_report(sets, summary), encoding="utf-8")


if __name__ == "__main__":
    run_eval()
    print(f"Wrote {OUT_MD}, {OUT_JSON}, and {OUT_CSV}")
