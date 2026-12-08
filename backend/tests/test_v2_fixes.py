from pathlib import Path

from demo_app.fixes.fix_raise_db_connect_timeout import apply_fix as fix_timeout
from demo_app.fixes.fix_raise_max_pool_cap import apply_fix as fix_cap
from demo_app.fixes.fix_set_default_currency import apply_fix as fix_currency


def test_v2_fix_scripts_succeed_on_v2_files(tmp_path: Path):
    cfg = tmp_path / "config.py"
    cfg.write_text(Path("demo_app/app/config.py").read_text(encoding="utf-8"), encoding="utf-8")

    db = tmp_path / "db.py"
    db.write_text(Path("demo_app/app/db.py").read_text(encoding="utf-8"), encoding="utf-8")

    assert fix_timeout(cfg) is True
    assert "DB_CONNECT_TIMEOUT = 5.0" in cfg.read_text(encoding="utf-8")

    assert fix_currency(cfg) is True
    assert 'DEFAULT_CURRENCY = "INR"' in cfg.read_text(encoding="utf-8")

    assert fix_cap(db) is True
    assert "MAX_POOL_CAP = 20" in db.read_text(encoding="utf-8")


def test_v2_fix_scripts_fail_cleanly_on_v1_like_files(tmp_path: Path):
    v1_cfg = tmp_path / "config_v1.py"
    v1_cfg.write_text("DB_TIMEOUT = 2.0\nPOOL_SIZE = 5\n", encoding="utf-8")

    v1_db = tmp_path / "db_v1.py"
    v1_db.write_text("def record_payment():\n    pass\n", encoding="utf-8")

    assert fix_timeout(v1_cfg) is False
    assert fix_currency(v1_cfg) is False
    assert fix_cap(v1_db) is False