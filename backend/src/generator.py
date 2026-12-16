import os
import re
import httpx

_RESOLVED_MODEL: str | None = None


def _resolve_model(gemini_key: str) -> str | None:
    global _RESOLVED_MODEL
    if _RESOLVED_MODEL:
        return _RESOLVED_MODEL
    env_model = os.getenv("GEMINI_MODEL", "").strip()
    if env_model:
        _RESOLVED_MODEL = env_model.removeprefix("models/")
        return _RESOLVED_MODEL
    try:
        resp = httpx.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={gemini_key}",
            timeout=10.0,
        )
        resp.raise_for_status()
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
        preferred = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-3-flash-preview"]
        ordered = [m for m in preferred if m in raw_candidates] + [
            m for m in raw_candidates if m not in preferred
        ]
        for candidate in ordered:
            probe = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{candidate}:generateContent?key={gemini_key}",
                json={"contents": [{"parts": [{"text": "Reply OK"}]}]},
                timeout=10.0,
            )
            if probe.status_code in (200, 429):
                _RESOLVED_MODEL = candidate
                return _RESOLVED_MODEL
    except Exception:
        return None
    return None


def _all_numbers_cited(llm_text: str, allowed_context: str) -> bool:
    """Ensure every number in LLM output (except step prefixes 1.-3.) appears in evidence."""
    allowed: set[str] = set()
    for tok in re.findall(r"\d+(?:\.\d+)?", allowed_context):
        allowed.add(tok)
        if "." in tok:
            allowed.update(tok.split("."))
    cleaned_lines = [re.sub(r"^\s*[1-3][\.\)]\s*", "", line) for line in llm_text.splitlines()]
    found = re.findall(r"\d+(?:\.\d+)?", "\n".join(cleaned_lines))
    return all(num in allowed for num in found)


def _fallback_resolution_steps(
    verdict: str,
    fix_text: str,
    gate_reason: str,
    top_cause: dict | None,
) -> str:
    cause_line = (
        f"1. Verify the primary symptom: {top_cause['cause']} (confidence {top_cause['confidence']:.2f})."
        if top_cause
        else "1. Inspect the error logs to confirm the failing component."
    )
    if verdict == "VALID":
        step2 = f"2. Apply the historical fix on a staging instance first: {fix_text or 'Follow stored incident procedure'}."
        step3 = "3. Re-run load/health checks to confirm error rates drop below threshold."
    elif verdict == "OBSOLETE":
        step2 = f"2. Do NOT apply the old fix as written ({gate_reason})."
        step3 = "3. Inspect the renamed or removed setting/function in the target version and update the fix target accordingly."
    else:
        step2 = f"2. Pause automated changes for human review ({gate_reason})."
        step3 = f"3. Compare the modified code path against the old fix ({fix_text or 'stored fix'}) before deploying."
    return f"Resolution steps:\n{cause_line}\n{step2}\n{step3}"


def _llm_resolution_steps(
    evidence: dict,
    top_rec: dict,
    target_version: str,
) -> str | None:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        return None
    model_name = _resolve_model(gemini_key)
    if not model_name:
        return None

    ranked = evidence.get("ranked_causes") or []
    top_cause = ranked[0] if ranked else {}
    prompt = (
        "You are an SRE assistant writing concise troubleshooting and resolution steps.\n"
        "STRICT RULES:\n"
        "- Do NOT change or contradict the deterministic Gate Verdict below.\n"
        "- Cite only numbers and symbols present in the facts below.\n"
        "- Output 3 short numbered steps (max 90 words total).\n\n"
        f"Target version: {target_version}\n"
        f"Log counts: errors={evidence.get('error_count', 0)}, "
        f"timeouts={evidence.get('timeout_count', 0)}, "
        f"successes={evidence.get('success_count', 0)}\n"
        f"Top estimated cause: {top_cause.get('cause', 'Unknown')} "
        f"(confidence={top_cause.get('confidence', 0.0)})\n"
        f"Matched incident: {top_rec.get('incident_id')} (from {top_rec.get('source_version')})\n"
        f"Old fix text: {top_rec.get('fix_text', '')}\n"
        f"Gate verdict (FIXED): {top_rec.get('gate_verdict')}\n"
        f"Gate diff evidence: {top_rec.get('gate_reason', '')}\n"
    )
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_name}:generateContent?key={gemini_key}"
    )
    try:
        resp = httpx.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=15.0,
        )
        resp.raise_for_status()
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        if not text or not _all_numbers_cited(text, prompt):
            return None
        return f"Resolution steps:\n{text}"
    except Exception:
        return None


def generate_explanation(
    evidence: dict,
    recommendations: list[dict],
    target_version: str | None,
) -> str:
    """Build a readable explanation and step-by-step resolution guidance.

    The gate verdict and rule-based confidence estimates are never altered.
    """
    if not target_version:
        return (
            "Target app version could not be determined from the logs. "
            "Please select a version to run compatibility gating."
        )

    ranked = evidence.get("ranked_causes") or []
    top_cause = ranked[0] if ranked else None

    parts: list[str] = [
        f"Analyzed {evidence.get('total_lines', 0)} log line(s) on {target_version} "
        f"({evidence.get('error_count', 0)} error(s), {evidence.get('warning_count', 0)} warning(s), "
        f"{evidence.get('success_count', 0)} success(es))."
    ]

    if top_cause:
        parts.append(
            f"Top estimated root cause: {top_cause['cause']} "
            f"(rule-based estimate: {top_cause['confidence']:.2f})."
        )

    if not recommendations:
        parts.append("No similar historical incidents were retrieved from the knowledge base.")
        return " ".join(parts)

    top_rec = recommendations[0]
    verdict = top_rec.get("gate_verdict", "UNKNOWN")
    inc_id = top_rec.get("incident_id", "unknown")
    src_ver = top_rec.get("source_version", "unknown")
    reason = top_rec.get("gate_reason", "")

    parts.append(
        f"Closest past incident is {inc_id} (from {src_ver}). "
        f"Version-consistency gate verdict: {verdict}. {reason} "
        "This is a suggestion only; a human must review before applying any change."
    )

    steps = _llm_resolution_steps(evidence, top_rec, target_version) or _fallback_resolution_steps(
        verdict=verdict,
        fix_text=top_rec.get("fix_text", ""),
        gate_reason=reason,
        top_cause=top_cause,
    )
    return " ".join(parts) + "\n\n" + steps
