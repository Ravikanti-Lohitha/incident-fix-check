import argparse
import time
from concurrent.futures import ThreadPoolExecutor
import httpx


def send_payment(idx: int, url: str, amount: float = 100.0) -> int:
    try:
        resp = httpx.post(
            f"{url}/pay",
            json={"user_id": f"user_{idx}", "amount": amount},
            timeout=10.0,
        )
        return resp.status_code
    except Exception:
        return 0


def run_load(url: str, total: int, workers: int, amount: float = 100.0) -> dict:
    start = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(lambda i: send_payment(i, url, amount), range(total)))
    elapsed = round(time.time() - start, 2)

    summary = {
        "total": total,
        "ok_200": statuses.count(200),
        "bad_400": statuses.count(400),
        "err_503": statuses.count(503),
        "other": sum(1 for s in statuses if s not in (200, 400, 503)),
        "elapsed_sec": elapsed,
    }
    print(summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--total", type=int, default=50)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--amount", type=float, default=100.0)
    args = parser.parse_args()
    run_load(args.url, args.total, args.workers, args.amount)