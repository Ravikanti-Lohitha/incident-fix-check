from backend.src.database import seed_incidents
from backend.src.pipeline import analyze_incident
from backend.src.retriever import HybridRetriever
from backend.src.root_cause import rank_root_causes


def test_retriever_search_empty_exclude_identical_to_default():
    seed_incidents()
    ret = HybridRetriever()
    query = "ERROR [app=v2.0] Payment failed user_id=u9: Database connection timed out after 0.2s (in_use=5 of pool_size=5)"
    for mode in ("hybrid", "bm25", "vector"):
        base = ret.search(query, top_k=5, mode=mode)
        empty_list = ret.search(query, top_k=5, mode=mode, exclude_incident_ids=[])
        empty_set = ret.search(query, top_k=5, mode=mode, exclude_incident_ids=set())
        explicit_none = ret.search(query, top_k=5, mode=mode, exclude_incident_ids=None)
        assert empty_list == base
        assert empty_set == base
        assert explicit_none == base


def test_retriever_search_excludes_incident_before_ranking():
    seed_incidents()
    ret = HybridRetriever()
    query = 'FATAL: unrecognized configuration parameter "checkpoint_segments"'
    for mode in ("hybrid", "bm25", "vector"):
        base = ret.search(query, top_k=4, mode=mode)
        assert len(base) == 4
        drop_id = base[0]["incident_id"]
        filtered = ret.search(query, top_k=3, mode=mode, exclude_incident_ids=[drop_id])
        assert len(filtered) == 3
        assert drop_id not in [h["incident_id"] for h in filtered]
        assert [h["incident_id"] for h in filtered] == [h["incident_id"] for h in base[1:4]]


def test_rank_root_causes_empty_exclude_identical_and_exclusion_works():
    seed_incidents()
    ret = HybridRetriever()
    log = '2026-12-16 14:10:00 UTC [510] FATAL:  unrecognized configuration parameter "checkpoint_segments"'
    base = rank_root_causes(log, retriever=ret)
    empty_list = rank_root_causes(log, retriever=ret, exclude_incident_ids=[])
    empty_set = rank_root_causes(log, retriever=ret, exclude_incident_ids=set())
    assert empty_list.to_dict() == base.to_dict()
    assert empty_set.to_dict() == base.to_dict()

    matched_ids = {inc for c in base.ranked_candidates for inc in c.matched_incidents}
    assert matched_ids
    heldout = rank_root_causes(log, retriever=ret, exclude_incident_ids=matched_ids)
    heldout_ids = {inc for c in heldout.ranked_candidates for inc in c.matched_incidents}
    assert heldout_ids.isdisjoint(matched_ids)


def test_analyze_incident_empty_exclude_identical_and_exclusion_works():
    seed_incidents()
    log = "ERROR [app=v2.0] Payment failed user_id=u9: Database connection timed out after 0.2s (in_use=5 of pool_size=5)"
    base = analyze_incident(log, target_version="v2.0", top_k=3, mode="hybrid", software="demo_app")
    empty_list = analyze_incident(
        log, target_version="v2.0", top_k=3, mode="hybrid", software="demo_app", exclude_incident_ids=[]
    )
    assert empty_list["root_cause_analysis"] == base["root_cause_analysis"]
    assert empty_list["recommendations"] == base["recommendations"]

    drop_id = base["recommendations"][0]["incident_id"]
    heldout = analyze_incident(
        log, target_version="v2.0", top_k=3, mode="hybrid", software="demo_app", exclude_incident_ids=[drop_id]
    )
    assert drop_id not in [r["incident_id"] for r in heldout["recommendations"]]
    heldout_rc_ids = {
        inc for c in heldout["root_cause_analysis"]["ranked_candidates"] for inc in c["matched_incidents"]
    }
    assert drop_id not in heldout_rc_ids
