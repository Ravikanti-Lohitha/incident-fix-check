from backend.src.log_adapters import (
    detect_software_format,
    normalize_logs_for_analysis,
    parse_log_line,
)


def test_parse_postgresql_log_without_version_tag():
    line = "2026-12-16 09:00:05.123 UTC [105] FATAL:  remaining connection slots are reserved for roles with the SUPERUSER attribute"
    parsed = parse_log_line(line)
    assert parsed.software == "postgresql"
    assert parsed.level == "FATAL"
    assert parsed.process_id == "105"
    assert parsed.app_version is None
    assert parsed.message.startswith("remaining connection slots")


def test_parse_mysql_log_with_error_code_and_subsystem():
    line = "2026-12-16T09:15:02.123456Z 22 [ERROR] [MY-012132] [InnoDB] Deadlock found when trying to get lock; try restarting transaction"
    parsed = parse_log_line(line)
    assert parsed.software == "mysql"
    assert parsed.level == "ERROR"
    assert parsed.error_code == "MY-012132"
    assert parsed.subsystem == "InnoDB"
    assert parsed.app_version is None
    assert parsed.message.startswith("Deadlock found")


def test_normalize_logs_detects_software_and_versions_cleanly():
    pg_multi = "\n".join([
        "2026-12-16 09:00:01 UTC [101] LOG:  checkpoint complete",
        "2026-12-16 09:00:05 UTC [105] ERROR:  canceling statement due to statement timeout",
    ])
    norm = normalize_logs_for_analysis(pg_multi)
    assert norm["software"] == "postgresql"
    assert norm["detected_versions"] == []
    assert len(norm["normalized_messages"]) == 2
