# Gate & AST Diff Rule Change Log

| Date | Commit | Module | Change & Reason |
| :--- | :--- | :--- | :--- |
| 2026-12-09 | `5eb0242` | `backend/src/change_diff.py` | Initial AST symbol diffing for Python `config_key` assignments and `function` definitions across Git tags. |
| 2026-12-09 | `7fb873f` | `backend/src/gate.py` | Initial deterministic rules: `VALID` if dependencies unchanged; `OBSOLETE` if removed/renamed; `UNKNOWN` (`NEEDS REVIEW` in UI) if modified/unverified. **Gate logic unchanged since this commit.** |
| 2026-12-12 | `0f7e1ef` | `backend/src/change_diff.py` | Added `compute_zip_diff` for `.zip` archive uploads in Web UI (`gate.py` unchanged). |
| 2026-12-13 | `974369c` | `backend/src/change_diff.py` | Returned explicit `VersionDiff.error` when a Git tag is missing (`gate.py` unchanged; `gate-frozen` tagged on 13 Dec 2026). |
| 2026-12-16 | post-freeze | `change_diff.py`, `gate.py` | Post-freeze hardening: failed diffs or empty dependencies return `UNKNOWN` (`NEEDS_REVIEW`), and `class:` / `route:` dependencies are checked via AST instead of file-level fallback. Not re-tuned on test set. |
| 2026-12-16 | after-error-analysis | `change_diff.py`, `gate.py` | Added opt-in `verify_target_symbols=True` (`find_missing_target_symbols`) so same-version checks (`v2.0 -> v2.0`, `CASE-28`) flag missing target symbols as `OBSOLETE`. Kept `verify_target_symbols=False` as default so frozen headline results remain unchanged; post-fix numbers reported separately in `results/eval_after_error_analysis.csv`. |
