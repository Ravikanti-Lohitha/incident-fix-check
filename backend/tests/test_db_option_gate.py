from backend.src.db_options import (
    diff_db_options,
    gate_db_option_fix,
    list_available_db_versions,
)


def test_real_db_option_catalogs_are_loaded():
    pg_vers = list_available_db_versions("postgresql")
    my_vers = list_available_db_versions("mysql")
    assert {"pg-9.4", "pg-14", "pg-16"}.issubset(set(pg_vers))
    assert {"mysql-5.7", "mysql-8.0", "mysql-8.4"}.issubset(set(my_vers))


def test_postgres_removed_checkpoint_segments_flagged_obsolete_with_evidence():
    diff = diff_db_options("postgresql", "pg-9.4", "pg-16")
    assert diff["status"] == "OK"
    assert "checkpoint_segments" in diff["removed"]

    res = gate_db_option_fix(
        software="postgresql",
        from_version="pg-9.4",
        to_version="pg-16",
        dependencies=["db_option:checkpoint_segments@postgresql"],
    )
    assert res.verdict == "OBSOLETE"
    assert res.removed_dependencies == ["checkpoint_segments"]
    assert res.evidence[0]["status"] == "REMOVED"
    assert res.evidence[0]["from_catalog"] == "postgresql_pg-9.4.txt"
    assert res.evidence[0]["to_catalog"] == "postgresql_pg-16.txt"


def test_mysql_removed_query_cache_and_default_auth_plugin_flagged_obsolete():
    r1 = gate_db_option_fix(
        software="mysql",
        from_version="mysql-5.7",
        to_version="mysql-8.0",
        dependencies=["db_option:query_cache_size@mysql"],
    )
    assert r1.verdict == "OBSOLETE"
    assert r1.removed_dependencies == ["query_cache_size"]

    r2 = gate_db_option_fix(
        software="mysql",
        from_version="mysql-8.0",
        to_version="mysql-8.4",
        dependencies=["db_option:default_authentication_plugin@mysql"],
    )
    assert r2.verdict == "OBSOLETE"
    assert r2.removed_dependencies == ["default_authentication_plugin"]


def test_preserved_db_options_return_valid_and_unsupported_returns_cannot_compare():
    ok = gate_db_option_fix(
        software="postgresql",
        from_version="pg-14",
        to_version="pg-16",
        dependencies=["db_option:max_connections@postgresql", "db_option:statement_timeout@postgresql"],
    )
    assert ok.verdict == "VALID"
    assert ok.preserved_dependencies == ["max_connections", "statement_timeout"]

    unsup = gate_db_option_fix(
        software="redis",
        from_version="6.0",
        to_version="7.2",
        dependencies=["db_option:maxmemory@redis"],
    )
    assert unsup.verdict == "CANNOT_COMPARE"
