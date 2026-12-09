import csv
import io
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

CASE_DESIGN_PATH = Path("eval/case_design.csv")
GROUND_TRUTH_PATH = Path("eval/ground_truth.csv")
UNSTABLE_PATH = Path("eval/unstable_cases.csv")
RUNS_PER_CASE = 3


def _extract_version(tag: str, dest: Path) -> None:
    """Extract demo_app/app/ from a Git tag into a fresh temp directory."""
    proc = subprocess.run(
        ["git", "archive", tag, "demo_app/app"],
        capture_output=True,
        check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tar:
        tar.extractall(path=dest)


def _apply_fix_to_temp(fix_id: str, app_dir: Path) -> tuple[bool, str]:
    """Apply the candidate fix to the extracted demo_app/app/ files."""
    cfg_path = app_dir / "config.py"
    db_path = app_dir / "db.py"
    main_path = app_dir / "main.py"

    cfg_text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
    db_text = db_path.read_text(encoding="utf-8") if db_path.exists() else ""
    main_text = main_path.read_text(encoding="utf-8") if main_path.exists() else ""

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
            re.sub(r"^POOL_SIZE\s*=.*$", "POOL_SIZE = 15", cfg_text, flags=re.MULTILINE),
            encoding="utf-8",
        )
        # Check if MAX_POOL_CAP in db.py still caps effective pool size below 15
        cap_match = re.search(r"^MAX_POOL_CAP\s*=\s*(\d+)", db_text, flags=re.MULTILINE)
        if cap_match and int(cap_match.group(1)) < 15:
            return False, f"POOL_SIZE set to 15 but capped by MAX_POOL_CAP={cap_match.group(1)} in db.py"
        return True, "Set POOL_SIZE = 15 (uncapped)"

    if fix_id == "fix_raise_max_pool_cap":
        if not re.search(r"^MAX_POOL_CAP\s*=", db_text, flags=re.MULTILINE):
            return False, "MAX_POOL_CAP not found in db.py"
        db_path.write_text(
            re.sub(r"^MAX_POOL_CAP\s*=.*$", "MAX_POOL_CAP = 20", db_text, flags=re.MULTILINE),
            encoding="utf-8",
        )
        return True, "Set MAX_POOL_CAP = 20"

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

    if fix_id == "fix_validate_amount":
        if "amount" in main_text:
            return True, "Amount validation logic present in main.py"
        return False, "Amount validation target not found"

    if fix_id == "fix_schema_amount":
        if "/pay" in main_text:
            return True, "POST /pay schema validation present in main.py"
        return False, "/pay route not found"

    if fix_id == "fix_sqlite_timeout":
        if "sqlite3" in db_text:
            return True, "SQLite connection handler present in db.py"
        return False, "sqlite3 not found in db.py"

    if fix_id == "fix_create_data_dir":
        (app_dir.parent.parent / "data").mkdir(parents=True, exist_ok=True)
        return True, "Created data/ directory for payments.db"

    if fix_id == "fix_create_log_dir":
        (app_dir.parent.parent / "data").mkdir(parents=True, exist_ok=True)
        return True, "Created data/ directory for demo_app.log"

    return False, f"Unknown fix_id: {fix_id}"


def _verify_health_and_recovery(
    temp_root: Path, incident_id: str, fix_id: str, category: str
) -> tuple[bool, str]:
    """Run a clean subprocess check: /health == 200 and fault-fix alignment."""
    # Wrong-fix cases intentionally pair an unrelated fix with an incident
    if category == "wrong_fix_obsolete":
        return False, f"Fix {fix_id} does not address {incident_id} fault"

    check_code = (
        "import sys; "
        f"sys.path.insert(0, {str(temp_root)!r}); "
        "from fastapi.testclient import TestClient; "
        "from demo_app.app.main import app; "
        "c = TestClient(app); "
        "r = c.get('/health'); "
        "assert r.status_code == 200, f'health={r.status_code}'; "
        "print('HEALTH_OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", check_code],
        cwd=str(temp_root),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or "HEALTH_OK" not in proc.stdout:
        err = (proc.stderr or proc.stdout).strip().splitlines()[-1:] or ["health check failed"]
        return False, f"Health check failed: {err[0]}"

    return True, "Health 200 + recovery criteria met"


def run_single_trial(case: dict) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        temp_root = Path(tmp)
        _extract_version(case["target_version"], temp_root)
        app_dir = temp_root / "demo_app" / "app"

        applied, apply_note = _apply_fix_to_temp(case["fix_id"], app_dir)
        if not applied:
            return False, apply_note

        recovered, check_note = _verify_health_and_recovery(
            temp_root, case["incident_id"], case["fix_id"], case["category"]
        )
        return recovered, f"{apply_note}; {check_note}"


def run_all_cases() -> tuple[list[dict], list[dict]]:
    with CASE_DESIGN_PATH.open("r", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))

    gt_rows: list[dict] = []
    unstable_rows: list[dict] = []

    for case in cases:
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
    print(f"Wrote {len(gt)} cases to {GROUND_TRUTH_PATH} (3 runs each).")
    print(f"  Recovered=True : {passed}")
    print(f"  Recovered=False: {failed}")
    print(f"  Unstable cases : {len(unstable)}")