import csv
import json
from pathlib import Path

from backend.src.change_diff import compute_version_diff
from backend.src.gate import evaluate_fix_compatibility

CASE_DESIGN_PATH = Path("eval/case_design.csv")
GROUND_TRUTH_PATH = Path("eval/ground_truth.csv")
SPLIT_PATH = Path("eval/split.json")
RESULTS_DIR = Path("results")
SUMMARY_CSV = RESULTS_DIR / "eval_summary.csv"
PREDICTIONS_CSV = RESULTS_DIR / "eval_predictions.csv"

# Exact dependencies for each candidate fix script
FIX_DEPENDENCIES: dict[str, list[str]] = {
    "fix_raise_db_timeout": ["config_key:DB_TIMEOUT@demo_app/app/config.py"],
    "fix_raise_db_connect_timeout": ["config_key:DB_CONNECT_TIMEOUT@demo_app/app/config.py"],
    "fix_raise_pool_size": [
        "config_key:POOL_SIZE@demo_app/app/config.py",
        "function:record_payment@demo_app/app/db.py",
    ],
    "fix_raise_max_pool_cap": [
        "config_key:MAX_POOL_CAP@demo_app/app/db.py",
        "function:record_payment@demo_app/app/db.py",
    ],
    "fix_set_default_currency": ["config_key:DEFAULT_CURRENCY@demo_app/app/config.py"],
    "fix_validate_amount": ["function:pay@demo_app/app/main.py"],
    "fix_schema_amount": ["function:pay@demo_app/app/main.py"],
    "fix_sqlite_timeout": ["function:record_payment@demo_app/app/db.py"],
    "fix_create_data_dir": ["config_key:DB_PATH@demo_app/app/config.py"],
    "fix_create_log_dir": ["config_key:LOG_PATH@demo_app/app/config.py"],
}


def _dep_files(deps: list[str]) -> set[str]:
    return {d.partition("@")[2].strip() for d in deps if "@" in d}


def _predict_system(system: str, case: dict, diff_cache: dict) -> tuple[bool, str]:
    """Return (allow_apply: bool, raw_verdict: str)."""
    src = case["source_version"]
    tgt = case["target_version"]
    deps = FIX_DEPENDENCIES.get(case["fix_id"], [])

    if system == "B1_version_filter":
        ok = src == tgt
        return ok, "VALID" if ok else "OBSOLETE"

    if system == "B2_no_gate":
        return True, "VALID"

    key = (src, tgt)
    if key not in diff_cache:
        diff_cache[key] = compute_version_diff(src, tgt)
    diff = diff_cache[key]

    if system == "B3_file_diff":
        if src == tgt:
            return True, "VALID"
        touched = _dep_files(deps) & set(diff.changed_files)
        if touched:
            return False, "OBSOLETE"
        return True, "VALID"

    if system == "Ours_ast_gate":
        res = evaluate_fix_compatibility(
            source_version=src,
            target_version=tgt,
            fix_dependencies=deps,
            diff=diff,
        )
        return (res.verdict == "VALID"), res.verdict

    raise ValueError(f"Unknown system: {system}")


def _compute_metrics(records: list[dict]) -> dict:
    tp = sum(1 for r in records if r["pred_allow"] and r["recovered"])
    fp = sum(1 for r in records if r["pred_allow"] and not r["recovered"])
    tn = sum(1 for r in records if not r["pred_allow"] and not r["recovered"])
    fn = sum(1 for r in records if not r["pred_allow"] and r["recovered"])

    total = len(records)
    acc = (tp + tn) / total if total else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    unsafe_apply_rate = fp / (fp + tn) if (fp + tn) else 0.0
    false_block_rate = fn / (fn + tp) if (fn + tp) else 0.0

    return {
        "n": total,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "unsafe_apply_rate": round(unsafe_apply_rate, 4),
        "false_block_rate": round(false_block_rate, 4),
    }


def run_evaluation() -> tuple[list[dict], list[dict]]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with CASE_DESIGN_PATH.open("r", encoding="utf-8") as f:
        cases = {r["case_id"]: r for r in csv.DictReader(f)}

    with GROUND_TRUTH_PATH.open("r", encoding="utf-8") as f:
        gt = {r["case_id"]: (r["recovered"] == "True") for r in csv.DictReader(f)}

    split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
    systems = ["B1_version_filter", "B2_no_gate", "B3_file_diff", "Ours_ast_gate"]

    diff_cache: dict = {}
    summary_rows: list[dict] = []
    prediction_rows: list[dict] = []

    for split_name in ("dev", "test"):
        case_ids = split[split_name]
        for system in systems:
            records = []
            for cid in case_ids:
                case = cases[cid]
                recovered = gt[cid]
                pred_allow, verdict = _predict_system(system, case, diff_cache)
                records.append({"pred_allow": pred_allow, "recovered": recovered})
                prediction_rows.append(
                    {
                        "split": split_name,
                        "system": system,
                        "case_id": cid,
                        "incident_id": case["incident_id"],
                        "source_version": case["source_version"],
                        "target_version": case["target_version"],
                        "fix_id": case["fix_id"],
                        "category": case["category"],
                        "recovered": recovered,
                        "pred_allow": pred_allow,
                        "verdict": verdict,
                    }
                )

            metrics = _compute_metrics(records)
            summary_rows.append({"split": split_name, "system": system, **metrics})

    with SUMMARY_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        writer.writerows(summary_rows)

    with PREDICTIONS_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(prediction_rows[0].keys()))
        writer.writeheader()
        writer.writerows(prediction_rows)

    return summary_rows, prediction_rows


if __name__ == "__main__":
    summary, _ = run_evaluation()
    print(f"{'Split':<6} {'System':<18} {'Acc':>6} {'Prec':>6} {'Rec':>6} {'F1':>6} {'Unsafe(FPR)':>12} {'Block(FNR)':>11}")
    print("-" * 78)
    for r in summary:
        print(
            f"{r['split']:<6} {r['system']:<18} "
            f"{r['accuracy']:>6.2f} {r['precision']:>6.2f} {r['recall']:>6.2f} "
            f"{r['f1']:>6.2f} {r['unsafe_apply_rate']:>12.2f} {r['false_block_rate']:>11.2f}"
        )
    print(f"\nSaved {SUMMARY_CSV} and {PREDICTIONS_CSV}")