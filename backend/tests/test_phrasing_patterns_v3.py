import pytest

from backend.src.root_cause import infer_cause_class, rank_root_causes


class _NoRetriever:
    def search(self, *args, **kwargs):
        return []


@pytest.mark.parametrize(
    "line,expected",
    [
        ('ERROR: invalid input syntax for type uuid: "bad-id"', "invalid_input"),
        ('ERROR: invalid input value for enum order_state: "draft2"', "invalid_input"),
        ("ERROR 1226 (42000): User 'svc' has exceeded the 'max_user_connections' resource", "pool_exhaustion"),
        ("FATAL: max_user_connections limit reached for role worker", "pool_exhaustion"),
        ("ERROR 3572 (HY000): Statement aborted because lock(s) could not be acquired immediately and NOWAIT is set.", "db_lock"),
        ("ERROR: could not acquire a lock on relation orders with NOWAIT", "db_lock"),
        ("ERROR 1048 (23000): Column 'email' cannot be null", "missing_field"),
        ('ValidationError: Field "currency" cannot be null', "missing_field"),
        ("ERROR 1142 (42000): SELECT command denied to user 'ro_user'@'10.0.0.1' for table 'orders'", "permission_or_auth"),
        ("ERROR: INSERT privilege denied for user 'guest'", "permission_or_auth"),
    ],
)
def test_phrasing_families_rank_and_infer(line: str, expected: str):
    assert infer_cause_class(line) == expected
    log = f"2026-12-20 14:00:01 INFO Service ready\n2026-12-20 14:00:02 ERROR {line}"
    res = rank_root_causes(log, retriever=_NoRetriever())
    assert res.top_cause_class == expected
    assert res.abstained is False
