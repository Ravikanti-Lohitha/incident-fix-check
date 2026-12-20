from __future__ import annotations

import csv
from pathlib import Path
from typing import Any
from unittest.mock import patch

import backend.src.root_cause as rc
from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever

OUT_DIR = Path("eval/results_rc_v3")
OUT_CSV = OUT_DIR / "rc_v3_phrasing_cases.csv"
OUT_MD = OUT_DIR / "PHRASING_REPORT.md"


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
        ("fresh", "fresh (`FRESH-01`..`FRESH-16`, NOW DEV DATA — NOT HELD-OUT)", fresh),
    ]


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    ok = sum(1 for r in rows if r["correct"])
    faults = [r for r in rows if r["expected"] != "unknown"]
    unks = [r for r in rows if r["expected"] == "unknown"]
    ans = [r for r in rows if not r["abstained"]]
    return {
        "n": n, "ok": ok,
        "fault_ok": sum(1 for r in faults if r["correct"]), "n_fault": len(faults),
        "unk_ok": sum(1 for r in unks if r["correct"]), "n_unk": len(unks),
        "answered": len(ans), "wrong": sum(1 for r in ans if not r["correct"]),
    }


def _run_cases(cases: list[dict[str, str]], key: str, stage: str, ret: HybridRetriever) -> list[dict[str, Any]]:
    rows = []
    for c in cases:
        raw = Path(c["log_file"]).read_text(encoding="utf-8", errors="replace")
        r = rc.rank_root_causes(raw, retriever=ret, abstain_threshold=0.50, preprocess="v1", bonus_mode="v1", header_strip="v2")
        rows.append({
            "dataset": key, "stage": stage, "slot_id": c["slot_id"],
            "expected": c["cause_class"], "pred": r.top_cause_class,
            "correct": r.top_cause_class == c["cause_class"],
            "abstained": r.abstained, "conf": r.top_confidence,
        })
    return rows


def run() -> None:
    seed_incidents()
    ret = HybridRetriever()
    sets = _load_allowed_sets()
    all_rows: list[dict[str, Any]] = []
    md: list[str] = [
        "# `rc-v3` Phrasing Patterns Report (Tuned on `FRESH-01..16`)",
        "",
        "- **Branch:** `rc-v3` (tag `rc-v2-frozen` remains pinned at `7ce098b`).",
        "- **IMPORTANT — NOT HELD-OUT:** The 5 phrasing families added in this commit were selected after inspecting `FRESH-01..16`. Consequently, **`FRESH-01..16` are now DEV data and numbers below on `FRESH-01..16` are NOT held-out evaluation results.** Generalization must be measured on a pre-registered new holdout (`FRESH-17+`).",
        "- **Sealed test set policy:** `RC-13..RC-30` was **not** evaluated here because the sealed test set has already been seen once.",
        "- **Comparison:** `before` = Part 1 bug fixes only (`_BASE_CLASS_PATTERNS`); `after` = Part 2 (`_CLASS_PATTERNS` including `_FRESH_DEV_PHRASING_PATTERNS`). Config: `preprocess=\"v1\"`, `bonus_mode=\"v1\"`, `header_strip=\"v2\"`, `abstain_threshold=0.50`.",
        "",
    ]

    for key, label, cases in sets:
        with patch.dict(rc._CLASS_PATTERNS, {k: list(v) for k, v in rc._BASE_CLASS_PATTERNS.items()}, clear=True):
            before = _run_cases(cases, key, "before", ret)
        after = _run_cases(cases, key, "after", ret)
        all_rows.extend(before + after)
        mb, ma = _metrics(before), _metrics(after)

        md += [
            f"## {label}",
            "",
            "| Stage | Top-1 Accuracy | Fault Recall | `unknown` OK | Answered | Wrong Answers |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
            f"| `before` (bug fixes only) | {mb['ok']}/{mb['n']} ({100*mb['ok']/mb['n']:.1f}%) | {mb['fault_ok']}/{mb['n_fault']} | {mb['unk_ok']}/{mb['n_unk']} | {mb['answered']}/{mb['n']} | {mb['wrong']} |",
            f"| `after` (+5 phrasing patterns) | {ma['ok']}/{ma['n']} ({100*ma['ok']/ma['n']:.1f}%) | {ma['fault_ok']}/{ma['n_fault']} | {ma['unk_ok']}/{ma['n_unk']} | {ma['answered']}/{ma['n']} | {ma['wrong']} |",
            "",
            "### Per-Case Before / After",
            "",
            "| Slot | Expected | Before (conf) | After (conf) | Delta |",
            "| :--- | :--- | :--- | :--- | :---: |",
        ]
        for rb, ra in zip(before, after):
            if rb["pred"] == ra["pred"] and rb["conf"] == ra["conf"]:
                delta = "unchanged"
            elif rb["correct"] == ra["correct"]:
                delta = "conf changed"
            elif ra["correct"]:
                delta = "GAIN"
            else:
                delta = "REGRESSION"
            md.append(
                f"| `{rb['slot_id']}` | `{rb['expected']}` | `{rb['pred']}` ({rb['conf']}) | `{ra['pred']}` ({ra['conf']}) | {delta} |"
            )
        md.append("")

    md += [
        "## Generated Files",
        "- `eval/results_rc_v3/rc_v3_phrasing_cases.csv`",
        "- `eval/results_rc_v3/PHRASING_REPORT.md`",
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
