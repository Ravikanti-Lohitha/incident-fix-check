from backend.src.gate import evaluate_fix_compatibility


def test_gate_marks_removed_config_key_obsolete():
    res = evaluate_fix_compatibility(
        source_version="v1.0",
        target_version="v2.0",
        fix_dependencies=["config_key:DB_TIMEOUT@demo_app/app/config.py"],
    )
    assert res.verdict == "OBSOLETE"
    assert "DB_TIMEOUT" in res.reason


def test_gate_marks_modified_function_needs_review():
    res = evaluate_fix_compatibility(
        source_version="v1.0",
        target_version="v2.0",
        fix_dependencies=[
            "config_key:POOL_SIZE@demo_app/app/config.py",
            "function:record_payment@demo_app/app/db.py",
        ],
    )
    assert res.verdict == "NEEDS_REVIEW"
    assert "record_payment" in res.reason


def test_gate_allows_harmless_change_in_same_file():
    res = evaluate_fix_compatibility(
        source_version="v1.0",
        target_version="v2.0",
        fix_dependencies=["config_key:DB_PATH@demo_app/app/config.py"],
    )
    assert res.verdict == "VALID"


def test_gate_marks_v2_only_key_obsolete_on_v1():
    res = evaluate_fix_compatibility(
        source_version="v2.0",
        target_version="v1.0",
        fix_dependencies=["config_key:MAX_POOL_CAP@demo_app/app/db.py"],
    )
    assert res.verdict == "OBSOLETE"
    assert "MAX_POOL_CAP" in res.reason


def test_gate_same_version_is_valid():
    res = evaluate_fix_compatibility(
        source_version="v1.0",
        target_version="v1.0",
        fix_dependencies=["config_key:DB_TIMEOUT@demo_app/app/config.py"],
    )
    assert res.verdict == "VALID"