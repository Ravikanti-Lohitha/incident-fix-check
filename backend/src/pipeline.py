import json
from collections.abc import Iterable

from backend.src.database import get_all_incidents, seed_incidents
from backend.src.evidence import extract_evidence
from backend.src.gate import evaluate_fix_compatibility
from backend.src.generator import generate_explanation
from backend.src.log_adapters import detect_software_format
from backend.src.parser import detect_version, mask_sensitive, parse_logs
from backend.src.retriever import HybridRetriever
from backend.src.root_cause import rank_root_causes
from backend.src.version_gate_v2 import evaluate_version_gate, normalize_software_name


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
    priority = [
        l for l in lines
        if any(tag in l.upper() for tag in ("ERROR", "FATAL", "PANIC", "WARNING", "422", "500", "TIMEOUT", "DEADLOCK", "DENIED"))
    ]
    selected = priority[:5] if priority else lines[:5]
    return " ".join(selected)


def _infer_incident_software(inc_meta: dict, hit: dict) -> str:
    sw = str(inc_meta.get("software") or hit.get("software") or "").strip().lower()
    if sw:
        return normalize_software_name(sw)
    ver = str(inc_meta.get("app_version") or hit.get("app_version") or "").lower()
    if ver.startswith("pg-"):
        return "postgresql"
    if ver.startswith("mysql-"):
        return "mysql"
    return "demo_app"


def analyze_incident(
    raw_logs: str,
    target_version: str | None = None,
    top_k: int = 3,
    mode: str = "hybrid",
    software: str | None = None,
    exclude_incident_ids: Iterable[str] | None = None,
) -> dict:
    """Run log-adapter -> root-cause ranking -> version detect -> hybrid retrieval -> multi-software gate -> explanation."""
    seed_incidents()

    lines = [line for line in raw_logs.splitlines() if line.strip()]
    detected_sw = detect_software_format(raw_logs, software_hint=software)
    norm_sw = normalize_software_name(software) if (software and software.strip().lower() != "auto") else detected_sw

    version_info = detect_version(lines)
    parsed = parse_logs(raw_logs)
    evidence = extract_evidence(raw_logs).to_dict()

    excluded = set(exclude_incident_ids) if exclude_incident_ids else set()
    retriever = HybridRetriever()
    root_cause = rank_root_causes(
        raw_logs,
        retriever=retriever,
        exclude_incident_ids=excluded,
    )
    root_cause_dict = root_cause.to_dict()

    resolved_target = (
        target_version.strip()
        if isinstance(target_version, str) and target_version.strip()
        else version_info.get("version")
    )

    # Never guess a version if none was detected or multiple versions were found;
    # still return the root-cause diagnosis immediately so the user gets value without version tags.
    if not resolved_target:
        found = version_info.get("versions_found") or []
        if len(found) > 1:
            reason = f"Multiple app versions detected in logs ({', '.join(found)}). Please select the target version."
        elif norm_sw == "postgresql":
            reason = "PostgreSQL logs detected without a version tag. Root cause ranked above; select a PostgreSQL release (e.g. pg-14, pg-16) to run version-checked fix verification."
        elif norm_sw == "mysql":
            reason = "MySQL logs detected without a version tag. Root cause ranked above; select a MySQL release (e.g. mysql-8.0, mysql-8.4) to run version-checked fix verification."
        else:
            reason = "No [app=...] version tag found in logs. Root cause ranked above; specify the target version to verify fix compatibility."
        return {
            "status": "needs_user_choice",
            "message": reason,
            "detected_software": norm_sw,
            "detected_version": version_info,
            "target_version": None,
            "root_cause_analysis": root_cause_dict,
            "query_used": _build_query_from_logs(raw_logs),
            "parsed_line_count": len(lines),
            "parsed_templates": len(parsed.get("templates", [])) if isinstance(parsed, dict) else 0,
            "evidence": evidence,
            "explanation": generate_explanation(evidence, [], None),
            "recommendations": [],
        }

    query = _build_query_from_logs(raw_logs)

    # Fetch extra candidates and prefer matching-software incidents when available
    raw_hits = retriever.search(
        query,
        top_k=max(top_k * 4, 12),
        mode=mode,
        exclude_incident_ids=excluded,
    )
    meta_by_id = {inc["incident_id"]: inc for inc in get_all_incidents()}

    same_sw_hits = []
    other_hits = []
    for h in raw_hits:
        inc_meta = meta_by_id.get(h.get("incident_id", ""), {})
        inc_sw = _infer_incident_software(inc_meta, h)
        if norm_sw in ("demo_app", "postgresql", "mysql") and inc_sw == norm_sw:
            same_sw_hits.append((h, inc_meta, inc_sw))
        else:
            other_hits.append((h, inc_meta, inc_sw))

    selected_hits = (same_sw_hits + other_hits)[:top_k]

    recommendations = []
    for hit, inc_meta, inc_sw in selected_hits:
        raw_deps = hit.get("fix_dependencies") or inc_meta.get("fix_dependencies") or inc_meta.get("dependencies") or []
        deps = _normalize_dependencies(raw_deps)
        src_ver = hit.get("app_version") or inc_meta.get("app_version") or ""

        if norm_sw == "demo_app" and inc_sw == "demo_app":
            gate = evaluate_fix_compatibility(
                source_version=src_ver,
                target_version=resolved_target,
                fix_dependencies=deps,
            )
            gate_verdict = gate.verdict
            gate_reason = gate.reason
            gate_method = "ast_symbol_diff"
            checked_deps = gate.checked_dependencies
            gate_evidence = []
        else:
            ugate = evaluate_version_gate(
                software=norm_sw,
                from_version=src_ver,
                to_version=resolved_target,
                dependencies=deps,
            )
            gate_verdict = ugate.verdict
            gate_reason = ugate.summary
            gate_method = ugate.method
            checked_deps = deps
            gate_evidence = ugate.evidence

        recommendations.append(
            {
                "incident_id": hit["incident_id"],
                "software": inc_sw,
                "cause_class": inc_meta.get("cause_class", ""),
                "source_version": src_ver,
                "symptom": hit.get("symptom", ""),
                "root_cause": hit.get("root_cause", ""),
                "fix_text": hit.get("fix_text", ""),
                "retrieval_mode": hit.get("retrieval_mode", mode),
                "retrieval_score": round(float(hit.get("score", 0.0)), 4),
                "gate_verdict": gate_verdict,
                "gate_reason": gate_reason,
                "gate_method": gate_method,
                "checked_dependencies": checked_deps,
                "gate_evidence": gate_evidence,
            }
        )

    explanation = generate_explanation(evidence, recommendations, resolved_target)

    return {
        "status": "ok",
        "detected_software": norm_sw,
        "detected_version": version_info,
        "target_version": resolved_target,
        "root_cause_analysis": root_cause_dict,
        "query_used": query,
        "parsed_line_count": len(lines),
        "parsed_templates": len(parsed.get("templates", [])) if isinstance(parsed, dict) else 0,
        "evidence": evidence,
        "explanation": explanation,
        "recommendations": recommendations,
    }
