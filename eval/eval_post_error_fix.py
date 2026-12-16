import csv, json
from pathlib import Path
from backend.src.change_diff import compute_version_diff
from backend.src.gate import evaluate_fix_compatibility
from eval.run_eval import CASE_DESIGN_PATH, FIX_DEPENDENCIES, GROUND_TRUTH_PATH, SPLIT_PATH, _compute_metrics

OUT_CSV = Path('results/eval_after_error_analysis.csv')

def run_post_error_eval() -> list[dict]:
    cases = {r['case_id']: r for r in csv.DictReader(CASE_DESIGN_PATH.open(encoding='utf-8'))}
    gt = {r['case_id']: (r['recovered'] == 'True') for r in csv.DictReader(GROUND_TRUTH_PATH.open(encoding='utf-8'))}
    split = json.loads(SPLIT_PATH.read_text(encoding='utf-8'))
    diffs, rows = {}, []
    for split_name in ('dev', 'test'):
        recs = []
        for cid in split[split_name]:
            c = cases[cid]
            key = (c['source_version'], c['target_version'])
            if key not in diffs:
                diffs[key] = compute_version_diff(*key)
            res = evaluate_fix_compatibility(c['source_version'], c['target_version'], FIX_DEPENDENCIES[c['fix_id']], diff=diffs[key], verify_target_symbols=True)
            allow = True if res.verdict == 'VALID' else (False if res.verdict == 'OBSOLETE' else None)
            recs.append({'pred_allow': allow, 'recovered': gt[cid], 'verdict': res.verdict})
        rows.append({'split': split_name, 'system': 'Ours_ast_gate_after_error_analysis', **_compute_metrics(recs)})
    with OUT_CSV.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows

if __name__ == '__main__':
    for r in run_post_error_eval():
        print(f"{r['split']:<5} | Acc={r['accuracy_all']:.2f} [{r['acc_ci_lo']:.2f},{r['acc_ci_hi']:.2f}] | DecAcc={r['accuracy_decided']:.2f} | Unk={r['unknown_rate']*100:.1f}% | F1={r['f1']:.2f} | Unsafe={r['unsafe_apply_rate']:.2f} | Block={r['false_block_rate']:.2f}")
