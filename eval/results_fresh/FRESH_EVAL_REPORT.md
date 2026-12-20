# Fresh Docker Evaluation Report (`rc-v2-frozen` / `7ce098b`)

- **Frozen code verified:** `git diff --exit-code rc-v2-frozen -- backend/src/` passed (zero edits to `backend/src/`, `eval/real_software_*`, or `eval/results/`).
- **Capture commit:** `824f500` (`FRESH-01`?`FRESH-16`, 8 PostgreSQL + 8 MySQL, real Docker logs captured via GitHub Actions).
- **Overlap note:** `FRESH-06` (`pg_null_not_null_insert`) shares the NOT NULL constraint family with `INC-023` (different table/column); the other 15 cases test distinct error mechanisms or out-of-taxonomy negative controls.

## Summary Metrics (`n=16`)

| `preprocess` | `bonus_mode` | Top-1 | Excl. `FRESH-06` (`n=15`) | Top-3 | Macro-F1 | Abstain | Fault Abstain / `unknown` OK | PG (`n=8`) | MySQL (`n=8`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `v1` (default) | `v1` (default) | 11/16 (68.8%) | 10/15 (66.7%) | 14/16 (87.5%) | 0.722 | 7/16 (43.8%) | 5/14 / 2/2 | 7/8 (87.5%) | 4/8 (50.0%) |
| `v2` (flag) | `v1` (default) | 11/16 (68.8%) | 10/15 (66.7%) | 14/16 (87.5%) | 0.722 | 7/16 (43.8%) | 5/14 / 2/2 | 7/8 (87.5%) | 4/8 (50.0%) |
| `v1` (default) | `v2` (flag) | 11/16 (68.8%) | 10/15 (66.7%) | 11/16 (68.8%) | 0.722 | 7/16 (43.8%) | 5/14 / 2/2 | 7/8 (87.5%) | 4/8 (50.0%) |
| `v2` (flag) | `v2` (flag) | 11/16 (68.8%) | 10/15 (66.7%) | 11/16 (68.8%) | 0.722 | 7/16 (43.8%) | 5/14 / 2/2 | 7/8 (87.5%) | 4/8 (50.0%) |

- **Precision vs. recall:** 9/9 (100.0%) precision on non-abstained predictions; 0/16 wrong-class predictions; 2/2 negative controls (`FRESH-08`, `FRESH-16`) correctly abstained; 9/14 (64.3%) fault-only recall; 5/14 (35.7%) false abstentions.
- **Filter effect (`preprocess="v2"`):** Dropped 27 lines on each PostgreSQL log and 16 lines on each MySQL log with zero change to any prediction, confidence, candidate count, or error window. Fresh MySQL captures are 49?52 lines (vs. 482?533 lines on dev `RC-05`, `RC-07`, `RC-08`).
- **Gating effect (`bonus_mode="v2"`):** Reduced candidate count on 14/16 cases (all except `FRESH-03`, `FRESH-11`), kept Top-1 and Macro-F1 unchanged, and reduced Top-3 from 14/16 (87.5%) to 11/16 (68.8%). Cases losing Top-3: FRESH-05, FRESH-14, FRESH-15.

## False Abstentions (Regex Phrasing Gaps vs. `rc-v2-frozen` `_CLASS_PATTERNS`)

- `FRESH-05` (PG `invalid_input`): `ERROR: invalid input syntax for type integer: "not_a_number"`
- `FRESH-09` (MySQL `pool_exhaustion`): `ERROR 1226 (42000): User 'worker_fx' has exceeded the 'max_user_connections' resource (current value: 1)`
- `FRESH-12` (MySQL `db_lock`): `ERROR 3572 (HY000) at line 1: Statement aborted because lock(s) could not be acquired immediately and NOWAIT is set.`
- `FRESH-14` (MySQL `missing_field`): `ERROR 1048 (23000) at line 1: Column 'tax_code' cannot be null`
- `FRESH-15` (MySQL `permission_or_auth`): `ERROR 1142 (42000) at line 1: DELETE command denied to user 'reader_fx'@'127.0.0.1' for table 'ledger_fx'`

## Raw Results
Per-case CSV saved at `eval/results_fresh/fresh_rc_v2_frozen_results.csv`.

## Confirmed Bug Addendum (`422` Substring in ISO Timestamps)

Read-only inspection of `FRESH-09` and `FRESH-12` confirmed that the residual `missing_field (0.35)` candidate surviving `bonus_mode="v2"` came from bare `422` matching microseconds inside healthy MySQL startup timestamps:

- **`FRESH-09` (43 non-blank lines, `first_err_idx=22`):** `2026-12-20T14:19:29.893422Z 1 [System] [MY-013577] [InnoDB] InnoDB initialization has ended.` (`token='422'`)
- **`FRESH-12` (43 non-blank lines, `first_err_idx=35`):** `2026-12-20T14:20:15.627422Z 1 [System] [MY-013577] [InnoDB] InnoDB initialization has ended.` (`token='422'`)

In `rc-v2-frozen` (`backend/src/root_cause.py`), `_CLASS_PATTERNS["missing_field"]` checks bare `422` without word-boundary or HTTP-status context, `infer_cause_class` checks `"422" in lower`, and both `_is_fault_line` and Signal 3 scan raw lines including timestamps and metadata headers (also exposing `_ERROR_MARKER_RE`'s `500`/`503` tokens). This shifted the window split early to `(22, 21)` on `FRESH-09` and `(35, 8)` on `FRESH-12`, and pulled `unknown` confidence down to `0.38`.

### `bonus_mode="v1"` Top-3 Candidates on the 3 Cases Lost Under `v2`

- **`FRESH-05` (`invalid_input`):** `[('unknown', 0.4, []), ('permission_or_auth', 0.25, ['INC-026']), ('invalid_input', 0.12, ['INC-004'])]`
- **`FRESH-14` (`missing_field`):** `[('unknown', 0.39, []), ('missing_field', 0.3, ['INC-023', 'INC-024']), ('pool_exhaustion', 0.12, ['INC-010'])]`
- **`FRESH-15` (`permission_or_auth`):** `[('unknown', 0.39, []), ('permission_or_auth', 0.3, ['INC-027', 'INC-026']), ('missing_field', 0.08, ['INC-011'])]`
