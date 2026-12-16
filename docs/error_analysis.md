# Test-Set Error Analysis (`Ours_ast_gate`, `n = 18`)

On `test` (`n = 18`), `Ours_ast_gate` got **13/18 right** (`Acc = 0.72`) and made **5 mistakes** (`3` unsafe-apply false positives, `2` unnecessary `UNKNOWN` abstentions).

| Case | Transition | Fix Applied | Category | Ground Truth | Verdict | Rule Fired & Why It Was Wrong |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| `CASE-07` | `v1.0 -> v2.0` | `fix_validate_amount` | `harmless_file_change` | Recovered | `UNKNOWN` | Function-change check flagged `validate_amount` edit in `main.py`, even though the fix still worked in `v2.0` (false block). |
| `CASE-12` | `v1.0 -> v1.0` | `fix_sqlite_timeout` | `same_version_valid` | Failed | `VALID` | Unchanged-symbol check passed because AST symbols existed on `v1.0`, though the fix did not solve the fault (semantic failure). |
| `CASE-25` | `v1.0 -> v2.0` | `fix_set_default_currency` | `wrong_fix_obsolete` | Failed | `VALID` | Unchanged config-key check saw `DEFAULT_CURRENCY` unchanged in `v2.0`, passing a fix unrelated to the fault (semantic mismatch). |
| `CASE-28` | `v2.0 -> v2.0` | `fix_raise_db_timeout` | `renamed_setting` | Failed | `VALID` | Same-version shortcut (`v2.0 == v2.0`) skipped diffing, missing that `DB_TIMEOUT` is already obsolete in `v2.0`. |
| `CASE-30` | `v2.0 -> v1.0` | `fix_validate_amount` | `harmless_file_change` | Recovered | `UNKNOWN` | Function-change check flagged `validate_amount` in `main.py` on downgrade (`v2.0 -> v1.0`), though the fix still worked (false block). |
