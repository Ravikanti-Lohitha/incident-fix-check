import pytest

from backend.src.root_cause import infer_cause_class


def test_permission_denied_for_schema_maps_to_permission_or_auth_in_v2():
    msg = "ERROR: permission denied for schema public"
    assert infer_cause_class(msg) == "permission_or_auth"
    assert infer_cause_class(msg, class_order="v2") == "permission_or_auth"


def test_class_order_v1_reproduces_old_schema_precedence():
    msg = "ERROR: permission denied for schema public"
    assert infer_cause_class(msg, class_order="v1") == "missing_field"


def test_specific_error_phrases_beat_broad_schema_word_in_v2():
    assert infer_cause_class("Query timeout while reading schema metadata") == "timeout"
    assert infer_cause_class("Access denied to schema billing") == "permission_or_auth"
    assert infer_cause_class("Unrecognized configuration parameter schema_mode") == "invalid_input"


def test_plain_schema_mismatch_still_maps_to_missing_field_in_v2():
    assert infer_cause_class("Payload schema mismatch on orders table") == "missing_field"


def test_invalid_class_order_raises():
    with pytest.raises(ValueError):
        infer_cause_class("permission denied for schema public", class_order="v9")
