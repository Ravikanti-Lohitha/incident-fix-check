import eval.eval_retrieval_dev as dev_mod
import eval.eval_retrieval_test as test_mod

def test_retrieval_evals_use_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(dev_mod, 'OUTPUT_CSV', tmp_path / 'retrieval_dev.csv')
    monkeypatch.setattr(test_mod, 'OUTPUT_CSV', tmp_path / 'retrieval_test.csv')
    dev_rows = dev_mod.run_eval()
    test_rows = test_mod.run_test_retrieval()
    assert len(dev_rows) == 3 and len(test_rows) == 3
    assert {r['mode'] for r in test_rows} == {'bm25', 'vector', 'hybrid'}
