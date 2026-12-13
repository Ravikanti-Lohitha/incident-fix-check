import eval.run_eval as run_eval_mod


def test_eval_generates_summary_and_beats_no_gate_on_safety(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(run_eval_mod, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(run_eval_mod, "SUMMARY_CSV", tmp_path / "eval_summary.csv")
    monkeypatch.setattr(run_eval_mod, "PREDICTIONS_CSV", tmp_path / "eval_predictions.csv")

    summary, predictions = run_eval_mod.run_evaluation()

    assert (tmp_path / "eval_summary.csv").exists()
    assert (tmp_path / "eval_predictions.csv").exists()
    assert len(summary) == len(run_eval_mod.ALL_SYSTEMS) * 2
    assert len(predictions) == 30 * len(run_eval_mod.ALL_SYSTEMS)

    test_by_sys = {r["system"]: r for r in summary if r["split"] == "test"}
    assert test_by_sys["Ours_ast_gate"]["unsafe_apply_rate"] < test_by_sys["B0_always_valid"]["unsafe_apply_rate"]
    assert 0.0 <= test_by_sys["Ours_ast_gate"]["unknown_rate"] <= 1.0
    assert (
        test_by_sys["Ours_ast_gate"]["acc_ci_lo"]
        <= test_by_sys["Ours_ast_gate"]["accuracy_all"]
        <= test_by_sys["Ours_ast_gate"]["acc_ci_hi"]
    )