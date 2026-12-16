from backend.src.database import seed_incidents
from backend.src.root_cause import rank_root_causes


def test_rank_root_causes_uses_window_lift_and_identifies_pool_exhaustion():
    seed_incidents()
    logs = "\n".join([
        "2026-12-16 10:00:01 INFO Payment processed user_id=u1 amount=20.0",
        "2026-12-16 10:00:02 INFO Payment processed user_id=u2 amount=35.0",
        "2026-12-16 10:00:05 ERROR [app=v2.0] Payment failed user_id=u3: Connection pool saturated at MAX_POOL_CAP=8",
        "2026-12-16 10:00:06 ERROR [app=v2.0] Payment failed user_id=u4: Connection pool saturated at MAX_POOL_CAP=8",
    ])
    res = rank_root_causes(logs)
    assert res.top_cause_class == "pool_exhaustion"
    assert res.abstained is False
    assert res.healthy_window_lines == 2
    assert res.error_window_lines == 2
    assert len(res.surging_templates) >= 1


def test_rank_root_causes_handles_postgres_and_mysql_faults():
    seed_incidents()
    pg_log = "2026-12-16 11:12:00 UTC [412] FATAL:  password authentication failed for user \"app_user\""
    pg_res = rank_root_causes(pg_log)
    assert pg_res.top_cause_class == "permission_or_auth"
    assert pg_res.abstained is False

    my_log = "2026-12-16T11:15:02.123456Z 14 [ERROR] [MY-012132] [InnoDB] Deadlock found when trying to get lock; try restarting transaction"
    my_res = rank_root_causes(my_log)
    assert my_res.top_cause_class == "db_lock"
    assert my_res.abstained is False


def test_rank_root_causes_abstains_with_unknown_on_unrecognized_error():
    seed_incidents()
    ambiguous = "2026-12-16 12:00:00 ERROR Subsystem worker exited with opaque vendor status code XZ-991"
    res = rank_root_causes(ambiguous)
    assert res.top_cause_class == "unknown"
    assert res.abstained is True
    assert res.top_confidence < 0.50
