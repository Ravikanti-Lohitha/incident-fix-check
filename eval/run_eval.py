import csv
import json
import os
import random
import time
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
LLM_CACHE_PATH = RESULTS_DIR / "llm_cache.json"

_LAST_LLM_CALL_TS = 0.0
_MIN_LLM_INTERVAL_SEC = float(os.getenv("LLM_INTERVAL_SEC", "4.2"))
_RESOLVED_GEMINI_MODEL: str | None = None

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


def _load_llm_cache() -> dict[str, str]:
    if LLM_CACHE_PATH.exists():
        try:
            data = json.loads(LLM_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items()}
        except Exception:
            pass
    return {}


def _save_llm_cache(cache: dict[str, str]) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    LLM_CACHE_PATH.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")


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


def _pace_llm_calls() -> None:
    global _LAST_LLM_CALL_TS
    now = time.time()
    wait = _MIN_LLM_INTERVAL_SEC - (now - _LAST_LLM_CALL_TS)
    if wait > 0:
        time.sleep(wait)
    _LAST_LLM_CALL_TS = time.time()


def _resolve_gemini_model(gemini_key: str) -> str:
    """Resolve and cache a Gemini model that actually responds to generateContent."""
    global _RESOLVED_GEMINI_MODEL
    if _RESOLVED_GEMINI_MODEL:
        return _RESOLVED_GEMINI_MODEL

    env_model = os.getenv("GEMINI_MODEL", "").strip()
    if env_model:
        _RESOLVED_GEMINI_MODEL = env_model.removeprefix("models/")
        print(f"[LLM] Using configured Gemini model: {_RESOLVED_GEMINI_MODEL}")
        return _RESOLVED_GEMINI_MODEL

    try:
        resp = httpx.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={gemini_key}",
            timeout=15.0,
        )
        resp.raise_for_status()
    except Exception as exc:
        safe_err = str(exc).split("?key=")[0]
        raise RuntimeError(f"Failed to list Gemini models: {safe_err}") from None

    models = resp.json().get("models", [])
    raw_candidates = [
        m["name"].removeprefix("models/")
        for m in models
        if "generateContent" in m.get("supportedGenerationMethods", [])
        and "gemini" in m.get("name", "").lower()
        and not any(
            bad in m.get("name", "").lower()
            for bad in ("image", "audio", "tts", "embedding", "robotics", "computer-use")
        )
    ]

    preferred_order = [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite-preview",
        "gemini-3-flash-preview",
    ]
    ordered = [m for m in preferred_order if m in raw_candidates] + [
        m for m in raw_candidates if m not in preferred_order
    ]

    for candidate in ordered:
        test_url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{candidate}:generateContent?key={gemini_key}"
        )
        try:
            probe = httpx.post(
                test_url,
                json={"contents": [{"parts": [{"text": "Reply OK"}]}]},
                timeout=12.0,
            )
            if probe.status_code == 200:
                _RESOLVED_GEMINI_MODEL = candidate
                print(f"[LLM] Verified working Gemini model: {_RESOLVED_GEMINI_MODEL}")
                return _RESOLVED_GEMINI_MODEL
        except Exception:
            continue

    raise RuntimeError(f"No working Gemini generateContent model found among: {ordered[:8]}")


def _parse_verdict_text(text: str) -> str:
    upper = text.upper()
    for label in ("LIKELY_OBSOLETE", "OBSOLETE", "UNKNOWN", "VALID"):
        if label in upper:
            return "OBSOLETE" if label == "LIKELY_OBSOLETE" else label
    return "UNKNOWN"


def _call_llm_verdict(prompt: str) -> str | None:
    """Call Gemini or OpenAI with pacing and retries; raises on quota/network exhaustion."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        model_name = _resolve_gemini_model(gemini_key)
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:generateContent?key={gemini_key}"
        )
        max_attempts = 5
        for attempt in range(max_attempts):
            _pace_llm_calls()
            try:
                resp = httpx.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=25.0,
                )
                if resp.status_code in (429, 503):
                    if attempt == max_attempts - 1:
                        raise RuntimeError(
                            f"Gemini API returned HTTP {resp.status_code} on all {max_attempts} attempts "
                            f"(model={model_name}). Not caching failed verdict."
                        )
                    wait_s = 15.0 * (attempt + 1)
                    print(f"    [HTTP {resp.status_code} transient limit, retrying in {wait_s:.0f}s...]")
                    time.sleep(wait_s)
                    continue
                resp.raise_for_status()
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return _parse_verdict_text(text)
            except RuntimeError:
                raise
            except Exception as exc:
                safe_err = str(exc).split("?key=")[0]
                if attempt == max_attempts - 1:
                    raise RuntimeError(f"Gemini API failed after retries: {safe_err}") from None
                wait_s = 8.0 * (attempt + 1)
                print(f"    [network/API hiccup: {safe_err} — retrying in {wait_s:.0f}s...]")
                time.sleep(wait_s)
        raise RuntimeError("Gemini API failed to produce a verdict.")

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if openai_key:
        max_attempts = 5
        for attempt in range(max_attempts):
            _pace_llm_calls()
            try:
                resp = httpx.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={
                        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0,
                    },
                    timeout=25.0,
                )
                if resp.status_code in (429, 503):
                    if attempt == max_attempts - 1:
                        raise RuntimeError(
                            f"OpenAI API returned HTTP {resp.status_code} on all {max_attempts} attempts."
                        )
                    time.sleep(15.0 * (attempt + 1))
                    continue
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
                return _parse_verdict_text(text)
            except RuntimeError:
                raise
            except Exception as exc:
                if attempt == max_attempts - 1:
                    raise RuntimeError(f"OpenAI API failed after retries: {exc}") from None
                time.sleep(8.0 * (attempt + 1))
        raise RuntimeError("OpenAI API failed to produce a verdict.")

    return None


def _predict_system(
    system: str,
    case: dict,
    diff_cache: dict,
    llm_cache: dict[str, str] | None = None,
) -> tuple[bool | None, str, bool]:
    """Return (allow_apply: bool | None, raw_verdict: str, from_cache: bool)."""
    src = case["source_version"]
    tgt = case["target_version"]
    deps = FIX_DEPENDENCIES.get(case["fix_id"], [])

    if system == "B0_always_valid":
        return True, "VALID", False

    if system == "B1_same_version":
        ok = src == tgt
        return ok, ("VALID" if ok else "OBSOLETE"), False

    if system == "B2_major_version":
        ok = _major_version(src) == _major_version(tgt)
        return ok, ("VALID" if ok else "OBSOLETE"), False

    key = (src, tgt)
    if key not in diff_cache:
        diff_cache[key] = compute_version_diff(src, tgt)
    diff = diff_cache[key]

    if system == "B3_file_diff":
        if src == tgt:
            return True, "VALID", False
        touched = _dep_files(deps) & set(diff.changed_files)
        return (False, "OBSOLETE", False) if touched else (True, "VALID", False)

    if system in ("B4_llm_no_diff", "B5_llm_with_diff"):
        cache_key = f"{system}::{case['case_id']}"
        from_cache = False
        if llm_cache is not None and cache_key in llm_cache:
            verdict = llm_cache[cache_key]
            from_cache = True
        elif not (os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")):
            return None, "SKIPPED", False
        else:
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
            verdict = _call_llm_verdict(prompt)
            if verdict is None:
                raise RuntimeError("LLM verdict unexpectedly returned None despite API key being set.")
            if llm_cache is not None:
                llm_cache[cache_key] = verdict
                _save_llm_cache(llm_cache)

        if verdict == "VALID":
            return True, "VALID", from_cache
        if verdict == "OBSOLETE":
            return False, "OBSOLETE", from_cache
        return None, "UNKNOWN", from_cache

    if system == "Ours_ast_gate":
        res = evaluate_fix_compatibility(
            source_version=src,
            target_version=tgt,
            fix_dependencies=deps,
            diff=diff,
        )
        if res.verdict == "VALID":
            return True, "VALID", False
        if res.verdict == "OBSOLETE":
            return False, "OBSOLETE", False
        return None, "UNKNOWN", False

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
    llm_cache = _load_llm_cache()
    summary_rows: list[dict] = []
    prediction_rows: list[dict] = []

    for split_name in ("dev", "test"):
        case_ids = split[split_name]
        for system in ALL_SYSTEMS:
            records = []
            for idx, cid in enumerate(case_ids, start=1):
                case = cases[cid]
                recovered = gt[cid]
                pred_allow, verdict, cached = _predict_system(system, case, diff_cache, llm_cache)
                if system in ("B4_llm_no_diff", "B5_llm_with_diff") and verdict != "SKIPPED":
                    tag = " (cached)" if cached else ""
                    print(f"  [{split_name} {system} {idx}/{len(case_ids)}] {cid} -> {verdict}{tag}")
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
        f"\n{'Split':<5} {'System':<18} {'Acc(95% CI)':<20} {'DecAcc':>6} "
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