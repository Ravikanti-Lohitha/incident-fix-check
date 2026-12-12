# Engineering Log — incident-fix-check

## 2026-12-09
- **Completed Steps 1–5:** Demo app (`v1.0` and `v2.0` Git tags), Drain3 log parser, version detector, anomaly detector, and Hybrid Retriever (BM25 + NumPy cosine + RRF).
- **Completed Step 8:** Designed 30 evaluation cases (`eval/case_design.csv`), added `v2.0` incidents (`INC-009..INC-011`) to `kb/seed_incidents.json`, ran all 30 cases × 3 trials (`eval/ground_truth.csv`: 19 True, 11 False, 0 unstable), and sealed the 40/60 stratified split (`eval/split.json`) before writing gate code.
- **Completed Step 6:** Built AST-based symbol diff (`backend/src/change_diff.py`) and deterministic version-consistency gate (`backend/src/gate.py`) outputting `VALID`, `NEEDS_REVIEW`, or `OBSOLETE`.
- **Completed Step 7:** Wired end-to-end pipeline (`backend/src/pipeline.py`) and FastAPI `POST /analyze` endpoint (`backend/api/main.py`).
- **Completed Step 9:** Benchmarked `Ours_ast_gate` against `B1_version_filter`, `B2_no_gate`, and `B3_file_diff` (`results/eval_summary.csv`).

## 2026-12-12
- **Completed Step 10:** Finalized `README.md` with full setup, API usage, and sealed test benchmark results. All 27 `pytest` tests passing.