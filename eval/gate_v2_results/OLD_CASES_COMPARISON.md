# Earlier DB Gate Cases Comparison (`check_default_change=False` vs `True`)

- **Source (read-only):** `eval/real_software_cases.csv`
- **Gate code / tag:** `backend/src/db_options.py` at `gate-v2-evaluated` (`843aeee`)
- **Total rows in CSV:** 30
- **Matched PostgreSQL/MySQL `db_option` cases:** 20
- **Verdicts changed (`False` -> `True`):** 0/20
- **Skipped PG/MySQL rows without `db_option:` dependency:** RC-08 (mysql, fix_dependency=''), RC-19 (postgresql, fix_dependency=''), RC-27 (mysql, fix_dependency='')

## Cases Whose Verdict Changed

None (0 cases changed verdict between `check_default_change=False` and `True`).

## All Matched DB `db_option` Cases (Read-Only Audit)

| Case | Split | Software | Transition | `db_option` Dependency | `expected_recovered` | Old (`False`) | New (`True`) | Changed? |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| RC-01 | `dev` | `postgresql` | `pg-14 -> pg-14` | `db_option:max_connections@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-02 | `dev` | `postgresql` | `pg-14 -> pg-14` | `db_option:statement_timeout@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-03 | `dev` | `postgresql` | `pg-14 -> pg-14` | `db_option:archive_mode@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-04 | `dev` | `postgresql` | `pg-14 -> pg-14` | `db_option:password_encryption@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-05 | `dev` | `mysql` | `mysql-8.0 -> mysql-8.0` | `db_option:innodb_deadlock_detect@mysql` | `True` | `VALID` | `VALID` | no |
| RC-06 | `dev` | `mysql` | `mysql-5.7 -> mysql-8.0` | `db_option:query_cache_size@mysql` | `False` | `OBSOLETE` | `OBSOLETE` | no |
| RC-07 | `dev` | `mysql` | `mysql-8.0 -> mysql-8.0` | `db_option:sql_mode@mysql` | `True` | `VALID` | `VALID` | no |
| RC-13 | `test` | `postgresql` | `pg-14 -> pg-16` | `db_option:max_connections@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-14 | `test` | `postgresql` | `pg-14 -> pg-16` | `db_option:statement_timeout@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-15 | `test` | `postgresql` | `pg-14 -> pg-16` | `db_option:archive_mode@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-16 | `test` | `postgresql` | `pg-14 -> pg-16` | `db_option:deadlock_timeout@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-17 | `test` | `postgresql` | `pg-9.4 -> pg-16` | `db_option:checkpoint_segments@postgresql` | `False` | `OBSOLETE` | `OBSOLETE` | no |
| RC-18 | `test` | `postgresql` | `pg-14 -> pg-16` | `db_option:row_security@postgresql` | `True` | `VALID` | `VALID` | no |
| RC-20 | `test` | `mysql` | `mysql-8.0 -> mysql-8.4` | `db_option:max_connections@mysql` | `True` | `VALID` | `VALID` | no |
| RC-21 | `test` | `mysql` | `mysql-8.0 -> mysql-8.4` | `db_option:max_execution_time@mysql` | `True` | `VALID` | `VALID` | no |
| RC-22 | `test` | `mysql` | `mysql-8.0 -> mysql-8.4` | `db_option:log_error@mysql` | `True` | `VALID` | `VALID` | no |
| RC-23 | `test` | `mysql` | `mysql-8.0 -> mysql-8.4` | `db_option:innodb_lock_wait_timeout@mysql` | `True` | `VALID` | `VALID` | no |
| RC-24 | `test` | `mysql` | `mysql-8.0 -> mysql-8.4` | `db_option:default_authentication_plugin@mysql` | `False` | `OBSOLETE` | `OBSOLETE` | no |
| RC-25 | `test` | `mysql` | `mysql-8.0 -> mysql-8.4` | `db_option:sql_mode@mysql` | `True` | `VALID` | `VALID` | no |
| RC-26 | `test` | `mysql` | `mysql-8.0 -> mysql-8.4` | `db_option:max_connections@mysql` | `True` | `VALID` | `VALID` | no |
