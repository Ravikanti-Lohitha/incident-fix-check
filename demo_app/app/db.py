import os
import sqlite3
import threading
import time
from demo_app.app import config

MAX_POOL_CAP = 8
EFFECTIVE_POOL_SIZE = min(config.POOL_SIZE, MAX_POOL_CAP)

_pool_semaphore = threading.BoundedSemaphore(EFFECTIVE_POOL_SIZE)
_in_use_lock = threading.Lock()
_in_use = 0


def init_db() -> None:
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            amount REAL NOT NULL,
            status TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def record_payment(user_id: str, amount: float) -> int:
    global _in_use
    acquired = _pool_semaphore.acquire(timeout=config.DB_CONNECT_TIMEOUT)
    if not acquired:
        with _in_use_lock:
            current_in_use = _in_use
        raise TimeoutError(
            f"Database connection timed out after {config.DB_CONNECT_TIMEOUT}s "
            f"(in_use={current_in_use} of pool_size={EFFECTIVE_POOL_SIZE})"
        )

    with _in_use_lock:
        _in_use += 1

    try:
        time.sleep(config.QUERY_DELAY_SEC)
        conn = sqlite3.connect(config.DB_PATH)
        cursor = conn.execute(
            "INSERT INTO payments (user_id, amount, status, created_at) VALUES (?, ?, ?, ?)",
            (user_id, amount, "SUCCESS", time.time()),
        )
        conn.commit()
        payment_id = cursor.lastrowid
        conn.close()
        return payment_id
    finally:
        with _in_use_lock:
            _in_use -= 1
        _pool_semaphore.release()