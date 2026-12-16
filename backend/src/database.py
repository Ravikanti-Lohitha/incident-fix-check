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
    seed_v2_extra_incidents()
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


def seed_v2_extra_incidents(db_path_override=None) -> int:
    """Idempotently load INC-012..INC-028 (PostgreSQL, MySQL, demo_app) into the incidents table."""
    import json as _json
    import sqlite3 as _sqlite3
    from pathlib import Path as _Path

    extra_file = _Path(__file__).resolve().parents[1] / "data" / "incidents_v2_extra.json"
    if not extra_file.exists():
        return 0
    items = _json.loads(extra_file.read_text(encoding="utf-8"))

    target_db = db_path_override
    if target_db is None:
        for cand in ("DB_PATH", "DATABASE_PATH", "SQLITE_PATH"):
            if cand in globals():
                target_db = globals()[cand]
                break
    if target_db is None:
        target_db = _Path(__file__).resolve().parents[2] / "backend" / "incidents.db"

    conn = _sqlite3.connect(str(target_db))
    try:
        cols_info = conn.execute("PRAGMA table_info(incidents)").fetchall()
        if not cols_info:
            return 0
        existing_cols = {row[1] for row in cols_info}
        for col_name, col_def in (("software", "TEXT DEFAULT 'demo_app'"), ("cause_class", "TEXT DEFAULT ''")):
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE incidents ADD COLUMN {col_name} {col_def}")
                existing_cols.add(col_name)

        # Tag legacy INC-001..INC-011 with software='demo_app' if blank
        conn.execute("UPDATE incidents SET software = 'demo_app' WHERE software IS NULL OR software = ''")

        inserted = 0
        for item in items:
            row_exists = conn.execute(
                "SELECT 1 FROM incidents WHERE incident_id = ?", (item["incident_id"],)
            ).fetchone()
            if row_exists:
                continue
            row_map = {}
            for col in existing_cols:
                if col == "incident_id":
                    row_map[col] = item["incident_id"]
                elif col == "software":
                    row_map[col] = item["software"]
                elif col == "app_version":
                    row_map[col] = item["app_version"]
                elif col == "cause_class":
                    row_map[col] = item["cause_class"]
                elif col == "symptom":
                    row_map[col] = item["symptom"]
                elif col == "root_cause":
                    row_map[col] = item["root_cause"]
                elif col in ("fix_text", "fix_summary", "fix", "resolution"):
                    row_map[col] = item["fix_summary"]
                elif col in ("fix_steps", "steps", "resolution_steps"):
                    row_map[col] = item["fix_steps"]
                elif col in ("dependencies", "fix_dependencies", "deps"):
                    row_map[col] = _json.dumps(item["dependencies"])
                elif col in ("created_at", "timestamp"):
                    row_map[col] = "2026-12-16T00:00:00Z"
            for _, col, _, notnull, dflt, _ in cols_info:
                if notnull and dflt is None and col not in row_map:
                    row_map[col] = ""
            col_names = list(row_map.keys())
            placeholders = ", ".join("?" for _ in col_names)
            conn.execute(
                f"INSERT INTO incidents ({', '.join(col_names)}) VALUES ({placeholders})",
                [row_map[c] for c in col_names],
            )
            inserted += 1
        conn.commit()
        return inserted
    finally:
        conn.close()

