from eval.run_eval import ALL_SYSTEMS, PREDICTIONS_CSV, SUMMARY_CSV, run_evaluation


def test_eval_generates_summary_and_beats_no_gate_on_safety():
    summary, predictions = run_evaluation()

    assert SUMMARY_CSV.exists()
    assert PREDICTIONS_CSV.exists()
    assert len(summary) == len(ALL_SYSTEMS) * 2  # 7 systems x 2 splits (dev, test)
    assert len(predictions) == 30 * len(ALL_SYSTEMS)

    test_by_sys = {r["system"]: r for r in summary if r["split"] == "test"}

    # Our AST gate must have a strictly lower unsafe-apply rate than B0 (Always Valid)
    assert test_by_sys["Ours_ast_gate"]["unsafe_apply_rate"] < test_by_sys["B0_always_valid"]["unsafe_apply_rate"]
    # Our AST gate must report an explicit unknown_rate and bootstrap CI bounds
    assert 0.0 <= test_by_sys["Ours_ast_gate"]["unknown_rate"] <= 1.0
    assert test_by_sys["Ours_ast_gate"]["acc_ci_lo"] <= test_by_sys["Ours_ast_gate"]["accuracy_all"] <= test_by_sys["Ours_ast_gate"]["acc_ci_hi"]