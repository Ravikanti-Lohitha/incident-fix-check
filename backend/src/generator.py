def generate_explanation(
    evidence: dict,
    recommendations: list[dict],
    target_version: str | None,
) -> str:
    """Build a deterministic, template-based explanation strictly from evidence and gate output.

    Never alters the gate verdict or confidence estimates.
    """
    if not target_version:
        return "Target app version could not be determined from the logs. Please select a version to run compatibility gating."

    ranked = evidence.get("ranked_causes") or []
    top_cause = ranked[0] if ranked else None

    parts: list[str] = []
    parts.append(
        f"Analyzed {evidence.get('total_lines', 0)} log line(s) on {target_version} "
        f"({evidence.get('error_count', 0)} error(s), {evidence.get('warning_count', 0)} warning(s), "
        f"{evidence.get('success_count', 0)} success(es))."
    )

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
    return " ".join(parts)