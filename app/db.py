"""SQLite connection, transaction helper and migration runner.

Run migrations with:  python -m app.db migrate
"""

import argparse
import re
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

from .timeutil import register_sql_functions

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
_MIGRATION_RE = re.compile(r"^(\d{3})_([a-z0-9_]+)\.sql$")


class MigrationError(RuntimeError):
    pass


def connect(path, tz, busy_timeout_ms=5000):
    """Open a connection with foreign keys on, WAL (file DBs) and a busy timeout.

    The connection is in autocommit mode; use transaction() for writes.
    """
    path = str(path)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=busy_timeout_ms / 1000)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    register_sql_functions(conn, tz)
    return conn


@contextmanager
def transaction(conn):
    """Short write transaction. BEGIN IMMEDIATE takes the write lock up front,
    so contention surfaces at the start (honouring the busy timeout) rather than
    as a deadlock mid-transaction. Not reentrant."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


# --- Flask integration -------------------------------------------------------

def get_db():
    if "db" not in g:
        cfg = current_app.config
        g.db = connect(cfg["DATABASE"], cfg["TZ"], cfg["BUSY_TIMEOUT_MS"])
    return g.db


def close_db(exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


# --- Migrations --------------------------------------------------------------

def discover_migrations(directory=MIGRATIONS_DIR):
    """Return [(version, name, path)] sorted by version."""
    found = []
    for path in Path(directory).glob("*.sql"):
        match = _MIGRATION_RE.match(path.name)
        if not match:
            raise MigrationError(f"migration file name must look like 001_name.sql: {path.name}")
        found.append((int(match.group(1)), match.group(2), path))
    found.sort()
    versions = [v for v, _, _ in found]
    if len(versions) != len(set(versions)):
        raise MigrationError("duplicate migration version numbers")
    return found


def schema_version(conn):
    """Highest applied migration version, or None if the DB is not migrated."""
    try:
        row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0]


def migrate(conn, directory=MIGRATIONS_DIR):
    """Apply pending migrations in order, each atomically. Returns applied versions."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY,"
        " name TEXT NOT NULL,"
        " applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')))"
    )
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    newly_applied = []
    for version, name, path in discover_migrations(directory):
        if version in applied:
            continue
        # version is an int and name matched [a-z0-9_]+, so inlining them is safe.
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{path.read_text(encoding='utf-8')}\n;\n"
            f"INSERT INTO schema_migrations (version, name) VALUES ({version}, '{name}');\n"
            "COMMIT;"
        )
        try:
            conn.executescript(script)
        except Exception as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"migration {path.name} failed: {exc}") from exc
        newly_applied.append(version)
    return newly_applied


def main(argv=None):
    from .config import ConfigError, load_config, resolve_timezone

    parser = argparse.ArgumentParser(prog="python -m app.db")
    parser.add_argument("command", choices=["migrate"])
    parser.parse_args(argv)
    try:
        cfg = load_config()
        conn = connect(cfg["DATABASE"], resolve_timezone(cfg["TIMEZONE"]))
        applied = migrate(conn)
        version = schema_version(conn)
    except (ConfigError, MigrationError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"{cfg['DATABASE']}: applied {len(applied)} migration(s); schema version {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
