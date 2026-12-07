from backend.src.parser import detect_version, mask_sensitive, parse_logs
from backend.src.detector import WindowAnomalyDetector, detect_by_error_rule


def test_mask_sensitive():
    raw = "2026-12-06 10:00:01 INFO [app=v1.0] user_id=alice id=42 ip=192.168.1.5 token=abc123"
    masked = mask_sensitive(raw)
    assert "alice" not in masked
    assert "192.168.1.5" not in masked
    assert "abc123" not in masked
    assert "user_id=<USER_ID>" in masked
    assert "id=<ID>" in masked
    assert "<IP>" in masked
    assert "token=<SECRET>" in masked


def test_version_detection_one_none_multiple():
    one = detect_version(["2026-12-06 10:00:01 INFO [app=v2.0] Payment processed"])
    assert one["status"] == "detected"
    assert one["version"] == "v2.0"

    none = detect_version(["2026-12-06 10:00:01 INFO Payment processed without tag"])
    assert none["status"] == "none"
    assert none["version"] is None

    multi = detect_version(
        [
            "2026-12-06 10:00:01 INFO [app=v1.0] Payment processed",
            "2026-12-06 10:00:02 INFO [app=v2.0] Payment processed",
        ]
    )
    assert multi["status"] == "multiple"
    assert multi["version"] is None
    assert multi["found_versions"] == ["v1.0", "v2.0"]


def test_detector_healthy_vs_fault_on_v1_and_v2():
    healthy_v1_log = "\n".join(
        [
            f"2026-12-06 10:00:{i:02d} INFO [app=v1.0] Payment processed id={i} user_id=u{i} amount=100.0"
            for i in range(1, 31)
        ]
    )
    healthy_v2_log = "\n".join(
        [
            "2026-12-06 10:05:01 INFO [app=v2.0] Starting payment service version=v2.0 pool_size=5 db_connect_timeout=2.0",
            "2026-12-06 10:05:02 INFO [app=v2.0] Payment processed id=1 user_id=u1 amount=100.0",
            "2026-12-06 10:05:03 INFO [app=v2.0] Payment processed id=2 user_id=u2 amount=100.0",
        ]
    )
    fault_v1_log = "\n".join(
        [
            "2026-12-06 10:10:01 ERROR [app=v1.0] Payment failed user_id=u1: Database connection timed out after 2.0s (in_use=5 of pool_size=5)",
            "2026-12-06 10:10:02 ERROR [app=v1.0] Payment failed user_id=u2: Database connection timed out after 2.0s (in_use=5 of pool_size=5)",
        ]
    )
    fault_v2_log = "\n".join(
        [
            "2026-12-06 10:15:01 ERROR [app=v2.0] Payment failed user_id=u1: Database connection timed out after 0.2s (in_use=5 of pool_size=5)",
            "2026-12-06 10:15:02 ERROR [app=v2.0] Payment failed user_id=u2: Database connection timed out after 0.2s (in_use=5 of pool_size=5)",
        ]
    )

    healthy_v1_windows = parse_logs(healthy_v1_log)["windows"]
    healthy_v2_windows = parse_logs(healthy_v2_log)["windows"]
    fault_v1_windows = parse_logs(fault_v1_log)["windows"]
    fault_v2_windows = parse_logs(fault_v2_log)["windows"]

    detector = WindowAnomalyDetector().fit(healthy_v1_windows)

    # Healthy v2.0 must NOT trigger false alarms
    assert all(not r["is_anomalous"] for r in detector.detect(healthy_v2_windows))
    assert all(not r["is_anomalous"] for r in detect_by_error_rule(healthy_v2_windows))

    # Fault windows on both v1.0 and v2.0 MUST be flagged
    assert all(r["is_anomalous"] for r in detector.detect(fault_v1_windows))
    assert all(r["is_anomalous"] for r in detector.detect(fault_v2_windows))
    assert all(r["is_anomalous"] for r in detect_by_error_rule(fault_v2_windows))