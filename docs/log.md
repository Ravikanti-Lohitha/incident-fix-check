# Engineering Log — incident-fix-check

## 2026-12-09
- **Completed:** Step 5 (Hybrid Retriever: BM25 + NumPy cosine + RRF, `results/retrieval_dev.csv`, 3 new `v2.0` fault/fix pairs). All 11 `pytest` tests passing.
- **Started Step 8.1:** Designed 30 evaluation cases in `eval/case_design.csv` covering renamed settings, pool cap added, harmless file changes, same-version valid fixes, and reverse-version (`v2.0 -> v1.0`) obsolete fixes.
- **Pre-declared recovery rule:** Fix exits 0, `/health` returns 200, fault load test error rate < 5%, consistent across 3 runs.
- **Next:** Add `INC-009`, `INC-010`, and `INC-011` (`v2.0` incidents) to `kb/seed_incidents.json` (Step 8.2).