# Evaluation Report: Root-Cause-First & Version-Consistent Incident Remediation (`incident-fix-check`)

## 1. Benchmark Design & Experimental Protocol
- **Knowledge Base:** 28 historical incidents spanning `demo_app` (Python/FastAPI), `postgresql` (`pg-9.4`, `pg-14`, `pg-16`), and `mysql` (`mysql-5.7`, `mysql-8.0`, `mysql-8.4`) across 7 fault classes plus `unknown` abstention.
- **Pre-Registered Split (`eval/root_cause_split.json`):** 30 real-software log cases stratified into `dev` (`n=12`, `RC-01`?`RC-12`) and held-out `test` (`n=18`, `RC-13`?`RC-30`).
- **Real-Software Log & Ground-Truth Capture:** 23 PostgreSQL and MySQL fault scenarios executed in Docker containers with 3-trial majority-vote fix verification (`eval/real_software_ground_truth.csv`) and official CLI option catalogs.

## 2. Root-Cause Diagnosis Results

| Method | Dev Top-1 (n=12) | Test Top-1 (n=18) | All Top-1 (n=30) | All Top-3 (n=30) | All Macro-F1 | Unknown Recall | Exact McNemar p vs. Ours (All) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `B_rc_keyword` | 58.3% (7/12) | 50.0% (9/18) | 53.3% (16/30) | 53.3% | 0.553 | 25.0% | 0.1250 |
| `B_rc_drain3_freq` | 66.7% (8/12) | 61.1% (11/18) | 63.3% (19/30) | 63.3% | 0.652 | 25.0% | 0.5000 |
| `B_rc_retrieval_only` | 50.0% (6/12) | 27.8% (5/18) | 36.7% (11/30) | 36.7% | 0.350 | 0.0% | 0.0020 |
| `Ours_rc_evidence` | 83.3% (10/12) | 61.1% (11/18) | 70.0% (21/30) | 86.7% | 0.722 | 50.0% | ? |

### Per-Software Root-Cause Top-1 Accuracy (n=30)
- **`demo_app` (n=7):** 100.0%
- **`postgresql` (n=11):** 81.8%
- **`mysql` (n=12):** 41.7%

## 3. Multi-Software Version-Consistency Gate Results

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

## 5. Error Analysis & Scope Boundaries
1. **MySQL Entrypoint Bootstrap Verbosity (`RC-21`, `RC-23`, `RC-25`, `RC-27`):** Official MySQL container logs emit ~490 startup/socket lines before injected SQL errors, biasing Top-1 predictions toward `permission_or_auth` while keeping the true cause in Top-3 on 83.3% of `test` cases. Keeping `test` strictly sealed prevented post-hoc overfitting.
2. **Static Gate Boundary on Runtime Contention (`RC-11`):** In `RC-11` (`demo_app` `v1.0 -> v1.0`), `DB_TIMEOUT` still exists in `v1.0` so static symbol gating marks it `VALID`, even though tuning a timeout does not cure SQLite write-lock contention (`1/5` unsafe-apply across `n=26`).
3. **Supported Software Scope:** AST symbol gating covers Python (`demo_app` and uploaded `.zip` repositories); CLI `db_option` catalog gating covers PostgreSQL and MySQL; unsupported software explicitly returns `CANNOT_COMPARE`.
