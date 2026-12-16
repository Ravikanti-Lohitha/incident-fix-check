# Does the Old Fix Still Apply?
**Change-Evidence Gating of Historical Incident Resolutions across Software Releases**

A pilot-study research tool that reads application error logs, retrieves similar historical incidents across software releases, and uses AST symbol-level Git diffing to judge whether an old fix is still compatible (`VALID`, `OBSOLETE`, or `UNKNOWN`) before a human applies it.

> **Label Convention & Scope:** In code (`backend/src/gate.py`), evaluation tables, and the paper, the abstention verdict is **`UNKNOWN`** (shown as **`NEEDS REVIEW`** in the Web UI). All verdicts are produced deterministically from AST diffs?never by an LLM?and fixes are never applied automatically.

## Pipeline & Stack
1. **Parse & Version Detect (`parser.py`, `detector.py`):** Masks secrets, mines Drain3 templates, and detects `[app=vX.Y]` tags (`needs_user_choice` if missing/conflicting).
2. **Evidence & Root Cause (`evidence.py`):** Computes error/timeout/pool metrics and ranks rule-based root causes.
3. **Hybrid Retrieval (`retriever.py`):** Searches stored incidents via BM25 + Sentence-Transformer embeddings merged with RRF.
4. **AST Symbol Diff (`change_diff.py`):** Compares `config_key` and `function` symbols across Git tags or `.zip` uploads.
5. **Compatibility Gate (`gate.py`):** Emits `VALID`, `OBSOLETE`, or `UNKNOWN` (`NEEDS REVIEW` in UI) with diff citations.
6. **Explanation & Web UI (`generator.py`, `main.py`, `frontend/index.html`):** FastAPI + single-file HTML/CSS/JS UI with grounded 3-step checklists (optional Gemini phrasing; never alters gate verdicts).

## Timeline & Ground-Truth Disclosure
* `backend/src/gate.py` logic was committed on **9 Dec 2026** (`7fb873f`) and is unchanged since.
* After a first test run on **12 Dec 2026**, live 3-trial fault-injection ground truth (`eval/ground_truth.csv`) was re-recorded on **13 Dec 2026** (`21c9a02`) and `gate-frozen` was tagged on **13 Dec 2026** (`docs/rule_changes.md`).
* `CASE-03` and `CASE-11` (both in `test`) sit near the `MAX_POOL_CAP = 8` concurrency boundary (`eval/unstable_cases.csv`).

## Sealed Test Results ? All Cases (`n = 18`, 95% Bootstrap CIs)
| System | Acc (95% CI) | DecAcc | Unk% | F1 | Unsafe | Block |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B0_always_valid` | 0.56 [0.33, 0.78] | 0.56 | 0.0% | 0.71 | 1.00 | 0.00 |
| `B1` / `B2` / `B3` | 0.67 [0.44, 0.89] | 0.67 | 0.0% | 0.67 | 0.25 | 0.40 |
| `B4_llm_no_diff` | 0.72 [0.50, 0.89] | 0.80 | 16.7% | 0.76 | 0.38 | 0.20 |
| `B5_llm_with_diff` | 0.67 [0.44, 0.89] | 0.69 | 11.1% | 0.73 | 0.50 | 0.20 |
| `Ours_ast_gate` | 0.72 [0.50, 0.89] | 0.77 | 27.8% | 0.76 | 0.38 | 0.20 |

## Sensitivity Check ? Excluding Unstable `CASE-03` & `CASE-11` (`n = 16`)
| System | Acc | DecAcc | Unk% | F1 | Unsafe | Block |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B0_always_valid` | 0.62 | 0.62 | 0.0% | 0.77 | 1.00 | 0.00 |
| `B1` / `B2` / `B3` | 0.62 | 0.62 | 0.0% | 0.67 | 0.33 | 0.40 |
| `B4_llm_no_diff` | 0.69 | 0.79 | 12.5% | 0.76 | 0.50 | 0.20 |
| `B5_llm_with_diff` | 0.69 | 0.71 | 12.5% | 0.76 | 0.50 | 0.20 |
| `Ours_ast_gate` | 0.69 | 0.77 | 18.8% | 0.76 | 0.50 | 0.20 |

## Findings & Threats to Validity
* On the test set (`n = 18`), `Ours_ast_gate` (`Acc = 0.72`, `F1 = 0.76`) is statistically comparable to `B4` (`0.72`) and `B5` (`0.67`), while being deterministic and offline.
* It cuts false blocks compared with `B1`?`B3` (`0.20` vs `0.40`), but its unsafe-apply rate is higher (`0.38` vs `0.25` on `n = 18`; `0.50` vs `0.33` on `n = 16`) due to semantically mismatched fixes whose declared symbols still exist unchanged.
* **Threats to Validity:** Synthetic Python app with two tags (`v1.0`, `v2.0`) and small pilot size (`n = 30` total; `13` same-version, `17` cross-version; `n = 18` test).

## Post-Freeze & Error-Analysis Disclosures
* **Headline Results Unchanged After Post-Freeze Update:** Re-running `python -m eval.run_eval` after the post-freeze `class`/`route`/failed-diff hardening confirmed that all headline metrics in `results/eval_summary.csv` are **unchanged after the post-freeze update**.
* **After Error Analysis (`CASE-28` Target-Symbol Existence Check):** In the frozen gate (`verify_target_symbols=False`), `CASE-28` (`v2.0 -> v2.0`, `fix_raise_db_timeout`) was marked `VALID` because same-version checks skipped diffing even though `DB_TIMEOUT` does not exist in `v2.0`. Enabling `verify_target_symbols=True` (`results/eval_after_error_analysis.csv`) catches `CASE-28` as `OBSOLETE` (cutting `Unsafe` from `0.38` to `0.25`), while also flagging `CASE-15` and `CASE-16` because `FIX_DEPENDENCIES` declared `LOG_PATH` instead of `LOG_FILE` (`Block` rises from `0.20` to `0.40`). On `test` (`n = 18`), **after error analysis** metrics are `Acc = 0.67 [0.44, 0.89], DecAcc = 0.69, Unk = 27.8%, F1 = 0.67, Unsafe = 0.25, Block = 0.40` (`dev` remains `Acc = 0.75, F1 = 0.80`), kept separate from the frozen main result (`Acc = 0.72, F1 = 0.76`).
* **Retrieval Evaluation Caveat:** The 18 queries in `eval/retrieval_test_queries.json` (`results/retrieval_test.csv`) were written after constructing the knowledge base, and timeout queries accept any of three incidents sharing identical symptom text (`INC-001`?`INC-003`) as a hit. Accordingly, `Vector` and `Hybrid` scoring `1.00` shows little and retrieval is not claimed as a primary contribution.
* **Auxiliary Metrics Caveat (`results/auxiliary_metrics.json`):** On `test` (`n = 18`), offline pipeline latency is `701.38 ms` mean (`685.92 ms` median, `1487.05 ms` p95). Overall root-cause accuracy is `0.56` (`10/18`), and while high-confidence causes (`>= 0.65`) are accurate more often (`0.91` on `n = 11`) than low-confidence causes (`0.00` on `n = 7`), both subgroups are small?so this calibration pattern is **indicative, not proven**.
