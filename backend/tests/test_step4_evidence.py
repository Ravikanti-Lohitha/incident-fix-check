from backend.src.evidence import extract_evidence
from backend.src.generator import generate_explanation
from backend.src.pipeline import analyze_incident


def test_extract_evidence_counts_timeouts_and_pool_saturation():
    logs = (
        "2026-12-10 10:00:01 ERROR [app=v2.0] Payment failed user_id=u1: "
        "Database connection timed out after 0.2s (in_use=5 of pool_size=5)\n"
        "2026-12-10 10:00:02 INFO [app=v2.0] Payment processed id=1 user_id=u2 amount=100.0\n"
    )
    ev = extract_evidence(logs).to_dict()
    assert ev["error_count"] == 1
    assert ev["timeout_count"] == 1
    assert ev["success_count"] == 1
    assert ev["max_pool_in_use"] == 5
    assert ev["pool_size_seen"] == 5
    assert ev["ranked_causes"][0]["confidence"] == 0.80


def test_generator_preserves_gate_verdict_in_explanation():
    logs = (
        "ERROR [app=v2.0] Payment failed user_id=u9: "
        "Database connection timed out after 0.2s (in_use=5 of pool_size=5)"
    )
    result = analyze_incident(logs)
    assert "evidence" in result
    assert "explanation" in result
    top_verdict = result["recommendations"][0]["gate_verdict"]
    assert top_verdict in result["explanation"]
    assert "suggestion only" in result["explanation"].lower()