from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

OPTIONS_DIR = Path(__file__).resolve().parents[1] / "data" / "db_options"
SUPPORTED_DB_SOFTWARE = {"postgresql", "mysql"}

_PG_OPT_RE = re.compile(r"^([a-z][a-z0-9_.-]*)\t")
_MYSQL_FLAG_RE = re.compile(r"--([a-z][a-z0-9_-]{1,})")
_MYSQL_VAR_RE = re.compile(r"^([a-z][a-z0-9_-]{1,})\s{2,}(.+)$")


@dataclass
class DbOptionGateResult:
    verdict: str  # VALID | OBSOLETE | NEEDS_REVIEW | CANNOT_COMPARE
    software: str
    from_version: str
    to_version: str
    summary: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    removed_dependencies: list[str] = field(default_factory=list)
    preserved_dependencies: list[str] = field(default_factory=list)
    changed_default_dependencies: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_db_software(software: str | None) -> str:
    sw = (software or "").strip().lower()
    if sw in ("postgresql", "postgres", "pg"):
        return "postgresql"
    if sw in ("mysql", "mariadb"):
        return "mysql"
    return sw or "unknown"


def normalize_db_version(software: str, version: str) -> str:
    sw = normalize_db_software(software)
    v = (version or "").strip().lower()
    if sw == "postgresql":
        v = re.sub(r"^(postgresql|postgres|pg)[-_]?", "", v)
        return f"pg-{v}" if v else ""
    if sw == "mysql":
        v = re.sub(r"^mysql[-_]?", "", v)
        return f"mysql-{v}" if v else ""
    return v


def normalize_option_name(name: str) -> str:
    return name.strip().lower().lstrip("-").replace("-", "_")


def parse_postgres_options(raw_text: str) -> dict[str, str]:
    """Parse `postgres --describe-config` tab-separated output into {option_name: raw_line}."""
    options: dict[str, str] = {}
    for line in raw_text.splitlines():
        m = _PG_OPT_RE.match(line)
        if m:
            opt = normalize_option_name(m.group(1))
            options[opt] = line.strip()
    return options


def parse_mysql_options(raw_text: str) -> dict[str, str]:
    """Parse `mysqld --verbose --help` flags and variables table into {normalized_option: raw_line}."""
    options: dict[str, str] = {}
    in_vars_section = False
    for line in raw_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Variables (--variable-name=value)"):
            in_vars_section = True
            continue
        if in_vars_section:
            if stripped.startswith("---") or not stripped:
                continue
            m_var = _MYSQL_VAR_RE.match(stripped)
            if m_var:
                opt = normalize_option_name(m_var.group(1))
                options[opt] = stripped
            continue

        for flag in _MYSQL_FLAG_RE.findall(stripped):
            opt = normalize_option_name(flag)
            if opt not in options:
                options[opt] = stripped
    return options


def list_available_db_versions(software: str, options_dir: Path | None = None) -> list[str]:
    sw = normalize_db_software(software)
    base = options_dir or OPTIONS_DIR
    if not base.exists() or sw not in SUPPORTED_DB_SOFTWARE:
        return []
    prefix = f"{sw}_"
    versions = []
    for p in sorted(base.glob(f"{prefix}*.txt")):
        versions.append(p.stem.removeprefix(prefix))
    return versions


def load_db_option_catalog(
    software: str,
    version: str,
    options_dir: Path | None = None,
) -> tuple[dict[str, str] | None, str | None]:
    """Return (options_dict, catalog_filename) or (None, None) if unavailable."""
    sw = normalize_db_software(software)
    norm_v = normalize_db_version(sw, version)
    base = options_dir or OPTIONS_DIR
    if sw not in SUPPORTED_DB_SOFTWARE or not norm_v:
        return None, None
    path = base / f"{sw}_{norm_v}.txt"
    if not path.exists():
        return None, None
    raw = path.read_text(encoding="utf-8", errors="replace")
    parsed = parse_postgres_options(raw) if sw == "postgresql" else parse_mysql_options(raw)
    return parsed, path.name


def diff_db_options(
    software: str,
    from_version: str,
    to_version: str,
    options_dir: Path | None = None,
) -> dict[str, Any]:
    """Compare supported configuration options between two database releases."""
    sw = normalize_db_software(software)
    if sw not in SUPPORTED_DB_SOFTWARE:
        return {
            "status": "CANNOT_COMPARE",
            "reason": f"Unsupported software '{software}'. Supported DB option catalogs: postgresql, mysql.",
            "removed": [],
            "added": [],
            "common_count": 0,
        }

    src_opts, src_file = load_db_option_catalog(sw, from_version, options_dir=options_dir)
    tgt_opts, tgt_file = load_db_option_catalog(sw, to_version, options_dir=options_dir)
    if src_opts is None or tgt_opts is None:
        avail = list_available_db_versions(sw, options_dir=options_dir)
        return {
            "status": "CANNOT_COMPARE",
            "reason": f"Missing option catalog for {sw} ({from_version} -> {to_version}). Available: {avail}",
            "removed": [],
            "added": [],
            "common_count": 0,
        }

    src_keys = set(src_opts.keys())
    tgt_keys = set(tgt_opts.keys())
    return {
        "status": "OK",
        "software": sw,
        "from_version": normalize_db_version(sw, from_version),
        "to_version": normalize_db_version(sw, to_version),
        "from_catalog": src_file,
        "to_catalog": tgt_file,
        "removed": sorted(src_keys - tgt_keys),
        "added": sorted(tgt_keys - src_keys),
        "common_count": len(src_keys & tgt_keys),
    }


def parse_db_option_dependency(dep: str) -> tuple[str, str | None] | None:
    """Parse 'db_option:<option_name>@<software>' into (normalized_option, software)."""
    raw = dep.strip()
    if not raw.startswith("db_option:"):
        return None
    body = raw.removeprefix("db_option:")
    if "@" in body:
        opt_part, sw_part = body.split("@", 1)
        return normalize_option_name(opt_part), normalize_db_software(sw_part)
    return normalize_option_name(body), None


def extract_option_default(software: str, raw_entry: str | None) -> str | None:
    """Extract the default value string from a parsed catalog entry, or None if unavailable."""
    if not raw_entry:
        return None
    sw = normalize_db_software(software)
    if sw == "postgresql":
        cols = raw_entry.split("\t")
        return cols[4].strip() if len(cols) >= 5 else None
    if sw == "mysql":
        m = _MYSQL_VAR_RE.match(raw_entry.strip())
        return m.group(2).strip() if m else None
    return None


def gate_db_option_fix(
    software: str,
    from_version: str,
    to_version: str,
    dependencies: list[str],
    options_dir: Path | None = None,
    check_default_change: bool = True,
) -> DbOptionGateResult:
    """Verify whether a historical DB fix's `db_option` dependencies still exist in the target release."""
    sw = normalize_db_software(software)
    norm_from = normalize_db_version(sw, from_version)
    norm_to = normalize_db_version(sw, to_version)

    if sw not in SUPPORTED_DB_SOFTWARE:
        return DbOptionGateResult(
            verdict="CANNOT_COMPARE",
            software=sw,
            from_version=from_version,
            to_version=to_version,
            summary=f"Cannot compare versions for unsupported software '{software}'.",
        )

    src_opts, src_file = load_db_option_catalog(sw, from_version, options_dir=options_dir)
    tgt_opts, tgt_file = load_db_option_catalog(sw, to_version, options_dir=options_dir)
    if src_opts is None or tgt_opts is None:
        avail = list_available_db_versions(sw, options_dir=options_dir)
        return DbOptionGateResult(
            verdict="CANNOT_COMPARE",
            software=sw,
            from_version=norm_from or from_version,
            to_version=norm_to or to_version,
            summary=f"Cannot compare {sw} {from_version} -> {to_version}: release option catalog unavailable (available: {avail}).",
        )

    db_deps: list[str] = []
    for d in dependencies or []:
        parsed = parse_db_option_dependency(d)
        if parsed is not None:
            opt_name, dep_sw = parsed
            if dep_sw is None or dep_sw == sw:
                db_deps.append(opt_name)

    if not db_deps:
        return DbOptionGateResult(
            verdict="NEEDS_REVIEW",
            software=sw,
            from_version=norm_from,
            to_version=norm_to,
            summary="No db_option dependencies declared for this fix; manual review required.",
        )

    evidence: list[dict[str, Any]] = []
    removed: list[str] = []
    preserved: list[str] = []
    changed_defaults: list[str] = []
    change_notes: list[str] = []

    for opt in db_deps:
        in_src = opt in src_opts
        in_tgt = opt in tgt_opts
        if not in_tgt:
            removed.append(opt)
            evidence.append({
                "option": opt,
                "status": "REMOVED" if in_src else "ABSENT_IN_TARGET",
                "from_catalog": src_file,
                "to_catalog": tgt_file,
                "from_entry": src_opts.get(opt, "not listed"),
                "to_entry": None,
            })
            continue

        src_def = extract_option_default(sw, src_opts.get(opt)) if in_src else None
        tgt_def = extract_option_default(sw, tgt_opts.get(opt))
        if (
            check_default_change
            and in_src
            and src_def is not None
            and tgt_def is not None
            and src_def != tgt_def
        ):
            old_disp = src_def if src_def != "" else "''"
            new_disp = tgt_def if tgt_def != "" else "''"
            detail = f"default {old_disp} -> {new_disp}"
            changed_defaults.append(opt)
            change_notes.append(f"{opt} ({detail})")
            evidence.append({
                "option": opt,
                "status": "DEFAULT_CHANGED",
                "default_change": detail,
                "from_default": src_def,
                "to_default": tgt_def,
                "from_catalog": src_file,
                "to_catalog": tgt_file,
                "from_entry": src_opts.get(opt, "not listed"),
                "to_entry": tgt_opts[opt],
            })
        else:
            preserved.append(opt)
            evidence.append({
                "option": opt,
                "status": "PRESENT",
                "from_default": src_def,
                "to_default": tgt_def,
                "from_catalog": src_file,
                "to_catalog": tgt_file,
                "from_entry": src_opts.get(opt, "not listed"),
                "to_entry": tgt_opts[opt],
            })

    if removed:
        return DbOptionGateResult(
            verdict="OBSOLETE",
            software=sw,
            from_version=norm_from,
            to_version=norm_to,
            summary=f"Fix is OBSOLETE on {sw} {norm_to}: option(s) {removed} no longer accepted (checked {src_file} vs {tgt_file}).",
            evidence=evidence,
            removed_dependencies=removed,
            preserved_dependencies=preserved,
            changed_default_dependencies=changed_defaults,
        )

    if changed_defaults:
        return DbOptionGateResult(
            verdict="NEEDS_REVIEW",
            software=sw,
            from_version=norm_from,
            to_version=norm_to,
            summary=f"Fix NEEDS_REVIEW on {sw} {norm_to}: default changed for {', '.join(change_notes)} (checked {src_file} vs {tgt_file}).",
            evidence=evidence,
            removed_dependencies=[],
            preserved_dependencies=preserved,
            changed_default_dependencies=changed_defaults,
        )

    return DbOptionGateResult(
        verdict="VALID",
        software=sw,
        from_version=norm_from,
        to_version=norm_to,
        summary=f"Fix is VALID on {sw} {norm_to}: all {len(preserved)} db_option dependency(ies) accepted with unchanged defaults in {tgt_file}.",
        evidence=evidence,
        removed_dependencies=[],
        preserved_dependencies=preserved,
        changed_default_dependencies=[],
    )
