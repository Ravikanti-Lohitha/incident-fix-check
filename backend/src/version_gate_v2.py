from __future__ import annotations

import inspect
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from backend.src.db_options import (
    SUPPORTED_DB_SOFTWARE,
    diff_db_options,
    gate_db_option_fix,
    normalize_db_software,
)

SUPPORTED_SOFTWARE = {"demo_app", "postgresql", "mysql"}


@dataclass
class UnifiedGateResult:
    verdict: str  # VALID | OBSOLETE | NEEDS_REVIEW | CANNOT_COMPARE
    method: str  # ast_symbol_diff | db_option_catalog | unsupported
    software: str
    from_version: str
    to_version: str
    summary: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    removed_dependencies: list[str] = field(default_factory=list)
    preserved_dependencies: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_software_name(software: str | None) -> str:
    raw = (software or "").strip().lower()
    if raw in ("demo_app", "demo", "fastapi", "python"):
        return "demo_app"
    if raw in ("postgresql", "postgres", "pg"):
        return "postgresql"
    if raw in ("mysql", "mariadb"):
        return "mysql"
    return raw or "unknown"


def _parse_demo_dependency(dep: str) -> tuple[str, str, str]:
    """Parse 'type:symbol@path' into (dep_type, symbol, file_path)."""
    dep_type = "config_key"
    rest = dep.strip()
    if ":" in rest:
        dep_type, rest = rest.split(":", 1)
    if "@" in rest:
        symbol, file_path = rest.split("@", 1)
    else:
        symbol, file_path = rest, ""
    return dep_type.strip(), symbol.strip(), file_path.strip()


def _run_demo_app_ast_gate(
    from_version: str,
    to_version: str,
    dependencies: list[str],
) -> UnifiedGateResult:
    """Delegate demo_app version checks to backend.src.gate.evaluate_fix_compatibility."""
    if not dependencies:
        return UnifiedGateResult(
            verdict="NEEDS_REVIEW",
            method="ast_symbol_diff",
            software="demo_app",
            from_version=from_version,
            to_version=to_version,
            summary="No code or config dependencies declared for this fix; manual review required.",
        )

    if from_version.strip() == to_version.strip():
        return UnifiedGateResult(
            verdict="VALID",
            method="ast_symbol_diff",
            software="demo_app",
            from_version=from_version,
            to_version=to_version,
            summary=f"Source and target versions match ({to_version}); declared dependencies remain valid.",
            preserved_dependencies=list(dependencies),
            evidence=[{"dependency": d, "status": "SAME_VERSION"} for d in dependencies],
        )

    try:
        from backend.src.change_diff import compute_version_diff
        from backend.src.gate import evaluate_fix_compatibility

        diff_sig = inspect.signature(compute_version_diff)
        if "repo_path" in diff_sig.parameters:
            diff_res = compute_version_diff(from_version, to_version, repo_path=Path.cwd())
        else:
            diff_res = compute_version_diff(from_version, to_version)

        gate_sig = inspect.signature(evaluate_fix_compatibility)
        kwargs: dict[str, Any] = {}
        for name in gate_sig.parameters:
            if name in ("dependencies", "fix_dependencies", "deps"):
                kwargs[name] = dependencies
            elif name in ("diff", "version_diff", "diff_result"):
                kwargs[name] = diff_res
            elif name in ("from_version", "old_version", "source_version", "incident_version"):
                kwargs[name] = from_version
            elif name in ("to_version", "new_version", "target_version", "current_version"):
                kwargs[name] = to_version

        gate_res = evaluate_fix_compatibility(**kwargs)
        verdict = str(getattr(gate_res, "verdict", getattr(gate_res, "status", "NEEDS_REVIEW"))).upper()
        if verdict not in ("VALID", "OBSOLETE", "NEEDS_REVIEW", "CANNOT_COMPARE"):
            verdict = "NEEDS_REVIEW"
        reason = str(getattr(gate_res, "reason", getattr(gate_res, "summary", f"AST gate verdict: {verdict}")))
        raw_ev = getattr(gate_res, "evidence", getattr(gate_res, "details", []))
        evidence = raw_ev if isinstance(raw_ev, list) else ([{"detail": raw_ev}] if raw_ev else [])
        removed = list(getattr(gate_res, "obsolete_dependencies", getattr(gate_res, "removed_dependencies", [])) or [])
        if verdict == "OBSOLETE" and not removed:
            removed = list(dependencies)
        preserved = [d for d in dependencies if d not in removed] if verdict == "VALID" else []

        return UnifiedGateResult(
            verdict=verdict,
            method="ast_symbol_diff",
            software="demo_app",
            from_version=from_version,
            to_version=to_version,
            summary=reason,
            evidence=evidence,
            removed_dependencies=removed,
            preserved_dependencies=preserved,
        )
    except Exception as exc:
        return UnifiedGateResult(
            verdict="NEEDS_REVIEW",
            method="ast_symbol_diff",
            software="demo_app",
            from_version=from_version,
            to_version=to_version,
            summary=f"Static AST diff unavailable ({exc}); manual review required.",
        )


def evaluate_version_gate(
    software: str | None,
    from_version: str | None,
    to_version: str | None,
    dependencies: list[str] | None,
    options_dir: Path | None = None,
) -> UnifiedGateResult:
    """Unified version-consistency gate across demo_app (AST), PostgreSQL, and MySQL (db_option)."""
    sw = normalize_software_name(software)
    src_v = (from_version or "").strip()
    tgt_v = (to_version or "").strip()
    deps = [d.strip() for d in (dependencies or []) if d and d.strip()]

    if sw not in SUPPORTED_SOFTWARE:
        return UnifiedGateResult(
            verdict="CANNOT_COMPARE",
            method="unsupported",
            software=sw,
            from_version=src_v,
            to_version=tgt_v,
            summary=(
                f"Cannot compare versions for unsupported software '{software or 'unknown'}'. "
                "Supported software: demo_app (Python AST), postgresql, mysql (CLI option catalogs)."
            ),
        )

    if not src_v or not tgt_v:
        return UnifiedGateResult(
            verdict="CANNOT_COMPARE",
            method="db_option_catalog" if sw in SUPPORTED_DB_SOFTWARE else "ast_symbol_diff",
            software=sw,
            from_version=src_v,
            to_version=tgt_v,
            summary=f"Cannot compare versions for {sw}: both source and target versions are required.",
        )

    if sw in SUPPORTED_DB_SOFTWARE:
        db_res = gate_db_option_fix(
            software=sw,
            from_version=src_v,
            to_version=tgt_v,
            dependencies=deps,
            options_dir=options_dir,
        )
        return UnifiedGateResult(
            verdict=db_res.verdict,
            method="db_option_catalog",
            software=db_res.software,
            from_version=db_res.from_version,
            to_version=db_res.to_version,
            summary=db_res.summary,
            evidence=db_res.evidence,
            removed_dependencies=db_res.removed_dependencies,
            preserved_dependencies=db_res.preserved_dependencies,
        )

    return _run_demo_app_ast_gate(from_version=src_v, to_version=tgt_v, dependencies=deps)


def compare_software_versions(
    software: str | None,
    from_version: str | None,
    to_version: str | None,
    options_dir: Path | None = None,
) -> dict[str, Any]:
    """Return a structured diff summary between two releases for UI and API consumption."""
    sw = normalize_software_name(software)
    if sw in SUPPORTED_DB_SOFTWARE:
        return diff_db_options(sw, from_version or "", to_version or "", options_dir=options_dir)
    if sw == "demo_app":
        from backend.src.change_diff import compute_version_diff
        res = compute_version_diff(from_version or "", to_version or "")
        return res.__dict__ if hasattr(res, "__dict__") else dict(res)
    return {
        "status": "CANNOT_COMPARE",
        "reason": f"Unsupported software '{software}'.",
    }
