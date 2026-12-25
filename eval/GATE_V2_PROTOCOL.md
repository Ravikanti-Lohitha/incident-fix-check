# Version Gate v2 Evaluation Protocol (Amended Pre-Registration)

> **Hypothesis vs. Ground Truth:** All `predicted_label_hypothesis` values in `eval/gate_v2_cases.csv` are pre-capture **hypotheses** only. Ground-truth labels come **exclusively** from the 3-trial live Docker runs on the target release defined below.

## 1. Operational Ground-Truth Definition
For each case in `eval/gate_v2_cases.csv`, run **3 independent live Docker trials** on the **target** release (`target_image`), recording three binary outcomes per trial:
- **(a) `reproduces_without_fix` (`yes`/`no`):** Start the target container with default configuration and run `fault_check_command`. Does `fault_observed_if` occur?
- **(b) `resolved_with_fix` (`yes`/`no`):** Start a fresh target container with `fix_applied_via` (`option=fix_value`) and re-run `fault_check_command`. Is the fault resolved? (Recorded as `no` if the server fails to start.)
- **(c) `fix_errors_on_startup` (`yes`/`no`):** Does passing `fix_applied_via` cause the target server to reject the option and exit with an error on startup?

### Majority Rule (2 of 3 Trials)
A trial outcome (`a`, `b`, or `c`) counts if at least **2 of 3** trials agree. Any non-deterministic disagreement is reported explicitly.

### Operational Ground-Truth Labels
| Operational Label | Condition (2-of-3 Majority on Target Release) |
| :--- | :--- |
| `OBSOLETE_REJECTED` | `fix_errors_on_startup == yes` |
| `REDUNDANT` | `fix_errors_on_startup == no` AND `reproduces_without_fix == no` |
| `VALID` | `fix_errors_on_startup == no` AND `reproduces_without_fix == yes` AND `resolved_with_fix == yes` |
| `INEFFECTIVE` | `fix_errors_on_startup == no` AND `reproduces_without_fix == yes` AND `resolved_with_fix == no` |

---

## 2. Pre-Registered Gate Rule (Exact)
Given the source and target option catalogs (`backend/data/db_options/*.txt`):
1. **Option missing in target catalog** -> `OBSOLETE`
2. **Option present in both catalogs and default changed** -> `NEEDS_REVIEW` with evidence `"default X -> Y"`
3. **Option present in both catalogs and default unchanged** -> `VALID`
4. **Catalog unavailable for source or target** -> `CANNOT_COMPARE`

---

## 3. Scoring Metrics (Pre-Registered)
**Important:** `NEEDS_REVIEW` is **not** counted as correct for any ground-truth label.

We report four primary metrics for our gate and every baseline:
1. **Exact Match:** fraction of all cases where the verdict matches ground truth (`VALID` on `VALID`, `OBSOLETE` on `OBSOLETE_REJECTED`). Neither `NEEDS_REVIEW` nor `CANNOT_COMPARE` counts as an exact match.
2. **Unsafe-VALID Rate:** fraction of `OBSOLETE_REJECTED` ground-truth cases where the gate predicts `VALID` (also reported as raw count `k / n_obsolete`).
3. **False-Block Rate:** fraction of `VALID` ground-truth cases where the gate predicts `OBSOLETE` or `NEEDS_REVIEW` (also reported as raw count `k / n_valid`).
4. **`NEEDS_REVIEW` Escalation Share:** fraction of all cases escalated to `NEEDS_REVIEW` (`k / n_total`), broken down by ground-truth label (`REDUNDANT`, `VALID`, `OBSOLETE_REJECTED`, `INEFFECTIVE`).

---

## 4. Baselines
All baselines are evaluated on the exact same `eval/gate_v2_cases.csv` cases:
- **`B0` (Always `VALID`):** Predicts `VALID` for every case.
- **`B1` (Version String Differs -> `OBSOLETE`):** Predicts `OBSOLETE` whenever `source_image != target_image`, else `VALID`.
- **`B2` (Option Exists -> `VALID`):** Checks only whether `option` exists in the target catalog; predicts `VALID` if present, `OBSOLETE` if absent.
