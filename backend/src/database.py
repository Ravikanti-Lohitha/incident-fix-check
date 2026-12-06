import json
import sqlite3
from pathlib import Path

DB_PATH = Path("kb/incidents.db")
SEED_PATH = Path("kb/seed_incidents.json")


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS incidents (
            incident_id TEXT PRIMARY KEY,
            app_version TEXT NOT NULL,
            symptom TEXT NOT NULL,
            root_cause TEXT NOT NULL,
            fix_text TEXT NOT NULL,
            fix_script TEXT,
            fix_dependencies TEXT NOT NULL,
            recovered_on_origin INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            detected_version TEXT,
            similar_incident_id TEXT,
            fix_label TEXT,
            result_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            history_id INTEGER NOT NULL,
            vote TEXT NOT NULL,
            comment TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def seed_incidents() -> int:
    init_db()
    records = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    conn = get_connection()
    for rec in records:
        conn.execute(
            """
            INSERT OR REPLACE INTO incidents (
                incident_id, app_version, symptom, root_cause,
                fix_text, fix_script, fix_dependencies, recovered_on_origin
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["incident_id"],
                rec["app_version"],
                rec["symptom"],
                rec["root_cause"],
                rec["fix_text"],
                rec.get("fix_script", ""),
                json.dumps(rec["fix_dependencies"]),
                1 if rec.get("recovered_on_origin", True) else 0,
            ),
        )
    conn.commit()
    count = conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
    conn.close()
    return count


def get_all_incidents() -> list[dict]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM incidents ORDER BY incident_id").fetchall()
    conn.close()
    result = []
    for row in rows:
        item = dict(row)
        item["fix_dependencies"] = json.loads(item["fix_dependencies"])
        item["recovered_on_origin"] = bool(item["recovered_on_origin"])
        result.append(item)
    return result


if __name__ == "__main__":
    total = seed_incidents()
    print(f"Loaded {total} incidents into {DB_PATH}")