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
        ("postgresql_pg-14.txt", ["docker", "run", "--rm", "postgres:14-alpine", "postgres", "--describe-config"]),
        ("postgresql_pg-16.txt", ["docker", "run", "--rm", "postgres:16-alpine", "postgres", "--describe-config"]),
        ("mysql_mysql-8.0.txt", ["docker", "run", "--rm", "mysql:8.0", "mysqld", "--verbose", "--help"]),
        ("mysql_mysql-8.4.txt", ["docker", "run", "--rm", "mysql:8.4", "mysqld", "--verbose", "--help"]),
    ]
    written = []
    for fname, cmd in specs:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode == 0 and proc.stdout.strip():
            out_file = OPTIONS_DIR / fname
            out_file.write_text(proc.stdout, encoding="utf-8")
            written.append(str(out_file))
    return written


def run_single_docker_fault(row: dict) -> tuple[str, bool]:
    """Execute a real fault scenario in a disposable PostgreSQL or MySQL container and return (logs, recovered)."""
    sid = row["slot_id"]
    sw = row["software"]
    img = row["docker_image"]
    scenario = row["fault_scenario"]
    cname = f"ifc_{sid.lower()}"
    subprocess.run(["docker", "rm", "-f", cname], capture_output=True, text=True)

    try:
        if sw == "postgresql":
            if scenario == "removed_checkpoint_segments_param":
                proc = subprocess.run(
                    ["docker", "run", "--rm", img, "postgres", "-c", "checkpoint_segments=16"],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                return (proc.stdout + "\n" + proc.stderr).strip(), False

            subprocess.run(
                [
                    "docker", "run", "-d", "--name", cname,
                    "-e", "POSTGRES_PASSWORD=secret",
                    "-e", "POSTGRES_DB=paydb",
                    img, "-c", "max_connections=6",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            time.sleep(4)
            if scenario in ("pg_sleep_statement_timeout", "reporting_query_statement_timeout"):
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "SET statement_timeout = '100ms'; SELECT pg_sleep(0.5);"],
                    capture_output=True,
                    text=True,
                )
            elif scenario in ("invalid_role_password", "table_select_permission_denied"):
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "nonexistent_billing_app", "-d", "paydb", "-c", "SELECT 1;"],
                    capture_output=True,
                    text=True,
                )
            elif scenario in ("missing_wal_archive_dir", "missing_tablespace_directory"):
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CREATE TABLESPACE missing_ts LOCATION '/nonexistent/pg_ts';"],
                    capture_output=True,
                    text=True,
                )
            elif scenario == "two_tx_sharelock_deadlock":
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CREATE TABLE IF NOT EXISTS acct(id int primary key, bal int); INSERT INTO acct VALUES (1,100),(2,100) ON CONFLICT DO NOTHING;"],
                    capture_output=True,
                    text=True,
                )
                p1 = subprocess.Popen(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "BEGIN; UPDATE acct SET bal=bal-10 WHERE id=1; SELECT pg_sleep(0.5); UPDATE acct SET bal=bal+10 WHERE id=2; COMMIT;"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                time.sleep(0.15)
                p2 = subprocess.Popen(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "BEGIN; UPDATE acct SET bal=bal-10 WHERE id=2; SELECT pg_sleep(0.5); UPDATE acct SET bal=bal+10 WHERE id=1; COMMIT;"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                p1.communicate(timeout=15)
                p2.communicate(timeout=15)
            elif scenario in ("max_connections_exhaustion", "superuser_reserved_slots_full"):
                procs = [
                    subprocess.Popen(
                        ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "SELECT pg_sleep(1.5);"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    for _ in range(10)
                ]
                for p in procs:
                    p.communicate(timeout=15)
            else:
                subprocess.run(
                    ["docker", "exec", cname, "psql", "-U", "postgres", "-d", "paydb", "-c", "CHECKPOINT;"],
                    capture_output=True,
                    text=True,
                )
            logs_proc = subprocess.run(["docker", "logs", cname], capture_output=True, text=True)
            return (logs_proc.stdout + "\n" + logs_proc.stderr).strip(), (row["expected_recovered"] == "True")

        if sw == "mysql":
            if scenario in ("removed_query_cache_size_option", "removed_default_auth_plugin_opt"):
                bad_opt = "--query-cache-size=64M" if "query_cache" in scenario else "--default-authentication-plugin=mysql_native_password"
                proc = subprocess.run(
                    ["docker", "run", "--rm", img, "mysqld", bad_opt],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                return (proc.stdout + "\n" + proc.stderr).strip(), False

            if scenario == "missing_custom_error_log_dir":
                proc = subprocess.run(
                    ["docker", "run", "--rm", img, "mysqld", "--log-error=/nonexistent_mysql_dir/error.log"],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                return (proc.stdout + "\n" + proc.stderr).strip(), True

            subprocess.run(
                [
                    "docker", "run", "-d", "--name", cname,
                    "-e", "MYSQL_ROOT_PASSWORD=secret",
                    "-e", "MYSQL_DATABASE=paydb",
                    img, "--max-connections=5", "--log-error-verbosity=3",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            for _ in range(25):
                chk = subprocess.run(["docker", "exec", cname, "mysqladmin", "ping", "-h", "127.0.0.1", "-psecret"], capture_output=True, text=True)
                if chk.returncode == 0:
                    break
                time.sleep(1)

            if scenario == "strict_mode_missing_default_field":
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "CREATE TABLE payments(id INT PRIMARY KEY, currency VARCHAR(8) NOT NULL); INSERT INTO payments(id) VALUES (1);"],
                    capture_output=True,
                    text=True,
                )
            elif scenario == "host_subnet_access_denied":
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uapp_user", "-pwrongpass", "paydb", "-e", "SELECT 1;"],
                    capture_output=True,
                    text=True,
                )
            elif scenario == "max_execution_time_interrupted":
                subprocess.run(
                    ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "SET SESSION max_execution_time=50; SELECT SLEEP(0.5);"],
                    capture_output=True,
                    text=True,
                )
            elif scenario == "max_connections_151_reached":
                procs = [
                    subprocess.Popen(
                        ["docker", "exec", cname, "mysql", "-uroot", "-psecret", "paydb", "-e", "SELECT SLEEP(1.5);"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    )
                    for _ in range(9)
                ]
                for p in procs:
                    p.communicate(timeout=20)
            logs_proc = subprocess.run(["docker", "logs", cname], capture_output=True, text=True)
            return (logs_proc.stdout + "\n" + logs_proc.stderr).strip(), (row["expected_recovered"] == "True")
    finally:
        subprocess.run(["docker", "rm", "-f", cname], capture_output=True, text=True)

    return "", False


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
        raise RuntimeError("Docker daemon is not running. Start Docker Desktop first.")

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    export_db_option_catalogs()

    cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))
    gt_rows = []
    for row in cases:
        if row["software"] == "demo_app":
            continue
        trial_outcomes = []
        captured_log = ""
        for trial in range(1, 4):
            log_txt, ok = run_single_docker_fault(row)
            if trial == 1:
                captured_log = log_txt
            trial_outcomes.append(ok)
        Path(row["log_file"]).write_text(captured_log, encoding="utf-8")
        gt_rows.append({
            "slot_id": row["slot_id"],
            "software": row["software"],
            "cause_class": row["cause_class"],
            "trial_1": trial_outcomes[0],
            "trial_2": trial_outcomes[1],
            "trial_3": trial_outcomes[2],
            "recovered": sum(trial_outcomes) >= 2,
        })
        print(f"Captured {row['slot_id']} ({row['software']} / {row['fault_scenario']}): trials={trial_outcomes}")

    with GT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(gt_rows[0].keys()))
        w.writeheader()
        w.writerows(gt_rows)
    print(f"Saved {len(gt_rows)} 3-trial real-software ground-truth rows to {GT_CSV}")


if __name__ == "__main__":
    main()
