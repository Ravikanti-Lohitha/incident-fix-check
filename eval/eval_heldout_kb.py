from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from backend.src.database import seed_incidents
from backend.src.pipeline import analyze_incident
from backend.src.root_cause import infer_cause_class
from backend.src.root_cause_baselines import baseline_drain3_frequency, baseline_keyword_rules
from backend.src.version_gate_v2 import evaluate_version_gate

CASES_CSV = Path("eval/real_software_cases.csv")
GT_CSV = Path("eval/real_software_ground_truth.csv")
OUT_CSV = Path("eval/results/heldout_kb_results.csv")
OUT_MD = Path("eval/results/HELDOUT_KB_REPORT.md")


def _rec_cause(rec: dict[str, Any]) -> str:
    explicit = str(rec.get("cause_class") or "").strip()
    if explicit:
        return explicit
    return infer_cause_class(f"{rec.get('root_cause', '')} {rec.get('symptom', '')}")


def _pct(num: int, den: int) -> str:
    return f"{(num / den * 100):.1f}% ({num}/{den})" if den else "n/a"


def _rate(num: int, den: int) -> float:
    return (num / den * 100.0) if den else 0.0


def run_heldout_kb_eval() -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    seed_incidents()
    cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    gt_map = {
        r["slot_id"]: (r["recovered"].strip().lower() == "true")
        for r in csv.DictReader(GT_CSV.open(encoding="utf-8"))
    }

    rows: list[dict[str, Any]] = []
    for mode in ("normal", "heldout_kb"):
        for c in cases:
            sid = c["slot_id"]
            split = c["split"]
            expected_cause = c["cause_class"]
            matched_id = c["matched_incident_id"].strip()
            has_matched = matched_id != "NONE" and bool(matched_id)
            fix_dep = c["fix_dependency"].strip()
            actionable = has_matched and bool(fix_dep)
            recovered = gt_map[sid]

            excluded = [matched_id] if (mode == "heldout_kb" and has_matched) else []
            raw_log = Path(c["log_file"]).read_text(encoding="utf-8", errors="replace")

            res = analyze_incident(
                raw_logs=raw_log,
                target_version=c["target_version"].strip() or None,
                top_k=3,
                mode="hybrid",
                software=c["software"].strip() or None,
                exclude_incident_ids=excluded,
            )
            rc = res["root_cause_analysis"]
            recs = res.get("recommendations") or []
            rec_ids = [r["incident_id"] for r in recs]
            rec_causes = [_rec_cause(r) for r in recs]

            exact_hit1 = (rec_ids[0] == matched_id) if (has_matched and rec_ids) else ("" if not has_matched else False)
            exact_hit3 = (matched_id in rec_ids[:3]) if has_matched else ""
            cause_known = expected_cause != "unknown"
            cause_hit1 = (rec_causes[0] == expected_cause) if (cause_known and rec_causes) else ("" if not cause_known else False)
            cause_hit3 = (expected_cause in rec_causes[:3]) if cause_known else ""

            # Direct CSV-fix gate accuracy (uses fix_dependency from CSV, independent of KB)
            if actionable:
                direct_gate = evaluate_version_gate(
                    software=c["software"],
                    from_version=c["source_version"],
                    to_version=c["target_version"],
                    dependencies=[fix_dep],
                )
                direct_verdict = direct_gate.verdict
                direct_correct: bool | str = (direct_verdict == "VALID") == recovered
                pipe_verdict = recs[0]["gate_verdict"] if recs else "NONE"
                pipe_matches_gt: bool | str = (pipe_verdict == "VALID") == recovered
            else:
                direct_verdict = ""
                direct_correct = ""
                pipe_verdict = recs[0]["gate_verdict"] if recs else ""
                pipe_matches_gt = ""

            # KB-independent baselines
            d3_pred = baseline_drain3_frequency(raw_log).top_cause_class
            kw_pred = baseline_keyword_rules(raw_log).top_cause_class

            rows.append(
                {
                    "mode": mode,
                    "split": split,
                    "slot_id": sid,
                    "software": c["software"],
                    "expected_cause": expected_cause,
                    "matched_incident_id": matched_id,
                    "excluded_incident_ids": ";".join(excluded),
                    "rc_pred": rc["top_cause_class"],
                    "rc_correct": rc["top_cause_class"] == expected_cause,
                    "rc_abstained": bool(rc["abstained"]),
                    "rc_confidence": rc["top_confidence"],
                    "drain3_pred": d3_pred,
                    "drain3_correct": d3_pred == expected_cause,
                    "keyword_pred": kw_pred,
                    "keyword_correct": kw_pred == expected_cause,
                    "top1_rec_id": rec_ids[0] if rec_ids else "",
                    "top3_rec_ids": ";".join(rec_ids[:3]),
                    "top1_rec_cause": rec_causes[0] if rec_causes else "",
                    "top3_rec_causes": ";".join(rec_causes[:3]),
                    "exact_hit_top1": exact_hit1,
                    "exact_hit_top3": exact_hit3,
                    "cause_hit_top1": cause_hit1,
                    "cause_hit_top3": cause_hit3,
                    "actionable_fix": actionable,
                    "ground_truth_recovered": recovered,
                    "direct_gate_verdict": direct_verdict,
                    "direct_gate_correct": direct_correct,
                    "pipeline_top1_verdict": pipe_verdict,
                    "pipeline_top1_matches_gt": pipe_matches_gt,
                }
            )

    summary: dict[tuple[str, str], dict[str, Any]] = {}
    for split in ("dev", "test"):
        for mode in ("normal", "heldout_kb"):
            sub = [r for r in rows if r["split"] == split and r["mode"] == mode]
            exact_sub = [r for r in sub if r["exact_hit_top1"] != ""]
            cause_sub = [r for r in sub if r["cause_hit_top1"] != ""]
            act_sub = [r for r in sub if r["actionable_fix"]]
            summary[(split, mode)] = {
                "n": len(sub),
                "rc_ok": sum(r["rc_correct"] for r in sub),
                "abstain_n": sum(r["rc_abstained"] for r in sub),
                "d3_ok": sum(r["drain3_correct"] for r in sub),
                "kw_ok": sum(r["keyword_correct"] for r in sub),
                "exact_n": len(exact_sub),
                "exact_t1": sum(bool(r["exact_hit_top1"]) for r in exact_sub),
                "exact_t3": sum(bool(r["exact_hit_top3"]) for r in exact_sub),
                "cause_n": len(cause_sub),
                "cause_t1": sum(bool(r["cause_hit_top1"]) for r in cause_sub),
                "cause_t3": sum(bool(r["cause_hit_top3"]) for r in cause_sub),
                "act_n": len(act_sub),
                "direct_gate_ok": sum(bool(r["direct_gate_correct"]) for r in act_sub),
                "pipe_gate_ok": sum(bool(r["pipeline_top1_matches_gt"]) for r in act_sub),
            }
    return rows, summary


def write_outputs(rows: list[dict[str, Any]], summary: dict[tuple[str, str], dict[str, Any]]) -> None:
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    def fmt_row(split: str, mode: str) -> str:
        s = summary[(split, mode)]
        return (
            f"| `{split}` (n={s['n']}) | `{mode}` | "
            f"{_pct(s['rc_ok'], s['n'])} | "
            f"{_pct(s['exact_t1'], s['exact_n'])} | "
            f"{_pct(s['exact_t3'], s['exact_n'])} | "
            f"{_pct(s['cause_t1'], s['cause_n'])} | "
            f"{_pct(s['cause_t3'], s['cause_n'])} | "
            f"{_pct(s['abstain_n'], s['n'])} | "
            f"{_pct(s['direct_gate_ok'], s['act_n'])} | "
            f"{_pct(s['pipe_gate_ok'], s['act_n'])} | "
            f"{_pct(s['d3_ok'], s['n'])} | "
            f"{_pct(s['kw_ok'], s['n'])} |"
        )

    dn, dh = summary[("dev", "normal")], summary[("dev", "heldout_kb")]
    tn, th = summary[("test", "normal")], summary[("test", "heldout_kb")]

    dev_rc_diff = _rate(dh["rc_ok"], dh["n"]) - _rate(dn["rc_ok"], dn["n"])
    test_rc_diff = _rate(th["rc_ok"], th["n"]) - _rate(tn["rc_ok"], tn["n"])
    dev_abs_diff = _rate(dh["abstain_n"], dh["n"]) - _rate(dn["abstain_n"], dn["n"])
    test_abs_diff = _rate(th["abstain_n"], th["n"]) - _rate(tn["abstain_n"], tn["n"])
    dev_ct1_diff = _rate(dh["cause_t1"], dh["cause_n"]) - _rate(dn["cause_t1"], dn["cause_n"])
    dev_ct3_diff = _rate(dh["cause_t3"], dh["cause_n"]) - _rate(dn["cause_t3"], dn["cause_n"])
    test_ct1_diff = _rate(th["cause_t1"], th["cause_n"]) - _rate(tn["cause_t1"], tn["cause_n"])
    test_ct3_diff = _rate(th["cause_t3"], th["cause_n"]) - _rate(tn["cause_t3"], tn["cause_n"])
    test_pg_diff = _rate(th["pipe_gate_ok"], th["act_n"]) - _rate(tn["pipe_gate_ok"], tn["act_n"])
    dev_pg_diff = _rate(dh["pipe_gate_ok"], dh["act_n"]) - _rate(dn["pipe_gate_ok"], dn["act_n"])

    # Exactly 5 plain sentences saying what dropped, by how much, and what that means
    s1 = (
        f"Removing each case's matched KB incident changed root-cause accuracy by "
        f"{dev_rc_diff:+.1f} pp on dev ({dn['rc_ok']}/{dn['n']} to {dh['rc_ok']}/{dh['n']}) "
        f"and {test_rc_diff:+.1f} pp on test ({tn['rc_ok']}/{tn['n']} to {th['rc_ok']}/{th['n']}), "
        f"while changing the abstain rate by {dev_abs_diff:+.1f} pp on dev "
        f"({dn['abstain_n']}/{dn['n']} to {dh['abstain_n']}/{dh['n']}) "
        f"and {test_abs_diff:+.1f} pp on test ({tn['abstain_n']}/{tn['n']} to {th['abstain_n']}/{th['n']})."
    )
    s2 = (
        f"Exact matched-incident retrieval hit fell to 0.0% in heldout_kb on both splits "
        f"(from {_pct(dn['exact_t1'], dn['exact_n'])} Top-1 / {_pct(dn['exact_t3'], dn['exact_n'])} Top-3 on dev "
        f"and {_pct(tn['exact_t1'], tn['exact_n'])} Top-1 / {_pct(tn['exact_t3'], tn['exact_n'])} Top-3 on test), "
        f"which is forced by construction because the target incident ID is excluded before ranking."
    )
    s3 = (
        f"Same-cause-class retrieval shifted by {dev_ct1_diff:+.1f} pp Top-1 and {dev_ct3_diff:+.1f} pp Top-3 on dev "
        f"({dn['cause_t1']}/{dn['cause_n']} to {dh['cause_t1']}/{dh['cause_n']} Top-1; "
        f"{dn['cause_t3']}/{dn['cause_n']} to {dh['cause_t3']}/{dh['cause_n']} Top-3), "
        f"and by {test_ct1_diff:+.1f} pp Top-1 and {test_ct3_diff:+.1f} pp Top-3 on test "
        f"({tn['cause_t1']}/{tn['cause_n']} to {th['cause_t1']}/{th['cause_n']} Top-1; "
        f"{tn['cause_t3']}/{tn['cause_n']} to {th['cause_t3']}/{th['cause_n']} Top-3), "
        f"showing how hard retrieval becomes once the exact scenario entry is gone."
    )
    s4 = (
        f"Direct CSV-fix gate accuracy stayed unchanged at {_pct(dn['direct_gate_ok'], dn['act_n'])} on dev "
        f"and {_pct(tn['direct_gate_ok'], tn['act_n'])} on test because it evaluates the case's declared option directly, "
        f"whereas comparing the pipeline's top-1 recommended fix verdict to the original Docker ground truth shifted by "
        f"{dev_pg_diff:+.1f} pp on dev ({dn['pipe_gate_ok']}/{dn['act_n']} to {dh['pipe_gate_ok']}/{dh['act_n']}) "
        f"and {test_pg_diff:+.1f} pp on test ({tn['pipe_gate_ok']}/{tn['act_n']} to {th['pipe_gate_ok']}/{th['act_n']}); "
        f"note that in heldout_kb the top-1 recommendation is a different incident whose own fix was not Docker-tested."
    )
    s5 = (
        f"The Drain3-freq baseline ({_pct(dn['d3_ok'], dn['n'])} dev, {_pct(tn['d3_ok'], tn['n'])} test) "
        f"and keyword baseline ({_pct(dn['kw_ok'], dn['n'])} dev, {_pct(tn['kw_ok'], tn['n'])} test) did not change "
        f"because neither uses the KB, which means any drop between normal and heldout_kb measures how much the pipeline "
        f"leaned on having a same-scenario incident stored in the KB (note: BM25/TF-IDF IDF stays fit on the full KB)."
    )

    lines = [
        "# Held-Out KB Evaluation (Leakage Check)",
        "",
        "Each `heldout_kb` case excludes only that case's `matched_incident_id` from the retriever candidate pool before ranking (for `NONE` / `unknown` cases, nothing is excluded). No weights, thresholds, or rules were changed.",
        "",
        "| Split | Mode | RC Acc | Exact-ID Hit@1 | Exact-ID Hit@3 | Same-Cause Hit@1 | Same-Cause Hit@3 | Abstain Rate | Gate Acc (CSV Fix) | Pipe Top-1 Verdict vs GT* | Drain3-Freq Acc | Keyword Acc |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        fmt_row("dev", "normal"),
        fmt_row("dev", "heldout_kb"),
        fmt_row("test", "normal"),
        fmt_row("test", "heldout_kb"),
        "",
        "*`Pipe Top-1 Verdict vs GT` checks `(recommendations[0]['gate_verdict'] == 'VALID') == recovered` against the original scenario's Docker ground truth. In `heldout_kb`, `recommendations[0]` is a different incident whose own fix was not run in Docker, so that column is not a direct test of the alternate fix.",
        "",
        "## Plain Summary",
        "",
        f"1. {s1}",
        f"2. {s2}",
        f"3. {s3}",
        f"4. {s4}",
        f"5. {s5}",
    ]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = run_heldout_kb_eval()
    write_outputs(rows, summary)
    print(OUT_MD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
