# Evaluation Report: Root-Cause-First & Version-Consistent Incident Remediation (`incident-fix-check`)

## 1. Benchmark Design & Experimental Protocol
- **Pre-Registered Sealed Split (`eval/root_cause_split.json`):** 30 real-software log cases stratified into `dev` (`n=12`, `RC-01`?`RC-12`) and held-out `test` (`n=18`, `RC-13`?`RC-30`), committed prior to ranker implementation. `dev` was used to filter PostgreSQL `initdb` bootstrap lines; `test` was evaluated once without post-hoc tuning.
- **Real-Software Logs & Catalogs:** 23 PostgreSQL and MySQL fault scenarios captured in disposable Docker containers (`postgres:14-alpine`, `postgres:16-alpine`, `mysql:8.0`, `mysql:8.4`) with 3-trial majority-vote ground truth (`eval/real_software_ground_truth.csv`), paired with official CLI configuration exports (`postgres --describe-config` and `mysqld --verbose --help`) and 7 `demo_app` scenarios.
- **Knowledge Base:** 28 historical incidents covering `demo_app`, PostgreSQL, and MySQL across 7 fault classes plus an `unknown` abstention class.

## 2. Root-Cause Diagnosis Results (Primary Result: Sealed `test`, n=18)
- **Key Finding:** On the sealed `test` split (`n=18`), `Ours_rc_evidence` achieves **61.1% (11/18)** Top-1 accuracy (95% bootstrap CI: `[38.9%, 83.3%]`), **MRR = 0.713**, and **83.3% (15/18)** Top-3 accuracy?showing **no statistically significant difference from the Drain3 frequency baseline** (`61.1%` on `test`, McNemar $p = 1.00$; `70.0%` vs. `63.3%` on `all`, $p = 0.50$). It significantly outperforms retrieval-only (`27.8%` on `test`, $p = 0.031$; `36.7%` on `all`, $p = 0.0020$) and the no-Drain3-lift ablation (`p = 0.0042` on `all`).

| Method | Sealed Test Top-1 (n=18) | Dev Top-1 (n=12) | All Top-1 (n=30) | All Top-3 (n=30) | All Macro-F1 | Exact McNemar p vs. Ours (Test / All) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B_rc_keyword` | 50.0% (9/18) | 58.3% (7/12) | 53.3% (16/30) | 53.3% | 0.553 | 0.6250 / 0.1250 |
| `B_rc_drain3_freq` | 61.1% (11/18) | 66.7% (8/12) | 63.3% (19/30) | 63.3% | 0.652 | 1.0000 / 0.5000 |
| `B_rc_retrieval_only` | 27.8% (5/18) | 50.0% (6/12) | 36.7% (11/30) | 36.7% | 0.350 | 0.0312 / 0.0020 |
| `Ours_rc_evidence` | 61.1% (11/18) | 83.3% (10/12) | 70.0% (21/30) | 86.7% | 0.722 | ? |

### Per-Software Root-Cause Top-1 Accuracy & Extended Diagnostics
- **`demo_app`:** 100.0% on `test` (3/3) and 100.0% on `all` (7/7).
- **`postgresql`:** 85.7% on `test` (6/7) and 81.8% on `all` (9/11).
- **`mysql` (Known Weakness):** **25.0% on `test` (2/8)** and **41.7% on `all` (5/12)** due to ~490 lines of container entrypoint bootstrap logs preceding injected SQL errors.
- **Abstention & Calibration (`test` n=18):** Abstention rate = 16.7% (3/18); selective accuracy when answering = **66.7%** (10/15); high-confidence (`>=0.70`, n=8) accuracy = 100.0%; median latency = 4.39 ms.
- **Leave-Scenario-Out Leakage Control (`test` n=18):** Masking matching-scenario KB entries yields **61.1%** Top-1 accuracy on `test` (**70.0%** on `all`), confirming that Drain3 surge + fault signatures drive classification rather than KB memorization.

## 3. Multi-Software Version-Consistency Gate Results
- **Interpretation Note:** On PostgreSQL and MySQL (`20/20` actionable cases), the gate checks the same CLI configuration catalog that governs whether the database server accepts or rejects the parameter. Thus, `100.0%` database accuracy validates that automated CLI catalog extraction and cross-version diffing work reliably rather than demonstrating a difficult prediction task. Meanwhile, `B0_no_gate` achieves `80.0%` (`test`) / `80.8%` (`all`) primarily due to valid-fix class prevalence (`12/15` on `test`), while `B_same_version_only` blocks valid cross-version upgrades (`91.7%` false-block rate on `test`, McNemar $p = 0.00098$).

| Method | Test Acc (n=15) | Test Unsafe-Apply | Test False-Block | All Acc (n=26) | All Unsafe-Apply | All False-Block | Exact McNemar p (Test / All) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `B0_no_gate` | 80.0% (12/15) | 100.0% (3/3) | 0.0% (0/12) | 80.8% (21/26) | 100.0% (5/5) | 0.0% (0/21) | 0.25000 / 0.12500 |
| `B_same_version_only` | 26.7% (4/15) | 0.0% (0/3) | 91.7% (11/12) | 53.8% (14/26) | 20.0% (1/5) | 52.4% (11/21) | 0.00098 / 0.00098 |
| `Ours_unified_gate` | 100.0% (15/15) | 0.0% (0/3) | 0.0% (0/12) | 96.2% (25/26) | 20.0% (1/5) | 0.0% (0/21) | ? |

## 4. Component Ablation Study (n=30)

| Variant | Top-1 Accuracy | Macro-F1 | Unknown Recall | False Abstention Rate | Exact McNemar p vs. Full |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `Ours_full` | 70.0% (21/30) | 0.722 | 50.0% | 15.4% | ? |
| `Abl_no_drain3_lift` | 30.0% (9/30) | 0.309 | 100.0% | 80.8% | 0.0042 |
| `Abl_no_kb_retrieval` | 66.7% (20/30) | 0.686 | 100.0% | 38.5% | 1.0000 |
| `Abl_no_abstention` | 63.3% (19/30) | 0.624 | 0.0% | 3.9% | 0.5000 |

## 5. Threats to Validity & Limitations
1. **KB-to-Test Scenario Overlap:** Each benchmark case in `eval/real_software_cases.csv` references a `matched_incident_id` authored in Phase 3 from the same fault scenario prior to Docker log capture (e.g., `checkpoint_segments`, removed in **PostgreSQL 9.5**, tested across a `pg-9.4 -> pg-16` upgrade). Consequently, retrieval and Top-3 recall numbers reflect an oracle-coverage KB rather than unseen failure generalization; the leave-scenario-out check in Section 2 isolates performance without matching KB scenarios.
2. **MySQL Docker Entrypoint Noise:** Official MySQL containers emit ~490 lines of initialization and socket/auth messages before injected SQL errors appear, degrading MySQL Top-1 accuracy to `25.0%` on `test` (`41.7%` overall). Because `test` was sealed after `dev` tuning, no post-hoc MySQL entrypoint rules were added to the evaluated model.
3. **Catalog Circularity & Sample Size:** Database option gating checks CLI parameter presence against the same software release that rejects missing options (`20/20`), and the 30-case benchmark (`18` `test`) limits statistical power for detecting modest accuracy differences between `Ours_rc_evidence` and `B_rc_drain3_freq`.
4. **Static Gate Boundary (`RC-11`):** Static symbol/option verification checks existence rather than runtime concurrency semantics (`1/5` unsafe-apply on `RC-11`, where `DB_TIMEOUT` still exists in `demo_app` `v1.0` but does not resolve SQLite write-lock contention).
