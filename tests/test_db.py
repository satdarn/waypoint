import sqlite3
import zoneinfo

import pytest

from app import db as dbmod

UTC = zoneinfo.ZoneInfo("UTC")


def test_connection_enables_foreign_keys_and_wal(tmp_path):
    conn = dbmod.connect(tmp_path / "a.db", UTC)
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_connect_creates_parent_directory(tmp_path):
    target = tmp_path / "nested" / "dir" / "a.db"
    dbmod.connect(target, UTC).close()
    assert target.exists()


def test_migrate_applies_initial_schema_and_is_idempotent(conn):
    # `conn` fixture's app already ran migrations once.
    assert dbmod.schema_version(conn) == 1
    assert dbmod.migrate(conn) == []
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"categories", "tasks", "schema_migrations"} <= tables
    row = conn.execute("SELECT version, name FROM schema_migrations").fetchone()
    assert (row["version"], row["name"]) == (1, "initial")


def test_schema_version_is_none_before_migration(tmp_path):
    conn = dbmod.connect(tmp_path / "fresh.db", UTC)
    assert dbmod.schema_version(conn) is None


def test_failed_migration_rolls_back_and_is_not_recorded(tmp_path):
    migrations = tmp_path / "m"
    migrations.mkdir()
    (migrations / "001_ok.sql").write_text("CREATE TABLE a (id INTEGER PRIMARY KEY);")
    (migrations / "002_bad.sql").write_text("CREATE TABLE b (id INTEGER PRIMARY KEY);\nTHIS IS NOT SQL;")
    conn = dbmod.connect(tmp_path / "x.db", UTC)
    with pytest.raises(dbmod.MigrationError, match="002_bad.sql"):
        dbmod.migrate(conn, migrations)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "a" in tables and "b" not in tables
    assert dbmod.schema_version(conn) == 1
    assert not conn.in_transaction


def test_migration_file_names_are_validated(tmp_path):
    (tmp_path / "bad name.sql").write_text("SELECT 1;")
    with pytest.raises(dbmod.MigrationError):
        dbmod.discover_migrations(tmp_path)


def test_duplicate_migration_versions_rejected(tmp_path):
    (tmp_path / "001_a.sql").write_text("SELECT 1;")
    (tmp_path / "001_b.sql").write_text("SELECT 1;")
    with pytest.raises(dbmod.MigrationError, match="duplicate"):
        dbmod.discover_migrations(tmp_path)


def test_transaction_commits_and_rolls_back(conn):
    with dbmod.transaction(conn):
        conn.execute("INSERT INTO categories (name, created_at) VALUES ('kept', 'x')")
    with pytest.raises(RuntimeError):
        with dbmod.transaction(conn):
            conn.execute("INSERT INTO categories (name, created_at) VALUES ('dropped', 'x')")
            raise RuntimeError("boom")
    names = [r["name"] for r in conn.execute("SELECT name FROM categories")]
    assert names == ["kept"]


def test_foreign_keys_are_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tasks (title, category_id, created_at, updated_at) VALUES ('t', 999, 'x', 'x')"
        )


@pytest.mark.parametrize("columns,values", [
    ("due_at, due_date", "'2026-10-24T00:00:00Z', '2026-10-24'"),   # both deadlines
    ("priority", "'critical'"),
    ("status", "'done'"),
    ("estimated_minutes", "0"),
    ("due_date", "'tomorrow'"),
    ("status", "'completed'"),                                        # completed without completed_at
    ("completed_at", "'2026-10-24T00:00:00Z'"),                       # completed_at on an open task
])
def test_schema_constraints_reject_bad_rows(conn, columns, values):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            f"INSERT INTO tasks (title, created_at, updated_at, {columns}) VALUES ('t', 'x', 'x', {values})"
        )


def test_category_name_unique_ignoring_case(conn):
    conn.execute("INSERT INTO categories (name, created_at) VALUES ('CSE 120', 'x')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO categories (name, created_at) VALUES ('cse 120', 'x')")


def test_main_migrates_database(tmp_path, monkeypatch, capsys):
    target = tmp_path / "cli.db"
    monkeypatch.setenv("WAYPOINT_DATABASE", str(target))
    assert dbmod.main(["migrate"]) == 0
    assert "schema version 1" in capsys.readouterr().out
    assert dbmod.main(["migrate"]) == 0
    assert "applied 0 migration(s)" in capsys.readouterr().out


def test_main_reports_bad_config(monkeypatch, capsys):
    monkeypatch.setenv("WAYPOINT_TIMEZONE", "Nowhere/Land")
    assert dbmod.main(["migrate"]) == 1
    assert "error:" in capsys.readouterr().err
