import base64
from fastapi.testclient import TestClient
from backend.api.main import app
from backend.src.change_diff import compute_version_diff
from backend.src.gate import evaluate_fix_compatibility
from backend.src.generator import _all_numbers_cited

client = TestClient(app)

def test_gate_handles_class_and_route_ast_dependencies():
    cls_res = evaluate_fix_compatibility('v1.0', 'v2.0', ['class:PaymentRequest@demo_app/app/main.py'])
    assert cls_res.verdict == 'VALID'
    rt_res = evaluate_fix_compatibility('v1.0', 'v2.0', ['route:/pay@demo_app/app/main.py'])
    assert rt_res.verdict == 'NEEDS_REVIEW'

def test_gate_returns_needs_review_on_failed_diff_or_empty_deps():
    empty = evaluate_fix_compatibility('v1.0', 'v2.0', [])
    assert empty.verdict == 'NEEDS_REVIEW'
    bad_diff = compute_version_diff('v1.0', 'v99.0-missing')
    res = evaluate_fix_compatibility('v1.0', 'v99.0-missing', ['config_key:DB_TIMEOUT@demo_app/app/config.py'], diff=bad_diff)
    assert res.verdict == 'NEEDS_REVIEW'

def test_upload_rejects_files_over_5mb():
    oversized = base64.b64encode(b'x' * (5 * 1024 * 1024 + 10)).decode('ascii')
    resp = client.post('/analyze-upload', json={'old_zip_b64': oversized, 'new_zip_b64': 'e30='})
    assert resp.status_code == 413

def test_cited_number_verification():
    ctx = 'Log counts: errors=3, timeouts=2, confidence=0.80'
    assert _all_numbers_cited('1. Confirm 3 errors and 2 timeouts.\n2. Check confidence 0.80.\n3. Restart service.', ctx)
    assert not _all_numbers_cited('1. Increase pool to 999 workers.', ctx)
