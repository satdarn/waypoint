import re

from ..db import transaction
from ..errors import NotFoundError, ValidationError
from ..timeutil import format_utc, parse_instant, parse_local_date

PRIORITIES = ("low", "normal", "high", "urgent")
STATUSES = ("open", "completed", "cancelled")

_WRITABLE = {
    "title", "description", "category_id", "priority", "status",
    "due_at", "due_date", "estimated_minutes",
}
MAX_TITLE = 200
MAX_DESCRIPTION = 5000
MAX_ESTIMATE_MINUTES = 1_000_000
DEFAULT_LIMIT = 50
MAX_LIMIT = 200

_DUE = "wp_due_instant(due_at, due_date)"
_RANK = "CASE priority WHEN 'urgent' THEN 3 WHEN 'high' THEN 2 WHEN 'normal' THEN 1 ELSE 0 END"
# Allowlist: user input selects a key; it is never interpolated into SQL.
# Ties are always broken by id ascending so ordering is deterministic.
_SORTS = {
    "due": f"({_DUE} IS NULL), {_DUE} ASC, id ASC",
    "-due": f"({_DUE} IS NULL), {_DUE} DESC, id ASC",
    "priority": f"{_RANK} ASC, ({_DUE} IS NULL), {_DUE} ASC, id ASC",
    "-priority": f"{_RANK} DESC, ({_DUE} IS NULL), {_DUE} ASC, id ASC",
    "created": "created_at ASC, id ASC",
    "-created": "created_at DESC, id ASC",
}
_LIST_PARAMS = {"category_id", "status", "priority", "due_before", "due_after", "sort", "limit", "offset"}
_DIGITS = re.compile(r"[0-9]{1,12}")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _one_of(name, value, allowed):
    if value not in allowed:
        raise ValidationError(f"{name} must be one of: {', '.join(allowed)}")
    return value


def _validate(data, tz, *, creating):
    """Check types and formats of the supplied fields (no database access)."""
    unknown = set(data) - _WRITABLE
    if unknown:
        raise ValidationError(f"unknown or read-only field(s): {', '.join(sorted(unknown))}")
    clean = {}
    if creating or "title" in data:
        title = data.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValidationError("title is required and must be a non-empty string")
        title = title.strip()
        if len(title) > MAX_TITLE:
            raise ValidationError(f"title must be at most {MAX_TITLE} characters")
        clean["title"] = title
    if "description" in data:
        description = data["description"]
        if description is None:
            description = ""
        if not isinstance(description, str):
            raise ValidationError("description must be a string")
        if len(description) > MAX_DESCRIPTION:
            raise ValidationError(f"description must be at most {MAX_DESCRIPTION} characters")
        clean["description"] = description
    if "category_id" in data:
        category_id = data["category_id"]
        if category_id is not None and not _is_int(category_id):
            raise ValidationError("category_id must be an integer or null")
        clean["category_id"] = category_id
    if "priority" in data:
        clean["priority"] = _one_of("priority", data["priority"], PRIORITIES)
    if "status" in data:
        clean["status"] = _one_of("status", data["status"], STATUSES)
    if "due_at" in data:
        if data["due_at"] is None:
            clean["due_at"] = None
        else:
            try:
                clean["due_at"] = format_utc(parse_instant(data["due_at"], tz))
            except ValueError as exc:
                raise ValidationError(f"due_at: {exc}") from None
    if "due_date" in data:
        if data["due_date"] is None:
            clean["due_date"] = None
        else:
            try:
                clean["due_date"] = parse_local_date(data["due_date"]).isoformat()
            except ValueError as exc:
                raise ValidationError(f"due_date: {exc}") from None
    if "estimated_minutes" in data:
        minutes = data["estimated_minutes"]
        if minutes is not None and not (_is_int(minutes) and 0 < minutes <= MAX_ESTIMATE_MINUTES):
            raise ValidationError(
                f"estimated_minutes must be null or an integer from 1 to {MAX_ESTIMATE_MINUTES}"
            )
        clean["estimated_minutes"] = minutes
    return clean


def _check_single_deadline(values):
    if values["due_at"] is not None and values["due_date"] is not None:
        raise ValidationError(
            "a task may have due_at or due_date, not both; set the other to null to switch"
        )


def _check_category(conn, category_id):
    if category_id is not None and conn.execute(
        "SELECT 1 FROM categories WHERE id = ?", (category_id,)
    ).fetchone() is None:
        raise ValidationError(f"category_id {category_id} does not exist")


def _get(conn, task_id):
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"task {task_id} not found")
    return dict(row)


def get_task(conn, task_id):
    return _get(conn, task_id)


def create_task(conn, data, now, tz):
    clean = _validate(data, tz, creating=True)
    stamp = format_utc(now)
    status = clean.get("status", "open")
    values = {
        "title": clean["title"],
        "description": clean.get("description", ""),
        "category_id": clean.get("category_id"),
        "priority": clean.get("priority", "normal"),
        "status": status,
        "due_at": clean.get("due_at"),
        "due_date": clean.get("due_date"),
        "estimated_minutes": clean.get("estimated_minutes"),
        "created_at": stamp,
        "updated_at": stamp,
        "completed_at": stamp if status == "completed" else None,
    }
    _check_single_deadline(values)
    columns = list(values)  # fixed keys defined above, not user input
    with transaction(conn):
        _check_category(conn, values["category_id"])
        cursor = conn.execute(
            f"INSERT INTO tasks ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
            [values[c] for c in columns],
        )
        return _get(conn, cursor.lastrowid)


def update_task(conn, task_id, data, now, tz):
    clean = _validate(data, tz, creating=False)
    with transaction(conn):
        current = _get(conn, task_id)
        if not clean:
            return current
        _check_category(conn, clean.get("category_id"))
        _check_single_deadline({**current, **clean})
        changes = dict(clean)
        stamp = format_utc(now)
        if "status" in clean and clean["status"] != current["status"]:
            changes["completed_at"] = stamp if clean["status"] == "completed" else None
        changes["updated_at"] = stamp
        # Column names come from _WRITABLE-validated keys plus two fixed names.
        assignments = ", ".join(f"{column} = ?" for column in changes)
        conn.execute(f"UPDATE tasks SET {assignments} WHERE id = ?", [*changes.values(), task_id])
        return _get(conn, task_id)


def _transition(conn, task_id, status, now):
    """Idempotent status change used by complete/reopen, so retries are safe."""
    with transaction(conn):
        current = _get(conn, task_id)
        if current["status"] == status:
            return current
        stamp = format_utc(now)
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
            (status, stamp if status == "completed" else None, stamp, task_id),
        )
        return _get(conn, task_id)


def complete_task(conn, task_id, now):
    return _transition(conn, task_id, "completed", now)


def reopen_task(conn, task_id, now):
    return _transition(conn, task_id, "open", now)


def delete_task(conn, task_id):
    with transaction(conn):
        _get(conn, task_id)
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def _int_param(params, name, default, minimum, maximum=None):
    raw = params.get(name)
    if raw is None:
        return default
    if not _DIGITS.fullmatch(raw):
        raise ValidationError(f"{name} must be a non-negative integer")
    value = int(raw)
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"{minimum}-{maximum}" if maximum is not None else f">= {minimum}"
        raise ValidationError(f"{name} must be {bound}")
    return value


def list_tasks(conn, params):
    """List tasks. `params` is a dict of single string values (query parameters)."""
    unknown = set(params) - _LIST_PARAMS
    if unknown:
        raise ValidationError(f"unknown query parameter(s): {', '.join(sorted(unknown))}")

    where, args = [], []
    if "category_id" in params:
        where.append("category_id = ?")
        args.append(_int_param(params, "category_id", None, 0))
    if "status" in params:
        where.append("status = ?")
        args.append(_one_of("status", params["status"], STATUSES))
    if "priority" in params:
        where.append("priority = ?")
        args.append(_one_of("priority", params["priority"], PRIORITIES))
    # Inclusive bounds on the deadline's local calendar date. Tasks with no
    # deadline never match a due filter (NULL comparisons are false).
    for name, operator in (("due_before", "<="), ("due_after", ">=")):
        if name in params:
            try:
                bound = parse_local_date(params[name]).isoformat()
            except ValueError as exc:
                raise ValidationError(f"{name}: {exc}") from None
            where.append(f"wp_due_local_date(due_at, due_date) {operator} ?")
            args.append(bound)

    sort = params.get("sort", "due")
    if sort not in _SORTS:
        raise ValidationError(f"sort must be one of: {', '.join(_SORTS)}")
    limit = _int_param(params, "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
    offset = _int_param(params, "offset", 0, 0)

    where_sql = f" WHERE {' AND '.join(where)}" if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM tasks{where_sql}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM tasks{where_sql} ORDER BY {_SORTS[sort]} LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}
