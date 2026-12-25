from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever
from backend.src.root_cause import rank_root_causes

OUT_DIR = Path("eval/results_rc_v3")
OUT_CSV = OUT_DIR / "rc_v3_bugfix_cases.csv"
OUT_MD = OUT_DIR / "BUGFIX_REPORT.md"


def _load_allowed_sets() -> list[tuple[str, str, list[dict[str, str]]]]:
    rs = list(csv.DictReader(Path("eval/real_software_cases.csv").open(encoding="utf-8")))
    dev = sorted([r for r in rs if r["split"] == "dev"], key=lambda r: r["slot_id"])
    assert all(r["split"] == "dev" for r in dev)
    assert not any(r["slot_id"] >= "RC-13" for r in dev), "Sealed test set RC-13..RC-30 must not be evaluated!"

    fresh = sorted(list(csv.DictReader(Path("eval/fresh_docker_cases.csv").open(encoding="utf-8"))), key=lambda r: r["slot_id"])
    for r in fresh:
        r["log_file"] = str(Path("eval/fresh_docker_logs") / f"{r['slot_id']}.log")
    return [
        ("dev", "dev (`RC-01`..`RC-12`, tuned dev split)", dev),
        ("fresh", "fresh (`FRESH-01`..`FRESH-16`, Docker batch)", fresh),
    ]


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    ok = sum(1 for r in rows if r["correct"])
    faults = [r for r in rows if r["expected"] != "unknown"]
    f_ok = sum(1 for r in faults if r["correct"])
    unks = [r for r in rows if r["expected"] == "unknown"]
    u_ok = sum(1 for r in unks if r["correct"])
    ans = [r for r in rows if not r["abstained"]]
    wrong = sum(1 for r in ans if not r["correct"])
    return {
        "n": n, "ok": ok, "fault_ok": f_ok, "n_fault": len(faults),
        "unk_ok": u_ok, "n_unk": len(unks), "answered": len(ans), "wrong": wrong,
    }


def run() -> None:
    seed_incidents()
    ret = HybridRetriever()
    sets = _load_allowed_sets()
    all_rows: list[dict[str, Any]] = []
    md: list[str] = [
        "# `rc-v3` Parsing Bugfix Report (`header_strip=\"v1\"` vs `\"v2\"`)",
        "",
        "- **Branch:** `rc-v3` (tag `rc-v2-frozen` remains pinned at `7ce098b`).",
        "- **Scope:** Genuine parsing bug fixes only (`_strip_log_header` in `_is_fault_line` + Signal 3, and HTTP-status boundaries for `422`/`500`/`503` in `_CLASS_PATTERNS`, `_ERROR_MARKER_RE`, and `infer_cause_class`). Zero new phrasing patterns were added.",
        "- **Config:** `preprocess=\"v1\"`, `bonus_mode=\"v1\"`, `abstain_threshold=0.50`.",
        "- **Sealed test set policy:** `RC-13`..`RC-30` was **not** evaluated here because the sealed test set has already been seen once.",
        "",
    ]

    for key, label, cases in sets:
        by_mode: dict[str, list[dict[str, Any]]] = {"v1": [], "v2": []}
        for hs in ("v1", "v2"):
            for c in cases:
                raw = Path(c["log_file"]).read_text(encoding="utf-8", errors="replace")
                r = rank_root_causes(raw, retriever=ret, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1", header_strip=hs)
                cands = "; ".join(f"{cand.cause_class}:{cand.confidence}" for cand in r.ranked_candidates)
                row = {
                    "dataset": key, "header_strip": hs, "slot_id": c["slot_id"],
                    "expected": c["cause_class"], "pred": r.top_cause_class,
                    "correct": r.top_cause_class == c["cause_class"],
                    "abstained": r.abstained, "conf": r.top_confidence,
                    "h_lines": r.healthy_window_lines, "e_lines": r.error_window_lines,
                    "candidates": cands,
                }
                by_mode[hs].append(row)
                all_rows.append(row)

        m1, m2 = _metrics(by_mode["v1"]), _metrics(by_mode["v2"])
        md += [
            f"## {label}",
            "",
            "| Mode | Top-1 Accuracy | Fault Recall | `unknown` OK | Answered | Wrong Answers |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
            f"| `header_strip=\"v1\"` (old) | {m1['ok']}/{m1['n']} ({100*m1['ok']/m1['n']:.1f}%) | {m1['fault_ok']}/{m1['n_fault']} | {m1['unk_ok']}/{m1['n_unk']} | {m1['answered']}/{m1['n']} | {m1['wrong']} |",
            f"| `header_strip=\"v2\"` (new default) | {m2['ok']}/{m2['n']} ({100*m2['ok']/m2['n']:.1f}%) | {m2['fault_ok']}/{m2['n_fault']} | {m2['unk_ok']}/{m2['n_unk']} | {m2['answered']}/{m2['n']} | {m2['wrong']} |",
            "",
            "### Per-Case Changes (`v1` -> `v2`)",
            "",
        ]
        changed = []
        for r1, r2 in zip(by_mode["v1"], by_mode["v2"]):
            if (r1["pred"], r1["conf"], r1["h_lines"], r1["e_lines"], r1["candidates"]) != (
                r2["pred"], r2["conf"], r2["h_lines"], r2["e_lines"], r2["candidates"]
            ):
                changed.append((r1, r2))
        if not changed:
            md.append("No per-case changes in prediction, confidence, window split, or candidate list.")
        else:
            md += [
                "| Slot | Expected | `v1` pred (conf, h/e) | `v2` pred (conf, h/e) | Outcome Delta | Candidate List Change |",
                "| :--- | :--- | :--- | :--- | :---: | :--- |",
            ]
            for r1, r2 in changed:
                if r1["correct"] == r2["correct"]:
                    delta = "same"
                elif r2["correct"]:
                    delta = "GAIN"
                else:
                    delta = "REGRESSION"
                md.append(
                    f"| `{r1['slot_id']}` | `{r1['expected']}` | `{r1['pred']}` ({r1['conf']}, {r1['h_lines']}/{r1['e_lines']}) "
                    f"| `{r2['pred']}` ({r2['conf']}, {r2['h_lines']}/{r2['e_lines']}) | {delta} "
                    f"| `{r1['candidates']}` -> `{r2['candidates']}` |"
                )
        md.append("")

    md += [
        "## Read-Only Diagnostic: Why `drain3_freq` Predicted `missing_field` on `FRESH-07`",
        "",
        "- `FRESH-07` (`expected=permission_or_auth`) logs `ERROR:  permission denied for schema public`.",
        "- `baseline_drain3_frequency` mines two templates containing `permission denied for schema public` and calls `infer_cause_class(tmpl)`.",
        "- In `backend/src/root_cause.py`, `infer_cause_class` checks `\"schema\" in lower` (returning `missing_field`) **before** checking `\"permission denied\"` (returning `permission_or_auth`).",
        "- Because the PostgreSQL error contains the word `schema`, both templates map to `missing_field`, giving `B_rc_drain3_freq` prediction `missing_field` (`confidence=0.63`). The baseline and that rule were intentionally left untouched in this bug-fix commit.",
        "",
        "## Generated Files",
        "- `eval/results_rc_v3/rc_v3_bugfix_cases.csv`",
        "- `eval/results_rc_v3/BUGFIX_REPORT.md`",
    ]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")


if __name__ == "__main__":
    run()
    print(f"Wrote {OUT_MD} and {OUT_CSV}")
