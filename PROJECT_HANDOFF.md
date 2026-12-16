@'
# Project Context & Handoff: Change-Evidence Gating of Historical Incident Resolutions (`incident-fix-check`)

## 1. Repository & Access
- **GitHub Repository:** `https://github.com/Ravikanti-Lohitha/incident-fix-check`
- **Primary Branch:** `main` (latest verified code commit: `1f488d1`)
- **Tech Stack:** Python 3.11, FastAPI, Uvicorn, Python `ast` module, Drain3 log template mining, Hybrid BM25 + Vector retrieval (Reciprocal Rank Fusion), single-file HTML/CSS/JS frontend, Pytest (32 unit & evaluation tests), and Gemini API (`gemini-3.5-flash-lite`) for optional resolution-step phrasing and LLM baselines.

> **Instructions for AI Collaborators:** Inspect the repository structure, `README.md`, `backend/`, `eval/`, `results/`, and `frontend/index.html` at the GitHub URL above. All core engineering, live fault-injection ground truth, 7-system evaluation benchmarks, unit tests, and web UI features are complete and pushed to `main`.

---

## 2. Core Problem & Research Contribution
When production incidents recur after a software upgrade, engineers frequently reuse historical fixes from older incident tickets without verifying whether the underlying code symbols still exist or behave the same way in the new release. Blindly applying outdated fixes causes failed recoveries or configuration errors, whereas relying solely on LLMs to judge compatibility introduces non-determinism and hallucinated approvals.

**Core Contribution:**
1. **Cross-Version Retrieval + Deterministic AST Symbol Gating:** Retrieves similar past incidents across releases and compares Abstract Syntax Tree (AST) symbols (`config_key` assignments and `function` definitions) between source and target versions (via Git tags or `.zip` snapshots) to classify each candidate fix as `VALID`, `OBSOLETE`, or `NEEDS_REVIEW` (`UNKNOWN`) with exact code-diff evidence.
2. **Strict Separation of Deterministic Gating and LLM Generation:** All compatibility verdicts and root-cause confidence scores are produced deterministically without LLM involvement. An LLM (`gemini-3.5-flash-lite`, with an offline rule-based fallback) is used only to format a 3-step troubleshooting checklist grounded strictly in the computed evidence and fixed gate verdict.
3. **Human-in-the-Loop Safety:** The system refuses to guess when log version tags are missing or conflicting (`needs_user_choice`) and presents fixes strictly as human-reviewed recommendations rather than automated mutations.

---

## 3. End-to-End 6-Stage Architecture & File Map

| Stage | Module(s) | Responsibility |
| :--- | :--- | :--- |
| **1. Collect & Parse** | `backend/src/parser.py`, `backend/src/detector.py` | Masks sensitive tokens, extracts Drain3 log templates, and detects `[app=vX.Y]` tags. Returns `status: "needs_user_choice"` when tags are missing or conflicting. |
| **2. Evidence & Diagnosis** | `backend/src/evidence.py` | Aggregates log metrics (line count, errors, warnings, successes, timeouts, pool saturation) and ranks rule-based root causes with confidence estimates. |
| **3. Cross-Version Retrieval** | `backend/src/retriever.py` | Searches historical incidents across all stored versions using Hybrid BM25 + Vector search merged via Reciprocal Rank Fusion (RRF). |
| **4. AST Symbol Diff** | `backend/src/change_diff.py` | Parses Python ASTs across Git tags (`v1.0` ↔ `v2.0`) or uploaded `.zip` archives to extract `added_keys`, `removed_keys`, `modified_keys`, `added_functions`, `removed_functions`, and `modified_functions`. |
| **5. Version-Consistency Gate** | `backend/src/gate.py` | Evaluates declared fix dependencies (`config_key:<NAME>@<file>`, `function:<NAME>@<file>`) against the AST diff to emit `VALID`, `OBSOLETE`, or `NEEDS_REVIEW` (`UNKNOWN`) with diff citations. Zero imports from `eval/`. |
| **6. Explanation, API & UI** | `backend/src/generator.py`, `backend/api/main.py`, `frontend/index.html` | FastAPI endpoints (`/analyze`, `/analyze-upload`, `/health`) serving a 4-tab Web UI (`Analyze`, `Upload App (.zip)`, `History`, `Results`) and grounded 3-step resolution checklists. |

---

## 4. Target Application (`demo_app`) & Historical Incidents
- **`demo_app/` (`v1.0` and `v2.0` Git tags):** A FastAPI payment service (`demo_app/app/main.py`, `config.py`, `db.py`) with realistic cross-release drift between `v1.0` and `v2.0`:
  - `DB_TIMEOUT` in `config.py` (`v1.0`) was removed/renamed to `DB_CONNECT_TIMEOUT` in `v2.0` (makes `fix_raise_db_timeout` `OBSOLETE` on `v2.0`).
  - `record_payment` in `db.py` was modified in `v2.0` and `MAX_POOL_CAP = 8` was introduced (triggers `NEEDS_REVIEW` / `UNKNOWN` for fixes touching `record_payment`).
  - `DEFAULT_CURRENCY` was added to `config.py` in `v2.0` (an unrelated edit that file-level diffing `B3` falsely flags as breaking, whereas `Ours_ast_gate` accurately passes as `VALID`).
- **Stored Knowledge Base (`backend/data/`):** Seeded historical incidents (`INC-001` through `INC-010`) mapped to structured fix procedures and AST symbol dependencies.

---

## 5. Experimental Evaluation & Sealed Benchmark Results

### Protocol & Sealing (`eval/`)
- **Benchmark Suite (`eval/case_design.csv`):** 30 fault-injection scenarios (`13` same-version, `17` cross-version) across `v1.0` and `v2.0`.
- **Live Ground Truth (`eval/run_ground_truth.py`, `eval/ground_truth.csv`):** Each case checks out the target version, starts a live `uvicorn` server, injects concurrent HTTP traffic, measures pre-fix error rates, applies the candidate fix, restarts the server, and measures post-fix recovery across **3 independent trials** (`19` recovered, `11` did not recover, plus `2` boundary-unstable cases near `MAX_POOL_CAP = 8` logged in `eval/unstable_cases.csv`: `CASE-03`, `CASE-11`).
- **Train/Test Sealing (`eval/split.json`):** Pre-committed 40/60 split (`dev`: `n = 12`, `test`: `n = 18`). `gate.py` was frozen before test-set evaluation.
- **Evaluated Systems (`eval/run_eval.py`):**
  - `B0_always_valid`: Unconditional reuse baseline (no gating).
  - `B1_same_version`: Allows fix only if `source_version == target_version`.
  - `B2_major_version`: Allows fix if major version matches (`v1.x == v1.y`).
  - `B3_file_diff`: Blocks fix if any file referenced in its dependencies changed between versions.
  - `B4_llm_no_diff`: LLM (`gemini-3.5-flash-lite`) judging compatibility from incident/fix metadata without code diff.
  - `B5_llm_with_diff`: LLM (`gemini-3.5-flash-lite`) supplied with the exact AST symbol diff summary.
  - `Ours_ast_gate`: Deterministic AST symbol-level dependency gate.

### Complete Results (`results/eval_summary.csv`, 95% Bootstrap CIs, 1,000 Resamples)
*Note: `B4` and `B5` were evaluated live with `gemini-3.5-flash-lite` and persisted in `results/llm_cache.json`.*

| Split | System | Accuracy (95% CI) | Decided Acc | Unknown % | F1 | Unsafe-Apply (FPR) | False-Block (FNR) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `dev` (`n=12`) | `B0_always_valid` | 0.75 [0.50, 1.00] | 0.75 | 0.0% | 0.86 | 1.00 | 0.00 |
| `dev` (`n=12`) | `B1_same_version` | 0.67 [0.42, 0.92] | 0.67 | 0.0% | 0.71 | 0.00 | 0.44 |
| `dev` (`n=12`) | `B2_major_version` | 0.67 [0.42, 0.92] | 0.67 | 0.0% | 0.71 | 0.00 | 0.44 |
| `dev` (`n=12`) | `B3_file_diff` | 0.67 [0.42, 0.92] | 0.67 | 0.0% | 0.71 | 0.00 | 0.44 |
| `dev` (`n=12`) | `B4_llm_no_diff` | 0.75 [0.50, 1.00] | 1.00 | 41.7% | 0.80 | 0.00 | 0.33 |
| `dev` (`n=12`) | `B5_llm_with_diff` | 0.92 [0.75, 1.00] | 1.00 | 8.3% | 0.94 | 0.00 | 0.11 |
| `dev` (`n=12`) | `Ours_ast_gate` | 0.75 [0.50, 1.00] | 1.00 | 25.0% | 0.80 | 0.00 | 0.33 |
| **`test` (`n=18`)** | `B0_always_valid` | 0.56 [0.33, 0.78] | 0.56 | 0.0% | 0.71 | 1.00 | 0.00 |
| **`test` (`n=18`)** | `B1_same_version` | 0.67 [0.44, 0.89] | 0.67 | 0.0% | 0.67 | 0.25 | 0.40 |
| **`test` (`n=18`)** | `B2_major_version` | 0.67 [0.44, 0.89] | 0.67 | 0.0% | 0.67 | 0.25 | 0.40 |
| **`test` (`n=18`)** | `B3_file_diff` | 0.67 [0.44, 0.89] | 0.67 | 0.0% | 0.67 | 0.25 | 0.40 |
| **`test` (`n=18`)** | `B4_llm_no_diff` | 0.72 [0.50, 0.89] | 0.80 | 16.7% | 0.76 | 0.38 | 0.20 |
| **`test` (`n=18`)** | `B5_llm_with_diff` | 0.67 [0.44, 0.89] | 0.69 | 11.1% | 0.73 | 0.50 | 0.20 |
| **`test` (`n=18`)** | **`Ours_ast_gate`** | **0.72 [0.50, 0.89]** | **0.77** | **27.8%** | **0.76** | **0.38** | **0.20** |

### Key Analytical Takeaways & Honest Limitations
1. **Outperforms Static Heuristics (`B0`–`B3`):** Achieves higher test accuracy (`0.72` vs `0.56–0.67`) and F1 (`0.76` vs `0.67–0.71`), cutting false rejections in half (`0.20` vs `0.40`) by ignoring harmless unrelated edits in modified files.
2. **Generalizes Better Than Diff-Aware LLM (`B5`):** While `B5_llm_with_diff` overfits `dev` (`0.92` accuracy), it drops to `0.67` accuracy (`0.73` F1) and `0.50` unsafe-apply rate on unseen `test` cases. `Ours_ast_gate` ties `B4_llm_no_diff` (`0.72` accuracy, `0.76` F1) offline, deterministically, and with auditable code-diff citations.
3. **Semantic Mismatch Trade-off (`Unsafe = 0.38` vs `0.25`):** On `wrong_fix_obsolete` test cases where a fix's declared config key still exists unchanged in `v2.0` even though the fix is semantically mismatched to the fault, `Ours_ast_gate` passes the fix (`VALID`), whereas coarse version heuristics (`B1`–`B3`) block all cross-version fixes indiscriminately.
4. **Pilot Scope Threats to Validity:** Evaluated on a synthetic Python service with two release tags (`v1.0`, `v2.0`) and `n = 30` cases (`n = 18` test), yielding wide 95% confidence intervals.

---

## 6. Local Commands & Current Status
- **Run unit & evaluation tests (32 tests):** `.\.venv\Scripts\python.exe -m pytest -v`
- **Re-run evaluation (uses `results/llm_cache.json` unless cleared):** `.\.venv\Scripts\python.exe -m eval.run_eval`
- **Run Web UI + FastAPI server:** `.\.venv\Scripts\uvicorn.exe backend.api.main:app --reload` (open `http://127.0.0.1:8000/`)
- **Completed:** Full backend pipeline, AST symbol differ, deterministic gate, ground-truth fault-injection harness, 7-system evaluation with Gemini baselines, LLM-grounded resolution steps, interactive Web UI (including `needs_user_choice` version picker), `README.md`, and GitHub push.
- **Remaining:** Drafting/polishing the IEEE/project research paper, creating architecture & workflow figures, and preparing presentation slides and demo walkthrough notes.
'@ | Set-Content -Path PROJECT_HANDOFF.md -Encoding utf8
Get-Item PROJECT_HANDOFF.md

## Post-Freeze & Error-Analysis Disclosures
* **Headline Results Unchanged After Post-Freeze Update:** Re-running `python -m eval.run_eval` after the post-freeze `class`/`route`/failed-diff hardening confirmed that all headline metrics in `results/eval_summary.csv` are **unchanged after the post-freeze update**.
* **After Error Analysis (`CASE-28` Target-Symbol Existence Check):** In the frozen gate (`verify_target_symbols=False`), `CASE-28` (`v2.0 -> v2.0`, `fix_raise_db_timeout`) was marked `VALID` because same-version checks skipped diffing even though `DB_TIMEOUT` does not exist in `v2.0`. Enabling `verify_target_symbols=True` (`results/eval_after_error_analysis.csv`) catches `CASE-28` as `OBSOLETE` (cutting `Unsafe` from `0.38` to `0.25`), while also flagging `CASE-15` and `CASE-16` because `FIX_DEPENDENCIES` declared `LOG_PATH` instead of `LOG_FILE` (`Block` rises from `0.20` to `0.40`). On `test` (`n = 18`), **after error analysis** metrics are `Acc = 0.67 [0.44, 0.89], DecAcc = 0.69, Unk = 27.8%, F1 = 0.67, Unsafe = 0.25, Block = 0.40` (`dev` remains `Acc = 0.75, F1 = 0.80`), kept separate from the frozen main result (`Acc = 0.72, F1 = 0.76`).
* **Retrieval Evaluation Caveat:** The 18 queries in `eval/retrieval_test_queries.json` (`results/retrieval_test.csv`) were written after constructing the knowledge base, and timeout queries accept any of three incidents sharing identical symptom text (`INC-001`?`INC-003`) as a hit. Accordingly, `Vector` and `Hybrid` scoring `1.00` shows little and retrieval is not claimed as a primary contribution.
* **Auxiliary Metrics Caveat (`results/auxiliary_metrics.json`):** On `test` (`n = 18`), offline pipeline latency is `701.38 ms` mean (`685.92 ms` median, `1487.05 ms` p95). Overall root-cause accuracy is `0.56` (`10/18`), and while high-confidence causes (`>= 0.65`) are accurate more often (`0.91` on `n = 11`) than low-confidence causes (`0.00` on `n = 7`), both subgroups are small?so this calibration pattern is **indicative, not proven**.
