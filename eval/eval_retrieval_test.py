import csv, json
from pathlib import Path
from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever
from eval.eval_retrieval_dev import compute_metrics

QUERIES_PATH = Path('eval/retrieval_test_queries.json')
OUTPUT_CSV = Path('results/retrieval_test.csv')

def run_test_retrieval() -> list[dict]:
    seed_incidents()
    queries = json.loads(QUERIES_PATH.read_text(encoding='utf-8'))
    retriever = HybridRetriever()
    rows = [compute_metrics(retriever, queries, mode) for mode in ('bm25', 'vector', 'hybrid')]
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_CSV.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['mode', 'num_queries', 'recall_at_1', 'recall_at_3', 'mrr'])
        w.writeheader()
        w.writerows(rows)
    return rows

if __name__ == '__main__':
    for r in run_test_retrieval():
        print(f"{r['mode']:6s} | n={r['num_queries']} | R@1={r['recall_at_1']:.4f} | R@3={r['recall_at_3']:.4f} | MRR={r['mrr']:.4f}")
