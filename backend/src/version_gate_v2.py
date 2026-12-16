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
    """Delegate demo_app version checks to the existing AST diff engine."""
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
        from backend.src import diff as diff_mod
        diff_fn = getattr(diff_mod, "compute_version_diff", None)
        if diff_fn is None:
            raise RuntimeError("compute_version_diff not available")

        diff_res = diff_fn(from_version, to_version)
        if hasattr(diff_res, "__dict__"):
            diff_dict = dict(diff_res.__dict__)
        elif isinstance(diff_res, dict):
            diff_dict = diff_res
        else:
            diff_dict = {}

        if diff_dict.get("error"):
            return UnifiedGateResult(
                verdict="NEEDS_REVIEW",
                method="ast_symbol_diff",
                software="demo_app",
                from_version=from_version,
                to_version=to_version,
                summary=f"AST diff failed ({diff_dict['error']}); manual review required.",
            )

        removed_keys = set(diff_dict.get("removed_config_keys", []) or [])
        removed_funcs = set(diff_dict.get("removed_functions", []) or [])
        modified_funcs = set(diff_dict.get("modified_functions", []) or [])
        removed_classes = set(diff_dict.get("removed_classes", []) or [])
        modified_classes = set(diff_dict.get("modified_classes", []) or [])
        removed_routes = set(diff_dict.get("removed_routes", []) or [])
        modified_routes = set(diff_dict.get("modified_routes", []) or [])

        # Also inspect nested symbol lists if diff_dict groups them under 'changes'
        for ch in diff_dict.get("changes", []) or []:
            cdict = ch.__dict__ if hasattr(ch, "__dict__") else (ch if isinstance(ch, dict) else {})
            ctype = str(cdict.get("change_type", cdict.get("status", ""))).lower()
            kind = str(cdict.get("symbol_type", cdict.get("kind", ""))).lower()
            sym = str(cdict.get("symbol", cdict.get("name", ""))).strip()
            if not sym:
                continue
            if "remove" in ctype or "delete" in ctype or "rename" in ctype:
                if "config" in kind or "key" in kind:
                    removed_keys.add(sym)
                elif "route" in kind:
                    removed_routes.add(sym)
                elif "class" in kind:
                    removed_classes.add(sym)
                else:
                    removed_funcs.add(sym)
            elif "modif" in ctype or "chang" in ctype:
                if "route" in kind:
                    modified_routes.add(sym)
                elif "class" in kind:
                    modified_classes.add(sym)
                else:
                    modified_funcs.add(sym)

        removed: list[str] = []
        needs_review: list[str] = []
        preserved: list[str] = []
        evidence: list[dict[str, Any]] = []

        for dep in dependencies:
            dep_type, symbol, fpath = _parse_demo_dependency(dep)
            if dep_type == "config_key" and symbol in removed_keys:
                removed.append(dep)
                evidence.append({"dependency": dep, "status": "REMOVED", "symbol": symbol, "file": fpath})
            elif dep_type == "function" and symbol in removed_funcs:
                removed.append(dep)
                evidence.append({"dependency": dep, "status": "REMOVED", "symbol": symbol, "file": fpath})
            elif dep_type == "class" and symbol in removed_classes:
                removed.append(dep)
                evidence.append({"dependency": dep, "status": "REMOVED", "symbol": symbol, "file": fpath})
            elif dep_type == "route" and symbol in removed_routes:
                removed.append(dep)
                evidence.append({"dependency": dep, "status": "REMOVED", "symbol": symbol, "file": fpath})
            elif (
                (dep_type == "function" and symbol in modified_funcs)
                or (dep_type == "class" and symbol in modified_classes)
                or (dep_type == "route" and symbol in modified_routes)
            ):
                needs_review.append(dep)
                evidence.append({"dependency": dep, "status": "MODIFIED", "symbol": symbol, "file": fpath})
            else:
                preserved.append(dep)
                evidence.append({"dependency": dep, "status": "UNCHANGED", "symbol": symbol, "file": fpath})

        if removed:
            return UnifiedGateResult(
                verdict="OBSOLETE",
                method="ast_symbol_diff",
                software="demo_app",
                from_version=from_version,
                to_version=to_version,
                summary=f"Fix is OBSOLETE on demo_app {to_version}: removed symbol(s) {removed}.",
                evidence=evidence,
                removed_dependencies=removed,
                preserved_dependencies=preserved,
            )
        if needs_review:
            return UnifiedGateResult(
                verdict="NEEDS_REVIEW",
                method="ast_symbol_diff",
                software="demo_app",
                from_version=from_version,
                to_version=to_version,
                summary=f"Fix NEEDS_REVIEW on demo_app {to_version}: modified symbol(s) {needs_review}.",
                evidence=evidence,
                preserved_dependencies=preserved,
            )
        return UnifiedGateResult(
            verdict="VALID",
            method="ast_symbol_diff",
            software="demo_app",
            from_version=from_version,
            to_version=to_version,
            summary=f"Fix is VALID on demo_app {to_version}: all {len(preserved)} symbol dependency(ies) unchanged.",
            evidence=evidence,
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
        from backend.src.diff import compute_version_diff
        res = compute_version_diff(from_version or "", to_version or "")
        return res.__dict__ if hasattr(res, "__dict__") else dict(res)
    return {
        "status": "CANNOT_COMPARE",
        "reason": f"Unsupported software '{software}'.",
    }
