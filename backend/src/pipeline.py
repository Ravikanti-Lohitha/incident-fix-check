import json

from backend.src.database import seed_incidents
from backend.src.evidence import extract_evidence
from backend.src.gate import evaluate_fix_compatibility
from backend.src.generator import generate_explanation
from backend.src.parser import detect_version, mask_sensitive, parse_logs
from backend.src.retriever import HybridRetriever


def _normalize_dependencies(raw_deps) -> list[str]:
    if isinstance(raw_deps, list):
        return [str(d) for d in raw_deps]
    if isinstance(raw_deps, str) and raw_deps.strip():
        try:
            parsed = json.loads(raw_deps)
            if isinstance(parsed, list):
                return [str(d) for d in parsed]
        except json.JSONDecodeError:
            return [d.strip() for d in raw_deps.split(",") if d.strip()]
    return []


def _build_query_from_logs(raw_logs: str) -> str:
    lines = [mask_sensitive(line.strip()) for line in raw_logs.splitlines() if line.strip()]
    priority = [l for l in lines if any(tag in l.upper() for tag in ("ERROR", "WARNING", "422", "500", "TIMEOUT"))]
    selected = priority[:5] if priority else lines[:5]
    return " ".join(selected)


def analyze_incident(
    raw_logs: str,
    target_version: str | None = None,
    top_k: int = 3,
    mode: str = "hybrid",
) -> dict:
    """Run parse -> version detect -> evidence -> hybrid retrieval -> gate -> explanation."""
    seed_incidents()

    lines = [line for line in raw_logs.splitlines() if line.strip()]
    version_info = detect_version(lines)
    parsed = parse_logs(raw_logs)
    evidence = extract_evidence(raw_logs).to_dict()

    resolved_target = (
        target_version.strip()
        if isinstance(target_version, str) and target_version.strip()
        else version_info.get("version")
    )

    # Never guess a version if none was detected or multiple versions were found
    if not resolved_target:
        found = version_info.get("versions_found") or []
        reason = (
            f"Multiple app versions detected in logs ({', '.join(found)}). Please select the target version."
            if len(found) > 1
            else "No [app=...] version tag found in logs. Please specify the target version."
        )
        return {
            "status": "needs_user_choice",
            "message": reason,
            "detected_version": version_info,
            "target_version": None,
            "query_used": _build_query_from_logs(raw_logs),
            "parsed_line_count": len(lines),
            "parsed_templates": len(parsed.get("templates", [])) if isinstance(parsed, dict) else 0,
            "evidence": evidence,
            "explanation": generate_explanation(evidence, [], None),
            "recommendations": [],
        }

    query = _build_query_from_logs(raw_logs)

    retriever = HybridRetriever()
    hits = retriever.search(query, top_k=top_k, mode=mode)

    recommendations = []
    for hit in hits:
        deps = _normalize_dependencies(hit.get("fix_dependencies", []))
        gate = evaluate_fix_compatibility(
            source_version=hit["app_version"],
            target_version=resolved_target,
            fix_dependencies=deps,
        )
        recommendations.append(
            {
                "incident_id": hit["incident_id"],
                "source_version": hit["app_version"],
                "symptom": hit.get("symptom", ""),
                "root_cause": hit.get("root_cause", ""),
                "fix_text": hit.get("fix_text", ""),
                "retrieval_mode": hit.get("retrieval_mode", mode),
                "retrieval_score": round(float(hit.get("score", 0.0)), 4),
                "gate_verdict": gate.verdict,
                "gate_reason": gate.reason,
                "checked_dependencies": gate.checked_dependencies,
            }
        )

    explanation = generate_explanation(evidence, recommendations, resolved_target)

    return {
        "status": "ok",
        "detected_version": version_info,
        "target_version": resolved_target,
        "query_used": query,
        "parsed_line_count": len(lines),
        "parsed_templates": len(parsed.get("templates", [])) if isinstance(parsed, dict) else 0,
        "evidence": evidence,
        "explanation": explanation,
        "recommendations": recommendations,
    }