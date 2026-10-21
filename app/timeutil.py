"""Time helpers shared by services.

Storage conventions:
  * instants are UTC strings 'YYYY-MM-DDTHH:MM:SSZ' (second precision)
  * date-only deadlines are 'YYYY-MM-DD' calendar dates in the configured timezone
"""

import re
from datetime import date, datetime, time, timedelta, timezone

UTC = timezone.utc
_INSTANT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def format_utc(dt):
    """Format an aware datetime as a UTC instant string (microseconds dropped)."""
    return dt.astimezone(UTC).strftime(_INSTANT_FORMAT)


def parse_stored(text):
    """Parse a stored UTC instant string back to an aware datetime."""
    return datetime.strptime(text, _INSTANT_FORMAT).replace(tzinfo=UTC)


def parse_instant(text, tz):
    """Parse client input into an aware UTC datetime.

    Requires a time component. A string with an offset or 'Z' is taken as given;
    a naive string is interpreted in `tz`. Ambiguous or nonexistent local times
    (DST transitions) resolve the way zoneinfo does by default (fold=0).
    Raises ValueError on bad input.
    """
    if not isinstance(text, str) or not _TIMESTAMP_RE.match(text):
        raise ValueError("expected an ISO 8601 timestamp such as 2026-10-24T17:00 or 2026-10-24T17:00:00Z")
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(UTC)
    except (ValueError, OverflowError):
        raise ValueError("not a valid ISO 8601 timestamp") from None


def parse_local_date(text):
    """Parse a strict YYYY-MM-DD string. Raises ValueError on bad input."""
    if not isinstance(text, str) or not _DATE_RE.match(text):
        raise ValueError("expected a date in YYYY-MM-DD format")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError("not a valid calendar date") from None


def end_of_local_day(day, tz):
    """The UTC instant at which local calendar date `day` ends (start of the next day)."""
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)


def due_instant(due_at, due_date, tz):
    """Effective deadline as a UTC instant string, or None.

    A date-only deadline is due at the end of that local day, so it sorts after
    timed deadlines on the same date and is overdue only once the day is over.
    """
    if due_at:
        return due_at
    if due_date:
        return format_utc(end_of_local_day(date.fromisoformat(due_date), tz))
    return None


def due_local_date(due_at, due_date, tz):
    """The local calendar date of the deadline as 'YYYY-MM-DD', or None."""
    if due_at:
        return parse_stored(due_at).astimezone(tz).date().isoformat()
    return due_date or None


def register_sql_functions(conn, tz):
    """Expose deadline helpers to SQL so sorting/filtering stays server-side."""
    conn.create_function("wp_due_instant", 2, lambda a, d: due_instant(a, d, tz), deterministic=True)
    conn.create_function("wp_due_local_date", 2, lambda a, d: due_local_date(a, d, tz), deterministic=True)
