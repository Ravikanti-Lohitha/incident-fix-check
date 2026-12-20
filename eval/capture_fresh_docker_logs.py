from __future__ import annotations

import argparse, csv, json, subprocess, time
from pathlib import Path

CASES_CSV = Path("eval/fresh_docker_cases.csv")
OUT_DIR = Path("eval/fresh_docker_logs")
MANIFEST_PATH = OUT_DIR / "capture_manifest.json"


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")


def _pg_exec(cname: str, sql: str, user: str = "postgres", pw: str = "secret"):
    return _run(["docker", "exec", "-e", f"PGPASSWORD={pw}", cname, "psql", "-h", "127.0.0.1", "-U", user, "-d", "postgres", "-c", sql], timeout=30)


def _my_exec(cname: str, sql: str, user: str = "root", pw: str = "secret", pub_key: bool = False):
    cmd = ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-u", user, f"-p{pw}"]
    if pub_key:
        cmd.append("--get-server-public-key")
    return _run(cmd + ["-e", sql], timeout=30)


def _wait_ready(fn, label: str, limit_s: int, step_s: float) -> None:
    deadline = time.time() + limit_s
    while time.time() < deadline:
        if fn().returncode == 0:
            return
        time.sleep(step_s)
    raise RuntimeError(f"{label} did not become ready in {limit_s}s")


def _capture_pg(cname: str, scenario: str) -> str:
    chunks: list[str] = []
    if scenario == "pg_role_conn_limit":
        _pg_exec(cname, "CREATE ROLE svc_worker LOGIN PASSWORD 'pw' CONNECTION LIMIT 1;")
        bg = subprocess.Popen(["docker", "exec", "-e", "PGPASSWORD=pw", cname, "psql", "-h", "127.0.0.1", "-U", "svc_worker", "-d", "postgres", "-c", "SELECT pg_sleep(5);"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(1.2)
        fg = _pg_exec(cname, "SELECT 1;", user="svc_worker", pw="pw")
        chunks += [fg.stdout, fg.stderr]
        bg.communicate(timeout=20)
    elif scenario == "pg_idle_in_tx_timeout":
        p = subprocess.Popen(["docker", "exec", "-i", "-e", "PGPASSWORD=secret", cname, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert p.stdin is not None
        p.stdin.write("SET idle_in_transaction_session_timeout = '200ms';\nBEGIN;\nSELECT 1;\n")
        p.stdin.flush()
        time.sleep(1.5)
        p.stdin.write("SELECT 2;\n\\q\n")
        p.stdin.flush()
        out, err = p.communicate(timeout=20)
        chunks += [out, err]
    elif scenario == "pg_copy_missing_csv":
        _pg_exec(cname, "CREATE TABLE imports_fx(id int);")
        fg = _pg_exec(cname, "COPY imports_fx FROM '/var/tmp/nonexistent_batch_load.csv' CSV;")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_nowait_row_lock":
        _pg_exec(cname, "CREATE TABLE orders_fx(id int PRIMARY KEY, state text); INSERT INTO orders_fx VALUES (1, 'open');")
        bg = subprocess.Popen(["docker", "exec", "-e", "PGPASSWORD=secret", cname, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres", "-c", "BEGIN; SELECT * FROM orders_fx WHERE id = 1 FOR UPDATE; SELECT pg_sleep(4); COMMIT;"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(1.2)
        fg = _pg_exec(cname, "SELECT * FROM orders_fx WHERE id = 1 FOR UPDATE NOWAIT;")
        chunks += [fg.stdout, fg.stderr]
        bg.communicate(timeout=20)
    elif scenario == "pg_invalid_int_syntax":
        fg = _pg_exec(cname, "SELECT CAST('not_a_number' AS integer);")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_null_not_null_insert":
        _pg_exec(cname, "CREATE TABLE invoices_fx(id int PRIMARY KEY, tax_code text NOT NULL);")
        fg = _pg_exec(cname, "INSERT INTO invoices_fx(id, tax_code) VALUES (1, NULL);")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_role_create_denied":
        _pg_exec(cname, "CREATE ROLE ro_analyst LOGIN PASSWORD 'pw';")
        fg = _pg_exec(cname, "CREATE TABLE unauthorized_tbl(id int);", user="ro_analyst", pw="pw")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_unique_violation":
        _pg_exec(cname, "CREATE TABLE skus_fx(sku text PRIMARY KEY); INSERT INTO skus_fx VALUES ('SKU-100');")
        fg = _pg_exec(cname, "INSERT INTO skus_fx VALUES ('SKU-100');")
        chunks += [fg.stdout, fg.stderr]
    else:
        raise ValueError(f"Unknown PG scenario: {scenario}")
    return "\n".join(c for c in chunks if c)


def _capture_mysql(cname: str, scenario: str) -> str:
    chunks: list[str] = []
    _my_exec(cname, "CREATE DATABASE IF NOT EXISTS testdb;")
    if scenario == "mysql_max_user_conns":
        _my_exec(cname, "CREATE USER 'worker_fx'@'%' IDENTIFIED BY 'pw123' WITH MAX_USER_CONNECTIONS 1;")
        bg = subprocess.Popen(["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-u", "worker_fx", "-ppw123", "--get-server-public-key", "-e", "SELECT SLEEP(5);"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(1.2)
        fg = _my_exec(cname, "SELECT 1;", user="worker_fx", pw="pw123", pub_key=True)
        chunks += [fg.stdout, fg.stderr]
        bg.communicate(timeout=20)
    elif scenario == "mysql_idle_disconnect":
        p = subprocess.Popen(["docker", "exec", "-i", cname, "mysql", "-h", "127.0.0.1", "-u", "root", "-psecret", "-B", "-N"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert p.stdin is not None
        p.stdin.write("SET SESSION wait_timeout = 1;\nSELECT 1;\n")
        p.stdin.flush()
        time.sleep(2.6)
        p.stdin.write("SELECT 2;\nexit\n")
        p.stdin.flush()
        out, err = p.communicate(timeout=20)
        chunks += [out, err]
    elif scenario == "mysql_load_missing_file":
        _my_exec(cname, "CREATE TABLE testdb.imports_fx(id int);")
        fg = _my_exec(cname, "LOAD DATA INFILE '/var/lib/mysql-files/nonexistent_batch_load.csv' INTO TABLE testdb.imports_fx;")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_nowait_row_lock":
        _my_exec(cname, "CREATE TABLE testdb.orders_fx(id int PRIMARY KEY, state varchar(20)) ENGINE=InnoDB; INSERT INTO testdb.orders_fx VALUES (1, 'open');")
        bg = subprocess.Popen(["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-u", "root", "-psecret", "-e", "START TRANSACTION; SELECT * FROM testdb.orders_fx WHERE id = 1 FOR UPDATE; SELECT SLEEP(4); COMMIT;"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(1.2)
        fg = _my_exec(cname, "SELECT * FROM testdb.orders_fx WHERE id = 1 FOR UPDATE NOWAIT;")
        chunks += [fg.stdout, fg.stderr]
        bg.communicate(timeout=20)
    elif scenario == "mysql_invalid_int":
        _my_exec(cname, "CREATE TABLE testdb.metrics_fx(id int PRIMARY KEY, qty int NOT NULL);")
        fg = _my_exec(cname, "INSERT INTO testdb.metrics_fx(id, qty) VALUES (1, 'bad_int');")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_null_not_null":
        _my_exec(cname, "CREATE TABLE testdb.invoices_fx(id int PRIMARY KEY, tax_code varchar(32) NOT NULL);")
        fg = _my_exec(cname, "INSERT INTO testdb.invoices_fx(id, tax_code) VALUES (1, NULL);")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_cmd_denied":
        _my_exec(cname, "CREATE TABLE testdb.ledger_fx(id int PRIMARY KEY); CREATE USER 'reader_fx'@'%' IDENTIFIED BY 'pw123'; GRANT SELECT ON testdb.ledger_fx TO 'reader_fx'@'%';")
        fg = _my_exec(cname, "DELETE FROM testdb.ledger_fx;", user="reader_fx", pw="pw123", pub_key=True)
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_dup_entry":
        _my_exec(cname, "CREATE TABLE testdb.skus_fx(sku varchar(32) PRIMARY KEY); INSERT INTO testdb.skus_fx VALUES ('SKU-100');")
        fg = _my_exec(cname, "INSERT INTO testdb.skus_fx VALUES ('SKU-100');")
        chunks += [fg.stdout, fg.stderr]
    else:
        raise ValueError(f"Unknown MySQL scenario: {scenario}")
    return "\n".join(c for c in chunks if c)


def run_capture() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, object]] = []
    for row in csv.DictReader(CASES_CSV.open(encoding="utf-8")):
        slot, sw, img, scen = row["slot_id"], row["software"], row["docker_image"], row["scenario"]
        cname = f"fx-{slot.lower()}"
        print(f"=== Capturing {slot} ({sw}, {img}, {scen}) ===", flush=True)
        _run(["docker", "rm", "-f", cname])
        try:
            env = "POSTGRES_PASSWORD=secret" if sw == "postgresql" else "MYSQL_ROOT_PASSWORD=secret"
            start = _run(["docker", "run", "-d", "--name", cname, "-e", env, img])
            if start.returncode != 0:
                raise RuntimeError(f"docker run failed: {start.stderr}")
            if sw == "postgresql":
                _wait_ready(lambda: _pg_exec(cname, "SELECT 1;"), cname, 60, 1.0)
                client_out = _capture_pg(cname, scen)
            elif sw == "mysql":
                _wait_ready(lambda: _my_exec(cname, "SELECT 1;"), cname, 90, 1.5)
                client_out = _capture_mysql(cname, scen)
            else:
                raise ValueError(f"Unsupported software: {sw}")
            time.sleep(0.5)
            dlogs = _run(["docker", "logs", cname], timeout=30)
            combined = "\n".join(p for p in (dlogs.stdout, dlogs.stderr, client_out) if p.strip())
            log_path = OUT_DIR / f"{slot}.log"
            log_path.write_text(combined + "\n", encoding="utf-8")
            tail = next((ln for ln in reversed(client_out.splitlines()) if ln.strip()), "")
            manifest.append({"slot_id": slot, "software": sw, "docker_image": img, "scenario": scen, "line_count": len(combined.splitlines()), "client_last_line": tail[:200]})
            print(f"  saved {log_path} ({len(combined.splitlines())} lines) | last: {tail[:140]}", flush=True)
        finally:
            _run(["docker", "rm", "-f", cname])
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote manifest: {MANIFEST_PATH}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-env", action="store_true")
    ap.add_argument("--run-docker", action="store_true")
    args = ap.parse_args()
    if args.check_env:
        r = _run(["docker", "--version"])
        print(r.stdout.strip() or r.stderr.strip())
        if r.returncode != 0:
            raise SystemExit(1)
    if args.run_docker:
        run_capture()


if __name__ == "__main__":
    main()
