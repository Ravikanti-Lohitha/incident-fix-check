from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever
from backend.src.root_cause_baselines import (
    baseline_drain3_frequency,
    baseline_keyword_rules,
    baseline_llm_only,
    baseline_retrieval_only,
)
from eval.eval_root_cause_dev import verify_dev_methods


def test_all_four_baselines_run_cleanly_on_sample_logs():
    seed_incidents()
    retriever = HybridRetriever()
    sample = "2026-12-16 10:00:05 ERROR [app=v1.0] Payment failed user_id=u1: Database connection timed out after 1.0s (in_use=5 of pool_size=5)"

    kw = baseline_keyword_rules(sample)
    d3 = baseline_drain3_frequency(sample)
    ret = baseline_retrieval_only(sample, retriever=retriever)
    llm_cached = baseline_llm_only(
        sample,
        cache={"k1": "pool_exhaustion, timeout"},
        cache_key="k1",
    )

    assert kw.top_cause_class == "pool_exhaustion"
    assert d3.top_cause_class == "pool_exhaustion"
    assert ret.top_cause_class == "pool_exhaustion"
    assert llm_cached.top_cause_class == "pool_exhaustion"
    assert llm_cached.ranked_classes == ["pool_exhaustion", "timeout"]


def test_dev_verification_runner_executes_all_methods():
    rows = verify_dev_methods()
    assert len(rows) == 6
    assert rows[0]["Ours_rc_evidence"] == "pool_exhaustion"
    assert rows[4]["Ours_rc_evidence"] == "unknown"
