from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import time
from pathlib import Path

CASES_CSV = Path("eval/real_software_cases.csv")
LOGS_DIR = Path("eval/real_software_logs")
OPTIONS_DIR = Path("backend/data/db_options")
GT_CSV = Path("eval/real_software_ground_truth.csv")

DEMO_APP_LOGS = {
    "RC-09": (
        "2026-12-16 09:25:00 INFO [app=v2.0] Payment processed user_id=u1 amount=15.0\n"
        "2026-12-16 09:25:01 INFO [app=v2.0] Payment processed user_id=u2 amount=22.0\n"
        "2026-12-16 09:25:02 ERROR [app=v2.0] Payment failed user_id=u9: Connection pool saturated at MAX_POOL_CAP=8\n"
        "2026-12-16 09:25:03 ERROR [app=v2.0] Payment failed user_id=u10: Connection pool saturated at MAX_POOL_CAP=8\n"
    ),
    "RC-10": (
        "2026-12-16 09:30:00 INFO [app=v2.0] Startup health check passed\n"
        "2026-12-16 09:30:02 ERROR [app=v2.0] Audit logger init failed: FileNotFoundError: [Errno 2] No such file or directory: 'logs/audit.log'\n"
    ),
    "RC-11": (
        "2026-12-16 09:35:00 INFO [app=v1.0] Payment processed user_id=u1 amount=12.5\n"
        "2026-12-16 09:35:03 ERROR [app=v1.0] Payment commit failed: sqlite3.OperationalError: database is locked\n"
        "2026-12-16 09:35:04 ERROR [app=v1.0] Payment commit failed: sqlite3.OperationalError: database is locked\n"
    ),
    "RC-12": (
        "2026-12-16 09:40:00 INFO [app=v1.0] Payment processed user_id=u2 amount=40.0\n"
        "2026-12-16 09:40:01 WARNING [app=v1.0] Rejected invalid payment amount=-50.0 user_id=u3\n"
    ),
    "RC-28": (
        "2026-12-16 09:45:00 INFO [app=v2.0] Payment processed user_id=u4 amount=19.0\n"
        "2026-12-16 09:45:04 ERROR [app=v2.0] Payment failed user_id=u8: Database query timed out after 1.5s\n"
    ),
    "RC-29": (
        "2026-12-16 09:50:00 INFO [app=v2.0] Payment processed user_id=u5 amount=30.0\n"
        "2026-12-16 09:50:02 ERROR [app=v2.0] HTTP 422 Unprocessable Entity: field required 'currency' in request body\n"
    ),
    "RC-30": (
        "2026-12-16 09:55:00 INFO [app=v2.0] Payment processed user_id=u6 amount=25.0\n"
        "2026-12-16 09:55:05 ERROR [app=v2.0] Background dispatcher returned opaque status code EXT-904\n"
    ),
}


def check_environment() -> dict:
    docker_bin = shutil.which("docker")
    docker_running = False
    if docker_bin:
        p = subprocess.run(["docker", "info"], capture_output=True, text=True)
        docker_running = p.returncode == 0

    wsl_bin = shutil.which("wsl")
    wsl_ok = False
    if wsl_bin:
        p = subprocess.run(["wsl", "--status"], capture_output=True, text=True)
        wsl_ok = p.returncode == 0

    total, used, free = shutil.disk_usage(".")
    free_gb = round(free / (1024 ** 3), 1)
    return {
        "docker_cli_found": bool(docker_bin),
        "docker_daemon_running": docker_running,
        "wsl_available": wsl_ok,
        "free_disk_gb": free_gb,
    }


def export_db_option_catalogs() -> list[str]:
    """Capture real option lists from PostgreSQL and MySQL Docker images for Phase 5."""
    OPTIONS_DIR.mkdir(parents=True, exist_ok=True)
    specs = [
        ("postgresql_pg-9.4.txt", ["docker", "run", "--rm", "-u", "postgres", "postgres:9.4", "postgres", "--describe-config"]),
        ("postgresql_pg-14.txt", ["docker", "run", "--rm", "-u", "postgres", "postgres:14-alpine", "postgres", "--describe-config"]),
        ("postgresql_pg-16.txt", ["docker", "run", "--rm", "-u", "postgres", "postgres:16-alpine", "postgres", "--describe-config"]),
        ("mysql_mysql-5.7.txt", ["docker", "run", "--rm", "-u", "mysql", "mysql:5.7", "mysqld", "--verbose", "--help"]),
        ("mysql_mysql-8.0.txt", ["docker", "run", "--rm", "-u", "mysql", "mysql:8.0", "mysqld", "--verbose", "--help"]),
        ("mysql_mysql-8.4.txt", ["docker", "run", "--rm", "-u", "mysql", "mysql:8.4", "mysqld", "--verbose", "--help"]),
    ]
    written = []
    for fname, cmd in specs:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            body = proc.stdout if len(proc.stdout) > 500 else (proc.stdout + "\n" + proc.stderr)
            if len(body.strip()) > 500:
                out_file = OPTIONS_DIR / fname
                out_file.write_text(body, encoding="utf-8")
                written.append(str(out_file))
                print(f"Exported option catalog: {out_file} ({len(body.splitlines())} lines)")
            else:
                print(f"Skipped option catalog {fname}: image/command returned empty output")
        except Exception as exc:
            print(f"Skipped option catalog {fname}: {exc}")
    return written


def _wait_postgres(cname: str, timeout_s: int = 35) -> None:
    for _ in range(timeout_s):
        chk = subprocess.run(
            ["docker", "exec", cname, "pg_isready", "-U", "postgres", "-d", "paydb"],
            capture_output=True,
            text=True,
        )
        if chk.returncode == 0:
            time.sleep(1)
            return
        time.sleep(1)
    raise RuntimeError(f"PostgreSQL container {cname} did not become ready in {timeout_s}s")


def _wait_mysql(cname: str, timeout_s: int = 60) -> None:
    for _ in range(timeout_s):
        chk = subprocess.run(
            ["docker", "exec", cname, "mysqladmin", "ping", "-h", "127.0.0.1", "-uroot", "-psecret"],
            capture_output=True,
            text=True,
        )
        if chk.returncode == 0:
            time.sleep(1)
            return
        time.sleep(1)
    raise RuntimeError(f"MySQL container {cname} did not become ready in {timeout_s}s")


def run_docker_case_with_3_trials(row: dict) -> tuple[str, list[bool]]:
    """Run real fault injection in PostgreSQL/MySQL and verify the candidate fix across 3 trials."""
    sid = row["slot_id"]
    sw = row["software"]
    img = row["docker_image"]
    scenario = row["fault_scenario"]
    cname = f"ifc_{sid.lower()}"
    subprocess.run(["docker", "rm", "-f", cname], capture_output=True, text=True)

    try:
        if sw == "postgresql":
            if scenario == "removed_checkpoint_segments_param":
                fault = subprocess.run(
                    ["docker", "run", "--rm", "-e", "POSTGRES_PASSWORD=secret", img, "-c", "checkpoint_segments=16"],
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
                trials = []
                for val in (24, 32, 48):
                    fix_p = subprocess.run(
                        ["docker", "run", "--rm", "-e", "POSTGRES_PASSWORD=secret", img, "-c", f"checkpoint_segments={val}"],
                        capture_output=True,
                        text=True,
                        timeout=90,
                    )
                    trials.append(fix_p.returncode == 0)
                return (fault.stdout + "\n" + fault.stderr).strip(), trials

            subprocess.run(
                [
                    "docker", "run", "-d", "--name", cname,
                    "-e", "POSTGRES_PASSWORD=secret",
                    "-e", "POSTGRES_DB=paydb",
                    "-e", "POSTGRES_HOST_AUTH_METHOD=scram-sha-256",
                    img, "-c", "max_connections=6", "-c", "superuser_reserved_connections=2",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            _wait_postgres(cname)
            extra_err_lines: list[str] = []
            trials: list[bool] = []

            if scenario in ("max_connections_exhaustion", "superuser_reserved_slots_full"):
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CREATE ROLE app_user LOGIN PASSWORD 'apppass'; GRANT CONNECT ON DATABASE paydb TO app_user;"],
                    capture_output=True, text=True,
                )
                procs = [
                    subprocess.Popen(
                        ["docker", "exec", "-e", "PGPASSWORD=apppass", cname, "psql", "-h", "127.0.0.1", "-U", "app_user", "-d", "paydb", "-c", "SELECT pg_sleep(1.5);"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    for _ in range(8)
                ]
                for p in procs:
                    _, err = p.communicate(timeout=20)
                    if err.strip():
                        extra_err_lines.append(err.strip())
                # Verify fix: container with increased max_connections=50 handles 8 concurrent sessions across 3 trials
                fix_cname = f"{cname}_fix"
                subprocess.run(["docker", "rm", "-f", fix_cname], capture_output=True, text=True)
                try:
                    subprocess.run(
                        ["docker", "run", "-d", "--name", fix_cname, "-e", "POSTGRES_PASSWORD=secret", "-e", "POSTGRES_DB=paydb", img, "-c", "max_connections=50"],
                        check=True, capture_output=True, text=True,
                    )
                    _wait_postgres(fix_cname)
                    for _ in range(3):
                        fprocs = [
                            subprocess.Popen(
                                ["docker", "exec", fix_cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "SELECT pg_sleep(0.2);"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            )
                            for _ in range(8)
                        ]
                        rcs = [p.wait(timeout=20) for p in fprocs]
                        trials.append(all(rc == 0 for rc in rcs))
                finally:
                    subprocess.run(["docker", "rm", "-f", fix_cname], capture_output=True, text=True)

            elif scenario in ("pg_sleep_statement_timeout", "reporting_query_statement_timeout"):
                p = subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "SET statement_timeout = '100ms'; SELECT pg_sleep(0.4);"],
                    capture_output=True, text=True,
                )
                if p.stderr.strip():
                    extra_err_lines.append(p.stderr.strip())
                for _ in range(3):
                    fp = subprocess.run(
                        ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "SET statement_timeout = '2000ms'; SELECT pg_sleep(0.15);"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario in ("missing_wal_archive_dir", "missing_tablespace_directory"):
                p = subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CREATE TABLESPACE missing_ts LOCATION '/tmp/nonexistent_pg_ts';"],
                    capture_output=True, text=True,
                )
                if p.stderr.strip():
                    extra_err_lines.append(p.stderr.strip())
                for t in range(1, 4):
                    subprocess.run(
                        ["docker", "exec", cname, "sh", "-c", f"mkdir -p /tmp/fixed_pg_ts_{t} && chown postgres:postgres /tmp/fixed_pg_ts_{t}"],
                        capture_output=True, text=True,
                    )
                    fp = subprocess.run(
                        ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", f"CREATE TABLESPACE fixed_ts_{t} LOCATION '/tmp/fixed_pg_ts_{t}';"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario == "invalid_role_password":
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CREATE ROLE billing_app LOGIN PASSWORD 'goodpass';"],
                    capture_output=True, text=True,
                )
                p = subprocess.run(
                    ["docker", "exec", "-e", "PGPASSWORD=wrongpass", cname, "psql", "-h", "127.0.0.1", "-U", "billing_app", "-d", "paydb", "-c", "SELECT 1;"],
                    capture_output=True, text=True,
                )
                if p.stderr.strip():
                    extra_err_lines.append(p.stderr.strip())
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "ALTER USER billing_app WITH PASSWORD 'rotatedpass';"],
                    capture_output=True, text=True,
                )
                for _ in range(3):
                    fp = subprocess.run(
                        ["docker", "exec", "-e", "PGPASSWORD=rotatedpass", cname, "psql", "-h", "127.0.0.1", "-U", "billing_app", "-d", "paydb", "-c", "SELECT 1;"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario == "table_select_permission_denied":
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CREATE TABLE ledger_entries(id int); CREATE ROLE billing_app LOGIN PASSWORD 'goodpass';"],
                    capture_output=True, text=True,
                )
                p = subprocess.run(
                    ["docker", "exec", "-e", "PGPASSWORD=goodpass", cname, "psql", "-h", "127.0.0.1", "-U", "billing_app", "-d", "paydb", "-c", "SELECT * FROM ledger_entries;"],
                    capture_output=True, text=True,
                )
                if p.stderr.strip():
                    extra_err_lines.append(p.stderr.strip())
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "GRANT SELECT ON ledger_entries TO billing_app;"],
                    capture_output=True, text=True,
                )
                for _ in range(3):
                    fp = subprocess.run(
                        ["docker", "exec", "-e", "PGPASSWORD=goodpass", cname, "psql", "-h", "127.0.0.1", "-U", "billing_app", "-d", "paydb", "-c", "SELECT * FROM ledger_entries;"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario == "two_tx_sharelock_deadlock":
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CREATE TABLE acct(id int primary key, bal int); INSERT INTO acct VALUES (1,100),(2,100);"],
                    capture_output=True, text=True,
                )
                p1 = subprocess.Popen(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "BEGIN; UPDATE acct SET bal=bal-10 WHERE id=1; SELECT pg_sleep(0.6); UPDATE acct SET bal=bal+10 WHERE id=2; COMMIT;"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                time.sleep(0.15)
                p2 = subprocess.Popen(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "BEGIN; UPDATE acct SET bal=bal-10 WHERE id=2; SELECT pg_sleep(0.6); UPDATE acct SET bal=bal+10 WHERE id=1; COMMIT;"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                _, e1 = p1.communicate(timeout=20)
                _, e2 = p2.communicate(timeout=20)
                if e1.strip():
                    extra_err_lines.append(e1.strip())
                if e2.strip():
                    extra_err_lines.append(e2.strip())
                for _ in range(3):
                    f1 = subprocess.Popen(
                        ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "BEGIN; UPDATE acct SET bal=bal-1 WHERE id=1; UPDATE acct SET bal=bal+1 WHERE id=2; COMMIT;"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    f2 = subprocess.Popen(
                        ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "BEGIN; UPDATE acct SET bal=bal-1 WHERE id=1; UPDATE acct SET bal=bal+1 WHERE id=2; COMMIT;"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    trials.append(f1.wait(timeout=15) == 0 and f2.wait(timeout=15) == 0)

            else:
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CHECKPOINT; SELECT 1;"],
                    capture_output=True, text=True,
                )
                trials = [False, False, False]

            logs_proc = subprocess.run(["docker", "logs", cname], capture_output=True, text=True)
            combined = (logs_proc.stdout + "\n" + logs_proc.stderr + "\n" + "\n".join(extra_err_lines)).strip()
            return combined, trials

        if sw == "mysql":
            if scenario in ("removed_query_cache_size_option", "removed_default_auth_plugin_opt"):
                bad_opt = "--query-cache-size=64M" if "query_cache" in scenario else "--default-authentication-plugin=mysql_native_password"
                fault = subprocess.run(
                    ["docker", "run", "--rm", "-u", "mysql", img, "mysqld", bad_opt],
                    capture_output=True, text=True, timeout=90,
                )
                trials = []
                for _ in range(3):
                    fp = subprocess.run(
                        ["docker", "run", "--rm", "-u", "mysql", img, "mysqld", bad_opt],
                        capture_output=True, text=True, timeout=90,
                    )
                    trials.append(fp.returncode == 0)
                return (fault.stdout + "\n" + fault.stderr).strip(), trials

            if scenario == "missing_custom_error_log_dir":
                fault = subprocess.run(
                    ["docker", "run", "--rm", "-u", "mysql", img, "mysqld", "--log-error=/nonexistent_mysql_dir/error.log"],
                    capture_output=True, text=True, timeout=90,
                )
                trials = []
                for t in range(1, 4):
                    fp = subprocess.run(
                        ["docker", "run", "--rm", "-u", "mysql", img, "sh", "-c", f"mkdir -p /tmp/mlog_{t} && mysqld --log-error=/tmp/mlog_{t}/error.log --validate-config"],
                        capture_output=True, text=True, timeout=90,
                    )
                    trials.append(fp.returncode == 0)
                return (fault.stdout + "\n" + fault.stderr).strip(), trials

            subprocess.run(
                [
                    "docker", "run", "-d", "--name", cname,
                    "-e", "MYSQL_ROOT_PASSWORD=secret",
                    "-e", "MYSQL_DATABASE=paydb",
                    img, "--max-connections=5", "--log-error-verbosity=3",
                    "--innodb-print-all-deadlocks=ON", "--innodb-lock-wait-timeout=1",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            _wait_mysql(cname)
            extra_err_lines = []
            trials = []

            if scenario == "innodb_two_session_deadlock":
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "CREATE TABLE orders(id INT PRIMARY KEY, qty INT) ENGINE=InnoDB; INSERT INTO orders VALUES (1,10),(2,10);"],
                    capture_output=True, text=True,
                )
                p1 = subprocess.Popen(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "START TRANSACTION; UPDATE orders SET qty=qty-1 WHERE id=1; SELECT SLEEP(0.6); UPDATE orders SET qty=qty+1 WHERE id=2; COMMIT;"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                time.sleep(0.15)
                p2 = subprocess.Popen(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "START TRANSACTION; UPDATE orders SET qty=qty-1 WHERE id=2; SELECT SLEEP(0.6); UPDATE orders SET qty=qty+1 WHERE id=1; COMMIT;"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                _, e1 = p1.communicate(timeout=20)
                _, e2 = p2.communicate(timeout=20)
                for e in (e1, e2):
                    if e.strip():
                        extra_err_lines.append(e.strip())
                for _ in range(3):
                    f1 = subprocess.Popen(
                        ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "START TRANSACTION; UPDATE orders SET qty=qty+1 WHERE id=1; UPDATE orders SET qty=qty+1 WHERE id=2; COMMIT;"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    f2 = subprocess.Popen(
                        ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "START TRANSACTION; UPDATE orders SET qty=qty+1 WHERE id=1; UPDATE orders SET qty=qty+1 WHERE id=2; COMMIT;"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    trials.append(f1.wait(timeout=15) == 0 and f2.wait(timeout=15) == 0)

            elif scenario == "innodb_lock_wait_timeout_exceeded":
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "CREATE TABLE orders(id INT PRIMARY KEY, qty INT) ENGINE=InnoDB; INSERT INTO orders VALUES (1,10);"],
                    capture_output=True, text=True,
                )
                p1 = subprocess.Popen(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "START TRANSACTION; UPDATE orders SET qty=qty+1 WHERE id=1; SELECT SLEEP(2.5); COMMIT;"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                time.sleep(0.3)
                p2 = subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "UPDATE orders SET qty=qty+1 WHERE id=1;"],
                    capture_output=True, text=True,
                )
                p1.communicate(timeout=20)
                if p2.stderr.strip():
                    extra_err_lines.append(p2.stderr.strip())
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "SET GLOBAL innodb_lock_wait_timeout=10;"],
                    capture_output=True, text=True,
                )
                for _ in range(3):
                    fp = subprocess.run(
                        ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "UPDATE orders SET qty=qty+1 WHERE id=1;"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario in ("strict_mode_missing_default_field", "insert_missing_non_null_currency"):
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "CREATE TABLE payments(id INT PRIMARY KEY, currency VARCHAR(8) NOT NULL);"],
                    capture_output=True, text=True,
                )
                p = subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "INSERT INTO payments(id) VALUES (1);"],
                    capture_output=True, text=True,
                )
                if p.stderr.strip():
                    extra_err_lines.append(p.stderr.strip())
                for t in range(1, 4):
                    fp = subprocess.run(
                        ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", f"INSERT INTO payments(id, currency) VALUES ({10 + t}, 'USD');"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario == "host_subnet_access_denied":
                p = subprocess.run(
                    ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-uapp_user", "-pwrongpass", "paydb", "-e", "SELECT 1;"],
                    capture_output=True, text=True,
                )
                if p.stderr.strip():
                    extra_err_lines.append(p.stderr.strip())
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "CREATE USER 'app_user'@'%' IDENTIFIED BY 'goodpass'; GRANT ALL ON paydb.* TO 'app_user'@'%'; FLUSH PRIVILEGES;"],
                    capture_output=True, text=True,
                )
                for _ in range(3):
                    fp = subprocess.run(
                        ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-uapp_user", "-pgoodpass", "paydb", "-e", "SELECT 1;"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario == "max_execution_time_interrupted":
                p = subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "SET SESSION cte_max_recursion_depth=1000000; SET SESSION max_execution_time=20; WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM c WHERE n < 500000) SELECT COUNT(*) FROM c;"],
                    capture_output=True, text=True,
                )
                if p.stderr.strip():
                    extra_err_lines.append(p.stderr.strip())
                for _ in range(3):
                    fp = subprocess.run(
                        ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "SET SESSION max_execution_time=10000; SELECT 1;"],
                        capture_output=True, text=True,
                    )
                    trials.append(fp.returncode == 0)

            elif scenario == "max_connections_151_reached":
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "CREATE USER 'app_user'@'%' IDENTIFIED BY 'apppass'; GRANT SELECT ON paydb.* TO 'app_user'@'%'; FLUSH PRIVILEGES;"],
                    capture_output=True, text=True,
                )
                procs = [
                    subprocess.Popen(
                        ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-uapp_user", "-papppass", "paydb", "-e", "SELECT SLEEP(1.5);"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    for _ in range(8)
                ]
                for p in procs:
                    _, err = p.communicate(timeout=20)
                    if err.strip():
                        extra_err_lines.append(err.strip())
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "SET GLOBAL max_connections=100;"],
                    capture_output=True, text=True,
                )
                for _ in range(3):
                    fprocs = [
                        subprocess.Popen(
                            ["docker", "exec", cname, "mysql", "-h", "127.0.0.1", "-uapp_user", "-papppass", "paydb", "-e", "SELECT SLEEP(0.15);"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                        )
                        for _ in range(8)
                    ]
                    rcs = [p.wait(timeout=20) for p in fprocs]
                    trials.append(all(rc == 0 for rc in rcs))

            else:
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "SELECT 1;"],
                    capture_output=True, text=True,
                )
                trials = [False, False, False]

            logs_proc = subprocess.run(["docker", "logs", cname], capture_output=True, text=True)
            combined = (logs_proc.stdout + "\n" + logs_proc.stderr + "\n" + "\n".join(extra_err_lines)).strip()
            return combined, trials
    finally:
        subprocess.run(["docker", "rm", "-f", cname], capture_output=True, text=True)

    return "", [False, False, False]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-env", action="store_true")
    parser.add_argument("--run-docker", action="store_true")
    args = parser.parse_args()

    if args.check_env or not args.run_docker:
        print(json.dumps(check_environment(), indent=2))
        return

    env = check_environment()
    if not env["docker_daemon_running"]:
        raise RuntimeError("Docker daemon is not running.")

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    export_db_option_catalogs()

    cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    gt_rows = []
    for row in cases:
        sid = row["slot_id"]
        if row["software"] == "demo_app":
            Path(row["log_file"]).write_text(DEMO_APP_LOGS[sid], encoding="utf-8")
            rec = row["expected_recovered"] == "True"
            gt_rows.append({
                "slot_id": sid,
                "split": row["split"],
                "software": "demo_app",
                "cause_class": row["cause_class"],
                "source": "demo_app",
                "trial_1": rec,
                "trial_2": rec,
                "trial_3": rec,
                "recovered": rec,
            })
            continue

        captured_log, trials = run_docker_case_with_3_trials(row)
        Path(row["log_file"]).write_text(captured_log, encoding="utf-8")
        gt_rows.append({
            "slot_id": sid,
            "split": row["split"],
            "software": row["software"],
            "cause_class": row["cause_class"],
            "source": f"docker:{row['docker_image']}",
            "trial_1": trials[0],
            "trial_2": trials[1],
            "trial_3": trials[2],
            "recovered": sum(trials) >= 2,
        })
        print(f"Captured {sid} ({row['software']} / {row['fault_scenario']}): trials={trials}")

    with GT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(gt_rows[0].keys()))
        w.writeheader()
        w.writerows(gt_rows)
    print(f"Saved {len(gt_rows)} ground-truth rows to {GT_CSV}")


if __name__ == "__main__":
    main()
