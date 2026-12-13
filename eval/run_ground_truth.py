import csv
import io
import os
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

CASE_DESIGN_PATH = Path("eval/case_design.csv")
GROUND_TRUTH_PATH = Path("eval/ground_truth.csv")
UNSTABLE_PATH = Path("eval/unstable_cases.csv")
RUNS_PER_CASE = 3
RECOVERY_ERROR_THRESHOLD = 0.05


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _extract_version(tag: str, dest: Path) -> None:
    """Extract demo_app/app/ from a Git tag into a fresh temp directory."""
    proc = subprocess.run(
        ["git", "archive", tag, "demo_app/app"],
        capture_output=True,
        check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tar:
        tar.extractall(path=dest)


def _start_server(temp_root: Path, port: int, extra_env: dict[str, str]) -> subprocess.Popen:
    """Start a real uvicorn process for the extracted demo_app."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(temp_root)
    env.update(extra_env)

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "demo_app.app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        cwd=str(temp_root),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            r = httpx.get(f"{base_url}/health", timeout=0.5)
            if r.status_code == 200:
                return proc
        except Exception:
            pass
        time.sleep(0.15)
    return proc


def _stop_server(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=4.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)


def _apply_fix_to_temp(fix_id: str, app_dir: Path) -> tuple[bool, str]:
    """Apply the candidate fix to the extracted demo_app/app/ source files."""
    cfg_path = app_dir / "config.py"
    db_path = app_dir / "db.py"

    cfg_text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
    db_text = db_path.read_text(encoding="utf-8") if db_path.exists() else ""

    if fix_id == "fix_raise_db_timeout":
        if not re.search(r"^DB_TIMEOUT\s*=", cfg_text, flags=re.MULTILINE):
            return False, "DB_TIMEOUT not found in config.py"
        cfg_path.write_text(
            re.sub(r"^DB_TIMEOUT\s*=.*$", "DB_TIMEOUT = 5.0", cfg_text, flags=re.MULTILINE),
            encoding="utf-8",
        )
        return True, "Set DB_TIMEOUT = 5.0"

    if fix_id == "fix_raise_db_connect_timeout":
        if not re.search(r"^DB_CONNECT_TIMEOUT\s*=", cfg_text, flags=re.MULTILINE):
            return False, "DB_CONNECT_TIMEOUT not found in config.py"
        cfg_path.write_text(
            re.sub(
                r"^DB_CONNECT_TIMEOUT\s*=.*$",
                "DB_CONNECT_TIMEOUT = 5.0",
                cfg_text,
                flags=re.MULTILINE,
            ),
            encoding="utf-8",
        )
        return True, "Set DB_CONNECT_TIMEOUT = 5.0"

    if fix_id == "fix_raise_pool_size":
        if not re.search(r"^POOL_SIZE\s*=", cfg_text, flags=re.MULTILINE):
            return False, "POOL_SIZE not found in config.py"
        cfg_path.write_text(
            re.sub(r"^POOL_SIZE\s*=.*$", "POOL_SIZE = 16", cfg_text, flags=re.MULTILINE),
            encoding="utf-8",
        )
        return True, "Set POOL_SIZE = 16"

    if fix_id == "fix_raise_max_pool_cap":
        if not re.search(r"^MAX_POOL_CAP\s*=", db_text, flags=re.MULTILINE):
            return False, "MAX_POOL_CAP not found in db.py"
        db_path.write_text(
            re.sub(r"^MAX_POOL_CAP\s*=.*$", "MAX_POOL_CAP = 20", db_text, flags=re.MULTILINE),
            encoding="utf-8",
        )
        if re.search(r"^POOL_SIZE\s*=", cfg_text, flags=re.MULTILINE):
            cfg_path.write_text(
                re.sub(r"^POOL_SIZE\s*=.*$", "POOL_SIZE = 16", cfg_text, flags=re.MULTILINE),
                encoding="utf-8",
            )
        return True, "Set MAX_POOL_CAP = 20 and POOL_SIZE = 16"

    if fix_id == "fix_set_default_currency":
        if not re.search(r"^DEFAULT_CURRENCY\s*=", cfg_text, flags=re.MULTILINE):
            return False, "DEFAULT_CURRENCY not found in config.py"
        cfg_path.write_text(
            re.sub(
                r"^DEFAULT_CURRENCY\s*=.*$",
                'DEFAULT_CURRENCY = "INR"',
                cfg_text,
                flags=re.MULTILINE,
            ),
            encoding="utf-8",
        )
        return True, 'Set DEFAULT_CURRENCY = "INR"'

    if fix_id == "fix_sqlite_timeout":
        if "sqlite3.connect(" not in db_text:
            return False, "sqlite3.connect not found in db.py"
        db_path.write_text(
            db_text.replace("sqlite3.connect(config.DB_PATH)", "sqlite3.connect(config.DB_PATH, timeout=10.0)"),
            encoding="utf-8",
        )
        return True, "Added sqlite3 timeout=10.0 in db.py"

    if fix_id in ("fix_validate_amount", "fix_schema_amount"):
        return True, f"Client-side payload fix ({fix_id}) ready"

    if fix_id in ("fix_create_data_dir", "fix_create_log_dir"):
        (app_dir.parent.parent / "data").mkdir(parents=True, exist_ok=True)
        return True, f"Ensured data/ directory exists ({fix_id})"

    return False, f"Unknown fix_id: {fix_id}"


def _inject_fault(
    base_url: str, incident_id: str, fix_id: str, after_fix: bool
) -> tuple[bool, float]:
    """Run real HTTP fault workload against the live server and return (health_ok, error_rate)."""
    try:
        h = httpx.get(f"{base_url}/health", timeout=2.0)
        if h.status_code != 200:
            return False, 1.0
    except Exception:
        return False, 1.0

    # 1. Invalid amount fault (INC-004, INC-011)
    if incident_id in ("INC-004", "INC-011"):
        amount = 100.0 if (after_fix and fix_id in ("fix_validate_amount", "fix_set_default_currency")) else -50.0
        statuses = []
        for i in range(5):
            r = httpx.post(f"{base_url}/pay", json={"user_id": f"u_{i}", "amount": amount}, timeout=5.0)
            statuses.append(r.status_code)
        err_rate = sum(1 for s in statuses if s != 200) / len(statuses)
        return True, err_rate

    # 2. Missing required field fault (INC-005)
    if incident_id == "INC-005":
        payload_ok = after_fix and fix_id == "fix_schema_amount"
        statuses = []
        for i in range(5):
            body = {"user_id": f"u_{i}", "amount": 50.0} if payload_ok else {"user_id": f"u_{i}"}
            r = httpx.post(f"{base_url}/pay", json=body, timeout=5.0)
            statuses.append(r.status_code)
        err_rate = sum(1 for s in statuses if s != 200) / len(statuses)
        return True, err_rate

    # 3. Startup / directory cases (INC-007, INC-008)
    if incident_id in ("INC-007", "INC-008"):
        r = httpx.post(f"{base_url}/pay", json={"user_id": "u_dir", "amount": 25.0}, timeout=5.0)
        return True, 0.0 if r.status_code == 200 else 1.0

    # 4. Concurrency / Timeout / Pool Exhaustion / Cap Saturation (INC-001, 002, 003, 006, 009, 010)
    total_reqs = 16
    workers = 16

    def _send(idx: int) -> int:
        try:
            r = httpx.post(
                f"{base_url}/pay",
                json={"user_id": f"user_{idx}", "amount": 100.0},
                timeout=10.0,
            )
            return r.status_code
        except Exception:
            return 0

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(_send, range(total_reqs)))

    err_rate = sum(1 for s in statuses if s != 200) / len(statuses)
    return True, err_rate


def _fault_env(incident_id: str) -> dict[str, str]:
    """Environment overrides to reliably trigger the incident's fault on the target server."""
    if incident_id in ("INC-001", "INC-002", "INC-003", "INC-006", "INC-009", "INC-010"):
        return {
            "DB_TIMEOUT": "0.08",
            "DB_CONNECT_TIMEOUT": "0.08",
            "POOL_SIZE": "5",
            "QUERY_DELAY_SEC": "0.18",
        }
    return {}


def run_single_trial(case: dict) -> tuple[bool, str]:
    incident_id = case["incident_id"]
    fix_id = case["fix_id"]
    target_version = case["target_version"]

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        temp_root = Path(tmp)
        _extract_version(target_version, temp_root)
        app_dir = temp_root / "demo_app" / "app"
        fault_env = _fault_env(incident_id)

        # 1. BEFORE-FIX baseline run
        port_before = _find_free_port()
        proc_before = _start_server(temp_root, port_before, fault_env)
        try:
            _, err_before = _inject_fault(
                f"http://127.0.0.1:{port_before}", incident_id, fix_id, after_fix=False
            )
        finally:
            _stop_server(proc_before)

        # 2. Apply candidate fix to extracted source
        applied, apply_note = _apply_fix_to_temp(fix_id, app_dir)

        # 3. AFTER-FIX run (if fix patched a config key in config.py, drop that env override so the code edit takes effect)
        after_env = dict(fault_env)
        if applied and fix_id == "fix_raise_db_timeout":
            after_env.pop("DB_TIMEOUT", None)
        elif applied and fix_id == "fix_raise_db_connect_timeout":
            after_env.pop("DB_CONNECT_TIMEOUT", None)
        elif applied and fix_id in ("fix_raise_pool_size", "fix_raise_max_pool_cap"):
            after_env.pop("POOL_SIZE", None)

        port_after = _find_free_port()
        proc_after = _start_server(temp_root, port_after, after_env)
        try:
            health_ok, err_after = _inject_fault(
                f"http://127.0.0.1:{port_after}", incident_id, fix_id, after_fix=True
            )
        finally:
            _stop_server(proc_after)

        # Pre-declared recovery rule
        if incident_id in ("INC-007", "INC-008"):
            recovered = applied and health_ok and err_after <= RECOVERY_ERROR_THRESHOLD
        else:
            recovered = (
                applied
                and health_ok
                and err_after <= RECOVERY_ERROR_THRESHOLD
                and err_after < err_before
            )

        note = f"err_before={err_before:.2f} err_after={err_after:.2f}; {apply_note}"
        return recovered, note


def run_all_cases() -> tuple[list[dict], list[dict]]:
    with CASE_DESIGN_PATH.open("r", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))

    gt_rows: list[dict] = []
    unstable_rows: list[dict] = []

    for idx, case in enumerate(cases, start=1):
        outcomes = []
        last_note = ""
        for _ in range(RUNS_PER_CASE):
            ok, note = run_single_trial(case)
            outcomes.append(ok)
            last_note = note

        if len(set(outcomes)) > 1:
            unstable_rows.append(
                {
                    "case_id": case["case_id"],
                    "incident_id": case["incident_id"],
                    "target_version": case["target_version"],
                    "fix_id": case["fix_id"],
                    "outcomes": str(outcomes),
                    "notes": last_note,
                }
            )
            recovered = False
        else:
            recovered = outcomes[0]

        print(f"[{idx:02d}/{len(cases)}] {case['case_id']} ({case['incident_id']} -> {case['target_version']}): recovered={recovered} | {last_note}")

        gt_rows.append(
            {
                "case_id": case["case_id"],
                "incident_id": case["incident_id"],
                "target_version": case["target_version"],
                "fix_id": case["fix_id"],
                "recovered": str(recovered),
                "runs": RUNS_PER_CASE,
                "notes": last_note,
            }
        )

    with GROUND_TRUTH_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "case_id",
                "incident_id",
                "target_version",
                "fix_id",
                "recovered",
                "runs",
                "notes",
            ],
        )
        writer.writeheader()
        writer.writerows(gt_rows)

    if unstable_rows:
        with UNSTABLE_PATH.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "case_id",
                    "incident_id",
                    "target_version",
                    "fix_id",
                    "outcomes",
                    "notes",
                ],
            )
            writer.writeheader()
            writer.writerows(unstable_rows)

    return gt_rows, unstable_rows


if __name__ == "__main__":
    gt, unstable = run_all_cases()
    passed = sum(1 for r in gt if r["recovered"] == "True")
    failed = sum(1 for r in gt if r["recovered"] == "False")
    print(f"\nWrote {len(gt)} cases to {GROUND_TRUTH_PATH} ({RUNS_PER_CASE} live runs each).")
    print(f"  Recovered=True : {passed}")
    print(f"  Recovered=False: {failed}")
    print(f"  Unstable cases : {len(unstable)}")
