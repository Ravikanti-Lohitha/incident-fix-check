# incident-fix-check

**Change-Aware Historical Incident Retrieval for Version-Consistent Root Cause Analysis of Software Systems**

`incident-fix-check` retrieves historical incident fixes from application logs and automatically verifies whether each candidate fix is still compatible with the target software version using **AST-based symbol-level diffing** (`config_key` and `function` level) instead of brittle file-level diffs or strict version filters.

---

## Architecture

1. **Log Parsing & Version Detection (`backend/src/parser.py`)** — Masks sensitive tokens, extracts Drain3 templates, and detects the running app version (`v1.0` / `v2.0`).
2. **Hybrid Retriever (`backend/src/retriever.py`)** — Combines BM25 lexical search and cosine vector similarity via Reciprocal Rank Fusion (RRF) over `kb/seed_incidents.json`.
3. **AST Symbol-Level Diff (`backend/src/change_diff.py`)** — Compares Git tags (`v1.0` vs `v2.0`) using `git show` + Python `ast` to detect added, removed, and modified config keys and functions.
4. **Version-Consistency Gate (`backend/src/gate.py`)** — Classifies each retrieved fix as `VALID`, `NEEDS_REVIEW`, or `OBSOLETE` with an explicit reason.
5. **FastAPI Pipeline & Frontend (`backend/api/main.py`, `backend/src/pipeline.py`, `frontend/index.html`)** — Exposes `GET /`, `GET /health`, and `POST /analyze`.

---

## Quick Start

```powershell
# 1. Activate virtual environment
.\.venv\Scripts\Activate.ps1

# 2. Run all 27 automated tests
.\.venv\Scripts\python.exe -m pytest -v

# 3. Reproduce the full evaluation benchmark
.\.venv\Scripts\python.exe -m eval.run_eval

# 4. Start the FastAPI server + Web UI ([http://127.0.0.1:8000/](http://127.0.0.1:8000/))
.\.venv\Scripts\uvicorn.exe backend.api.main:app --reload
```

### Example `POST /analyze` Request
```json
{
  "raw_logs": "ERROR [app=v2.0] Payment failed user_id=u9: Database connection timed out after 0.2s (in_use=5 of pool_size=5)",
  "top_k": 3,
  "mode": "hybrid"
}
```

---

## Evaluation Results

Evaluated on 30 ground-truth cases (3 trials per case, 0 unstable) with a pre-committed 40/60 stratified split (`eval/split.json`: 12 dev, 18 sealed test).

| Split | System | Accuracy | Precision | Recall | F1 | Unsafe-Apply (FPR) | False-Block (FNR) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Dev (n=12)** | `B1_version_filter` | 0.7500 | 1.0000 | 0.6250 | 0.7692 | 0.0000 | 0.3750 |
| **Dev (n=12)** | `B2_no_gate` | 0.6667 | 0.6667 | 1.0000 | 0.8000 | 1.0000 | 0.0000 |
| **Dev (n=12)** | `B3_file_diff` | 0.7500 | 1.0000 | 0.6250 | 0.7692 | 0.0000 | 0.3750 |
| **Dev (n=12)** | **`Ours_ast_gate`** | **0.8333** | **1.0000** | **0.7500** | **0.8571** | **0.0000** | **0.2500** |
| **Test (n=18)** | `B1_version_filter` | 0.6111 | 0.7500 | 0.5455 | 0.6316 | 0.2857 | 0.4545 |
| **Test (n=18)** | `B2_no_gate` | 0.6111 | 0.6111 | 1.0000 | 0.7586 | 1.0000 | 0.0000 |
| **Test (n=18)** | `B3_file_diff` | 0.6111 | 0.7500 | 0.5455 | 0.6316 | 0.2857 | 0.4545 |
| **Test (n=18)** | **`Ours_ast_gate`** | **0.6667** | **0.7273** | **0.7273** | **0.7273** | **0.4286** | **0.2727** |

---

## Repository Structure

```text
backend/
  api/main.py             # FastAPI app (GET /, GET /health, POST /analyze)
  src/parser.py           # Log masking, Drain3 templates, version detection
  src/detector.py         # Anomaly detection
  src/retriever.py        # Hybrid retriever (BM25 + vector + RRF)
  src/change_diff.py      # Git + AST symbol-level diff
  src/gate.py             # Deterministic version-consistency gate
  src/pipeline.py         # End-to-end orchestration
  tests/                  # Unit and integration tests
frontend/
  index.html              # Single-page Web UI for live incident analysis
demo_app/                 # Target FastAPI payment service (v1.0 & v2.0 tags)
eval/                     # Case design, 3x ground-truth runner, sealed split, benchmark
kb/seed_incidents.json    # Historical incident knowledge base (v1.0 & v2.0)
results/                  # Generated evaluation CSVs
docs/log.md               # Engineering log
```