import re

from ..db import transaction
from ..errors import ConflictError, NotFoundError, ValidationError
from ..timeutil import format_utc

CATEGORY_TYPES = ("class", "club", "work", "personal", "other")
_FIELDS = {"name", "type", "color"}
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_MAX_NAME = 100


def normalize_name(value):
    """Trim and collapse internal whitespace. Uniqueness is then case-insensitive (ASCII)."""
    return " ".join(value.split())


def _validate(data, *, creating):
    unknown = set(data) - _FIELDS
    if unknown:
        raise ValidationError(f"unknown or read-only field(s): {', '.join(sorted(unknown))}")
    clean = {}
    if "name" in data or creating:
        name = data.get("name")
        if not isinstance(name, str) or not normalize_name(name):
            raise ValidationError("name is required and must be a non-empty string")
        name = normalize_name(name)
        if len(name) > _MAX_NAME:
            raise ValidationError(f"name must be at most {_MAX_NAME} characters")
        clean["name"] = name
    if "type" in data:
        if data["type"] not in CATEGORY_TYPES:
            raise ValidationError(f"type must be one of: {', '.join(CATEGORY_TYPES)}")
        clean["type"] = data["type"]
    if "color" in data:
        color = data["color"]
        if color is not None and not (isinstance(color, str) and _COLOR_RE.match(color)):
            raise ValidationError("color must be null or a hex color like #3366cc")
        clean["color"] = color.lower() if color else None
    return clean


def _row(conn, category_id):
    row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"category {category_id} not found")
    return dict(row)


def _ensure_name_free(conn, name, exclude_id=None):
    row = conn.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()  # NOCASE column
    if row is not None and row["id"] != exclude_id:
        raise ConflictError(f"a category named {name!r} already exists")


def list_categories(conn, type_=None):
    if type_ is not None and type_ not in CATEGORY_TYPES:
        raise ValidationError(f"type must be one of: {', '.join(CATEGORY_TYPES)}")
    sql = "SELECT * FROM categories"
    args = []
    if type_ is not None:
        sql += " WHERE type = ?"
        args.append(type_)
    sql += " ORDER BY name COLLATE NOCASE ASC, id ASC"
    items = [dict(r) for r in conn.execute(sql, args)]
    return {"items": items, "total": len(items)}


def get_category(conn, category_id):
    return _row(conn, category_id)


def create_category(conn, data, now):
    clean = _validate(data, creating=True)
    with transaction(conn):
        _ensure_name_free(conn, clean["name"])
        cursor = conn.execute(
            "INSERT INTO categories (name, type, color, created_at) VALUES (?, ?, ?, ?)",
            (clean["name"], clean.get("type", "other"), clean.get("color"), format_utc(now)),
        )
        return _row(conn, cursor.lastrowid)


def update_category(conn, category_id, data):
    clean = _validate(data, creating=False)
    with transaction(conn):
        current = _row(conn, category_id)
        if "name" in clean:
            _ensure_name_free(conn, clean["name"], exclude_id=category_id)
        if clean:
            # Column names come from the _FIELDS allowlist via _validate, never from input.
            assignments = ", ".join(f"{column} = ?" for column in clean)
            conn.execute(
                f"UPDATE categories SET {assignments} WHERE id = ?",
                [*clean.values(), category_id],
            )
        return _row(conn, category_id) if clean else current


def delete_category(conn, category_id):
    with transaction(conn):
        _row(conn, category_id)
        in_use = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE category_id = ?", (category_id,)
        ).fetchone()[0]
        if in_use:
            raise ConflictError(
                f"category {category_id} is used by {in_use} task(s); reassign or delete them first"
            )
        conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
