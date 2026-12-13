# Does the Old Fix Still Apply?
**Change-Evidence Gating of Historical Incident Resolutions across Software Releases**

A pilot-study research tool that reads application error logs, retrieves similar historical incidents across software releases, and uses AST symbol-level Git diffing to judge whether an old fix is still compatible (`VALID`, `OBSOLETE`, or `UNKNOWN` / `NEEDS_REVIEW`) before a human applies it.

> **Novelty & Scope:** In the papers we examined, we did not find a system that uses release-level code changes to gate whether a past incident's fix still applies on a newer version. All verdicts are produced by deterministic rules over Git diffs—never by an LLM—and fixes are never executed automatically.

---

## Architecture & Pipeline
1. **Collect & Parse (`backend/src/parser.py`, `detector.py`):** Masks sensitive tokens, extracts Drain3 log templates, and detects `[app=vX.Y]` version tags. If no version tag or multiple conflicting tags are found, the pipeline returns `needs_user_choice` instead of guessing.
2. **Evidence & Root-Cause Estimates (`backend/src/evidence.py`):** Computes log metrics (errors, warnings, successes, timeouts, pool saturation) and ranks candidate root causes with rule-based confidence estimates and evidence for/against.
3. **Cross-Version Retrieval (`backend/src/retriever.py`):** Searches all stored incident versions using Hybrid BM25 + Vector search merged via Reciprocal Rank Fusion (RRF).
4. **AST Symbol-Level Diff (`backend/src/change_diff.py`):** Compares `config_key` assignments and `function` definitions between Git tags (`v1.0` ↔ `v2.0`) or uploaded `.zip` archives. Missing Git tags return an explicit error rather than an empty diff.
5. **Version-Consistency Gate (`backend/src/gate.py`):** Applies deterministic rules over declared fix dependencies to output `VALID`, `OBSOLETE`, or `NEEDS_REVIEW` (`UNKNOWN`), with exact diff evidence.
6. **Explanation & Resolution Steps (`backend/src/generator.py`, `frontend/index.html`):** Generates a readable explanation and 3-step troubleshooting checklist grounded strictly in the evidence and gate verdict (optionally using Gemini when `GEMINI_API_KEY` is set, with a deterministic offline fallback; never altering the gate verdict). Served via FastAPI (`backend/api/main.py`) with a single-file web UI.

---

## Quick Start

```powershell
# 1. Activate virtual environment
.\.venv\Scripts\Activate.ps1

# 2. Run all unit & evaluation tests (32 tests)
.\.venv\Scripts\python.exe -m pytest -v

# 3. Start the web app (UI + FastAPI backend)
.\.venv\Scripts\uvicorn.exe backend.api.main:app --reload
# Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/)