# Fresh Docker Batch Baselines Report (`rc-v2-frozen` / `7ce098b`)

- **Dataset:** `FRESH-01`–`FRESH-16` (`eval/fresh_docker_cases.csv`, `n=16`: 8 PostgreSQL + 8 MySQL; 14 fault cases + 2 out-of-taxonomy `unknown` controls).
- **System config:** `rank_root_causes(..., abstain_threshold=0.50, preprocess="v1", bonus_mode="v1")` — matches frozen tag `rc-v2-frozen` (`7ce098b`).
- **Command:** `.\.venv\Scripts\python.exe -m eval.eval_fresh_baselines` (reuses `backend/src/root_cause_baselines.py`, `_EmptyRetriever` from `eval/eval_ablations.py`, and `_exact_mcnemar_p` / `_macro_f1` from `eval/eval_root_cause_full.py`).
- **Omitted baseline:** `baseline_llm_only` (`B_rc_llm_only`) was not executed (requires live `GEMINI_API_KEY` call and was not requested).

## 1. Accuracy, Wilson 95% CI, Fault Recall & Non-Abstained Precision

| Method | Top-1 Accuracy (Wilson 95% CI) | Macro-F1 | Fault Recall (`n=14`) | False Abstain (`n=14`) | `unknown` OK (`n=2`) | Precision (Non-Abstained) | PG (`n=8`) | MySQL (`n=8`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Ours_rc_v2_frozen` | 11/16 (68.8%, 95% CI 44.4%–85.8%) | 0.722 | 9/14 (64.3%) | 5/14 | 2/2 | 9/9 (100.0%) | 7/8 | 4/8 |
| `B_rc_keyword` | 10/16 (62.5%, 95% CI 38.6%–81.5%) | 0.613 | 8/14 (57.1%) | 4/14 | 2/2 | 8/10 (80.0%) | 7/8 | 3/8 |
| `B_rc_drain3_freq` | 10/16 (62.5%, 95% CI 38.6%–81.5%) | 0.618 | 8/14 (57.1%) | 5/14 | 2/2 | 8/9 (88.9%) | 6/8 | 4/8 |
| `B_rc_retrieval_only` | 11/16 (68.8%, 95% CI 44.4%–85.8%) | 0.650 | 11/14 (78.6%) | 0/14 | 0/2 | 11/16 (68.8%) | 7/8 | 4/8 |
| `Abl_no_kb_retrieval` | 10/16 (62.5%, 95% CI 38.6%–81.5%) | 0.633 | 8/14 (57.1%) | 6/14 | 2/2 | 8/8 (100.0%) | 6/8 | 4/8 |

## 2. Exact Two-Sided McNemar Test (`Ours_rc_v2_frozen` vs. Each Comparator)

| Comparator | Ours Only (`b`) | Other Only (`c`) | Discordant (`b+c`) | Exact p (two-sided) | Repo helper p | Discordant Case IDs |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `B_rc_keyword` | 1 | 0 | 1 | 1.0000 | 1.0 | ours=['FRESH-13']; other=[] |
| `B_rc_drain3_freq` | 1 | 0 | 1 | 1.0000 | 1.0 | ours=['FRESH-07']; other=[] |
| `B_rc_retrieval_only` | 4 | 4 | 8 | 1.0000 | 1.0 | ours=['FRESH-08', 'FRESH-10', 'FRESH-13', 'FRESH-16']; other=['FRESH-05', 'FRESH-12', 'FRESH-14', 'FRESH-15'] |
| `Abl_no_kb_retrieval` | 1 | 0 | 1 | 1.0000 | 1.0 | ours=['FRESH-07']; other=[] |

## 3. Per-Class Counts (`correct/support` and `pred=total_predicted`)

| Class | Support | `Ours_rc_v2_frozen` | `B_rc_keyword` | `B_rc_drain3_freq` | `B_rc_retrieval_only` | `Abl_no_kb_retrieval` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `pool_exhaustion` | 2 | 1/2 (pred=1) | 1/2 (pred=1) | 1/2 (pred=1) | 1/2 (pred=3) | 1/2 (pred=1) |
| `timeout` | 2 | 2/2 (pred=2) | 2/2 (pred=2) | 2/2 (pred=2) | 1/2 (pred=1) | 2/2 (pred=2) |
| `missing_file` | 2 | 2/2 (pred=2) | 2/2 (pred=2) | 2/2 (pred=2) | 2/2 (pred=2) | 2/2 (pred=2) |
| `db_lock` | 2 | 1/2 (pred=1) | 1/2 (pred=1) | 1/2 (pred=1) | 2/2 (pred=3) | 1/2 (pred=1) |
| `invalid_input` | 2 | 1/2 (pred=1) | 0/2 (pred=0) | 1/2 (pred=1) | 1/2 (pred=1) | 1/2 (pred=1) |
| `missing_field` | 2 | 1/2 (pred=1) | 1/2 (pred=3) | 1/2 (pred=2) | 2/2 (pred=4) | 1/2 (pred=1) |
| `permission_or_auth` | 2 | 1/2 (pred=1) | 1/2 (pred=1) | 0/2 (pred=0) | 2/2 (pred=2) | 0/2 (pred=0) |
| `unknown` | 2 | 2/2 (pred=7) | 2/2 (pred=6) | 2/2 (pred=7) | 0/2 (pred=0) | 2/2 (pred=8) |

## 4. Per-Case Predictions

| Slot | SW | Expected | `Ours` | `keyword` | `drain3_freq` | `retrieval_only` | `no_kb_ret` |
| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| `FRESH-01` | po | `pool_exhaustion` | pool_exhaustion (OK) | pool_exhaustion (OK) | pool_exhaustion (OK) | pool_exhaustion (OK) | pool_exhaustion (OK) |
| `FRESH-02` | po | `timeout` | timeout (OK) | timeout (OK) | timeout (OK) | timeout (OK) | timeout (OK) |
| `FRESH-03` | po | `missing_file` | missing_file (OK) | missing_file (OK) | missing_file (OK) | missing_file (OK) | missing_file (OK) |
| `FRESH-04` | po | `db_lock` | db_lock (OK) | db_lock (OK) | db_lock (OK) | db_lock (OK) | db_lock (OK) |
| `FRESH-05` | po | `invalid_input` | unknown (X) | unknown (X) | unknown (X) | invalid_input (OK) | unknown (X) |
| `FRESH-06` | po | `missing_field` | missing_field (OK) | missing_field (OK) | missing_field (OK) | missing_field (OK) | missing_field (OK) |
| `FRESH-07` | po | `permission_or_auth` | permission_or_auth (OK) | permission_or_auth (OK) | missing_field (X) | permission_or_auth (OK) | unknown (X) |
| `FRESH-08` | po | `unknown` | unknown (OK) | unknown (OK) | unknown (OK) | missing_field (X) | unknown (OK) |
| `FRESH-09` | my | `pool_exhaustion` | unknown (X) | missing_field (X) | unknown (X) | db_lock (X) | unknown (X) |
| `FRESH-10` | my | `timeout` | timeout (OK) | timeout (OK) | timeout (OK) | pool_exhaustion (X) | timeout (OK) |
| `FRESH-11` | my | `missing_file` | missing_file (OK) | missing_file (OK) | missing_file (OK) | missing_file (OK) | missing_file (OK) |
| `FRESH-12` | my | `db_lock` | unknown (X) | missing_field (X) | unknown (X) | db_lock (OK) | unknown (X) |
| `FRESH-13` | my | `invalid_input` | invalid_input (OK) | unknown (X) | invalid_input (OK) | missing_field (X) | invalid_input (OK) |
| `FRESH-14` | my | `missing_field` | unknown (X) | unknown (X) | unknown (X) | missing_field (OK) | unknown (X) |
| `FRESH-15` | my | `permission_or_auth` | unknown (X) | unknown (X) | unknown (X) | permission_or_auth (OK) | unknown (X) |
| `FRESH-16` | my | `unknown` | unknown (OK) | unknown (OK) | unknown (OK) | pool_exhaustion (X) | unknown (OK) |

## 5. Limitations & Interpretation Notes

- **Small sample / statistical power:** With `n=16`, Wilson 95% CIs are wide (~40+ percentage points) and exact McNemar tests have low power; any difference without `p < 0.05` should be reported as inconclusive rather than statistically significant.
- **Post-KB scenario design:** `FRESH-01`–`FRESH-16` were authored after inspecting `backend/data/incidents_v2_extra.json` and `_CLASS_PATTERNS`. `FRESH-06` shares the NOT NULL constraint family with `INC-023` (different table/column). All 5 misses by `Ours_rc_v2_frozen` are phrasing gaps in hand-written patterns (safe abstentions, not wrong-class guesses).
- **Short fresh MySQL logs:** Fresh MySQL captures are 48–51 lines in `capture_manifest.json` (49–52 lines via `splitlines()`), versus 482–533 lines on dev `RC-05`, `RC-07`, and `RC-08`, so this batch does not test long-log MySQL startup noise.
- **Confirmed `422`-in-timestamp bug affects shared code:** `rc-v2-frozen` matches bare `422` inside ISO timestamps (`.893422Z` on `FRESH-09`, `.627422Z` on `FRESH-12`). This affects `analyze_windows_with_drain3` (used by `Ours_rc_v2_frozen`, `Abl_no_kb_retrieval`, `B_rc_drain3_freq`, and `B_rc_retrieval_only`) and `_KEYWORD_RULES` in `B_rc_keyword`.
- **Test-suite command scope:** Full repo `.\.venv\Scripts\python.exe -m pytest -q` collects 72 tests (61 in `backend/tests/` + 11 in `eval/`), whereas running `pytest -q backend/` excludes `eval/`.

## 6. Generated Files
- `eval/results_fresh/fresh_baselines_predictions.csv`
- `eval/results_fresh/fresh_baselines_summary.json`
- `eval/results_fresh/FRESH_BASELINES_REPORT.md`
