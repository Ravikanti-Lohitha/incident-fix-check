# Holdout v3 Evaluation Report (`FRESH-17`..`FRESH-32`)

- **Holdout integrity:** Pre-registered from official PostgreSQL Appendix A & MySQL 8.0 Error Reference (`4771977`) before Docker log capture; `backend/src/` was not modified after pre-registration.
- **Comparison:** `rc_v3` (current `rc-v3` HEAD) vs. exact `rc_v2_frozen` (`7ce098b` via detached git worktree) and `rc-v3` baselines (`abstain_threshold=0.50`, `preprocess="v1"`, `bonus_mode="v1"`).
- **Dataset:** `n=16` (8 PostgreSQL + 8 MySQL: 14 real faults + 2 out-of-taxonomy `unknown` foreign-key controls).

## Method Summary (`FRESH-17`..`FRESH-32`)

| Method | Top-1 Accuracy (Wilson 95% CI) | Coverage | Precision When Answering (Wilson 95% CI) | Fault Recall | `unknown` OK | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `rc_v3` | 10/16 (62.5%, CI 38.6%-81.5%) | 10/16 (62.5%) | 8/10 (80.0%, CI 49.0%-94.3%) | 8/14 (57.1%) | 2/2 (100.0%) | 2 (FRESH-22, FRESH-23) |
| `rc_v2_frozen` | 10/16 (62.5%, CI 38.6%-81.5%) | 10/16 (62.5%) | 8/10 (80.0%, CI 49.0%-94.3%) | 8/14 (57.1%) | 2/2 (100.0%) | 2 (FRESH-22, FRESH-23) |
| `keyword` | 9/16 (56.2%, CI 33.2%-76.9%) | 9/16 (56.2%) | 7/9 (77.8%, CI 45.3%-93.7%) | 7/14 (50.0%) | 2/2 (100.0%) | 2 (FRESH-22, FRESH-23) |
| `drain3_freq` | 10/16 (62.5%, CI 38.6%-81.5%) | 10/16 (62.5%) | 8/10 (80.0%, CI 49.0%-94.3%) | 8/14 (57.1%) | 2/2 (100.0%) | 2 (FRESH-22, FRESH-23) |
| `retrieval_only` | 11/16 (68.8%, CI 44.4%-85.8%) | 16/16 (100.0%) | 11/16 (68.8%, CI 44.4%-85.8%) | 11/14 (78.6%) | 0/2 (0.0%) | 5 (FRESH-21, FRESH-23, FRESH-24, FRESH-29, FRESH-32) |
| `no_retrieval` | 9/16 (56.2%, CI 33.2%-76.9%) | 9/16 (56.2%) | 7/9 (77.8%, CI 45.3%-93.7%) | 7/14 (50.0%) | 2/2 (100.0%) | 2 (FRESH-22, FRESH-23) |

## Exact Two-Sided McNemar Tests (`rc_v3` vs. Comparator)

| Comparator | `rc_v3` Only Correct | Comparator Only Correct | Discordant (`b+c`) | Exact Two-Sided `p` |
| :--- | :---: | :---: | :---: | :---: |
| `rc_v2_frozen` | 0 | 0 | 0 | 1.0000 |
| `keyword` | 1 | 0 | 1 | 1.0000 |
| `drain3_freq` | 0 | 0 | 0 | 1.0000 |
| `retrieval_only` | 2 | 3 | 5 | 1.0000 |
| `no_retrieval` | 1 | 0 | 1 | 1.0000 |

## `rc_v3` Accuracy Split by Confidence (`>= 0.65` vs `< 0.65`)

| Bucket | Cases (`n`) | Overall Accuracy (Wilson 95% CI) | Answered Correct / Answered | Wrong | True `unknown` / False Abstain |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `>= 0.65` | 10 | 8/10 (80.0%, CI 49.0%-94.3%) | 8/10 (80.0%) | 2 | 0 / 0 |
| `< 0.65` | 6 | 2/6 (33.3%, CI 9.7%-70.0%) | n/a (0/0) | 0 | 2 / 4 |

## Per-Case Side-by-Side (`rc_v2_frozen` vs `rc_v3`)

| Slot | SW | Expected | `rc_v2_frozen` (conf) | `rc_v3` (conf) | Delta |
| :--- | :---: | :--- | :--- | :--- | :---: |
| `FRESH-17` | `po` | `pool_exhaustion` | `pool_exhaustion` (0.95) | `pool_exhaustion` (0.95) | same (OK) |
| `FRESH-18` | `po` | `timeout` | `timeout` (0.75) | `timeout` (0.75) | same (OK) |
| `FRESH-19` | `po` | `missing_file` | `missing_file` (0.93) | `missing_file` (0.93) | same (OK) |
| `FRESH-20` | `po` | `db_lock` | `db_lock` (0.77) | `db_lock` (0.77) | same (OK) |
| `FRESH-21` | `po` | `invalid_input` | `unknown` (0.4) | `unknown` (0.4) | same (MISS) |
| `FRESH-22` | `po` | `missing_field` | `missing_file` (0.67) | `missing_file` (0.67) | same (MISS) |
| `FRESH-23` | `po` | `permission_or_auth` | `missing_file` (0.87) | `missing_file` (0.87) | same (MISS) |
| `FRESH-24` | `po` | `unknown` | `unknown` (0.4) | `unknown` (0.4) | same (OK) |
| `FRESH-25` | `my` | `pool_exhaustion` | `unknown` (0.39) | `unknown` (0.39) | same (MISS) |
| `FRESH-26` | `my` | `timeout` | `timeout` (0.95) | `timeout` (0.95) | same (OK) |
| `FRESH-27` | `my` | `missing_file` | `missing_file` (0.95) | `missing_file` (0.95) | same (OK) |
| `FRESH-28` | `my` | `db_lock` | `db_lock` (0.95) | `db_lock` (0.95) | same (OK) |
| `FRESH-29` | `my` | `invalid_input` | `unknown` (0.4) | `unknown` (0.4) | same (MISS) |
| `FRESH-30` | `my` | `missing_field` | `unknown` (0.39) | `unknown` (0.39) | same (MISS) |
| `FRESH-31` | `my` | `permission_or_auth` | `permission_or_auth` (0.95) | `permission_or_auth` (0.95) | same (OK) |
| `FRESH-32` | `my` | `unknown` | `unknown` (0.39) | `unknown` (0.39) | same (OK) |

## Generated Files
- `eval/results_holdout_v3/holdout_v3_cases.csv`
- `eval/results_holdout_v3/holdout_v3_summary.json`
- `eval/results_holdout_v3/HOLDOUT_V3_REPORT.md`
