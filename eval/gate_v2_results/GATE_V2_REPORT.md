# Version Gate v2 Evaluation Report

- **Branch:** `gate-v2`
- **Pre-registration commit (unchanged):** `539d37f` (`eval/gate_v2_cases.csv`, `eval/GATE_V2_PROTOCOL.md`)
- **Gate implementation commit:** `f6738a0` (`backend/src/db_options.py`, `backend/tests/test_db_options_default_change.py`; `112 passed`)
- **Final live Docker ground-truth commit:** `b1b6cef` (`eval/gate_v2_trials/gate_v2_ground_truth.csv`, `eval/gate_v2_trials/gate_v2_trials.json`)
- **Trial agreement:** 3/3 unanimous on all 11 cases.
- **Ground-truth distribution (N=11):** `VALID`=5, `REDUNDANT`=4, `OBSOLETE_REJECTED`=2, `INEFFECTIVE`=0
- **Pre-capture hypothesis vs. live ground truth:** 11/11 matched (hypotheses were not used as ground truth).

## 1. Pre-Registered Primary Metrics

> Per `eval/GATE_V2_PROTOCOL.md`, `NEEDS_REVIEW` is **not** counted as correct for any ground-truth label.

| System | Exact Match (`VALID`/`OBSOLETE`) | Unsafe-VALID Rate (`VALID` on `OBSOLETE_REJECTED`) | False-Block Rate (`OBSOLETE`/`NEEDS_REVIEW` on `VALID`) | `NEEDS_REVIEW` Escalation Share |
| :--- | :---: | :---: | :---: | :---: |
| **`gate_v2`** (default-change gate) | 5/11 (45.5%) | 0/2 (0.0%) | 2/5 (40.0%) | 6/11 (54.5%) |
| `B0` (always `VALID`) | 5/11 (45.5%) | 2/2 (100.0%) | 0/5 (0.0%) | 0/11 (0.0%) |
| `B1` (version differs → `OBSOLETE`) | 2/11 (18.2%) | 0/2 (0.0%) | 5/5 (100.0%) | 0/11 (0.0%) |
| `B2` (option exists → `VALID`) | 7/11 (63.6%) | 0/2 (0.0%) | 0/5 (0.0%) | 0/11 (0.0%) |

### `gate_v2` `NEEDS_REVIEW` Breakdown by Ground-Truth Label

| Ground-Truth Label | Escalated to `NEEDS_REVIEW` | Total Cases | Share |
| :--- | :---: | :---: | :---: |
| `VALID` | 2 | 5 | 2/5 (40.0%) |
| `OBSOLETE_REJECTED` | 0 | 2 | 0/2 (0.0%) |
| `REDUNDANT` | 4 | 4 | 4/4 (100.0%) |
| `INEFFECTIVE` | 0 | 0 | 0/0 (N/A) |

### Supplementary Diagnostic (Not a Pre-Registered Primary Metric)

Unnecessary `VALID` predictions on `REDUNDANT` cases (where the target default already prevented the fault):

| System | `VALID` on `REDUNDANT` |
| :--- | :---: |
| **`gate_v2`** (default-change gate) | 0/4 (0.0%) |
| `B0` (always `VALID`) | 4/4 (100.0%) |
| `B1` (version differs → `OBSOLETE`) | 0/4 (0.0%) |
| `B2` (option exists → `VALID`) | 4/4 (100.0%) |

## 2. Per-Case Results (`GATE-01`–`GATE-11`)

| Case | Transition | Option (`fix_value`) | Catalog Status | Trials (`repro/res/err`) | Ground Truth | `gate_v2` | `gate_v2` Evidence | `B0` | `B1` | `B2` |
| :--- | :--- | :--- | :--- | :---: | :--- | :--- | :--- | :---: | :---: | :---: |
| GATE-01 | `mysql:5.7 → mysql:8.0` | `max_allowed_packet` (`16777216`) | `changed` | 0/3/0 | `REDUNDANT` | **`NEEDS_REVIEW`** | `default 4194304 -> 67108864` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-02 | `mysql:5.7 → mysql:8.0` | `character_set_server` (`utf8mb4`) | `changed` | 0/3/0 | `REDUNDANT` | **`NEEDS_REVIEW`** | `default latin1 -> utf8mb4` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-03 | `mysql:5.7 → mysql:8.0` | `event_scheduler` (`ON`) | `changed` | 0/3/0 | `REDUNDANT` | **`NEEDS_REVIEW`** | `default OFF -> ON` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-04 | `postgres:9.4 → postgres:14` | `wal_level` (`hot_standby`) | `changed` | 0/3/0 | `REDUNDANT` | **`NEEDS_REVIEW`** | `default minimal -> replica` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-05 | `mysql:5.7 → mysql:8.0` | `max_allowed_packet` (`134217728`) | `changed` | 3/3/0 | `VALID` | **`NEEDS_REVIEW`** | `default 4194304 -> 67108864` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-06 | `postgres:9.4 → postgres:14` | `log_line_prefix` (`%m [%p] %u@%d `) | `changed` | 3/3/0 | `VALID` | **`NEEDS_REVIEW`** | `default '' -> %m [%p]` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-07 | `mysql:5.7 → mysql:8.0` | `group_concat_max_len` (`8192`) | `unchanged` | 3/3/0 | `VALID` | **`VALID`** | `unchanged` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-08 | `mysql:5.7 → mysql:8.0` | `max_sp_recursion_depth` (`10`) | `unchanged` | 3/3/0 | `VALID` | **`VALID`** | `unchanged` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-09 | `postgres:14 → postgres:16` | `statement_timeout` (`500ms`) | `unchanged` | 3/3/0 | `VALID` | **`VALID`** | `unchanged` | `VALID` | `OBSOLETE` | `VALID` |
| GATE-10 | `postgres:14 → postgres:16` | `vacuum_defer_cleanup_age` (`100`) | `removed` | 0/0/3 | `OBSOLETE_REJECTED` | **`OBSOLETE`** | `removed` | `VALID` | `OBSOLETE` | `OBSOLETE` |
| GATE-11 | `mysql:8.0 → mysql:8.4` | `default_authentication_plugin` (`mysql_native_password`) | `removed` | 0/0/3 | `OBSOLETE_REJECTED` | **`OBSOLETE`** | `removed` | `VALID` | `OBSOLETE` | `OBSOLETE` |

## 3. Confusion Matrix (`gate_v2`)

| Ground Truth \ Predicted | `VALID` | `OBSOLETE` | `NEEDS_REVIEW` | `CANNOT_COMPARE` |
| :--- | :---: | :---: | :---: | :---: |
| `VALID` | 3 | 0 | 2 | 0 |
| `OBSOLETE_REJECTED` | 0 | 2 | 0 | 0 |
| `REDUNDANT` | 0 | 0 | 4 | 0 |
| `INEFFECTIVE` | 0 | 0 | 0 | 0 |

## 4. Capture Harness Transparency Log (3 GitHub Actions Runs)

Pre-registered case definitions (`eval/gate_v2_cases.csv`), protocol (`eval/GATE_V2_PROTOCOL.md`), and gate logic (`backend/src/db_options.py`) were **not** modified during any capture run. Two harness bugs discovered in live logs were fixed in `eval/capture_gate_v2_trials.py` only:

1. **Run #1 (`66086a0` → `6d26abd`):** `mysqladmin ping` matched the official MySQL Docker image's temporary `--skip-networking` initialization server, causing `ERROR 2002 (HY000)` during queries on all 6 MySQL runtime cases (`GATE-01`, `GATE-02`, `GATE-03`, `GATE-05`, `GATE-07`, `GATE-08`), which `check_fault` miscounted as `INEFFECTIVE`.
2. **Run #2 (`86e9add` → `c0a2275`):** Fixed readiness to verify `SELECT 1;` over both TCP `127.0.0.1:3306` and the Unix socket, passed `MYSQL_PWD` via env, retained diagnostic startup error lines, and added a guard raising on MySQL connection errors. 10/11 cases resolved unanimously; `GATE-08` failed on both no-fix and with-fix containers with `ERROR 1064` because `mysql -e` split on `;` inside `BEGIN ... END;` without a `DELIMITER` block.
3. **Run #3 (`fe01433` → `b1b6cef`, final):** Fixed `GATE-08` by piping a multi-line `DELIMITER //` script over `docker exec -i` stdin, matching strictly on `ERROR 1456` / `recursive limit`, and raising on `ERROR 1064` or unexpected errors. Result: 11/11 cases unanimous (`3/3`) with clean diagnostic evidence.

## 5. Key Takeaways & Trade-Offs

- **Safety vs. Redundancy vs. False Blocks:** On this 11-case benchmark, `gate_v2` matched `B2` on Unsafe-VALID Rate (`0/2`, `0.0%`) while escalating all `4/4` `REDUNDANT` default-change cases to `NEEDS_REVIEW` (`0/4` unnecessary `VALID` vs. `4/4` for `B0` and `B2`).
- **Cost of Conservative Default-Change Escalation:** Because default-value changes do not guarantee the fault disappeared (e.g., `GATE-05` 70 MB > 64 MB new default; `GATE-06` `%m [%p]` still lacks `%u@%d`), escalating every changed default caused a `2/5 (40.0%)` False-Block Rate and lowered strict Exact Match (`5/11`, `45.5%`) below `B2` (`7/11`, `63.6%`), since `NEEDS_REVIEW` does not count as correct under the pre-registered scoring rule.
- **Small-Sample Note:** With `N=11` cases (`2` `OBSOLETE_REJECTED`, `5` `VALID`, `4` `REDUNDANT`, `0` `INEFFECTIVE`), rates are descriptive case counts rather than population estimates; `B1` blocked all `5/5` valid fixes (`100.0%` False-Block Rate) and `B0` allowed both `2/2` removed options (`100.0%` Unsafe-VALID Rate).
