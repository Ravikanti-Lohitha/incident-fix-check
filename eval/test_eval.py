import csv
from pathlib import Path

from eval.run_eval import PREDICTIONS_CSV, SUMMARY_CSV, run_evaluation


def test_eval_generates_summary_and_beats_no_gate_on_safety():
    summary, predictions = run_evaluation()

    assert SUMMARY_CSV.exists()
    assert PREDICTIONS_CSV.exists()
    assert len(summary) == 8  # 4 systems x 2 splits (dev, test)
    assert len(predictions) == 30 * 4  # 30 cases x 4 systems

    test_by_sys = {r["system"]: r for r in summary if r["split"] == "test"}

    # Our AST gate must have a strictly lower unsafe-apply rate than B2 (No Gate)
    assert test_by_sys["Ours_ast_gate"]["unsafe_apply_rate"] < test_by_sys["B2_no_gate"]["unsafe_apply_rate"]
    # Our AST gate must have >= recall than B1 (Version-Filter Only) and B3 (File-Level Diff)
    assert test_by_sys["Ours_ast_gate"]["recall"] >= test_by_sys["B1_version_filter"]["recall"]
    assert test_by_sys["Ours_ast_gate"]["recall"] >= test_by_sys["B3_file_diff"]["recall"]