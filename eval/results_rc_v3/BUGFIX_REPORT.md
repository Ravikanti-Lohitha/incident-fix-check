# `rc-v3` Parsing Bugfix Report (`header_strip="v1"` vs `"v2"`)

- **Branch:** `rc-v3` (tag `rc-v2-frozen` remains pinned at `7ce098b`).
- **Scope:** Genuine parsing bug fixes only (`_strip_log_header` in `_is_fault_line` + Signal 3, and HTTP-status boundaries for `422`/`500`/`503` in `_CLASS_PATTERNS`, `_ERROR_MARKER_RE`, and `infer_cause_class`). Zero new phrasing patterns were added.
- **Config:** `preprocess="v1"`, `bonus_mode="v1"`, `abstain_threshold=0.50`.
- **Sealed test set policy:** `RC-13`..`RC-30` was **not** evaluated here because the sealed test set has already been seen once.

## dev (`RC-01`..`RC-12`, tuned dev split)

| Mode | Top-1 Accuracy | Fault Recall | `unknown` OK | Answered | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `header_strip="v1"` (old) | 10/12 (83.3%) | 9/11 | 1/1 | 9/12 | 0 |
| `header_strip="v2"` (new default) | 10/12 (83.3%) | 9/11 | 1/1 | 9/12 | 0 |

### Per-Case Changes (`v1` -> `v2`)

| Slot | Expected | `v1` pred (conf, h/e) | `v2` pred (conf, h/e) | Outcome Delta | Candidate List Change |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `RC-05` | `db_lock` | `db_lock` (0.62, 12/512) | `db_lock` (0.62, 12/512) | same | `db_lock:0.62; permission_or_auth:0.44; missing_field:0.43; missing_file:0.24; invalid_input:0.12` -> `db_lock:0.62; permission_or_auth:0.44; missing_file:0.24; invalid_input:0.12; missing_field:0.08` |
| `RC-08` | `unknown` | `unknown` (0.36, 12/466) | `unknown` (0.36, 12/466) | same | `unknown:0.36; permission_or_auth:0.44; missing_field:0.43; missing_file:0.24; invalid_input:0.12` -> `unknown:0.36; permission_or_auth:0.44; missing_file:0.24; invalid_input:0.12; missing_field:0.08` |

## fresh (`FRESH-01`..`FRESH-16`, Docker batch)

| Mode | Top-1 Accuracy | Fault Recall | `unknown` OK | Answered | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `header_strip="v1"` (old) | 11/16 (68.8%) | 9/14 | 2/2 | 9/16 | 0 |
| `header_strip="v2"` (new default) | 11/16 (68.8%) | 9/14 | 2/2 | 9/16 | 0 |

### Per-Case Changes (`v1` -> `v2`)

| Slot | Expected | `v1` pred (conf, h/e) | `v2` pred (conf, h/e) | Outcome Delta | Candidate List Change |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `FRESH-09` | `pool_exhaustion` | `unknown` (0.38, 22/21) | `unknown` (0.4, 42/1) | same | `unknown:0.38; missing_field:0.35; db_lock:0.3; invalid_input:0.08` -> `unknown:0.4; timeout:0.25; permission_or_auth:0.12; pool_exhaustion:0.08` |
| `FRESH-12` | `db_lock` | `unknown` (0.38, 35/8) | `unknown` (0.4, 42/1) | same | `unknown:0.38; missing_field:0.35; pool_exhaustion:0.25; invalid_input:0.12; missing_file:0.08` -> `unknown:0.4; timeout:0.25; pool_exhaustion:0.12; missing_file:0.08` |

## Read-Only Diagnostic: Why `drain3_freq` Predicted `missing_field` on `FRESH-07`

- `FRESH-07` (`expected=permission_or_auth`) logs `ERROR:  permission denied for schema public`.
- `baseline_drain3_frequency` mines two templates containing `permission denied for schema public` and calls `infer_cause_class(tmpl)`.
- In `backend/src/root_cause.py`, `infer_cause_class` checks `"schema" in lower` (returning `missing_field`) **before** checking `"permission denied"` (returning `permission_or_auth`).
- Because the PostgreSQL error contains the word `schema`, both templates map to `missing_field`, giving `B_rc_drain3_freq` prediction `missing_field` (`confidence=0.63`). The baseline and that rule were intentionally left untouched in this bug-fix commit.

## Generated Files
- `eval/results_rc_v3/rc_v3_bugfix_cases.csv`
- `eval/results_rc_v3/BUGFIX_REPORT.md`
