import csv
import json
import os
import random
from pathlib import Path

import httpx

from backend.src.change_diff import VersionDiff, compute_version_diff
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

ALL_SYSTEMS = [
    "B0_always_valid",
    "B1_same_version",
    "B2_major_version",
    "B3_file_diff",
    "B4_llm_no_diff",
    "B5_llm_with_diff",
    "Ours_ast_gate",
]


def _dep_files(deps: list[str]) -> set[str]:
    return {d.partition("@")[2].strip() for d in deps if "@" in d}


def _major_version(ver: str) -> str:
    cleaned = ver.strip().lstrip("vV")
    return cleaned.split(".")[0] if cleaned else ""


def _summarize_diff_for_llm(diff: VersionDiff) -> str:
    if diff.error:
        return f"Diff error: {diff.error}"
    if not diff.changed_files:
        return "No files changed between versions."
    lines = []
    for path, fd in diff.file_diffs.items():
        parts = []
        if fd.removed_keys:
            parts.append(f"removed_keys={sorted(fd.removed_keys)}")
        if fd.added_keys:
            parts.append(f"added_keys={sorted(fd.added_keys)}")
        if fd.modified_keys:
            parts.append(f"modified_keys={sorted(fd.modified_keys)}")
        if fd.removed_functions:
            parts.append(f"removed_funcs={sorted(fd.removed_functions)}")
        if fd.modified_functions:
            parts.append(f"modified_funcs={sorted(fd.modified_functions)}")
        if fd.added_functions:
            parts.append(f"added_funcs={sorted(fd.added_functions)}")
        lines.append(f"{path}: {', '.join(parts) if parts else 'non-symbol edit'}")
    return "\n".join(lines)


def _call_llm_verdict(prompt: str) -> str | None:
    """Call Gemini or OpenAI if an API key is configured; otherwise return None."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.0-flash:generateContent?key={gemini_key}"
        )
        try:
            resp = httpx.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=20.0,
            )
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].upper()
            for label in ("LIKELY_OBSOLETE", "OBSOLETE", "UNKNOWN", "VALID"):
                if label in text:
                    return "OBSOLETE" if label == "LIKELY_OBSOLETE" else label
        except Exception:
            return "UNKNOWN"

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if openai_key:
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0,
                },
                timeout=20.0,
            )
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].upper()
            for label in ("LIKELY_OBSOLETE", "OBSOLETE", "UNKNOWN", "VALID"):
                if label in text:
                    return "OBSOLETE" if label == "LIKELY_OBSOLETE" else label
        except Exception:
            return "UNKNOWN"

    return None


def _predict_system(system: str, case: dict, diff_cache: dict) -> tuple[bool | None, str]:
    """Return (allow_apply: bool | None, raw_verdict: str). None means UNKNOWN/SKIPPED."""
    src = case["source_version"]
    tgt = case["target_version"]
    deps = FIX_DEPENDENCIES.get(case["fix_id"], [])

    if system == "B0_always_valid":
        return True, "VALID"

    if system == "B1_same_version":
        ok = src == tgt
        return ok, "VALID" if ok else "OBSOLETE"

    if system == "B2_major_version":
        ok = _major_version(src) == _major_version(tgt)
        return ok, "VALID" if ok else "OBSOLETE"

    key = (src, tgt)
    if key not in diff_cache:
        diff_cache[key] = compute_version_diff(src, tgt)
    diff = diff_cache[key]

    if system == "B3_file_diff":
        if src == tgt:
            return True, "VALID"
        touched = _dep_files(deps) & set(diff.changed_files)
        return (False, "OBSOLETE") if touched else (True, "VALID")

    if system in ("B4_llm_no_diff", "B5_llm_with_diff"):
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")):
            return None, "SKIPPED"
        diff_section = (
            f"\nCode diff ({src} -> {tgt}):\n{_summarize_diff_for_llm(diff)}"
            if system == "B5_llm_with_diff"
            else ""
        )
        prompt = (
            "You are judging whether a past incident fix still applies to a target app version.\n"
            f"Incident: {case['incident_id']}\n"
            f"Fix: {case['fix_id']}\n"
            f"Dependencies: {deps}\n"
            f"Source version: {src}, Target version: {tgt}"
            f"{diff_section}\n"
            "Reply with exactly one word: VALID, OBSOLETE, or UNKNOWN."
        )
        verdict = _call_llm_verdict(prompt) or "UNKNOWN"
        if verdict == "VALID":
            return True, "VALID"
        if verdict == "OBSOLETE":
            return False, "OBSOLETE"
        return None, "UNKNOWN"

    if system == "Ours_ast_gate":
        res = evaluate_fix_compatibility(
            source_version=src,
            target_version=tgt,
            fix_dependencies=deps,
            diff=diff,
        )
        if res.verdict == "VALID":
            return True, "VALID"
        if res.verdict == "OBSOLETE":
            return False, "OBSOLETE"
        # Map NEEDS_REVIEW to UNKNOWN (abstained, human must check)
        return None, "UNKNOWN"

    raise ValueError(f"Unknown system: {system}")


def _bootstrap_ci(values: list[float], n_boot: int = 1000, seed: int = 42) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(n_boot):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    lo = means[int(0.025 * n_boot)]
    hi = means[min(n_boot - 1, int(0.975 * n_boot))]
    return round(lo, 4), round(hi, 4)


def _compute_metrics(records: list[dict]) -> dict:
    total = len(records)
    if total == 0:
        return {}

    skipped = all(r["verdict"] == "SKIPPED" for r in records)
    if skipped:
        return {
            "n": total,
            "decided_n": 0,
            "unknown_rate": 1.0,
            "accuracy_all": 0.0,
            "acc_ci_lo": 0.0,
            "acc_ci_hi": 0.0,
            "accuracy_decided": 0.0,
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "unsafe_apply_rate": 0.0,
            "false_block_rate": 0.0,
            "status": "SKIPPED_NO_LLM_KEY",
        }

    # For end-to-end safety metrics, UNKNOWN blocks automatic application (pred_allow_safe = pred_allow is True)
    tp = sum(1 for r in records if (r["pred_allow"] is True) and r["recovered"])
    fp = sum(1 for r in records if (r["pred_allow"] is True) and not r["recovered"])
    tn = sum(1 for r in records if (r["pred_allow"] is not True) and not r["recovered"])
    fn = sum(1 for r in records if (r["pred_allow"] is not True) and r["recovered"])

    decided = [r for r in records if r["pred_allow"] is not None]
    unknown_n = total - len(decided)
    unknown_rate = unknown_n / total

    acc_all_vec = [1.0 if ((r["pred_allow"] is True) == r["recovered"]) else 0.0 for r in records]
    acc_all = sum(acc_all_vec) / total
    acc_lo, acc_hi = _bootstrap_ci(acc_all_vec)

    decided_correct = sum(1 for r in decided if (r["pred_allow"] is True) == r["recovered"])
    acc_decided = decided_correct / len(decided) if decided else 0.0

    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    unsafe_apply_rate = fp / (fp + tn) if (fp + tn) else 0.0
    false_block_rate = fn / (fn + tp) if (fn + tp) else 0.0

    return {
        "n": total,
        "decided_n": len(decided),
        "unknown_rate": round(unknown_rate, 4),
        "accuracy_all": round(acc_all, 4),
        "acc_ci_lo": acc_lo,
        "acc_ci_hi": acc_hi,
        "accuracy_decided": round(acc_decided, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "unsafe_apply_rate": round(unsafe_apply_rate, 4),
        "false_block_rate": round(false_block_rate, 4),
        "status": "OK",
    }


def run_evaluation() -> tuple[list[dict], list[dict]]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with CASE_DESIGN_PATH.open("r", encoding="utf-8") as f:
        cases = {r["case_id"]: r for r in csv.DictReader(f)}

    with GROUND_TRUTH_PATH.open("r", encoding="utf-8") as f:
        gt = {r["case_id"]: (r["recovered"] == "True") for r in csv.DictReader(f)}

    split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))

    diff_cache: dict = {}
    summary_rows: list[dict] = []
    prediction_rows: list[dict] = []

    for split_name in ("dev", "test"):
        case_ids = split[split_name]
        for system in ALL_SYSTEMS:
            records = []
            for cid in case_ids:
                case = cases[cid]
                recovered = gt[cid]
                pred_allow, verdict = _predict_system(system, case, diff_cache)
                records.append({"pred_allow": pred_allow, "recovered": recovered, "verdict": verdict})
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
    print(
        f"{'Split':<5} {'System':<18} {'Acc(95% CI)':<20} {'DecAcc':>6} "
        f"{'Unk%':>6} {'F1':>6} {'Unsafe':>7} {'Block':>6} {'Status'}"
    )
    print("-" * 96)
    for r in summary:
        ci_str = f"{r['accuracy_all']:.2f} [{r['acc_ci_lo']:.2f},{r['acc_ci_hi']:.2f}]"
        print(
            f"{r['split']:<5} {r['system']:<18} {ci_str:<20} {r['accuracy_decided']:>6.2f} "
            f"{r['unknown_rate']*100:>5.1f}% {r['f1']:>6.2f} "
            f"{r['unsafe_apply_rate']:>7.2f} {r['false_block_rate']:>6.2f} {r['status']}"
        )
    print(f"\nSaved {SUMMARY_CSV} and {PREDICTIONS_CSV}")