from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever


def _get_retriever() -> HybridRetriever:
    seed_incidents()
    return HybridRetriever()


def test_v2_timeout_retrieves_v1_timeout_incidents():
    retriever = _get_retriever()
    query = (
        "ERROR [app=v2.0] Payment failed user_id=u9: "
        "Database connection timed out after 0.2s (in_use=5 of pool_size=5)"
    )
    hits = retriever.search(query, top_k=3, mode="hybrid")
    assert len(hits) == 3
    top_ids = {h["incident_id"] for h in hits}
    # Timeout incidents (v1.0 INC-001..003 and v2.0 INC-009) should dominate top-3
    assert top_ids.issubset({"INC-001", "INC-002", "INC-003", "INC-009"})


def test_invalid_amount_retrieves_inc_004():
    retriever = _get_retriever()
    query = "WARNING [app=v2.0] Rejected invalid payment amount=-50.0 user_id=u3"
    hits = retriever.search(query, top_k=1, mode="hybrid")
    assert len(hits) == 1
    assert hits[0]["incident_id"] == "INC-004"


def test_all_three_retrieval_modes_work():
    retriever = _get_retriever()
    query = "422 Unprocessable Entity on POST /pay missing required field amount"
    for mode in ("bm25", "vector", "hybrid"):
        hits = retriever.search(query, top_k=1, mode=mode)
        assert len(hits) == 1
        assert hits[0]["incident_id"] == "INC-005"
        assert hits[0]["retrieval_mode"] == mode


def test_only_version_filter_for_baseline_b1():
    retriever = _get_retriever()
    query = "ERROR [app=v2.0] Payment failed: Database connection timed out"

    # B1 filtering to v2.0 returns ONLY v2.0 incidents
    hits_v2 = retriever.search(query, top_k=5, mode="hybrid", only_version="v2.0")
    assert len(hits_v2) > 0
    assert all(h["app_version"] == "v2.0" for h in hits_v2)

    # Filtering to a non-existent version returns []
    assert retriever.search(query, top_k=3, mode="hybrid", only_version="v9.9") == []

    # Default search (all versions) returns incidents across versions
    hits_all = retriever.search(query, top_k=3, mode="hybrid")
    assert len(hits_all) == 3