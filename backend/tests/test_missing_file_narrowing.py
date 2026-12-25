import pytest

from backend.src.root_cause import infer_cause_class, rank_root_causes


class _NoRetriever:
    def search(self, *args, **kwargs):
        return []


@pytest.mark.parametrize(
    "line",
    [
        'ERROR: relation "orders" does not exist',
        'FATAL: role "ghost_svc" does not exist',
        'FATAL: database "billing_db" does not exist',
        'ERROR: schema "analytics" does not exist',
        'ERROR: column "missing_col" of relation "shipments" does not exist',
    ],
)
def test_db_object_does_not_exist_is_not_missing_file(line: str):
    assert infer_cause_class(line) != "missing_file"
    log = f"2026-12-25 10:00:01 INFO Service ready\n2026-12-25 10:00:02 ERROR {line}"
    res = rank_root_causes(log, retriever=_NoRetriever())
    assert res.top_cause_class != "missing_file"
    assert all(c.cause_class != "missing_file" for c in res.ranked_candidates)


@pytest.mark.parametrize(
    "line",
    [
        'ERROR: could not open file "/var/lib/app/config.yaml": No such file or directory',
        'ERROR: could not open file "/etc/app/secrets.env": does not exist',
        'ERROR: Directory /var/data/uploads does not exist',
        'ERROR: missing required socket directory /run/app',
    ],
)
def test_file_and_directory_missing_messages_still_match_missing_file(line: str):
    assert infer_cause_class(line) == "missing_file"
    log = f"2026-12-25 10:00:01 INFO Service ready\n2026-12-25 10:00:02 ERROR {line}"
    res = rank_root_causes(log, retriever=_NoRetriever())
    assert res.top_cause_class == "missing_file"
    assert res.abstained is False
