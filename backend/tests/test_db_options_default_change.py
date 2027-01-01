import pytest

from backend.src.db_options import gate_db_option_fix


@pytest.mark.parametrize(
    "software,src_v,tgt_v,opt,expected_snippet",
    [
        ("mysql", "5.7", "8.0", "max_allowed_packet", "default 4194304 -> 67108864"),
        ("mysql", "5.7", "8.0", "character_set_server", "default latin1 -> utf8mb4"),
        ("mysql", "5.7", "8.0", "event_scheduler", "default OFF -> ON"),
        ("postgresql", "9.4", "14", "wal_level", "default minimal -> replica"),
        ("postgresql", "9.4", "14", "log_line_prefix", "default '' -> %m [%p]"),
    ],
)
def test_default_changed_escalates_to_needs_review(
    software: str, src_v: str, tgt_v: str, opt: str, expected_snippet: str
):
    res = gate_db_option_fix(software, src_v, tgt_v, [f"db_option:{opt}@{software}"])
    assert res.verdict == "NEEDS_REVIEW"
    assert opt in res.changed_default_dependencies
    assert expected_snippet in res.summary
    assert any(e.get("default_change") == expected_snippet for e in res.evidence)


@pytest.mark.parametrize(
    "software,src_v,tgt_v,opt",
    [
        ("mysql", "5.7", "8.0", "group_concat_max_len"),
        ("mysql", "5.7", "8.0", "max_sp_recursion_depth"),
        ("postgresql", "14", "16", "statement_timeout"),
    ],
)
def test_unchanged_default_returns_valid(software: str, src_v: str, tgt_v: str, opt: str):
    res = gate_db_option_fix(software, src_v, tgt_v, [f"db_option:{opt}@{software}"])
    assert res.verdict == "VALID"
    assert res.changed_default_dependencies == []
    assert opt in res.preserved_dependencies


@pytest.mark.parametrize(
    "software,src_v,tgt_v,opt",
    [
        ("postgresql", "14", "16", "vacuum_defer_cleanup_age"),
        ("mysql", "8.0", "8.4", "default_authentication_plugin"),
    ],
)
def test_removed_option_returns_obsolete(software: str, src_v: str, tgt_v: str, opt: str):
    res = gate_db_option_fix(software, src_v, tgt_v, [f"db_option:{opt}@{software}"])
    assert res.verdict == "OBSOLETE"
    assert opt in res.removed_dependencies


def test_existence_only_mode_matches_b2_baseline():
    res = gate_db_option_fix(
        "mysql",
        "5.7",
        "8.0",
        ["db_option:max_allowed_packet@mysql"],
        check_default_change=False,
    )
    assert res.verdict == "VALID"
