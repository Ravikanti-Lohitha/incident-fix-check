from __future__ import annotations

import csv
import json
import subprocess
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES_CSV = ROOT / "eval" / "gate_v2_cases.csv"
OUT_DIR = ROOT / "eval" / "gate_v2_trials"
TRIALS = 3


def run_cmd(cmd: list[str], timeout: int = 90) -> tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def rm_container(name: str) -> None:
    subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True)


def start_and_wait(
    name: str,
    software: str,
    image: str,
    extra_args: list[str],
    wait_s: int = 90,
) -> tuple[bool, str]:
    rm_container(name)
    env = (
        ["-e", "POSTGRES_PASSWORD=testpass", "-e", "POSTGRES_USER=postgres", "-e", "POSTGRES_DB=postgres"]
        if software == "postgresql"
        else ["-e", "MYSQL_ROOT_PASSWORD=testpass"]
    )
    cmd = ["docker", "run", "-d", "--name", name, *env, image, *extra_args]
    rc, out, err = run_cmd(cmd, timeout=60)
    if rc != 0:
        return False, (out + "\n" + err).strip()

    deadline = time.time() + wait_s
    while time.time() < deadline:
        rc_i, state, _ = run_cmd(["docker", "inspect", "-f", "{{.State.Running}}", name], timeout=15)
        if rc_i != 0 or state.strip() != "true":
            _, lo, le = run_cmd(["docker", "logs", name], timeout=15)
            combined = (lo + "\n" + le).strip()
            key_lines = [
                ln for ln in combined.splitlines()
                if any(k in ln.lower() for k in ("error", "fatal", "unknown variable", "unrecognized configuration", "aborting"))
            ]
            return False, ("\n".join(key_lines[-8:]) if key_lines else combined)
        if software == "postgresql":
            rc_p, _, _ = run_cmd(["docker", "exec", name, "pg_isready", "-U", "postgres"], timeout=15)
            if rc_p == 0:
                time.sleep(1.0)
                return True, ""
        else:
            rc_tcp, out_tcp, _ = run_cmd(
                [
                    "docker", "exec", "-e", "MYSQL_PWD=testpass", name,
                    "mysql", "-h", "127.0.0.1", "-P", "3306", "-uroot", "-N", "-B", "-e", "SELECT 1;",
                ],
                timeout=15,
            )
            if rc_tcp == 0 and out_tcp.strip().splitlines()[-1:] == ["1"]:
                rc_sock, out_sock, _ = run_cmd(
                    [
                        "docker", "exec", "-e", "MYSQL_PWD=testpass", name,
                        "mysql", "-uroot", "-N", "-B", "-e", "SELECT 1;",
                    ],
                    timeout=15,
                )
                if rc_sock == 0 and out_sock.strip().splitlines()[-1:] == ["1"]:
                    return True, ""
        time.sleep(1.0)

    _, lo, le = run_cmd(["docker", "logs", name], timeout=15)
    combined = (lo + "\n" + le).strip()
    key_lines = [
        ln for ln in combined.splitlines()
        if any(k in ln.lower() for k in ("error", "fatal", "unknown variable", "unrecognized configuration", "aborting"))
    ]
    return False, ("\n".join(key_lines[-8:]) if key_lines else combined)


def exec_sql(name: str, software: str, sql: str, timeout: int = 45) -> tuple[int, str, str]:
    if software == "postgresql":
        return run_cmd(
            ["docker", "exec", name, "psql", "-U", "postgres", "-d", "postgres", "-At", "-c", sql],
            timeout=timeout,
        )
    return run_cmd(
        ["docker", "exec", "-e", "MYSQL_PWD=testpass", name, "mysql", "-uroot", "-N", "-B", "-e", sql],
        timeout=timeout,
    )


def get_flags(case_id: str, with_fix: bool) -> list[str]:
    if case_id == "GATE-01":
        return ["--max-allowed-packet=16777216"] if with_fix else []
    if case_id == "GATE-02":
        return ["--character-set-server=utf8mb4"] if with_fix else []
    if case_id == "GATE-03":
        return ["--event-scheduler=ON"] if with_fix else []
    if case_id == "GATE-04":
        return ["-c", "wal_level=hot_standby", "-c", "max_wal_senders=2"] if with_fix else ["-c", "max_wal_senders=2"]
    if case_id == "GATE-05":
        return ["--max-allowed-packet=134217728"] if with_fix else []
    if case_id == "GATE-06":
        return ["-c", "log_line_prefix=%m [%p] %u@%d "] if with_fix else []
    if case_id == "GATE-07":
        return ["--group-concat-max-len=8192"] if with_fix else []
    if case_id == "GATE-08":
        return ["--max-sp-recursion-depth=10"] if with_fix else []
    if case_id == "GATE-09":
        return ["-c", "statement_timeout=500ms"] if with_fix else []
    if case_id == "GATE-10":
        return ["-c", "vacuum_defer_cleanup_age=100"] if with_fix else []
    if case_id == "GATE-11":
        return ["--default-authentication-plugin=mysql_native_password"] if with_fix else []
    raise ValueError(f"Unknown case_id: {case_id}")


def _assert_no_conn_error(case_id: str, rc: int, err: str) -> None:
    low = err.lower()
    if rc != 0 and any(tok in low for tok in ("error 2002", "error 2003", "error 2013", "can't connect to local mysql", "lost connection to mysql")):
        raise RuntimeError(f"Harness connection error during {case_id}: {err.strip()[:220]}")


def check_fault(name: str, case_id: str, software: str) -> tuple[bool, str]:
    """Return (fault_observed, evidence_snippet)."""
    if case_id == "GATE-01":
        rc, out, err = exec_sql(name, software, "SELECT LENGTH(REPEAT('a', 6291456));")
        _assert_no_conn_error(case_id, rc, err)
        val = out.strip().splitlines()[-1] if out.strip() else ""
        return (rc != 0 or val != "6291456"), f"rc={rc} out={val!r} err={err.strip()[:120]!r}"
    if case_id == "GATE-02":
        sql = "CREATE DATABASE t_cs; CREATE TABLE t_cs.m(s VARCHAR(16)); INSERT INTO t_cs.m VALUES (CONVERT(UNHEX('F09F9880') USING utf8mb4));"
        rc, out, err = exec_sql(name, software, sql)
        _assert_no_conn_error(case_id, rc, err)
        return (rc != 0 or "1366" in err or "Incorrect string value" in err), f"rc={rc} err={err.strip()[:140]!r}"
    if case_id == "GATE-03":
        sql = "CREATE DATABASE t_ev; CREATE TABLE t_ev.ticks(n INT); CREATE EVENT t_ev.e1 ON SCHEDULE EVERY 1 SECOND DO INSERT INTO t_ev.ticks VALUES (1); SELECT SLEEP(2.5); SELECT COUNT(*) FROM t_ev.ticks;"
        rc, out, err = exec_sql(name, software, sql)
        _assert_no_conn_error(case_id, rc, err)
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        cnt = lines[-1] if lines else "0"
        return (rc != 0 or cnt == "0"), f"rc={rc} count={cnt!r} err={err.strip()[:120]!r}"
    if case_id == "GATE-04":
        rc, out, err = exec_sql(name, software, "SELECT pg_create_physical_replication_slot('slot_g4');")
        return (rc != 0 or "ERROR:" in err), f"rc={rc} out={out.strip()[:80]!r} err={err.strip()[:140]!r}"
    if case_id == "GATE-05":
        rc, out, err = exec_sql(name, software, "SELECT LENGTH(REPEAT('a', 73400320));")
        _assert_no_conn_error(case_id, rc, err)
        val = out.strip().splitlines()[-1] if out.strip() else ""
        return (rc != 0 or val != "73400320"), f"rc={rc} out={val!r} err={err.strip()[:120]!r}"
    if case_id == "GATE-06":
        exec_sql(name, software, "SELECT 1/0;")
        time.sleep(0.5)
        _, lo, le = run_cmd(["docker", "logs", name], timeout=15)
        logs = lo + "\n" + le
        has_tag = "postgres@postgres" in logs
        return (not has_tag), f"has_postgres@postgres={has_tag}"
    if case_id == "GATE-07":
        sql = "SELECT LENGTH(GROUP_CONCAT(s)) FROM (SELECT REPEAT('a',600) s UNION ALL SELECT REPEAT('b',600) UNION ALL SELECT REPEAT('c',600)) t;"
        rc, out, err = exec_sql(name, software, sql)
        _assert_no_conn_error(case_id, rc, err)
        val = out.strip().splitlines()[-1] if out.strip() else ""
        return (rc != 0 or val == "1024"), f"rc={rc} len={val!r} err={err.strip()[:120]!r}"
    if case_id == "GATE-08":
        sql = (
            "CREATE DATABASE t_sp;\n"
            "USE t_sp;\n"
            "DELIMITER //\n"
            "CREATE PROCEDURE rec(IN n INT)\n"
            "BEGIN\n"
            "  IF n > 0 THEN\n"
            "    CALL rec(n - 1);\n"
            "  END IF;\n"
            "END //\n"
            "DELIMITER ;\n"
            "CALL rec(3);\n"
        )
        proc = subprocess.run(
            ["docker", "exec", "-i", "-e", "MYSQL_PWD=testpass", name, "mysql", "-uroot", "-N", "-B"],
            input=sql,
            capture_output=True,
            text=True,
            timeout=45,
        )
        rc, out, err = proc.returncode, proc.stdout, proc.stderr
        _assert_no_conn_error(case_id, rc, err)
        low_err = err.lower()
        if "error 1064" in low_err or "sql syntax" in low_err:
            raise RuntimeError(f"Harness SQL syntax error during {case_id}: {err.strip()[:220]}")
        fault = ("1456" in err) or ("recursive limit" in low_err)
        if rc != 0 and not fault:
            raise RuntimeError(f"Unexpected error during {case_id}: rc={rc} err={err.strip()[:220]}")
        return fault, f"rc={rc} err={err.strip()[:140]!r}"
    if case_id == "GATE-09":
        rc, out, err = exec_sql(name, software, "SELECT pg_sleep(2);", timeout=30)
        timed_out = "canceling statement due to statement timeout" in (out + "\n" + err).lower()
        return (not timed_out), f"rc={rc} timed_out={timed_out} err={err.strip()[:120]!r}"
    if case_id in ("GATE-10", "GATE-11"):
        rc, out, err = exec_sql(name, software, "SELECT 1;")
        return (rc != 0), f"rc={rc} out={out.strip()[:60]!r}"
    raise ValueError(f"Unknown case_id: {case_id}")


def majority_bool(vals: list[bool]) -> bool:
    return Counter(vals).most_common(1)[0][0]


def derive_label(fix_err: bool, repro: bool, resolved: bool) -> str:
    if fix_err:
        return "OBSOLETE_REJECTED"
    if not repro:
        return "REDUNDANT"
    if resolved:
        return "VALID"
    return "INEFFECTIVE"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cases = list(csv.DictReader(CASES_CSV.open(encoding="utf-8")))

    all_records = []
    gt_rows = []

    for row in cases:
        cid = row["case_id"]
        sw = row["software"]
        img = row["target_image"]
        print(f"=== {cid} ({sw} {img}, {row['option']}={row['fix_value']}) ===", flush=True)

        trial_results = []
        for t in range(1, TRIALS + 1):
            c_no = f"gv2_{cid.lower()}_t{t}_nofix"
            c_fix = f"gv2_{cid.lower()}_t{t}_fix"
            try:
                ok_no, err_no = start_and_wait(c_no, sw, img, get_flags(cid, with_fix=False))
                if ok_no:
                    repro, ev_no = check_fault(c_no, cid, sw)
                else:
                    repro, ev_no = False, f"no-fix container failed to start: {err_no[:160]}"
            finally:
                rm_container(c_no)

            try:
                ok_fix, err_fix = start_and_wait(c_fix, sw, img, get_flags(cid, with_fix=True))
                if not ok_fix:
                    fix_err = True
                    resolved = False
                    ev_fix = f"startup_error: {err_fix[:600]}"
                else:
                    fix_err = False
                    fault_with_fix, ev_fix = check_fault(c_fix, cid, sw)
                    resolved = not fault_with_fix
            finally:
                rm_container(c_fix)

            tr = {
                "trial": t,
                "reproduces_without_fix": repro,
                "resolved_with_fix": resolved,
                "fix_errors_on_startup": fix_err,
                "evidence_without_fix": ev_no,
                "evidence_with_fix": ev_fix,
            }
            trial_results.append(tr)
            print(f"  trial {t}: repro={repro} resolved={resolved} fix_err={fix_err}", flush=True)

        repro_maj = majority_bool([x["reproduces_without_fix"] for x in trial_results])
        resolved_maj = majority_bool([x["resolved_with_fix"] for x in trial_results])
        fix_err_maj = majority_bool([x["fix_errors_on_startup"] for x in trial_results])
        gt_label = derive_label(fix_err_maj, repro_maj, resolved_maj)

        all_records.append({
            "case_id": cid,
            "software": sw,
            "source_image": row["source_image"],
            "target_image": img,
            "option": row["option"],
            "fix_value": row["fix_value"],
            "predicted_label_hypothesis": row["predicted_label_hypothesis"],
            "ground_truth_label": gt_label,
            "majority_reproduces_without_fix": repro_maj,
            "majority_resolved_with_fix": resolved_maj,
            "majority_fix_errors_on_startup": fix_err_maj,
            "trials": trial_results,
        })
        gt_rows.append({
            "case_id": cid,
            "software": sw,
            "source_image": row["source_image"],
            "target_image": img,
            "option": row["option"],
            "fix_value": row["fix_value"],
            "reproduces_without_fix_yes": sum(1 for x in trial_results if x["reproduces_without_fix"]),
            "resolved_with_fix_yes": sum(1 for x in trial_results if x["resolved_with_fix"]),
            "fix_errors_on_startup_yes": sum(1 for x in trial_results if x["fix_errors_on_startup"]),
            "ground_truth_label": gt_label,
            "predicted_label_hypothesis": row["predicted_label_hypothesis"],
        })
        print(f"  => GROUND TRUTH: {gt_label} (hypothesis: {row['predicted_label_hypothesis']})", flush=True)

    (OUT_DIR / "gate_v2_trials.json").write_text(json.dumps(all_records, indent=2) + "\n", encoding="utf-8")
    with (OUT_DIR / "gate_v2_ground_truth.csv").open("w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=list(gt_rows[0].keys()))
        w.writeheader()
        w.writerows(gt_rows)
    print(f"Wrote {OUT_DIR / 'gate_v2_trials.json'} and {OUT_DIR / 'gate_v2_ground_truth.csv'}")


if __name__ == "__main__":
    main()
