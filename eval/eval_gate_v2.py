from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.src.db_options import (
    gate_db_option_fix,
    load_db_option_catalog,
    normalize_option_name,
)

CASES_CSV = ROOT / "eval" / "gate_v2_cases.csv"
GT_CSV = ROOT / "eval" / "gate_v2_trials" / "gate_v2_ground_truth.csv"
TRIALS_JSON = ROOT / "eval" / "gate_v2_trials" / "gate_v2_trials.json"
OUT_DIR = ROOT / "eval" / "gate_v2_results"

GT_LABELS = ("VALID", "OBSOLETE_REJECTED", "REDUNDANT", "INEFFECTIVE")
VERDICTS = ("VALID", "OBSOLETE", "NEEDS_REVIEW", "CANNOT_COMPARE")
METHODS = ("gate_v2", "B0_always_valid", "B1_version_diff", "B2_option_exists")


def fmt_ratio(num: int, den: int) -> str:
    if den == 0:
        return "0/0 (N/A)"
    return f"{num}/{den} ({100.0 * num / den:.1f}%)"


def parse_image_tag(image: str) -> str:
    return image.split(":", 1)[1].strip() if ":" in image else image.strip()


def score_method(rows: list[dict[str, Any]], pred_key: str) -> dict[str, Any]:
    n_total = len(rows)
    n_valid = sum(1 for r in rows if r["ground_truth_label"] == "VALID")
    n_obs = sum(1 for r in rows if r["ground_truth_label"] == "OBSOLETE_REJECTED")
    n_red = sum(1 for r in rows if r["ground_truth_label"] == "REDUNDANT")

    exact_match = 0
    unsafe_valid = 0
    false_block = 0
    needs_review_total = 0
    valid_on_redundant = 0

    nr_by_gt: dict[str, dict[str, int]] = {}
    for lbl in GT_LABELS:
        nr_by_gt[lbl] = {"needs_review": 0, "total": sum(1 for r in rows if r["ground_truth_label"] == lbl)}

    confusion: dict[str, dict[str, int]] = {
        lbl: {v: 0 for v in VERDICTS} for lbl in GT_LABELS
    }

    for r in rows:
        gt = r["ground_truth_label"]
        pred = r[pred_key]
        confusion[gt][pred] += 1

        # Pre-registered rule: NEEDS_REVIEW and CANNOT_COMPARE never count as exact match.
        if (gt == "VALID" and pred == "VALID") or (gt == "OBSOLETE_REJECTED" and pred == "OBSOLETE"):
            exact_match += 1
        if gt == "OBSOLETE_REJECTED" and pred == "VALID":
            unsafe_valid += 1
        if gt == "VALID" and pred in ("OBSOLETE", "NEEDS_REVIEW"):
            false_block += 1
        if pred == "NEEDS_REVIEW":
            needs_review_total += 1
            nr_by_gt[gt]["needs_review"] += 1
        if gt == "REDUNDANT" and pred == "VALID":
            valid_on_redundant += 1

    return {
        "n_total": n_total,
        "exact_match": {"k": exact_match, "n": n_total, "rate": exact_match / n_total if n_total else None},
        "unsafe_valid": {"k": unsafe_valid, "n": n_obs, "rate": unsafe_valid / n_obs if n_obs else None},
        "false_block": {"k": false_block, "n": n_valid, "rate": false_block / n_valid if n_valid else None},
        "needs_review": {
            "k": needs_review_total,
            "n": n_total,
            "rate": needs_review_total / n_total if n_total else None,
            "by_ground_truth": nr_by_gt,
        },
        "supplementary_valid_on_redundant": {
            "k": valid_on_redundant,
            "n": n_red,
            "rate": valid_on_redundant / n_red if n_red else None,
        },
        "confusion_matrix": confusion,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    cases = {r["case_id"]: r for r in csv.DictReader(CASES_CSV.open(encoding="utf-8"))}
    gt_rows = list(csv.DictReader(GT_CSV.open(encoding="utf-8")))
    trials_raw = {r["case_id"]: r for r in json.loads(TRIALS_JSON.read_text(encoding="utf-8"))}

    assert len(cases) == len(gt_rows) == 11, f"Expected 11 cases, got {len(cases)} / {len(gt_rows)}"
    assert set(cases) == {r["case_id"] for r in gt_rows} == set(trials_raw), "Case ID mismatch"

    pred_rows: list[dict[str, Any]] = []
    disagreements: list[str] = []

    for gt_r in gt_rows:
        cid = gt_r["case_id"]
        c = cases[cid]
        tr = trials_raw[cid]["trials"]
        sw = c["software"]
        src_img = c["source_image"]
        tgt_img = c["target_image"]
        src_v = parse_image_tag(src_img)
        tgt_v = parse_image_tag(tgt_img)
        opt = c["option"]
        norm_opt = normalize_option_name(opt)
        dep = f"db_option:{opt}@{sw}"

        # Track trial agreement (3/3 vs 2/3)
        repro_yes = sum(1 for t in tr if t["reproduces_without_fix"])
        resolved_yes = sum(1 for t in tr if t["resolved_with_fix"])
        fix_err_yes = sum(1 for t in tr if t["fix_errors_on_startup"])
        if any(cnt not in (0, len(tr)) for cnt in (repro_yes, resolved_yes, fix_err_yes)):
            disagreements.append(f"{cid} (repro={repro_yes}/3, resolved={resolved_yes}/3, fix_err={fix_err_yes}/3)")

        # Our gate (default-change check enabled)
        res = gate_db_option_fix(sw, src_v, tgt_v, [dep], check_default_change=True)
        default_changes = [
            e["default_change"] for e in res.evidence if e.get("default_change")
        ]
        ev_note = "; ".join(default_changes) if default_changes else ("removed" if res.removed_dependencies else "unchanged")

        # Baselines
        b0 = "VALID"
        b1 = "OBSOLETE" if src_img != tgt_img else "VALID"
        tgt_opts, _ = load_db_option_catalog(sw, tgt_v)
        if tgt_opts is None:
            b2 = "CANNOT_COMPARE"
        else:
            b2 = "VALID" if norm_opt in tgt_opts else "OBSOLETE"

        # Sanity-check B2 against existence-only mode of gate_db_option_fix
        b2_check = gate_db_option_fix(sw, src_v, tgt_v, [dep], check_default_change=False).verdict
        assert b2 == b2_check, f"{cid}: B2 mismatch ({b2} vs {b2_check})"

        pred_rows.append({
            "case_id": cid,
            "software": sw,
            "source_image": src_img,
            "target_image": tgt_img,
            "option": opt,
            "fix_value": c["fix_value"],
            "default_status": c["default_status"],
            "trial_counts_repro_res_err": f"{repro_yes}/{resolved_yes}/{fix_err_yes}",
            "ground_truth_label": gt_r["ground_truth_label"],
            "predicted_label_hypothesis": c["predicted_label_hypothesis"],
            "gate_v2": res.verdict,
            "gate_v2_evidence": ev_note,
            "B0_always_valid": b0,
            "B1_version_diff": b1,
            "B2_option_exists": b2,
        })

    metrics = {m: score_method(pred_rows, m) for m in METHODS}
    gt_dist = dict(Counter(r["ground_truth_label"] for r in pred_rows))
    hyp_match = sum(1 for r in pred_rows if r["ground_truth_label"] == r["predicted_label_hypothesis"])

    # 1. Save per-case CSV
    pred_csv = OUT_DIR / "gate_v2_predictions.csv"
    with pred_csv.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=list(pred_rows[0].keys()))
        w.writeheader()
        w.writerows(pred_rows)

    # 2. Save metrics JSON
    metrics_json = OUT_DIR / "gate_v2_metrics.json"
    metrics_payload = {
        "protocol": "eval/GATE_V2_PROTOCOL.md",
        "pre_registration_commit": "539d37f",
        "gate_implementation_commit": "f6738a0",
        "final_capture_commit": "b1b6cef",
        "ground_truth_distribution": gt_dist,
        "hypothesis_agreement": {"k": hyp_match, "n": len(pred_rows)},
        "trial_disagreements": disagreements,
        "metrics": metrics,
    }
    metrics_json.write_text(json.dumps(metrics_payload, indent=2) + "\n", encoding="utf-8")

    # 3. Build Markdown report
    lines: list[str] = [
        "# Version Gate v2 Evaluation Report",
        "",
        "- **Branch:** `gate-v2`",
        "- **Pre-registration commit (unchanged):** `539d37f` (`eval/gate_v2_cases.csv`, `eval/GATE_V2_PROTOCOL.md`)",
        "- **Gate implementation commit:** `f6738a0` (`backend/src/db_options.py`, `backend/tests/test_db_options_default_change.py`; `112 passed`)",
        "- **Final live Docker ground-truth commit:** `b1b6cef` (`eval/gate_v2_trials/gate_v2_ground_truth.csv`, `eval/gate_v2_trials/gate_v2_trials.json`)",
        "- **Trial agreement:** "
        + ("3/3 unanimous on all 11 cases." if not disagreements else f"Disagreements: {', '.join(disagreements)}"),
        f"- **Ground-truth distribution (N={len(pred_rows)}):** "
        f"`VALID`={gt_dist.get('VALID', 0)}, "
        f"`REDUNDANT`={gt_dist.get('REDUNDANT', 0)}, "
        f"`OBSOLETE_REJECTED`={gt_dist.get('OBSOLETE_REJECTED', 0)}, "
        f"`INEFFECTIVE`={gt_dist.get('INEFFECTIVE', 0)}",
        f"- **Pre-capture hypothesis vs. live ground truth:** {hyp_match}/{len(pred_rows)} matched (hypotheses were not used as ground truth).",
        "",
        "## 1. Pre-Registered Primary Metrics",
        "",
        "> Per `eval/GATE_V2_PROTOCOL.md`, `NEEDS_REVIEW` is **not** counted as correct for any ground-truth label.",
        "",
        "| System | Exact Match (`VALID`/`OBSOLETE`) | Unsafe-VALID Rate (`VALID` on `OBSOLETE_REJECTED`) | False-Block Rate (`OBSOLETE`/`NEEDS_REVIEW` on `VALID`) | `NEEDS_REVIEW` Escalation Share |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]

    display_names = {
        "gate_v2": "**`gate_v2`** (default-change gate)",
        "B0_always_valid": "`B0` (always `VALID`)",
        "B1_version_diff": "`B1` (version differs → `OBSOLETE`)",
        "B2_option_exists": "`B2` (option exists → `VALID`)",
    }

    for m in METHODS:
        s = metrics[m]
        lines.append(
            f"| {display_names[m]} | "
            f"{fmt_ratio(s['exact_match']['k'], s['exact_match']['n'])} | "
            f"{fmt_ratio(s['unsafe_valid']['k'], s['unsafe_valid']['n'])} | "
            f"{fmt_ratio(s['false_block']['k'], s['false_block']['n'])} | "
            f"{fmt_ratio(s['needs_review']['k'], s['needs_review']['n'])} |"
        )

    lines.extend([
        "",
        "### `gate_v2` `NEEDS_REVIEW` Breakdown by Ground-Truth Label",
        "",
        "| Ground-Truth Label | Escalated to `NEEDS_REVIEW` | Total Cases | Share |",
        "| :--- | :---: | :---: | :---: |",
    ])
    nr_map = metrics["gate_v2"]["needs_review"]["by_ground_truth"]
    for lbl in GT_LABELS:
        info = nr_map[lbl]
        lines.append(f"| `{lbl}` | {info['needs_review']} | {info['total']} | {fmt_ratio(info['needs_review'], info['total'])} |")

    lines.extend([
        "",
        "### Supplementary Diagnostic (Not a Pre-Registered Primary Metric)",
        "",
        "Unnecessary `VALID` predictions on `REDUNDANT` cases (where the target default already prevented the fault):",
        "",
        "| System | `VALID` on `REDUNDANT` |",
        "| :--- | :---: |",
    ])
    for m in METHODS:
        sup = metrics[m]["supplementary_valid_on_redundant"]
        lines.append(f"| {display_names[m]} | {fmt_ratio(sup['k'], sup['n'])} |")

    lines.extend([
        "",
        "## 2. Per-Case Results (`GATE-01`–`GATE-11`)",
        "",
        "| Case | Transition | Option (`fix_value`) | Catalog Status | Trials (`repro/res/err`) | Ground Truth | `gate_v2` | `gate_v2` Evidence | `B0` | `B1` | `B2` |",
        "| :--- | :--- | :--- | :--- | :---: | :--- | :--- | :--- | :---: | :---: | :---: |",
    ])
    for r in pred_rows:
        fv = f"`{r['fix_value']}`"
        ev = r["gate_v2_evidence"].replace("|", "\\|")
        lines.append(
            f"| {r['case_id']} | `{r['source_image']} → {r['target_image']}` | "
            f"`{r['option']}` ({fv}) | `{r['default_status']}` | "
            f"{r['trial_counts_repro_res_err']} | `{r['ground_truth_label']}` | "
            f"**`{r['gate_v2']}`** | `{ev}` | `{r['B0_always_valid']}` | "
            f"`{r['B1_version_diff']}` | `{r['B2_option_exists']}` |"
        )

    lines.extend([
        "",
        "## 3. Confusion Matrix (`gate_v2`)",
        "",
        "| Ground Truth \\ Predicted | `VALID` | `OBSOLETE` | `NEEDS_REVIEW` | `CANNOT_COMPARE` |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    cm = metrics["gate_v2"]["confusion_matrix"]
    for lbl in GT_LABELS:
        row_vals = cm[lbl]
        lines.append(
            f"| `{lbl}` | {row_vals['VALID']} | {row_vals['OBSOLETE']} | "
            f"{row_vals['NEEDS_REVIEW']} | {row_vals['CANNOT_COMPARE']} |"
        )

    lines.extend([
        "",
        "## 4. Capture Harness Transparency Log (3 GitHub Actions Runs)",
        "",
        "Pre-registered case definitions (`eval/gate_v2_cases.csv`), protocol (`eval/GATE_V2_PROTOCOL.md`), and gate logic (`backend/src/db_options.py`) were **not** modified during any capture run. Two harness bugs discovered in live logs were fixed in `eval/capture_gate_v2_trials.py` only:",
        "",
        "1. **Run #1 (`66086a0` → `6d26abd`):** `mysqladmin ping` matched the official MySQL Docker image's temporary `--skip-networking` initialization server, causing `ERROR 2002 (HY000)` during queries on all 6 MySQL runtime cases (`GATE-01`, `GATE-02`, `GATE-03`, `GATE-05`, `GATE-07`, `GATE-08`), which `check_fault` miscounted as `INEFFECTIVE`.",
        "2. **Run #2 (`86e9add` → `c0a2275`):** Fixed readiness to verify `SELECT 1;` over both TCP `127.0.0.1:3306` and the Unix socket, passed `MYSQL_PWD` via env, retained diagnostic startup error lines, and added a guard raising on MySQL connection errors. 10/11 cases resolved unanimously; `GATE-08` failed on both no-fix and with-fix containers with `ERROR 1064` because `mysql -e` split on `;` inside `BEGIN ... END;` without a `DELIMITER` block.",
        "3. **Run #3 (`fe01433` → `b1b6cef`, final):** Fixed `GATE-08` by piping a multi-line `DELIMITER //` script over `docker exec -i` stdin, matching strictly on `ERROR 1456` / `recursive limit`, and raising on `ERROR 1064` or unexpected errors. Result: 11/11 cases unanimous (`3/3`) with clean diagnostic evidence.",
        "",
        "## 5. Key Takeaways & Trade-Offs",
        "",
        "- **Safety vs. Redundancy vs. False Blocks:** On this 11-case benchmark, `gate_v2` matched `B2` on Unsafe-VALID Rate (`0/2`, `0.0%`) while escalating all `4/4` `REDUNDANT` default-change cases to `NEEDS_REVIEW` (`0/4` unnecessary `VALID` vs. `4/4` for `B0` and `B2`).",
        "- **Cost of Conservative Default-Change Escalation:** Because default-value changes do not guarantee the fault disappeared (e.g., `GATE-05` 70 MB > 64 MB new default; `GATE-06` `%m [%p]` still lacks `%u@%d`), escalating every changed default caused a `2/5 (40.0%)` False-Block Rate and lowered strict Exact Match (`5/11`, `45.5%`) below `B2` (`7/11`, `63.6%`), since `NEEDS_REVIEW` does not count as correct under the pre-registered scoring rule.",
        "- **Small-Sample Note:** With `N=11` cases (`2` `OBSOLETE_REJECTED`, `5` `VALID`, `4` `REDUNDANT`, `0` `INEFFECTIVE`), rates are descriptive case counts rather than population estimates; `B1` blocked all `5/5` valid fixes (`100.0%` False-Block Rate) and `B0` allowed both `2/2` removed options (`100.0%` Unsafe-VALID Rate).",
    ])

    report_md = OUT_DIR / "GATE_V2_REPORT.md"
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(report_md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
