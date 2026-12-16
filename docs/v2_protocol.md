# Pre-Registered Protocol: Root Cause First, Then Version Check
**Date:** 16 December 2026 | **Frozen v1 Baseline Tag:** `v1-pilot`

## 1. Frozen v1 Baselines (Preserved as Initial Version)
* **v1 Root-Cause Ranking (`results/auxiliary_metrics.json`):** Top-1 accuracy `0.56` (`10/18` test cases on single log lines taken from stored incidents).
* **v1 Version-Consistency Gate (`results/eval_summary.csv`):** Test accuracy `0.72` (`95% CI [0.50, 0.89]`), `F1 = 0.76`, `Unsafe-Apply = 0.38`, `False-Block = 0.20` (`n = 18`).

## 2. Supported Scope and Explicit Limitations
* **Supported Software:**
  1. `demo_app` (Python/FastAPI + SQLite): log parsing + AST symbol diffing across Git tags or two uploaded `.zip` archives.
  2. `postgresql`: server log parsing + release option comparison (`postgres --describe-config`, `db_option`).
  3. `mysql`: server log parsing + release option comparison (`mysqld --verbose --help`, `db_option`).
* **Unsupported Cases:**
  * Any software outside `demo_app`, `postgresql`, and `mysql` returns **`cannot compare`** for version checking.
  * Behavior-only changes, library upgrades, and data/schema migrations cannot be verified statically and return **`needs review`**.

## 3. Root-Cause Classes (`eval/root_cause_taxonomy.json`)
`pool_exhaustion`, `timeout`, `missing_file`, `db_lock`, `invalid_input`, `missing_field`, `permission_or_auth`, and `unknown` (abstention with low confidence).

## 4. Research Questions & Success Criteria
* **RQ1 (Root Cause):** Does evidence-based ranking (Drain3 templates, error-vs-healthy window comparison, similar-incident retrieval, and low-confidence `unknown` fallback) achieve higher Top-1 and Top-3 accuracy than keyword rules, retrieval-only, and LLM-only baselines on unseen logs (with 95% bootstrap CIs and calibration reported)?
* **RQ2 (Version Check):** Does checking code/option changes between releases judge an old fix better than version numbers, file-level changes, or an LLM (pre-declared criterion: beat `B3` and `B5` at a comparable false-block rate)?
* **RQ3 (End-to-End):** When root-cause ranking feeds into incident retrieval and version gating, how often is the final advice (cause, matching incident, fix label) correct, and which stage caused each error?

## 5. Honesty & Evaluation Rules
* `eval/root_cause_split.json` (`dev` `n = 12`, sealed `test` `n = 18`) is committed before log collection and tuning.
* Tune strictly on `dev`; evaluate `test` once and report actual numbers even if modest.
* Keep `v1-pilot` results (`0.56` root cause, `0.72` gate) and separate `"after error analysis"` rows visible in the report.
