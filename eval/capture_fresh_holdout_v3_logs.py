from __future__ import annotations

import argparse, csv, json, subprocess, time
from pathlib import Path

CASES_CSV = Path("eval/fresh_holdout_v3_cases.csv")
OUT_DIR = Path("eval/fresh_holdout_v3_logs")
MANIFEST_PATH = OUT_DIR / "capture_manifest.json"
DEFAULT_IMAGES = {"postgresql": "postgres:16", "mysql": "mysql:8.0"}


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")


def _pg_exec(cname: str, sql: str, user: str = "postgres", pw: str = "secret", db: str = "postgres"):
    return _run(
        ["docker", "exec", "-e", f"PGPASSWORD={pw}", cname, "psql", "-h", "127.0.0.1", "-U", user, "-d", db, "-c", sql],
        timeout=30,
    )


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
    if scenario == "pg_db_connection_limit":
        for stmt in (
            "CREATE ROLE svc_hx LOGIN PASSWORD 'pw';",
            "CREATE DATABASE holdout_db;",
            "ALTER DATABASE holdout_db CONNECTION LIMIT 1;",
        ):
            r = _pg_exec(cname, stmt)
            if r.returncode != 0:
                raise RuntimeError(f"PG setup failed for {stmt!r}: {r.stderr}")
        bg = subprocess.Popen(
            ["docker", "exec", "-e", "PGPASSWORD=pw", cname, "psql", "-h", "127.0.0.1", "-U", "svc_hx", "-d", "holdout_db", "-c", "SELECT pg_sleep(5);"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        time.sleep(1.2)
        fg = _pg_exec(cname, "SELECT 1;", user="svc_hx", pw="pw", db="holdout_db")
        chunks += [fg.stdout, fg.stderr]
        bg.communicate(timeout=20)
        if "too many connections" not in (fg.stderr or "").lower():
            raise RuntimeError(f"Expected 53300 too many connections in FRESH-17, got: {fg.stderr!r}")
    elif scenario == "pg_idle_session_timeout":
        p = subprocess.Popen(
            ["docker", "exec", "-i", "-e", "PGPASSWORD=secret", cname, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        assert p.stdin is not None
        p.stdin.write("SET idle_session_timeout = '1s';\nSELECT 1;\n")
        p.stdin.flush()
        time.sleep(2.4)
        p.stdin.write("SELECT 2;\n\\q\n")
        p.stdin.flush()
        out, err = p.communicate(timeout=20)
        chunks += [out, err]
    elif scenario == "pg_missing_extension_control_file":
        fg = _pg_exec(cname, "CREATE EXTENSION nonexistent_audit_ext;")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_two_session_deadlock":
        _pg_exec(cname, "CREATE TABLE dead_hx(id int PRIMARY KEY, v int); INSERT INTO dead_hx VALUES (1, 0), (2, 0);")
        s1 = subprocess.Popen(
            ["docker", "exec", "-e", "PGPASSWORD=secret", cname, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres",
             "-c", "BEGIN; UPDATE dead_hx SET v = 1 WHERE id = 1; SELECT pg_sleep(1.5); UPDATE dead_hx SET v = 1 WHERE id = 2; COMMIT;"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        time.sleep(0.5)
        s2 = subprocess.Popen(
            ["docker", "exec", "-e", "PGPASSWORD=secret", cname, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres",
             "-c", "BEGIN; UPDATE dead_hx SET v = 2 WHERE id = 2; SELECT pg_sleep(1.5); UPDATE dead_hx SET v = 2 WHERE id = 1; COMMIT;"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        o1, e1 = s1.communicate(timeout=25)
        o2, e2 = s2.communicate(timeout=25)
        chunks += [o1, e1, o2, e2]
    elif scenario == "pg_varchar_length_overflow":
        _pg_exec(cname, "CREATE TABLE codes_hx(id int PRIMARY KEY, code varchar(4));")
        fg = _pg_exec(cname, "INSERT INTO codes_hx VALUES (1, 'TOO_LONG_VAL');")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_undefined_column_insert":
        _pg_exec(cname, "CREATE TABLE shipments_hx(id int PRIMARY KEY, status text);")
        fg = _pg_exec(cname, "INSERT INTO shipments_hx(id, missing_tracking_no) VALUES (1, 'TRK-1');")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_invalid_auth_role_missing":
        fg = _pg_exec(cname, "SELECT 1;", user="ghost_svc_hx", pw="pw")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "pg_foreign_key_violation":
        _pg_exec(cname, "CREATE TABLE orders_hx(id int PRIMARY KEY); CREATE TABLE order_items_hx(id int PRIMARY KEY, order_id int REFERENCES orders_hx(id));")
        fg = _pg_exec(cname, "INSERT INTO order_items_hx VALUES (1, 999);")
        chunks += [fg.stdout, fg.stderr]
    else:
        raise ValueError(f"Unknown PG scenario: {scenario}")
    return "\n".join(c for c in chunks if c)


def _capture_mysql(cname: str, scenario: str) -> str:
    chunks: list[str] = []
    _my_exec(cname, "CREATE DATABASE IF NOT EXISTS testdb;")
    if scenario == "mysql_global_max_user_connections":
        _my_exec(cname, "CREATE USER 'svc_hx'@'%' IDENTIFIED BY 'pw123'; SET GLOBAL max_user_connections = 1;")
        bg = subprocess.Popen(
            ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-u", "svc_hx", "-ppw123", "--get-server-public-key", "-e", "SELECT SLEEP(5);"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        time.sleep(1.2)
        fg = _my_exec(cname, "SELECT 1;", user="svc_hx", pw="pw123", pub_key=True)
        chunks += [fg.stdout, fg.stderr]
        bg.communicate(timeout=20)
    elif scenario == "mysql_max_execution_time_exceeded":
        _my_exec(cname, "CREATE TABLE testdb.t_hx(id int); INSERT INTO testdb.t_hx VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10);")
        fg = _my_exec(
            cname,
            "SET SESSION max_execution_time = 100; "
            "SELECT COUNT(*) FROM testdb.t_hx a, testdb.t_hx b, testdb.t_hx c, testdb.t_hx d, testdb.t_hx e, testdb.t_hx f, testdb.t_hx g "
            "WHERE SHA2(CONCAT(a.id,b.id,c.id,d.id,e.id,f.id,g.id), 512) = 'never';",
        )
        chunks += [fg.stdout, fg.stderr]
        if "3024" not in (fg.stderr or ""):
            raise RuntimeError(f"Expected MySQL 3024 timeout in FRESH-26, got: {fg.stderr!r}")
    elif scenario == "mysql_missing_plugin_library":
        fg = _my_exec(cname, "INSTALL PLUGIN missing_audit SONAME 'nonexistent_audit_plugin.so';")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_innodb_deadlock":
        _my_exec(cname, "CREATE TABLE testdb.dead_hx(id int PRIMARY KEY, v int) ENGINE=InnoDB; INSERT INTO testdb.dead_hx VALUES (1, 0), (2, 0);")
        s1 = subprocess.Popen(
            ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-u", "root", "-psecret",
             "-e", "START TRANSACTION; UPDATE testdb.dead_hx SET v = 1 WHERE id = 1; SELECT SLEEP(1.5); UPDATE testdb.dead_hx SET v = 1 WHERE id = 2; COMMIT;"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        time.sleep(0.5)
        s2 = subprocess.Popen(
            ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-u", "root", "-psecret",
             "-e", "START TRANSACTION; UPDATE testdb.dead_hx SET v = 2 WHERE id = 2; SELECT SLEEP(1.5); UPDATE testdb.dead_hx SET v = 2 WHERE id = 1; COMMIT;"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        o1, e1 = s1.communicate(timeout=25)
        o2, e2 = s2.communicate(timeout=25)
        chunks += [o1, e1, o2, e2]
    elif scenario == "mysql_data_too_long_varchar":
        _my_exec(cname, "CREATE TABLE testdb.codes_hx(id int PRIMARY KEY, country_code varchar(4) NOT NULL);")
        fg = _my_exec(cname, "INSERT INTO testdb.codes_hx VALUES (1, 'TOO_LONG_CODE');")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_unknown_column_insert":
        _my_exec(cname, "CREATE TABLE testdb.shipments_hx(id int PRIMARY KEY, status varchar(20));")
        fg = _my_exec(cname, "INSERT INTO testdb.shipments_hx(id, missing_tracking_no) VALUES (1, 'TRK-1');")
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_specific_privilege_denied":
        _my_exec(cname, "CREATE USER 'app_hx'@'%' IDENTIFIED BY 'pw123';")
        fg = _my_exec(cname, "SET GLOBAL max_connections = 50;", user="app_hx", pw="pw123", pub_key=True)
        chunks += [fg.stdout, fg.stderr]
    elif scenario == "mysql_foreign_key_violation":
        _my_exec(cname, "CREATE TABLE testdb.orders_hx(id int PRIMARY KEY) ENGINE=InnoDB; CREATE TABLE testdb.order_items_hx(id int PRIMARY KEY, order_id int, FOREIGN KEY (order_id) REFERENCES testdb.orders_hx(id)) ENGINE=InnoDB;")
        fg = _my_exec(cname, "INSERT INTO testdb.order_items_hx VALUES (1, 999);")
        chunks += [fg.stdout, fg.stderr]
    else:
        raise ValueError(f"Unknown MySQL scenario: {scenario}")
    return "\n".join(c for c in chunks if c)


def run_capture() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, object]] = []
    for row in csv.DictReader(CASES_CSV.open(encoding="utf-8")):
        slot, sw, scen = row["slot_id"], row["software"], row["scenario"]
        img = row.get("docker_image") or DEFAULT_IMAGES[sw]
        cname = f"hx-{slot.lower()}"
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
            err_lines = [ln.strip() for ln in client_out.splitlines() if ln.strip()]
            tail = err_lines[-1] if err_lines else ""
            manifest.append({
                "slot_id": slot, "software": sw, "docker_image": img, "scenario": scen,
                "line_count": len(combined.splitlines()), "client_last_line": tail[:240],
            })
            print(f"  saved {log_path} ({len(combined.splitlines())} lines) | last: {tail[:160]}", flush=True)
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
