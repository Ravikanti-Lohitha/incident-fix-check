import csv, json, os, statistics, time
from pathlib import Path
from backend.src.database import get_all_incidents, seed_incidents
from backend.src.pipeline import analyze_incident

EXPECTED_CAUSE_KEYWORDS = {
    'INC-001': 'pool exhausted', 'INC-002': 'pool exhausted', 'INC-003': 'pool exhausted',
    'INC-004': 'invalid', 'INC-005': 'missing required field',
    'INC-006': 'sqlite', 'INC-007': 'directory', 'INC-008': 'directory',
    'INC-009': 'pool exhausted', 'INC-010': 'pool exhausted', 'INC-011': 'invalid',
}

def keyword_baseline_cause(log_line: str) -> str:
    u = log_line.upper()
    if 'TIMED OUT' in u or 'TIMEOUT' in u:
        return 'Connection pool exhausted'
    if 'INVALID' in u:
        return 'Invalid payment amount'
    if '422' in u or 'MISSING' in u:
        return 'Missing required field'
    return 'Unclassified'

def run_aux_metrics() -> dict:
    seed_incidents()
    incidents = {i['incident_id']: i for i in get_all_incidents()}
    cases = {r['case_id']: r for r in csv.DictReader(open('eval/case_design.csv', encoding='utf-8'))}
    test_ids = json.loads(Path('eval/split.json').read_text(encoding='utf-8'))['test']
    prev_key = os.environ.pop('GEMINI_API_KEY', None)
    latencies, rc_hits, base_hits, high_conf, low_conf = [], [], [], [], []
    try:
        for cid in test_ids:
            c = cases[cid]
            inc = incidents[c['incident_id']]
            log_line = inc['symptom'].replace('<*>', '1.0').replace(inc['app_version'], c['target_version'])
            t0 = time.perf_counter()
            res = analyze_incident(log_line, target_version=c['target_version'])
            latencies.append((time.perf_counter() - t0) * 1000.0)
            top_rc = res['evidence']['ranked_causes'][0]
            kw = EXPECTED_CAUSE_KEYWORDS[c['incident_id']]
            hit = kw in top_rc['cause'].lower()
            rc_hits.append(hit)
            base_hits.append(kw in keyword_baseline_cause(log_line).lower())
            (high_conf if top_rc['confidence'] >= 0.65 else low_conf).append(hit)
    finally:
        if prev_key:
            os.environ['GEMINI_API_KEY'] = prev_key
    lat_sorted = sorted(latencies)
    p95 = lat_sorted[min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))]
    out = {
        'n_test': len(test_ids),
        'latency_ms': {'mean': round(statistics.mean(latencies), 2), 'median': round(statistics.median(latencies), 2), 'p95': round(p95, 2)},
        'root_cause_accuracy': round(sum(rc_hits) / len(rc_hits), 4),
        'keyword_baseline_accuracy': round(sum(base_hits) / len(base_hits), 4),
        'calibration': {
            'high_conf_n': len(high_conf),
            'high_conf_acc': round(sum(high_conf) / len(high_conf), 4) if high_conf else 0.0,
            'low_conf_n': len(low_conf),
            'low_conf_acc': round(sum(low_conf) / len(low_conf), 4) if low_conf else 0.0,
        },
    }
    Path('results/auxiliary_metrics.json').write_text(json.dumps(out, indent=2), encoding='utf-8')
    return out

if __name__ == '__main__':
    print(json.dumps(run_aux_metrics(), indent=2))
