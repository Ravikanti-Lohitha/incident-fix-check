import csv
import json
from pathlib import Path

from backend.src.database import seed_incidents
from backend.src.retriever import HybridRetriever

QUERIES_PATH = Path("eval/retrieval_dev_queries.json")
OUTPUT_CSV = Path("results/retrieval_dev.csv")


def compute_metrics(retriever: HybridRetriever, queries: list[dict], mode: str) -> dict:
    recall_at_1 = 0
    recall_at_3 = 0
    rr_sum = 0.0

    for item in queries:
        expected = set(item["expected_ids"])
        hits = retriever.search(item["query"], top_k=5, mode=mode)
        hit_ids = [h["incident_id"] for h in hits]

        if hit_ids[:1] and hit_ids[0] in expected:
            recall_at_1 += 1
        if any(hid in expected for hid in hit_ids[:3]):
            recall_at_3 += 1

        rr = 0.0
        for rank, hid in enumerate(hit_ids, start=1):
            if hid in expected:
                rr = 1.0 / rank
                break
        rr_sum += rr

    n = max(len(queries), 1)
    return {
        "mode": mode,
        "num_queries": len(queries),
        "recall_at_1": round(recall_at_1 / n, 4),
        "recall_at_3": round(recall_at_3 / n, 4),
        "mrr": round(rr_sum / n, 4),
    }


def run_eval() -> list[dict]:
    seed_incidents()
    queries = json.loads(QUERIES_PATH.read_text(encoding="utf-8"))
    retriever = HybridRetriever()

    rows = [compute_metrics(retriever, queries, mode) for mode in ("bm25", "vector", "hybrid")]

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["mode", "num_queries", "recall_at_1", "recall_at_3", "mrr"]
        )
        writer.writeheader()
        writer.writerows(rows)

    return rows


if __name__ == "__main__":
    results = run_eval()
    print(f"Saved dev retrieval metrics to {OUTPUT_CSV}:")
    for r in results:
        print(
            f"  {r['mode']:6s} | queries={r['num_queries']} | "
            f"Recall@1={r['recall_at_1']:.4f} | Recall@3={r['recall_at_3']:.4f} | MRR={r['mrr']:.4f}"
        )