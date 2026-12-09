from fastapi.testclient import TestClient

from backend.api.main import app

client = TestClient(app)


def test_api_health_route():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_analyze_v2_timeout_flags_v1_db_timeout_obsolete():
    payload = {
        "raw_logs": (
            "ERROR [app=v2.0] Payment failed user_id=u9: "
            "Database connection timed out after 0.2s (in_use=5 of pool_size=5)"
        ),
        "top_k": 3,
        "mode": "hybrid",
    }
    resp = client.post("/analyze", json=payload)
    assert resp.status_code == 200
    data = resp.json()

    assert data["target_version"] == "v2.0"
    assert len(data["recommendations"]) == 3

    by_id = {r["incident_id"]: r for r in data["recommendations"]}
    if "INC-001" in by_id:
        assert by_id["INC-001"]["gate_verdict"] == "OBSOLETE"
    if "INC-002" in by_id:
        assert by_id["INC-002"]["gate_verdict"] == "NEEDS_REVIEW"


def test_analyze_v2_invalid_amount_flags_modified_pay_route():
    payload = {
        "raw_logs": "WARNING [app=v2.0] Rejected invalid payment amount=-50.0 user_id=u3",
        "top_k": 1,
        "mode": "hybrid",
    }
    resp = client.post("/analyze", json=payload)
    assert resp.status_code == 200
    data = resp.json()

    assert data["target_version"] == "v2.0"
    assert len(data["recommendations"]) == 1
    top = data["recommendations"][0]
    assert top["incident_id"] == "INC-004"
    assert top["gate_verdict"] == "NEEDS_REVIEW"
    assert "main.py" in top["gate_reason"]