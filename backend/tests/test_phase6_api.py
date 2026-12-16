from fastapi.testclient import TestClient

from backend.api.main import app

client = TestClient(app)


def test_analyze_postgres_without_version_still_returns_root_cause():
    payload = {
        "raw_logs": "2026-12-16 09:05:00 UTC [108] ERROR:  canceling statement due to statement timeout",
        "top_k": 3,
    }
    resp = client.post("/analyze", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "needs_user_choice"
    assert data["detected_software"] == "postgresql"
    assert data["root_cause_analysis"]["top_cause_class"] == "timeout"
    assert data["root_cause_analysis"]["abstained"] is False


def test_analyze_postgres_with_pg16_flags_removed_checkpoint_segments_obsolete():
    payload = {
        "raw_logs": '2026-12-16 14:10:00 UTC [510] FATAL:  unrecognized configuration parameter "checkpoint_segments"',
        "software": "postgresql",
        "target_version": "pg-16",
        "top_k": 3,
    }
    resp = client.post("/analyze", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["root_cause_analysis"]["top_cause_class"] == "invalid_input"
    inc21 = [r for r in data["recommendations"] if r["incident_id"] == "INC-021"]
    assert inc21, f"Expected INC-021 in recommendations, got {[r['incident_id'] for r in data['recommendations']]}"
    assert inc21[0]["gate_verdict"] == "OBSOLETE"
    assert inc21[0]["gate_method"] == "db_option_catalog"


def test_analyze_mysql_with_mysql84_checks_db_option_catalog():
    payload = {
        "raw_logs": "2026-12-16T09:15:02.001Z 22 [ERROR] [MY-000067] [Server] unknown variable 'query_cache_size=64M'",
        "software": "mysql",
        "target_version": "mysql-8.4",
        "top_k": 3,
    }
    resp = client.post("/analyze", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["detected_software"] == "mysql"
    assert data["root_cause_analysis"]["top_cause_class"] == "invalid_input"
    inc22 = [r for r in data["recommendations"] if r["incident_id"] == "INC-022"]
    assert inc22
    assert inc22[0]["gate_verdict"] == "OBSOLETE"


def test_analyze_unsupported_software_returns_cannot_compare():
    payload = {
        "raw_logs": "2026-12-16 10:00:00 ERROR redis connection pool exhausted",
        "software": "redis",
        "target_version": "7.2",
        "top_k": 2,
    }
    resp = client.post("/analyze", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert all(r["gate_verdict"] == "CANNOT_COMPARE" for r in data["recommendations"])


def test_db_versions_and_compare_db_options_endpoints():
    vresp = client.get("/db-versions")
    assert vresp.status_code == 200
    vdata = vresp.json()
    assert "pg-16" in vdata["postgresql"]
    assert "mysql-8.4" in vdata["mysql"]

    cresp = client.post(
        "/compare-db-options",
        json={
            "software": "postgresql",
            "from_version": "pg-9.4",
            "to_version": "pg-16",
            "fix_dependencies": ["db_option:checkpoint_segments@postgresql"],
        },
    )
    assert cresp.status_code == 200
    cdata = cresp.json()
    assert "checkpoint_segments" in cdata["diff"]["removed"]
    assert cdata["gate_result"]["verdict"] == "OBSOLETE"


def test_frontend_index_contains_root_cause_and_db_controls():
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.text
    assert 'id="software"' in body
    assert "PG-16 Obsolete Option" in body
    assert "MySQL 8.4 Obsolete Option" in body
    assert "renderRootCauseCard" in body
