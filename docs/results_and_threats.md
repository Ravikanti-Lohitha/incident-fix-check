## IV. Results

### A. Experimental Setup and Evaluation Protocol
We evaluated the system on a pilot benchmark of 30 incident-fix cases (`12` development, `18` sealed test; `13` same-version, `17` cross-version) across releases `v1.0` and `v2.0` of a FastAPI/SQLite payment service, backed by a knowledge base of 11 historical incidents (`INC-001` through `INC-011`). Ground-truth recovery labels were obtained via live fault-injection runs (`eval/run_ground_truth.py`): for each case, the target release was checked out from Git, started under `uvicorn`, subjected to concurrent HTTP traffic to trigger the fault, patched with the candidate fix, restarted, and re-tested across 3 independent trials (`90` total server runs). Across the 30 cases, `19` recovered, `11` did not recover, and `2` boundary cases (`CASE-03` and `CASE-11`, both in the `test` split) exhibited run-to-run variance near the `MAX_POOL_CAP = 8` concurrency threshold.

The deterministic gating logic in `backend/src/gate.py` was committed on 9 December 2026 (`7fb873f`) and remained unmodified for the primary evaluation. Following an initial test execution on 12 December 2026, the 3-trial live ground truth was re-recorded (`21c9a02`) and the `gate-frozen` tag (`8088653`) was applied on 13 December 2026. Subsequent post-freeze hardening for `class:`/`route:` AST symbols and failed diffs did not alter any headline metric (`unchanged after the post-freeze update`). In code and the web interface, the abstention verdict `UNKNOWN` is displayed as `NEEDS_REVIEW`; in binary safety metrics, both `OBSOLETE` and `UNKNOWN` block automatic application.

### B. Main Gating Comparison on the Sealed Test Set
Table I reports performance across all 7 compared systems on the sealed test set (`n = 18`), including 95% bootstrap confidence intervals (`1,000` resamples). On the development set (`n = 12`), `Ours_ast_gate` achieved `0.75` overall accuracy (`[0.50, 1.00]`), `1.00` decided accuracy (`25.0%` unknown rate), `0.80` F1, `0.00` unsafe-apply rate, and `0.33` false-block rate.

**Table I: Sealed Test-Set Evaluation Results (`n = 18`, Frozen Gate, 95% Bootstrap CIs)**
*(Values reflect the frozen gate configuration; LLM baselines `B4` and `B5` were evaluated via the Gemini API on 13 December 2026 using `gemini-3.5-flash-lite` (verified in Google AI Studio usage logs for project `gen-lang-client-0675890167`).)*

| System | Accuracy (95% CI) | Decided Acc | Unknown % | F1 | Unsafe-Apply (FPR) | False-Block (FNR) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B0_always_valid` | 0.56 [0.33, 0.78] | 0.56 | 0.0% | 0.71 | 1.00 | 0.00 |
| `B1_same_version` | 0.67 [0.44, 0.89] | 0.67 | 0.0% | 0.67 | 0.25 | 0.40 |
| `B2_major_version` | 0.67 [0.44, 0.89] | 0.67 | 0.0% | 0.67 | 0.25 | 0.40 |
| `B3_file_diff` | 0.67 [0.44, 0.89] | 0.67 | 0.0% | 0.67 | 0.25 | 0.40 |
| `B4_llm_no_diff` | 0.72 [0.50, 0.89] | 0.80 | 16.7% | 0.76 | 0.38 | 0.20 |
| `B5_llm_with_diff` | 0.67 [0.44, 0.89] | 0.69 | 11.1% | 0.73 | 0.50 | 0.20 |
| `Ours_ast_gate` | 0.72 [0.50, 0.89] | 0.77 | 27.8% | 0.76 | 0.38 | 0.20 |

On the sealed test set (`n = 18`), `Ours_ast_gate` (`Acc = 0.72`, `F1 = 0.76`) has overlapping confidence intervals with the LLM baselines `B4_llm_no_diff` (`Acc = 0.72`, `F1 = 0.76`) and `B5_llm_with_diff` (`Acc = 0.67`, `F1 = 0.73`), while operating deterministically offline and citing specific AST symbol changes. Compared with static version and file-diff heuristics (`B1`?`B3`), AST symbol gating cuts the false-block rate in half (`0.20` vs. `0.40`) by permitting fixes whose target symbols remain unchanged despite unrelated edits in the same file (`CASE-15`, `CASE-23`). However, `Ours_ast_gate` is less safe than the simple rules `B1`?`B3`, showing a higher unsafe-apply rate (`0.38` vs. `0.25`). This occurs both because `B1`?`B3` reject all cross-version fixes indiscriminately and because AST gating admits semantically mismatched fixes whose declared symbols still exist unchanged.

### C. Sensitivity to Unstable Boundary Cases
Because both concurrency-sensitive cases (`CASE-03` and `CASE-11`) fall in the `test` split, Table II reports test-set performance with those two cases removed (`n = 16`).

**Table II: Test-Set Sensitivity Excluding Unstable Cases `CASE-03` and `CASE-11` (`n = 16`)**

| System | Accuracy | Decided Acc | Unknown % | F1 | Unsafe-Apply (FPR) | False-Block (FNR) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B0_always_valid` | 0.62 | 0.62 | 0.0% | 0.77 | 1.00 | 0.00 |
| `B1` / `B2` / `B3` | 0.62 | 0.62 | 0.0% | 0.67 | 0.33 | 0.40 |
| `B4_llm_no_diff` | 0.69 | 0.79 | 12.5% | 0.76 | 0.50 | 0.20 |
| `B5_llm_with_diff` | 0.69 | 0.71 | 12.5% | 0.76 | 0.50 | 0.20 |
| `Ours_ast_gate` | 0.69 | 0.77 | 18.8% | 0.76 | 0.50 | 0.20 |

Excluding `CASE-03` and `CASE-11` shifts `Ours_ast_gate` accuracy from `0.72` to `0.69` (`F1 = 0.76`, `Decided Acc = 0.77`) and raises the unsafe-apply rate from `0.38` to `0.50` (`0.33` for `B1`?`B3`), preserving the relative trade-off between `Ours_ast_gate`, `B4`/`B5`, and static heuristics.

### D. Test-Set Error Analysis and Post-Error-Analysis Check
Across the 18 sealed test cases, `Ours_ast_gate` made 13 correct decisions and 5 errors (`3` unsafe-apply false positives and `2` unnecessary `UNKNOWN` abstentions), detailed in Table III.

**Table III: Complete Error Analysis of `Ours_ast_gate` on the Sealed Test Set (`n = 18`)**

| Case ID | Transition | Candidate Fix | Category | Ground Truth | Verdict | Rule Fired and Root Cause of Error |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| `CASE-07` | `v1.0 -> v2.0` | `fix_validate_amount` | `harmless_file_change` | Recovered | `UNKNOWN` | Function-modification rule flagged `main.py` edit even though amount validation still succeeded in `v2.0` (false block). |
| `CASE-12` | `v1.0 -> v1.0` | `fix_sqlite_timeout` | `same_version_valid` | Failed | `VALID` | Same-version / unchanged-symbol rule passed because AST symbols existed on `v1.0`, but the fix did not resolve SQLite lock contention (semantic failure). |
| `CASE-25` | `v1.0 -> v2.0` | `fix_set_default_currency` | `wrong_fix_obsolete` | Failed | `VALID` | Unchanged config-key rule verified `DEFAULT_CURRENCY` in `v2.0`, passing a fix unrelated to the database timeout symptom (semantic mismatch). |
| `CASE-28` | `v2.0 -> v2.0` | `fix_raise_db_timeout` | `renamed_setting` | Failed | `VALID` | Same-version shortcut (`v2.0 == v2.0`) skipped diffing, missing that `DB_TIMEOUT` was replaced by `DB_CONNECT_TIMEOUT` in `v2.0`. |
| `CASE-30` | `v2.0 -> v1.0` | `fix_validate_amount` | `harmless_file_change` | Recovered | `UNKNOWN` | Function-modification rule flagged `main.py` edit on downgrade (`v2.0 -> v1.0`) even though the fix still succeeded (false block). |

Error analysis exposed two distinct failure modes. First, `CASE-12` and `CASE-25` reflect a structural-versus-semantic boundary: AST diffing verifies whether referenced symbols still exist, not whether a retrieved fix addresses the active failure mechanism. Second, `CASE-28` exposed a bug in the same-version shortcut (`source_version == target_version`), which bypassed target-symbol verification when an older `v1.0` fix was evaluated against `v2.0`. Implementing an opt-in target-symbol existence check (`verify_target_symbols=True`, logged separately in `results/eval_after_error_analysis.csv`) catches `CASE-28` as `OBSOLETE` and lowers the test unsafe-apply rate from `0.38` to `0.25`. However, because `FIX_DEPENDENCIES` for `fix_create_log_dir` declared `LOG_PATH` rather than `LOG_FILE`, the same check also marked `CASE-15` and `CASE-16` as `OBSOLETE` (raising false blocks from `0.20` to `0.40`), yielding post-error-analysis test metrics of `Acc = 0.67 [0.44, 0.89]`, `Decided Acc = 0.69`, `Unknown = 27.8%`, `F1 = 0.67`, `Unsafe = 0.25`, and `Block = 0.40` (`dev` remained `Acc = 0.75`, `F1 = 0.80`). We keep the frozen gate (`Acc = 0.72`, `F1 = 0.76`) as our primary result to avoid post-hoc test tuning.

### E. Auxiliary Latency, Root-Cause, and Retrieval Measurements
On the 18 test cases (`results/auxiliary_metrics.json`), end-to-end offline analysis latency averaged `701.38 ms` (`median = 685.92 ms`, `p95 = 1487.05 ms`). Overall top-1 root-cause accuracy was `0.56` (`10/18`). Grouping predictions by the rule-based confidence estimator showed `0.91` accuracy (`10/11`) for high-confidence estimates (`>= 0.65`) compared with `0.00` (`0/7`) for low-confidence estimates (`< 0.65`); however, because both subgroups are small, this calibration pattern is **indicative rather than proven**.

On the 18-query retrieval evaluation (`results/retrieval_test.csv`), `BM25` achieved `Recall@1 = 0.89`, `Recall@3 = 1.00`, and `MRR = 0.94`, while `Vector` and `Hybrid` achieved `1.00` across all three metrics. Because these queries were written after constructing the knowledge base and timeout queries accept any of three incidents sharing identical symptom text (`INC-001`?`INC-003`) as a hit, these retrieval scores reflect a small, post-hoc query set rather than a generalizable retrieval advantage.

---

## V. Threats to Validity

1. **Internal Validity (Evaluation Timeline and Concurrency Variance):** Although `gate.py` logic remained fixed from 9 December 2026 onward, the ground-truth dataset was re-recorded (`21c9a02`) on 13 December 2026?one day after an initial test run on 12 December 2026?before tagging `gate-frozen` (`8088653`). Furthermore, two test cases (`CASE-03` and `CASE-11`) sit near the `MAX_POOL_CAP = 8` concurrency threshold and showed trial-to-trial variance; we mitigate this by disclosing the full timeline in `docs/rule_changes.md` and reporting test metrics both with (`n = 18`) and without (`n = 16`) those two cases. Finally, the 18 retrieval test queries were authored after the knowledge base was built and permit multi-incident matches on shared timeout templates, limiting claims about retrieval difficulty.
2. **Construct Validity (Structural Compatibility vs. Semantic Effectiveness):** AST symbol gating tests whether configuration keys, functions, classes, and routes referenced by a historical fix still exist unchanged in the target release. As demonstrated by `CASE-12` and `CASE-25`, symbol preservation does not guarantee that a fix resolves the underlying fault. Additionally, treating `UNKNOWN` (`NEEDS_REVIEW`) abstentions as non-applied in binary metrics conflates conservative human escalation with outright rejection (`OBSOLETE`), which is why both overall accuracy and decided-only accuracy (`Decided Acc`) are reported.
3. **External Validity (Pilot Scope and Synthetic Codebase):** This pilot study evaluates 30 cases (`13` same-version, `17` cross-version; `n = 18` test) on a single Python/FastAPI service with two release tags (`v1.0` and `v2.0`) and 11 seeded incidents. Consequently, 95% bootstrap confidence intervals are wide (`[0.50, 0.89]` on `test`), and subgroups in the root-cause calibration check (`n = 11` and `n = 7`) are too small to establish statistical significance. Validating AST-based change gating on multi-release production repositories with richer dependency graphs and external databases (e.g., PostgreSQL or MySQL) remains necessary before generalizing beyond this pilot setting.

---

## AI-Use Disclosure (For Acknowledgments / Ethics Note)
* **Drafting & Editing Assistance:** An AI assistant (Gemini) helped structure and draft the Results and Threats-to-Validity prose sections and format evaluation tables.
* **Human Verification:** The author independently wrote and audited all experimental scripts, verified every metric, confidence interval, commit hash (`7fb873f`, `21c9a02`, `8088653`), and error case directly against the repository CSV/JSON outputs, and edited the final text for technical accuracy.
