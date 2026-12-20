# Dev-Tuning Log: `rc-v2-frozen` (`7ce098b`)

- **Frozen Commit / Tag:** `7ce098b` (`rc-v2-frozen`), pushed to `origin/main`
- **Dev Evaluation Set:** `RC-01`?`RC-12` (`n=12`: 4 `postgresql`, 4 `mysql`, 4 `demo_app`). Sealed `test` (`RC-13`?`RC-30`) was not inspected or opened during tuning.
- **Test Suite Status at Freeze:** `72 passed in 14.93s` (includes 5 synthetic unit tests in `backend/tests/test_preprocess_and_bonus.py`).

## Changes Implemented (Behind Flags)
1. **Generic init/entrypoint filter (`preprocess_logs` in `backend/src/log_adapters.py`):**
   - `preprocess="v1"`: legacy passthrough (unchanged).
   - `preprocess="v2"`: drops leading lines before the first adapter-matched timestamped server line (or first ISO/syslog timestamp for generic logs); preserves all lines if none matches.
2. **Evidence-gated retrieval bonus (`rank_root_causes` in `backend/src/root_cause.py`):**
   - `bonus_mode="v1"`: legacy Signal 2 scoring (unchanged).
   - `bonus_mode="v2"`: applies the retrieval bonus only to classes with non-zero local evidence (Drain3 surge lift or regex fault signature).

## Dev-Only Results (`RC-01`?`RC-12`, `n=12`)

| `preprocess` | `bonus_mode` | Overall Top-1 | Abstain Rate | PostgreSQL (`n=4`) | MySQL (`n=4`) | `demo_app` (`n=4`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `v1` (default) | `v1` (default) | **10/12 (83.3%)** | 3/12 (25.0%) | 3/4 (75.0%) | **3/4 (75.0%)** | 4/4 (100.0%) |
| `v2` (flag) | `v1` (default) | 8/12 (66.7%) | 2/12 (16.7%) | 3/4 (75.0%) | 1/4 (25.0%) | 4/4 (100.0%) |
| `v1` (default) | `v2` (flag) | **10/12 (83.3%)** | 3/12 (25.0%) | 3/4 (75.0%) | **3/4 (75.0%)** | 4/4 (100.0%) |
| `v2` (flag) | `v2` (flag) | 8/12 (66.7%) | 2/12 (16.7%) | 3/4 (75.0%) | 1/4 (25.0%) | 4/4 (100.0%) |

## Observed Behavior & Why Both Defaults Stayed `v1`
- **`preprocess="v2"` dropped lines on dev** as follows: PostgreSQL (`RC-01`?`RC-04`) dropped 26 lines each (no prediction change); MySQL (`RC-05`, `RC-07`, `RC-08`) dropped 16 lines each; `RC-06` (entrypoint-only) and `demo_app` (`RC-09`?`RC-12`) dropped 0 lines.
- **Why MySQL regressed on dev under `preprocess="v2"`:** Dropping the leading 16 lines likely removed an early fault-trigger line, collapsing error windows from `(12, 512) -> (501, 11)` on `RC-05` (`conf 0.62 -> 0.74`), `(12, 468) -> (462, 6)` on `RC-07` (`missing_field -> permission_or_auth`, `conf 0.52 -> 0.68`), and `(12, 466) -> (459, 7)` on `RC-08` (`unknown -> permission_or_auth`, `conf 0.36 -> 0.62`). Because dev regressed (`10/12 -> 8/12`), default was kept at `preprocess="v1"`.
- **Why `bonus_mode` stayed `"v1"`:** `bonus_mode="v2"` tied `"v1"` on Top-1 (`10/12`) and abstention (`3/12`), while pruning zero-evidence candidate rows across 8 dev cases (`RC-02`, `RC-05`, `RC-06` with `unknown` conf `0.40 -> 0.45` and `4 -> 1` candidates, `RC-07`, `RC-08`, `RC-10`, `RC-11`, `RC-12`).
- **Frozen defaults confirmed:** `preprocess='v1'` across `preprocess_logs`, `normalize_logs_for_analysis`, `analyze_windows_with_drain3`, and `rank_root_causes`; `bonus_mode='v1'` on `rank_root_causes`.
