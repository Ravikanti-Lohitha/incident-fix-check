from backend.src.version_gate_v2 import evaluate_version_gate
from eval.eval_version_gate_db import run_db_gate_verification


def test_unified_gate_routes_postgresql_mysql_demo_app_and_unsupported():
    pg = evaluate_version_gate(
        software="postgresql",
        from_version="pg-9.4",
        to_version="pg-16",
        dependencies=["db_option:checkpoint_segments@postgresql"],
    )
    assert pg.verdict == "OBSOLETE"
    assert pg.method == "db_option_catalog"

    my = evaluate_version_gate(
        software="mysql",
        from_version="mysql-8.0",
        to_version="mysql-8.4",
        dependencies=["db_option:max_connections@mysql"],
    )
    assert my.verdict == "VALID"
    assert my.method == "db_option_catalog"

    demo = evaluate_version_gate(
        software="demo_app",
        from_version="v1.0",
        to_version="v2.0",
        dependencies=["config_key:DB_TIMEOUT@demo_app/app/config.py"],
    )
    assert demo.verdict == "OBSOLETE"
    assert demo.method == "ast_symbol_diff"

    unsup = evaluate_version_gate(
        software="nginx",
        from_version="1.24",
        to_version="1.26",
        dependencies=["db_option:worker_connections@nginx"],
    )
    assert unsup.verdict == "CANNOT_COMPARE"
    assert unsup.method == "unsupported"


def test_db_option_gate_matches_real_3_trial_docker_ground_truth():
    report = run_db_gate_verification()
    assert report["n_cases"] == 20
    assert report["unsafe_apply_rate"] == 0.0
    assert report["accuracy"] >= 0.90
