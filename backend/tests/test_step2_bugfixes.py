from backend.src.change_diff import compute_version_diff
from backend.src.pipeline import analyze_incident


def test_pipeline_does_not_guess_version_when_missing():
    result = analyze_incident("ERROR Payment failed: Database connection timed out")
    assert result["status"] == "needs_user_choice"
    assert result["target_version"] is None
    assert result["recommendations"] == []


def test_pipeline_does_not_guess_version_when_multiple_found():
    logs = (
        "ERROR [app=v1.0] Payment failed: timeout\n"
        "ERROR [app=v2.0] Payment failed: timeout\n"
    )
    result = analyze_incident(logs)
    assert result["status"] == "needs_user_choice"
    assert result["target_version"] is None


def test_compute_version_diff_reports_error_on_missing_tag():
    diff = compute_version_diff("v1.0", "v99.9-does-not-exist")
    assert diff.error is not None
    assert "not found" in diff.error.lower()
    assert diff.file_diffs == {}