from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

_VERSION_TAG_RE = re.compile(r"\[app=(v\d+\.\d+(?:\.\d+)?)\]", re.IGNORECASE)

# PostgreSQL: 2026-12-16 09:00:05.123 UTC [105] FATAL:  remaining connection slots...
_PG_LINE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:\s+[A-Z]{2,5})?)\s+"
    r"\[(?P<pid>\d+)\]\s+"
    r"(?P<level>DEBUG\d*|INFO|NOTICE|WARNING|ERROR|LOG|FATAL|PANIC|DETAIL|HINT|STATEMENT):\s*"
    r"(?P<msg>.*)$"
)

# MySQL 8.0 / 5.7: 2026-12-16T09:15:02.123456Z 22 [ERROR] [MY-012132] [InnoDB] Deadlock found...
_MYSQL_LINE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?)\s+"
    r"(?P<tid>\d+)\s+"
    r"\[(?P<level>Note|Warning|ERROR|System|Information)\]\s*"
    r"(?:\[(?P<code>MY-\d+)\]\s*)?"
    r"(?:\[(?P<subsys>[^\]]+)\]\s*)?"
    r"(?P<msg>.*)$"
)

# Demo app: 2026-12-16 09:25:02 ERROR [app=v2.0] Payment failed...
_DEMO_LINE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)\s+"
    r"(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\s+"
    r"(?:\[app=(?P<ver>v\d+\.\d+(?:\.\d+)?)\]\s+)?"
    r"(?P<msg>.*)$",
    re.IGNORECASE,
)

# Generic timestamp + level fallback
_GENERIC_LINE_RE = re.compile(
    r"^(?:(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|\s+[A-Z]{2,5})?)\s+)?"
    r"(?:\[?(?P<level>DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|FATAL|PANIC|CRITICAL)\]?:?\s+)?"
    r"(?P<msg>.+)$",
    re.IGNORECASE,
)


@dataclass
class ParsedLogEntry:
    raw: str
    software: str
    timestamp: str | None
    level: str
    message: str
    app_version: str | None = None
    error_code: str | None = None
    subsystem: str | None = None
    process_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_software_format(raw_logs: str, software_hint: str | None = None) -> str:
    """Detect whether raw logs come from demo_app, postgresql, mysql, or generic software."""
    if software_hint:
        hint = software_hint.strip().lower()
        if hint in ("postgresql", "postgres", "pg"):
            return "postgresql"
        if hint in ("mysql", "mariadb"):
            return "mysql"
        if hint in ("demo_app", "demo", "fastapi"):
            return "demo_app"

    lines = [ln.strip() for ln in raw_logs.splitlines() if ln.strip()]
    if not lines:
        return "generic"

    pg_hits = sum(1 for ln in lines if _PG_LINE_RE.match(ln))
    my_hits = sum(1 for ln in lines if _MYSQL_LINE_RE.match(ln))
    demo_hits = sum(1 for ln in lines if _VERSION_TAG_RE.search(ln))

    if demo_hits > 0:
        return "demo_app"
    if pg_hits > 0 and pg_hits >= my_hits:
        return "postgresql"
    if my_hits > 0:
        return "mysql"
    if any("innodb" in ln.lower() or "[my-" in ln.lower() or "mysqld" in ln.lower() for ln in lines):
        return "mysql"
    if any("postgres" in ln.lower() or "remaining connection slots" in ln.lower() or "statement timeout" in ln.lower() for ln in lines):
        return "postgresql"
    return "generic"


def parse_log_line(line: str, software_hint: str | None = None) -> ParsedLogEntry:
    """Parse a single PostgreSQL, MySQL, demo_app, or generic log line into structured fields."""
    raw = line.strip()
    if not raw:
        return ParsedLogEntry(raw="", software=software_hint or "generic", timestamp=None, level="INFO", message="")

    m_pg = _PG_LINE_RE.match(raw)
    if m_pg and (not software_hint or software_hint.lower() in ("postgresql", "postgres", "pg")):
        return ParsedLogEntry(
            raw=raw,
            software="postgresql",
            timestamp=m_pg.group("ts"),
            level=m_pg.group("level").upper(),
            message=m_pg.group("msg").strip(),
            process_id=m_pg.group("pid"),
        )

    m_my = _MYSQL_LINE_RE.match(raw)
    if m_my and (not software_hint or software_hint.lower() in ("mysql", "mariadb")):
        return ParsedLogEntry(
            raw=raw,
            software="mysql",
            timestamp=m_my.group("ts"),
            level=m_my.group("level").upper(),
            message=m_my.group("msg").strip(),
            error_code=m_my.group("code"),
            subsystem=m_my.group("subsys"),
            process_id=m_my.group("tid"),
        )

    m_demo = _DEMO_LINE_RE.match(raw)
    if m_demo and (m_demo.group("ver") or (software_hint and software_hint.lower() == "demo_app")):
        return ParsedLogEntry(
            raw=raw,
            software="demo_app",
            timestamp=m_demo.group("ts"),
            level=m_demo.group("level").upper(),
            message=m_demo.group("msg").strip(),
            app_version=m_demo.group("ver"),
        )

    m_gen = _GENERIC_LINE_RE.match(raw)
    if m_gen:
        ver_match = _VERSION_TAG_RE.search(raw)
        sw = software_hint.lower() if software_hint else ("demo_app" if ver_match else "generic")
        return ParsedLogEntry(
            raw=raw,
            software=sw,
            timestamp=m_gen.group("ts"),
            level=(m_gen.group("level") or "INFO").upper(),
            message=m_gen.group("msg").strip(),
            app_version=ver_match.group(1) if ver_match else None,
        )

    return ParsedLogEntry(raw=raw, software=software_hint or "generic", timestamp=None, level="INFO", message=raw)


_LEADING_TS_RE = re.compile(
    r"^\s*(?:\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}|[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})"
)


def _is_server_timestamped_line(line: str, software: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if software == "postgresql":
        return bool(_PG_LINE_RE.match(stripped))
    if software == "mysql":
        return bool(_MYSQL_LINE_RE.match(stripped))
    if software == "demo_app":
        return bool(_DEMO_LINE_RE.match(stripped))
    return bool(_LEADING_TS_RE.match(stripped))


def preprocess_logs(
    raw_logs: str,
    software_hint: str | None = None,
    preprocess: str = "v1",
) -> str:
    """Optionally drop container init/entrypoint lines before the first server timestamped line.

    preprocess="v1": return raw_logs unchanged (legacy behavior).
    preprocess="v2": drop leading lines before the first adapter-matched timestamped server
        log line (or before the first leading timestamp for generic logs). If no line matches,
        return raw_logs unchanged so entrypoint-only failures are preserved.
    """
    if preprocess == "v1":
        return raw_logs
    if preprocess != "v2":
        raise ValueError(f"Unsupported preprocess mode: {preprocess!r}. Use 'v1' or 'v2'.")
    if not raw_logs:
        return raw_logs

    detected_sw = detect_software_format(raw_logs, software_hint=software_hint)
    lines = raw_logs.splitlines()
    first_idx = next(
        (idx for idx, ln in enumerate(lines) if _is_server_timestamped_line(ln, detected_sw)),
        None,
    )
    if first_idx is None or first_idx == 0:
        return raw_logs
    return "\n".join(lines[first_idx:])


def normalize_logs_for_analysis(
    raw_logs: str,
    software_hint: str | None = None,
    preprocess: str = "v1",
) -> dict[str, Any]:
    """Parse multi-line logs into normalized entries, detected software, and version tags."""
    detected_sw = detect_software_format(raw_logs, software_hint=software_hint)
    cleaned_logs = preprocess_logs(raw_logs, software_hint=detected_sw, preprocess=preprocess)
    entries = [parse_log_line(ln, software_hint=detected_sw) for ln in cleaned_logs.splitlines() if ln.strip()]
    versions = sorted({e.app_version for e in entries if e.app_version})
    return {
        "software": detected_sw,
        "detected_versions": versions,
        "entries": [e.to_dict() for e in entries],
        "normalized_messages": [e.message for e in entries],
    }
