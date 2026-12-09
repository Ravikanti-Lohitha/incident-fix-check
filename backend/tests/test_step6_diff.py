from backend.src.change_diff import compute_version_diff


def test_v1_to_v2_diff_detects_renamed_timeout_and_pool_cap():
    diff = compute_version_diff("v1.0", "v2.0")
    assert "demo_app/app/config.py" in diff.changed_files
    assert "demo_app/app/db.py" in diff.changed_files

    cfg = diff.file_diffs["demo_app/app/config.py"]
    assert "DB_TIMEOUT" in cfg.removed_keys
    assert "DB_CONNECT_TIMEOUT" in cfg.added_keys
    assert "DEFAULT_CURRENCY" in cfg.added_keys
    assert "POOL_SIZE" not in cfg.removed_keys

    db = diff.file_diffs["demo_app/app/db.py"]
    assert "MAX_POOL_CAP" in db.added_keys
    assert "record_payment" in db.modified_functions


def test_v2_to_v1_reverse_diff_detects_removed_v2_keys():
    diff = compute_version_diff("v2.0", "v1.0")
    cfg = diff.file_diffs["demo_app/app/config.py"]
    assert "DB_CONNECT_TIMEOUT" in cfg.removed_keys
    assert "DEFAULT_CURRENCY" in cfg.removed_keys
    assert "DB_TIMEOUT" in cfg.added_keys

    db = diff.file_diffs["demo_app/app/db.py"]
    assert "MAX_POOL_CAP" in db.removed_keys


def test_same_version_diff_is_empty():
    diff = compute_version_diff("v1.0", "v1.0")
    assert diff.changed_files == []
    assert diff.file_diffs == {}