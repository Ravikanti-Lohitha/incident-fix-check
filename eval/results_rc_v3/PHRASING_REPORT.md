# `rc-v3` Phrasing Patterns Report (Tuned on `FRESH-01..16`)

- **Branch:** `rc-v3` (tag `rc-v2-frozen` remains pinned at `7ce098b`).
- **IMPORTANT — NOT HELD-OUT:** The 5 phrasing families added in this commit were selected after inspecting `FRESH-01..16`. Consequently, **`FRESH-01..16` are now DEV data and numbers below on `FRESH-01..16` are NOT held-out evaluation results.** Generalization must be measured on a pre-registered new holdout (`FRESH-17+`).
- **Sealed test set policy:** `RC-13..RC-30` was **not** evaluated here because the sealed test set has already been seen once.
- **Comparison:** `before` = Part 1 bug fixes only (`_BASE_CLASS_PATTERNS`); `after` = Part 2 (`_CLASS_PATTERNS` including `_FRESH_DEV_PHRASING_PATTERNS`). Config: `preprocess="v1"`, `bonus_mode="v1"`, `header_strip="v2"`, `abstain_threshold=0.50`.

## dev (`RC-01`..`RC-12`, tuned dev split)

| Stage | Top-1 Accuracy | Fault Recall | `unknown` OK | Answered | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `before` (bug fixes only) | 10/12 (83.3%) | 9/11 | 1/1 | 9/12 | 0 |
| `after` (+5 phrasing patterns) | 10/12 (83.3%) | 9/11 | 1/1 | 9/12 | 0 |

### Per-Case Before / After

| Slot | Expected | Before (conf) | After (conf) | Delta |
| :--- | :--- | :--- | :--- | :---: |
| `RC-01` | `pool_exhaustion` | `pool_exhaustion` (0.95) | `pool_exhaustion` (0.95) | unchanged |
| `RC-02` | `timeout` | `timeout` (0.95) | `timeout` (0.95) | unchanged |
| `RC-03` | `missing_file` | `missing_file` (0.95) | `missing_file` (0.95) | unchanged |
| `RC-04` | `permission_or_auth` | `unknown` (0.25) | `unknown` (0.25) | unchanged |
| `RC-05` | `db_lock` | `db_lock` (0.62) | `db_lock` (0.62) | unchanged |
| `RC-06` | `invalid_input` | `unknown` (0.4) | `unknown` (0.4) | unchanged |
| `RC-07` | `missing_field` | `missing_field` (0.52) | `missing_field` (0.52) | unchanged |
| `RC-08` | `unknown` | `unknown` (0.36) | `unknown` (0.36) | unchanged |
| `RC-09` | `pool_exhaustion` | `pool_exhaustion` (0.95) | `pool_exhaustion` (0.95) | unchanged |
| `RC-10` | `missing_file` | `missing_file` (0.9) | `missing_file` (0.9) | unchanged |
| `RC-11` | `db_lock` | `db_lock` (0.95) | `db_lock` (0.95) | unchanged |
| `RC-12` | `invalid_input` | `invalid_input` (0.95) | `invalid_input` (0.95) | unchanged |

## fresh (`FRESH-01`..`FRESH-16`, NOW DEV DATA — NOT HELD-OUT)

| Stage | Top-1 Accuracy | Fault Recall | `unknown` OK | Answered | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `before` (bug fixes only) | 11/16 (68.8%) | 9/14 | 2/2 | 9/16 | 0 |
| `after` (+5 phrasing patterns) | 16/16 (100.0%) | 14/14 | 2/2 | 14/16 | 0 |

### Per-Case Before / After

| Slot | Expected | Before (conf) | After (conf) | Delta |
| :--- | :--- | :--- | :--- | :---: |
| `FRESH-01` | `pool_exhaustion` | `pool_exhaustion` (0.95) | `pool_exhaustion` (0.95) | unchanged |
| `FRESH-02` | `timeout` | `timeout` (0.74) | `timeout` (0.74) | unchanged |
| `FRESH-03` | `missing_file` | `missing_file` (0.88) | `missing_file` (0.88) | unchanged |
| `FRESH-04` | `db_lock` | `db_lock` (0.95) | `db_lock` (0.95) | unchanged |
| `FRESH-05` | `invalid_input` | `unknown` (0.4) | `invalid_input` (0.79) | GAIN |
| `FRESH-06` | `missing_field` | `missing_field` (0.88) | `missing_field` (0.88) | unchanged |
| `FRESH-07` | `permission_or_auth` | `permission_or_auth` (0.95) | `permission_or_auth` (0.95) | unchanged |
| `FRESH-08` | `unknown` | `unknown` (0.39) | `unknown` (0.39) | unchanged |
| `FRESH-09` | `pool_exhaustion` | `unknown` (0.4) | `pool_exhaustion` (0.78) | GAIN |
| `FRESH-10` | `timeout` | `timeout` (0.7) | `timeout` (0.7) | unchanged |
| `FRESH-11` | `missing_file` | `missing_file` (0.95) | `missing_file` (0.95) | unchanged |
| `FRESH-12` | `db_lock` | `unknown` (0.4) | `db_lock` (0.7) | GAIN |
| `FRESH-13` | `invalid_input` | `invalid_input` (0.7) | `invalid_input` (0.7) | unchanged |
| `FRESH-14` | `missing_field` | `unknown` (0.39) | `missing_field` (0.95) | GAIN |
| `FRESH-15` | `permission_or_auth` | `unknown` (0.39) | `permission_or_auth` (0.95) | GAIN |
| `FRESH-16` | `unknown` | `unknown` (0.39) | `unknown` (0.39) | unchanged |

## Generated Files
- `eval/results_rc_v3/rc_v3_phrasing_cases.csv`
- `eval/results_rc_v3/PHRASING_REPORT.md`
