from eval.eval_retrieval_dev import OUTPUT_CSV, run_eval


def test_retrieval_dev_eval_generates_csv():
    rows = run_eval()
    assert OUTPUT_CSV.exists()
    assert len(rows) == 3
    by_mode = {r["mode"]: r for r in rows}
    assert set(by_mode.keys()) == {"bm25", "vector", "hybrid"}
    for r in rows:
        assert 0.0 <= r["recall_at_1"] <= 1.0
        assert 0.0 <= r["recall_at_3"] <= 1.0
        assert 0.0 <= r["mrr"] <= 1.0
    assert by_mode["hybrid"]["recall_at_3"] == 1.0