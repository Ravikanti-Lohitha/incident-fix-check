# Test-Set Error Analysis (`Ours_ast_gate`, `n = 18`)

On the sealed test set (`n = 18`), `Ours_ast_gate` got **13/18 cases right** (`Acc = 0.72`) and made **5 mistakes** (`3` unsafe-apply false positives and `2` unnecessary `UNKNOWN` abstentions).

| Case ID | Transition | Fix Applied | Category | Ground Truth | Gate Verdict | Rule That Fired & Why It Was Wrong |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| **`CASE-07`** | `v1.0 -> v2.0` | `fix_validate_amount` | `harmless_file_change` | Recovered (`True`) | `UNKNOWN` | **Rule:** Function-level change check. `validate_amount` in `demo_app/app/main.py` was flagged as modified/unverified across versions even though the validation fix still worked in `v2.0` (false block). |
| **`CASE-12`** | `v1.0 -> v1.0` | `fix_sqlite_timeout` | `same_version_valid` | Did not recover (`False`) | `VALID` | **Rule:** Same-version / unchanged dependency check. All declared AST symbols existed unchanged on `v1.0`, so the gate marked it `VALID`, but the fix itself did not resolve the injected fault (semantic failure). |
| **`CASE-25`** | `v1.0 -> v2.0` | `fix_set_default_currency` | `wrong_fix_obsolete` | Did not recover (`False`) | `VALID` | **Rule:** Unchanged config-key check. `DEFAULT_CURRENCY` exists unchanged in `v2.0`, so the gate passed it as `VALID`, even though changing currency does not fix the underlying incident (semantic mismatch). |
| **`CASE-28`** | `v2.0 -> v2.0` | `fix_raise_db_timeout` | `renamed_setting` | Did not recover (`False`) | `VALID` | **Rule:** Same-version shortcut (`v2.0 == v2.0`). Because source and target tags matched, the gate skipped diffing, even though `DB_TIMEOUT` is obsolete in `v2.0` (`DB_CONNECT_TIMEOUT` is used instead). |
| **`CASE-30`** | `v2.0 -> v1.0` | `fix_validate_amount` | `harmless_file_change` | Recovered (`True`) | `UNKNOWN` | **Rule:** Function-level change check. Reverse downgrade check (`v2.0 -> v1.0`) flagged `validate_amount` in `main.py` as changed/unverified despite the fix still succeeding on `v1.0` (false block). |

### Key Takeaway for Examiners
* **Why `VALID` can still fail (`CASE-12`, `CASE-25`, `CASE-28`):** AST gating verifies *structural compatibility* (whether symbols still exist), not *semantic correctness* (whether a retrieved fix actually solves the symptom) or same-version symbol validity.
* **Why `UNKNOWN` over-abstains (`CASE-07`, `CASE-30`):** Flagging any function edit in `main.py` as `UNKNOWN` protects safety on risky edits (`CASE-03`, `CASE-11`), at the cost of 2 conservative abstentions on harmless edits.
