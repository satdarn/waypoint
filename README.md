# Waypoint

A small self-hosted personal task and schedule manager: a Flask JSON API backed
by SQLite, with a Bash CLI, a phone-friendly web UI and a background worker
planned on top of it.

## Status

| Milestone | State |
|---|---|
| 1. Config, SQLite layer, migrations, app factory, error handling, health | done, tested |
| 2. Categories API | done, tested |
| 3. Tasks API | not started |
| 4. Events, recurrence, agenda/week | not started |
| 5. Worker | not started |
| 6. Bash CLI | not started |
| 7. Web UI | not started |
| 8. systemd examples, final docs | not started |

Only what is listed as done is implemented and covered by tests.

## Setup

Requires Python 3.11+.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

python -m app.db migrate          # create/upgrade the database
python wsgi.py                    # development server on 127.0.0.1:8000 (development only)
```

Production uses Gunicorn, never Flask's development server:

```bash
gunicorn --bind 127.0.0.1:8000 wsgi:app
```

## Configuration

All configuration is read from environment variables. Empty values fall back to
the default. Invalid values stop startup with an error.

| Variable | Default | Meaning |
|---|---|---|
| `WAYPOINT_DATABASE` | `instance/waypoint.db` | SQLite file (parent directory is created if missing) |
| `WAYPOINT_TIMEZONE` | `America/Los_Angeles` | IANA zone for date-only deadlines, display and recurrence |
| `WAYPOINT_HOST` | `127.0.0.1` | Bind address for `python wsgi.py`. Loopback by default; never all interfaces by default |
| `WAYPOINT_PORT` | `8000` | Port for `python wsgi.py` |
| `WAYPOINT_LOG_LEVEL` | `INFO` | Python logging level |
| `WAYPOINT_URL` | (CLI only) | Reserved for the CLI milestone |

## Database and migrations

* Migrations are numbered SQL files in `migrations/` (`001_initial.sql`, ...).
* `python -m app.db migrate` applies pending migrations in order. Each one runs
  in its own transaction together with its `schema_migrations` bookkeeping row, so
  a failed migration leaves nothing half-applied. Run it before starting the app,
  and again after upgrading. It is safe to re-run.
* The app does not migrate on startup. `GET /api/v1/health` returns `503` with
  code `database_not_migrated` until you do.
* Every connection enables `PRAGMA foreign_keys`, uses WAL mode, and has a busy
  timeout. If the database is still locked after the timeout, the API answers
  `503` with code `database_busy` and a `Retry-After` header.
* Migration files must not contain `BEGIN`/`COMMIT`; the runner supplies them.

## Time handling

* Stored instants are UTC strings: `2026-10-25T00:00:00Z` (second precision).
* Timestamp input with an offset or `Z` is used as given. A timestamp with no
  offset is read in `WAYPOINT_TIMEZONE`. Ambiguous or nonexistent local times
  around a DST change resolve the way Python's `zoneinfo` does by default.
* Date-only deadlines are calendar dates in `WAYPOINT_TIMEZONE`, stored as
  `YYYY-MM-DD`. They are never converted to midnight UTC. For ordering and
  overdue checks, a date-only deadline falls due at the *end* of that local day.

## API conventions

* All endpoints are under `/api/v1`.
* Errors are JSON, always in this shape:

  ```json
  {"error": {"code": "validation_error", "message": "priority must be one of: low, normal, high, urgent"}}
  ```

  Codes in use: `validation_error`, `invalid_json`, `not_found`,
  `method_not_allowed`, `conflict`, `database_busy`, `database_not_migrated`,
  `internal_error`. Unexpected errors are logged server-side and never leak details.

### Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/health` | `{"status": "ok", "schema_version": N}`, or `503` if unmigrated |
| GET | `/api/v1/categories` | List, ordered by name (case-insensitive). Optional `type` filter. Returns `{"items": [...], "total": N}` |
| POST | `/api/v1/categories` | Create. `201` with the new category |
| GET | `/api/v1/categories/<id>` | Fetch one |
| PATCH | `/api/v1/categories/<id>` | Update any of `name`, `type`, `color`. Send `{}` for a no-op |
| DELETE | `/api/v1/categories/<id>` | Delete. Returns `{"deleted": true, "id": N}`; a repeat is `404` |

### Categories

Fields: `id`, `name`, `type` (`class`, `club`, `work`, `personal`, `other`; default
`other`), `color` (`null` or `#rrggbb`, stored lowercase), `created_at`.

* **Name policy:** names are trimmed and internal whitespace runs collapse to one
  space. They must then be unique ignoring ASCII case, so `cse 120` conflicts
  with `CSE  120` (`409`). Non-ASCII letters are compared case-sensitively.
  Names are at most 100 characters.
* Unknown or read-only fields (`id`, `created_at`, anything else) are rejected with `400`.
* **Deleting a category that tasks still use returns `409`** rather than silently
  uncategorizing those tasks. Reassign or delete the tasks first.

## Tests

```bash
python -m pytest
```

Tests use a temporary database per test and a fixed injectable clock; they never
touch `instance/` and never depend on the current date.

## Layout

```
app/            Flask app: config.py, db.py, errors.py, timeutil.py, api/ (routes), services/ (domain logic)
migrations/     Numbered SQL migrations
tests/          pytest suite
wsgi.py         WSGI entry point (gunicorn wsgi:app)
```

`errors.py` and `timeutil.py` are small shared modules beyond the layout in
`context.md`; services and routes both need them.

## Security notes

Waypoint is a single-user app with no authentication. Keep it bound to loopback.
For remote access, bind to the desktop's VPN address and restrict the port with
the host firewall. Before exposing mutating endpoints to anything you do not
fully trust, add authentication. Never commit `instance/`, `.env` files or
database files (they are in `.gitignore`).
