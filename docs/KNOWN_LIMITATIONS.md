# Known Limitations & Evaluation Protocol Notes

## 1. Holdout Results Tied to Tag `rc-v3-holdout-evaluated` (`496f6a3`)
- All `FRESH-17`..`FRESH-32` holdout results in `eval/results_holdout_v3/HOLDOUT_V3_REPORT.md` correspond strictly to tag **`rc-v3-holdout-evaluated`** (commit `496f6a3`), evaluated against frozen baseline tag **`rc-v2-frozen`** (`7ce098b`).
- On that 16-case pre-registered holdout (8 PostgreSQL + 8 MySQL: 14 real faults, 2 foreign-key `unknown` controls):
  - `rc_v3` and `rc_v2_frozen` tied identically at **10/16 (62.5%, Wilson 95% CI 38.6%–81.5%)**, with 0 discordant pairs (exact two-sided McNemar `p = 1.0000`).
  - Answered precision was **8/10 (80.0%, CI 49.0%–94.3%)**, fault recall **8/14 (57.1%)**, `unknown` control accuracy **2/2 (100.0%)**, and **2 wrong answers** (`FRESH-22`, `FRESH-23`).
  - Confidence `>= 0.65` overall accuracy dropped from `100%` on prior splits to **8/10 (80.0%, CI 49.0%–94.3%)** because both wrong answers were high-confidence (`0.67`, `0.87`).
  - The 5 phrasing families added in `9cce4dc` produced **0/16** generalization gains on unseen official error wordings.

## 2. Post-Hoc `missing_file` Narrowing (Not Re-Evaluated on Holdout)
- After inspecting the `FRESH-17`..`FRESH-32` holdout failures, bare `"does not exist"` in `_CLASS_PATTERNS["missing_file"]` was narrowed so missing database objects (relation, role, database, schema, column) do not trigger `missing_file`, while file/directory-missing errors still do.
- This is a **post-hoc fix** committed after tag `rc-v3-holdout-evaluated`. Per evaluation discipline, the holdout was **not** re-run or re-reported after this change; any future claim about its impact requires a brand-new pre-registered holdout.

## 3. Retrieval-Bonus Trade-Off on Sealed `test` (`RC-13`..`RC-30`)
- In `eval/results_selective/SELECTIVE_PREDICTION_REPORT.md` (run on `rc-v2-frozen` / `7ce098b`), KB retrieval added `+1` fault recall with `0` wrong answers on `dev` (`9/11` vs. `8/11`) and `FRESH-01..16` (`9/14` vs. `8/14`).
- On sealed `test` (`RC-13`..`RC-30`), however, `no_retrieval` matched `ours` on overall accuracy (`11/18`) with **0 wrong answers** (`8/8` precision, `3/3` `unknown` caught), whereas adding retrieval gave only `+2` fault recall (`10/15` vs. `8/15`) at the cost of **5 wrong answers** (`RC-19`, `RC-21`, `RC-23`, `RC-25`, `RC-27`, including 2 of 3 `unknown` controls), all falling below `0.65` confidence.

## 4. Re-Captured Holdout Logs (`FRESH-17` and `FRESH-26`)
- Before running the holdout evaluation, capture verification showed two harness bugs in the initial GitHub Actions capture (`79993f8`):
  - `FRESH-17` (`pg_db_connection_limit`): multi-statement `psql -c` ran inside an implicit transaction, causing `CREATE DATABASE` to roll back `CREATE ROLE svc_hx` and emit `role "svc_hx" does not exist` instead of PostgreSQL `53300` (`too many connections`).
  - `FRESH-26` (`mysql_max_execution_time_exceeded`): the `mysql` CLI stripped `/*+ MAX_EXECUTION_TIME(100) */` without `-c`, so `ERROR 3024` never fired.
- Only the capture harness (`eval/capture_fresh_holdout_v3_logs.py`) was fixed (`25066a9`) and re-run (`5013fb0`) before the single-shot holdout evaluation; `eval/fresh_holdout_v3_cases.csv` and `backend/src/` were untouched.

## 5. Data Split Integrity Policy
- **Sealed `test` (`RC-13`..`RC-30`):** Has already been seen once and was **not** re-evaluated during `rc-v3` development.
- **`FRESH-01`..`FRESH-16`:** Used to identify phrasing gaps and tune `_FRESH_DEV_PHRASING_PATTERNS` (`9cce4dc`). Consequently, **`FRESH-01`..`FRESH-16` are now DEV data**, not held-out evaluation data.
