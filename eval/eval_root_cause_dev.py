from __future__ import annotations

import json
from pathlib import Path

from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever
from backend.src.root_cause import rank_root_causes
from backend.src.root_cause_baselines import (
    baseline_drain3_frequency,
    baseline_keyword_rules,
    baseline_llm_only,
    baseline_retrieval_only,
)

SAMPLE_DEV_LOGS: list[dict[str, str]] = [
    {
        "slot_id": "RC-01",
        "software": "postgresql",
        "expected_class": "pool_exhaustion",
        "log": "2026-12-16 09:00:01 UTC [101] LOG:  checkpoint complete\n2026-12-16 09:00:05 UTC [105] FATAL:  remaining connection slots are reserved for roles with the SUPERUSER attribute",
    },
    {
        "slot_id": "RC-02",
        "software": "postgresql",
        "expected_class": "timeout",
        "log": "2026-12-16 09:05:00 UTC [108] ERROR:  canceling statement due to statement timeout",
    },
    {
        "slot_id": "RC-04",
        "software": "postgresql",
        "expected_class": "permission_or_auth",
        "log": "2026-12-16 09:10:00 UTC [112] FATAL:  password authentication failed for user \"billing_app\"",
    },
    {
        "slot_id": "RC-05",
        "software": "mysql",
        "expected_class": "db_lock",
        "log": "2026-12-16T09:15:02.001Z 22 [ERROR] [MY-012132] [InnoDB] Deadlock found when trying to get lock; try restarting transaction",
    },
    {
        "slot_id": "RC-08",
        "software": "mysql",
        "expected_class": "unknown",
        "log": "2026-12-16T09:20:00.001Z 30 [ERROR] [MY-019999] [Server] Unexpected subsystem state code 0x7F3A",
    },
    {
        "slot_id": "RC-09",
        "software": "demo_app",
        "expected_class": "pool_exhaustion",
        "log": "2026-12-16 09:25:00 INFO Payment processed user_id=u1 amount=10.0\n2026-12-16 09:25:02 ERROR [app=v2.0] Payment failed user_id=u9: Connection pool saturated at MAX_POOL_CAP=8",
    },
]


def verify_dev_methods() -> list[dict]:
    seed_incidents()
    retriever = HybridRetriever()
    rows = []
    for item in SAMPLE_DEV_LOGS:
        log_txt = item["log"]
        kw = baseline_keyword_rules(log_txt)
        d3 = baseline_drain3_frequency(log_txt)
        ret = baseline_retrieval_only(log_txt, retriever=retriever)
        llm = baseline_llm_only(log_txt)
        ours = rank_root_causes(log_txt, retriever=retriever)
        rows.append(
            {
                "slot_id": item["slot_id"],
                "expected": item["expected_class"],
                "B_rc_keyword": kw.top_cause_class,
                "B_rc_drain3_freq": d3.top_cause_class,
                "B_rc_retrieval_only": ret.top_cause_class,
                "B_rc_llm_only": llm.top_cause_class if llm.status == "OK" else llm.status,
                "Ours_rc_evidence": ours.top_cause_class,
            }
        )
    return rows


if __name__ == "__main__":
    results = verify_dev_methods()
    print(json.dumps(results, indent=2))
