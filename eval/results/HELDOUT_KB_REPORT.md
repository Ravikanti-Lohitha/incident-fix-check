# Held-Out KB Evaluation (Leakage Check)

Each `heldout_kb` case excludes only that case's `matched_incident_id` from the retriever candidate pool before ranking (for `NONE` / `unknown` cases, nothing is excluded). No weights, thresholds, or rules were changed.

| Split | Mode | RC Acc | Exact-ID Hit@1 | Exact-ID Hit@3 | Same-Cause Hit@1 | Same-Cause Hit@3 | Abstain Rate | Gate Acc (CSV Fix) | Pipe Top-1 Verdict vs GT* | Drain3-Freq Acc | Keyword Acc |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `dev` (n=12) | `normal` | 83.3% (10/12) | 72.7% (8/11) | 81.8% (9/11) | 72.7% (8/11) | 81.8% (9/11) | 25.0% (3/12) | 90.9% (10/11) | 81.8% (9/11) | 66.7% (8/12) | 58.3% (7/12) |
| `dev` (n=12) | `heldout_kb` | 83.3% (10/12) | 0.0% (0/11) | 0.0% (0/11) | 9.1% (1/11) | 36.4% (4/11) | 25.0% (3/12) | 90.9% (10/11) | 54.5% (6/11) | 66.7% (8/12) | 58.3% (7/12) |
| `test` (n=18) | `normal` | 61.1% (11/18) | 46.7% (7/15) | 66.7% (10/15) | 53.3% (8/15) | 60.0% (9/15) | 16.7% (3/18) | 100.0% (15/15) | 93.3% (14/15) | 61.1% (11/18) | 50.0% (9/18) |
| `test` (n=18) | `heldout_kb` | 61.1% (11/18) | 0.0% (0/15) | 0.0% (0/15) | 20.0% (3/15) | 33.3% (5/15) | 16.7% (3/18) | 100.0% (15/15) | 86.7% (13/15) | 61.1% (11/18) | 50.0% (9/18) |

*`Pipe Top-1 Verdict vs GT` checks `(recommendations[0]['gate_verdict'] == 'VALID') == recovered` against the original scenario's Docker ground truth. In `heldout_kb`, `recommendations[0]` is a different incident whose own fix was not run in Docker, so that column is not a direct test of the alternate fix.

## Plain Summary

1. Removing each case's matched KB incident changed root-cause accuracy by +0.0 pp on dev (10/12 to 10/12) and +0.0 pp on test (11/18 to 11/18), while changing the abstain rate by +0.0 pp on dev (3/12 to 3/12) and +0.0 pp on test (3/18 to 3/18).
2. Exact matched-incident retrieval hit fell to 0.0% in heldout_kb on both splits (from 72.7% (8/11) Top-1 / 81.8% (9/11) Top-3 on dev and 46.7% (7/15) Top-1 / 66.7% (10/15) Top-3 on test), which is forced by construction because the target incident ID is excluded before ranking.
3. Same-cause-class retrieval shifted by -63.6 pp Top-1 and -45.5 pp Top-3 on dev (8/11 to 1/11 Top-1; 9/11 to 4/11 Top-3), and by -33.3 pp Top-1 and -26.7 pp Top-3 on test (8/15 to 3/15 Top-1; 9/15 to 5/15 Top-3), showing how hard retrieval becomes once the exact scenario entry is gone.
4. Direct CSV-fix gate accuracy stayed unchanged at 90.9% (10/11) on dev and 100.0% (15/15) on test because it evaluates the case's declared option directly, whereas comparing the pipeline's top-1 recommended fix verdict to the original Docker ground truth shifted by -27.3 pp on dev (9/11 to 6/11) and -6.7 pp on test (14/15 to 13/15); note that in heldout_kb the top-1 recommendation is a different incident whose own fix was not Docker-tested.
5. The Drain3-freq baseline (66.7% (8/12) dev, 61.1% (11/18) test) and keyword baseline (58.3% (7/12) dev, 50.0% (9/18) test) did not change because neither uses the KB, which means any drop between normal and heldout_kb measures how much the pipeline leaned on having a same-scenario incident stored in the KB (note: BM25/TF-IDF IDF stays fit on the full KB).
