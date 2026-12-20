from __future__ import annotations

import pytest

from backend.src.log_adapters import normalize_logs_for_analysis, preprocess_logs
from backend.src.root_cause import rank_root_causes


def test_preprocess_v2_drops_postgresql_init_banner_and_v1_keeps_it():
    raw = "\n".join([
        'The files belonging to this database system will be owned by user "postgres".',
        "waiting for server to start....2026-12-16 12:00:00.000 UTC [10] LOG:  starting PostgreSQL 16.1",
        '2026-12-16 12:00:00.001 UTC [10] LOG:  listening on Unix socket "/tmp/.s.PGSQL.5432"',
        "2026-12-16 12:00:05.000 UTC [22] ERROR:  canceling statement due to statement timeout",
    ])
    v1_out = preprocess_logs(raw, preprocess="v1")
    v2_out = preprocess_logs(raw, preprocess="v2")

    assert len(v1_out.splitlines()) == 4
    v2_lines = v2_out.splitlines()
    assert len(v2_lines) == 2
    assert v2_lines[0].startswith("2026-12-16 12:00:00.001 UTC [10] LOG:")


def test_preprocess_v2_drops_timestamped_mysql_entrypoint_lines():
    raw = "\n".join([
        "2026-12-16 12:00:00+00:00 [Note] [Entrypoint]: Entrypoint script started.",
        "2026-12-16 12:00:01+00:00 [Note] [Entrypoint]: Initializing database files",
        "2026-12-16T12:00:02.123456Z 0 [System] [MY-010116] [Server] /usr/sbin/mysqld starting",
        "2026-12-16T12:00:05.000000Z 9 [ERROR] [MY-012132] [InnoDB] Deadlock found",
    ])
    v2_lines = preprocess_logs(raw, preprocess="v2").splitlines()
    assert len(v2_lines) == 2
    assert "[MY-010116]" in v2_lines[0]
    assert "[MY-012132]" in v2_lines[1]


def test_preprocess_v2_preserves_entrypoint_only_and_clean_demo_logs():
    entrypoint_only = "\n".join([
        "2026-12-16 12:00:00+00:00 [Note] [Entrypoint]: Entrypoint script started.",
        "2026-12-16 12:00:00+00:00 [ERROR] [Entrypoint]: Database is uninitialized",
    ])
    assert preprocess_logs(entrypoint_only, software_hint="mysql", preprocess="v2") == entrypoint_only
    assert preprocess_logs(entrypoint_only, preprocess="v2") == entrypoint_only

    demo_raw = "\n".join([
        "2026-12-16 09:00:00 INFO [app=v2.0] Payment processed",
        "2026-12-16 09:00:01 ERROR [app=v2.0] Payment failed: timeout",
    ])
    assert preprocess_logs(demo_raw, preprocess="v2") == demo_raw


def test_preprocess_v2_generic_iso_and_syslog_and_normalize_flag():
    generic_iso = "\n".join([
        "Booting container image...",
        "Setting default options",
        "2026-12-16T12:00:00Z INFO server listening on port 8080",
        "2026-12-16T12:00:02Z ERROR request failed",
    ])
    assert len(preprocess_logs(generic_iso, preprocess="v2").splitlines()) == 2
    assert len(normalize_logs_for_analysis(generic_iso, preprocess="v2")["entries"]) == 2
    assert len(normalize_logs_for_analysis(generic_iso, preprocess="v1")["entries"]) == 4

    syslog_raw = "\n".join([
        "container init starting",
        "Dec 16 12:00:00 web1 app[42]: started",
        "Dec 16 12:00:01 web1 app[42]: ERROR timeout",
    ])
    assert len(preprocess_logs(syslog_raw, preprocess="v2").splitlines()) == 2

    with pytest.raises(ValueError):
        preprocess_logs("hello", preprocess="v99")


def test_bonus_mode_v2_gates_retrieval_on_local_evidence_and_v1_keeps_it():
    class _StubRetriever:
        def search(self, query, top_k=3, mode="hybrid"):
            return [
                {
                    "incident_id": "SYN-1",
                    "cause_class": "db_lock",
                    "root_cause": "Synthetic lock error",
                    "symptom": "Synthetic lock symptom",
                    "score": 0.9,
                }
            ]

    unrec_log = "\n".join([
        "2026-12-16 10:00:00 INFO [app=v1.0] Health ok",
        "2026-12-16 10:00:01 ERROR [app=v1.0] CustomZetaWidgetException code 9999",
    ])

    r_v1 = rank_root_causes(unrec_log, retriever=_StubRetriever(), bonus_mode="v1")
    r_v2 = rank_root_causes(unrec_log, retriever=_StubRetriever(), bonus_mode="v2")

    assert r_v1.abstained is True
    assert "db_lock" in [c.cause_class for c in r_v1.ranked_candidates]
    assert r_v2.abstained is True
    assert [c.cause_class for c in r_v2.ranked_candidates] == ["unknown"]

    with pytest.raises(ValueError):
        rank_root_causes(unrec_log, retriever=_StubRetriever(), bonus_mode="v99")
