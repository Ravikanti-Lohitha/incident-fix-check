import pytest

from backend.src.root_cause import (
    _ERROR_MARKER_RE,
    analyze_windows_with_drain3,
    infer_cause_class,
    rank_root_causes,
)


class _NoRetriever:
    def search(self, *args, **kwargs):
        return []


def test_timestamp_422_does_not_trigger_missing_field_in_v2():
    log = "\n".join([
        "2026-12-20T14:19:29.893422Z 1 [System] [MY-013577] [InnoDB] InnoDB initialization has ended.",
        "2026-12-20T14:19:30.100000Z 2 [System] [MY-010931] [Server] ready for connections.",
    ])
    res = rank_root_causes(log, retriever=_NoRetriever(), header_strip="v2")
    assert res.top_cause_class == "unknown"
    assert res.abstained is True
    assert res.error_window_lines == 0
    assert all(c.cause_class != "missing_field" for c in res.ranked_candidates)
    assert infer_cause_class("2026-12-20T14:19:29.893422Z InnoDB initialization has ended.") == "unknown"


def test_http_422_unprocessable_entity_still_triggers_missing_field():
    log = "\n".join([
        "2026-12-20 14:00:01 INFO Request started",
        "2026-12-20 14:00:02 ERROR HTTP 422 Unprocessable Entity",
    ])
    res = rank_root_causes(log, retriever=_NoRetriever(), header_strip="v2")
    assert res.top_cause_class == "missing_field"
    assert res.abstained is False
    assert infer_cause_class("HTTP 422 Unprocessable Entity") == "missing_field"
    assert infer_cause_class("POST /orders status=422") == "missing_field"


def test_header_strip_v1_reproduces_old_timestamp_422_behaviour():
    log = "\n".join([
        "2026-12-20T14:19:28.100000Z 0 [System] [MY-010116] [Server] starting up.",
        "2026-12-20T14:19:29.893422Z 1 [System] [MY-013577] [InnoDB] InnoDB initialization has ended.",
        "2026-12-20T14:19:30.100000Z 2 [System] [MY-010931] [Server] ready for connections.",
    ])
    v1_res = rank_root_causes(log, retriever=_NoRetriever(), header_strip="v1")
    v2_res = rank_root_causes(log, retriever=_NoRetriever(), header_strip="v2")

    assert v1_res.error_window_lines == 2
    assert any(c.cause_class == "missing_field" for c in v1_res.ranked_candidates)

    assert v2_res.error_window_lines == 0
    assert all(c.cause_class != "missing_field" for c in v2_res.ranked_candidates)


def test_500_and_503_in_timestamps_or_ids_do_not_trigger_error_window():
    healthy_log = "\n".join([
        "2026-12-20T14:19:29.500503Z 500 [System] [MY-013503] [InnoDB] Processed 500 rows in 503 ms.",
        "2026-12-20 14:19:30.503 UTC [500] LOG:  checkpoint complete",
    ])
    win = analyze_windows_with_drain3(healthy_log, header_strip="v2")
    assert win["error_lines"] == []
    assert _ERROR_MARKER_RE.search("Processed 500 rows in 503 ms") is None
    assert _ERROR_MARKER_RE.search("HTTP 503 Service Unavailable") is not None
    assert _ERROR_MARKER_RE.search("upstream status=500") is not None


def test_invalid_header_strip_flag_raises():
    with pytest.raises(ValueError):
        rank_root_causes("2026-12-20 14:00:01 INFO ok", header_strip="v9")
