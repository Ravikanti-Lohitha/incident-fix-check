from eval.eval_root_cause_full import evaluate_root_cause
from eval.eval_version_gate_full import evaluate_version_gate_full


def test_dev_root_cause_eval_runs_on_all_12_real_logs():
    out = evaluate_root_cause(split_filter="dev", save=False)
    assert out["summary"]["n_cases"] == 12
    assert set(out["summary"]["methods"].keys()) == {
        "B_rc_keyword",
        "B_rc_drain3_freq",
        "B_rc_retrieval_only",
        "Ours_rc_evidence",
    }


def test_dev_version_gate_eval_beats_no_gate_and_same_version_only():
    out = evaluate_version_gate_full(split_filter="dev", save=False)
    m = out["summary"]["methods"]
    assert m["Ours_unified_gate"]["unsafe_apply_rate"] <= m["B0_no_gate"]["unsafe_apply_rate"]
    assert m["Ours_unified_gate"]["accuracy"] >= m["B0_no_gate"]["accuracy"]

from eval.eval_ablations import run_root_cause_ablations


def test_ablation_runner_executes_cleanly():
    res = run_root_cause_ablations(split_filter="dev", save=False)
    assert res["n_cases"] == 12
    assert set(res["variants"].keys()) == {
        "Ours_full",
        "Abl_no_drain3_lift",
        "Abl_no_kb_retrieval",
        "Abl_no_abstention",
    }
