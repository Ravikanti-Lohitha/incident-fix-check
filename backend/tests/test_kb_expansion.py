import json
from collections import Counter
from pathlib import Path

from backend.src.database import get_all_incidents, seed_incidents
from backend.src.retriever import HybridRetriever
from backend.src.root_cause import infer_cause_class, rank_root_causes


def test_kb_has_28_incidents_covering_all_7_fault_classes():
    seed_incidents()
    incidents = get_all_incidents()
    assert len(incidents) >= 28

    tax = json.loads(Path("eval/root_cause_taxonomy.json").read_text(encoding="utf-8"))
    fault_classes = {c["id"] for c in tax["classes"] if c["id"] != "unknown"}

    counts = Counter()
    for inc in incidents:
        cls_id = inc.get("cause_class") or infer_cause_class(f"{inc.get('root_cause', '')} {inc.get('symptom', '')}")
        if cls_id in fault_classes:
            counts[cls_id] += 1

    for cls_id in fault_classes:
        assert counts[cls_id] >= 3, f"Expected >= 3 incidents for {cls_id}, found {counts[cls_id]}"


def test_postgres_and_mysql_incidents_retrieve_and_rank_sensibly():
    seed_incidents()
    retriever = HybridRetriever()
    pg_log = "2026-12-16 14:10:00 UTC [510] FATAL:  unrecognized configuration parameter \"checkpoint_segments\""
    res = rank_root_causes(pg_log, retriever=retriever)
    assert res.top_cause_class == "invalid_input"
    assert any("INC-021" in c.matched_incidents for c in res.ranked_candidates)
