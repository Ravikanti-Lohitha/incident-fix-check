# Version Gate v2 Evaluation Protocol (Pre-Registered)

## 1. Operational Ground-Truth Definition
For each case in `eval/gate_v2_cases.csv`, run **3 independent live Docker trials** on the **target** release (`target_image`), recording three binary outcomes per trial:
- **(a) `reproduces_without_fix` (`yes`/`no`):** Start the target container with default configuration and run the fault scenario without applying the fix. Does the fault reproduce?
- **(b) `resolved_with_fix` (`yes`/`no`):** Start a fresh target container with `option=fix_value` applied and re-run the same fault scenario. Is the fault resolved? (Recorded as `no` if the server fails to start.)
- **(c) `fix_errors_on_startup` (`yes`/`no`):** Does passing `option=fix_value` cause the target server to reject the option and exit with an error on startup?

### Majority Rule (2 of 3 Trials)
A trial outcome (`a`, `b`, or `c`) is assigned its majority value across the 3 trials (`>= 2/3` agreement). If any case exhibits non-deterministic disagreement that prevents a clean label, it is flagged explicitly in the report rather than silently dropped.

### Ground-Truth Labels
| Operational Label | Condition (2-of-3 Majority on Target Release) |
| :--- | :--- |
| `OBSOLETE_REJECTED` | `fix_errors_on_startup == yes` |
| `REDUNDANT` | `fix_errors_on_startup == no` AND `reproduces_without_fix == no` |
| `VALID` | `fix_errors_on_startup == no` AND `reproduces_without_fix == yes` AND `resolved_with_fix == yes` |
| `INEFFECTIVE` | `fix_errors_on_startup == no` AND `reproduces_without_fix == yes` AND `resolved_with_fix == no` |

---

## 2. Pre-Registered Verdict Mapping (Before Any Run)
Our version gate (`backend/src/version_gate_v2.py` / `backend/src/db_options.py`) emits one of four verdicts: `VALID`, `OBSOLETE`, `NEEDS_REVIEW`, `CANNOT_COMPARE`.

| Gate Verdict | Correct Operational Label(s) | Evaluation Interpretation |
| :--- | :--- | :--- |
| `VALID` | `VALID` | Safe and still needed on target. Wrong if ground truth is `OBSOLETE_REJECTED` (unsafe apply), `REDUNDANT` (unnecessary change), or `INEFFECTIVE`. |
| `OBSOLETE` | `OBSOLETE_REJECTED` | Correctly blocks a fix that the target server rejects. Wrong if ground truth is `VALID` (false rejection). |
| `NEEDS_REVIEW` | `REDUNDANT`, `INEFFECTIVE` | Conservative escalation when an option exists but its default/behavior changed or requires verification. Counted as **abstained/flagged** (never an unsafe apply) when reporting selective accuracy, and scored explicitly against `REDUNDANT` / `INEFFECTIVE` in the 4-class confusion matrix. |
| `CANNOT_COMPARE` | *(abstain — no option metadata available)* | Counted as abstention (not a wrong answer, not a correct classification). |

We will report both:
1. **Strict 4-class / binary safety metrics:** exact match under the table above, plus **Unsafe Apply Rate** (predicting `VALID` when ground truth is `OBSOLETE_REJECTED`) and **False Rejection Rate** (predicting `OBSOLETE` when ground truth is `VALID`).
2. **Redundancy Exposure:** how often an option-existence gate predicts `VALID` on `REDUNDANT` cases where the target default already solved the fault.

---

## 3. Baselines
All baselines are evaluated on the exact same `eval/gate_v2_cases.csv` cases:
- **`B0` (Always `VALID`):** Predicts `VALID` for every case regardless of version or option.
- **`B1` (Version String Differs → `OBSOLETE`):** Predicts `OBSOLETE` whenever `source_image != target_image`, else `VALID`.
- **`B2` (Option Exists → `VALID`):** Checks only whether `option` exists in the target release's option list (`backend/data/db_options/*.txt`); predicts `VALID` if present, `OBSOLETE` if absent.
