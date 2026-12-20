# Selective Prediction Report (`rc-v2-frozen` / `7ce098b`)

- **Mode:** Read-only re-run of frozen code (`preprocess="v1"`, `bonus_mode="v1"`, `abstain_threshold=0.50`).
- **Reporting rule:** `dev`, `test`, and `fresh` are reported strictly separately (not pooled).
- **Optimism note:** `dev` (`RC-01`..`RC-12`) numbers are optimistic because tuning was done on `dev`.
- **Definitions:** Coverage = share of cases where predicted class != `"unknown"`. Precision when answering = `correct / answered` with Wilson 95% CI.

## dev (RC-01..RC-12; tuned on dev, optimistic) (`n=12`: 11 faults, 1 unknown)

| Method | Coverage (Answered/Total) | Precision When Answering (Wilson 95% CI) | Fault Recall | Out-of-Taxonomy (`unknown` OK) | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `ours` | 9/12 (75.0%) | 9/9 (100.0%, CI 70.1%-100.0%) | 9/11 (81.8%) | 1/1 (100.0%) | 0 |
| `keyword` | 9/12 (75.0%) | 7/9 (77.8%, CI 45.3%-93.7%) | 7/11 (63.6%) | 0/1 (0.0%) | 2 (RC-07, RC-08) |
| `drain3_freq` | 10/12 (83.3%) | 8/10 (80.0%, CI 49.0%-94.3%) | 8/11 (72.7%) | 0/1 (0.0%) | 2 (RC-07, RC-08) |
| `retrieval_only` | 12/12 (100.0%) | 6/12 (50.0%, CI 25.4%-74.6%) | 6/11 (54.5%) | 0/1 (0.0%) | 6 (RC-04, RC-05, RC-06, RC-07, RC-08, RC-10) |
| `no_retrieval` | 8/12 (66.7%) | 8/8 (100.0%, CI 67.6%-100.0%) | 8/11 (72.7%) | 1/1 (100.0%) | 0 |

## test (RC-13..RC-30; sealed) (`n=18`: 15 faults, 3 unknown)

| Method | Coverage (Answered/Total) | Precision When Answering (Wilson 95% CI) | Fault Recall | Out-of-Taxonomy (`unknown` OK) | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `ours` | 15/18 (83.3%) | 10/15 (66.7%, CI 41.7%-84.8%) | 10/15 (66.7%) | 1/3 (33.3%) | 5 (RC-19, RC-21, RC-23, RC-25, RC-27) |
| `keyword` | 14/18 (77.8%) | 8/14 (57.1%, CI 32.6%-78.6%) | 8/15 (53.3%) | 1/3 (33.3%) | 6 (RC-14, RC-18, RC-19, RC-21, RC-25, RC-27) |
| `drain3_freq` | 15/18 (83.3%) | 10/15 (66.7%, CI 41.7%-84.8%) | 10/15 (66.7%) | 1/3 (33.3%) | 5 (RC-19, RC-21, RC-23, RC-25, RC-27) |
| `retrieval_only` | 18/18 (100.0%) | 5/18 (27.8%, CI 12.5%-50.9%) | 5/15 (33.3%) | 0/3 (0.0%) | 13 (RC-14, RC-18, RC-19, RC-20, RC-21, RC-22, RC-23, RC-24, RC-25, RC-26, RC-27, RC-28, RC-30) |
| `no_retrieval` | 8/18 (44.4%) | 8/8 (100.0%, CI 67.6%-100.0%) | 8/15 (53.3%) | 3/3 (100.0%) | 0 |

## fresh (FRESH-01..FRESH-16; post-KB Docker batch) (`n=16`: 14 faults, 2 unknown)

| Method | Coverage (Answered/Total) | Precision When Answering (Wilson 95% CI) | Fault Recall | Out-of-Taxonomy (`unknown` OK) | Wrong Answers |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `ours` | 9/16 (56.2%) | 9/9 (100.0%, CI 70.1%-100.0%) | 9/14 (64.3%) | 2/2 (100.0%) | 0 |
| `keyword` | 10/16 (62.5%) | 8/10 (80.0%, CI 49.0%-94.3%) | 8/14 (57.1%) | 2/2 (100.0%) | 2 (FRESH-09, FRESH-12) |
| `drain3_freq` | 9/16 (56.2%) | 8/9 (88.9%, CI 56.5%-98.0%) | 8/14 (57.1%) | 2/2 (100.0%) | 1 (FRESH-07) |
| `retrieval_only` | 16/16 (100.0%) | 11/16 (68.8%, CI 44.4%-85.8%) | 11/14 (78.6%) | 0/2 (0.0%) | 5 (FRESH-08, FRESH-09, FRESH-10, FRESH-13, FRESH-16) |
| `no_retrieval` | 8/16 (50.0%) | 8/8 (100.0%, CI 67.6%-100.0%) | 8/14 (57.1%) | 2/2 (100.0%) | 0 |

## `ours` Accuracy Split by Confidence (`>= 0.65` vs `< 0.65`)

> Note: `dev` is optimistic because the system was tuned on `dev`. Overall accuracy counts true `unknown` abstentions as correct; answered precision and wrong counts are shown alongside.

| Set | Bucket | Cases (`n`) | Overall Accuracy (Wilson 95% CI) | Answered Correct / Answered | Wrong | True `unknown` / False Abstain |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `dev` | `>= 0.65` | 7 | 7/7 (100.0%, CI 64.6%-100.0%) | 7/7 (100.0%) | 0 | 0 / 0 |
| `dev` | `< 0.65` | 5 | 3/5 (60.0%, CI 23.1%-88.2%) | 2/2 (100.0%) | 0 | 1 / 2 |
| `test` | `>= 0.65` | 9 | 9/9 (100.0%, CI 70.1%-100.0%) | 9/9 (100.0%) | 0 | 0 / 0 |
| `test` | `< 0.65` | 9 | 2/9 (22.2%, CI 6.3%-54.7%) | 1/6 (16.7%) | 5 | 1 / 2 |
| `fresh` | `>= 0.65` | 9 | 9/9 (100.0%, CI 70.1%-100.0%) | 9/9 (100.0%) | 0 | 0 / 0 |
| `fresh` | `< 0.65` | 7 | 2/7 (28.6%, CI 8.2%-64.1%) | n/a (0/0) | 0 | 2 / 5 |

## What the Numbers Show

1. `ours` answers 9/12 cases on `dev` (optimistic, tuned here), 15/18 on sealed `test`, and 9/16 on `fresh`, achieving answered precision of 9/9, 10/15, and 9/9 with 0, 5, and 0 wrong answer(s).
2. That selectivity lowers fault recall on real faults: `ours` gets 9/11 on `dev`, 10/15 on `test`, and 9/14 on `fresh`, while keeping 1/1, 1/3, and 2/2 out-of-taxonomy cases as `unknown`.
3. `retrieval_only` answers every case on all three sets (12/12, 18/18, 16/16) and reaches fault recall of 6/11, 5/15, and 11/14, at the cost of 6, 13, and 5 wrong answers and 0/1, 0/3, and 0/2 `unknown` controls caught.
4. Compared with the other abstaining methods (`dev`/`test`/`fresh`), `ours` makes 0/5/0 wrong answers versus 2/6/2 for `keyword`, 2/5/1 for `drain3_freq`, and 0/0/0 for `no_retrieval`, with fault recalls of 7/8/8, 8/10/8, and 8/8/8.
5. Splitting `ours` by confidence shows overall accuracy at `>= 0.65` of 7/7 (0 wrong) on `dev`, 9/9 (0 wrong) on `test`, and 9/9 (0 wrong) on `fresh`, versus 3/5, 2/9, and 2/7 below `0.65`, with wide Wilson intervals due to small set sizes.

## Generated Files
- `eval/results_selective/selective_prediction_cases.csv`
- `eval/results_selective/selective_prediction_summary.json`
- `eval/results_selective/SELECTIVE_PREDICTION_REPORT.md`
