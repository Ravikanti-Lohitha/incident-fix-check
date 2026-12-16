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
