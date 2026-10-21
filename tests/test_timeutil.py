from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app import timeutil

LA = ZoneInfo("America/Los_Angeles")


def test_naive_timestamp_is_interpreted_in_configured_timezone():
    # PDT (UTC-7) on 2026-10-24
    assert timeutil.format_utc(timeutil.parse_instant("2026-10-24T17:00", LA)) == "2026-10-25T00:00:00Z"
    # PST (UTC-8) after DST ends on 2026-11-01
    assert timeutil.format_utc(timeutil.parse_instant("2026-11-02T17:00", LA)) == "2026-11-03T01:00:00Z"


def test_explicit_offset_and_z_are_respected():
    assert timeutil.format_utc(timeutil.parse_instant("2026-10-24T10:00:00-07:00", LA)) == "2026-10-24T17:00:00Z"
    assert timeutil.format_utc(timeutil.parse_instant("2026-10-24T17:00:00Z", LA)) == "2026-10-24T17:00:00Z"


def test_fractional_seconds_are_truncated():
    assert timeutil.format_utc(timeutil.parse_instant("2026-10-24T17:00:00.987Z", LA)) == "2026-10-24T17:00:00Z"


@pytest.mark.parametrize("bad", ["2026-10-24", "tomorrow", "2026-13-01T10:00", "", None, 5, "2026-10-24Tbogus"])
def test_parse_instant_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        timeutil.parse_instant(bad, LA)


@pytest.mark.parametrize("bad", ["2026-10-24T10:00", "10/24/2026", "20261024", "2026-02-30", "2026-W43-6", None, 5])
def test_parse_local_date_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        timeutil.parse_local_date(bad)


def test_date_only_deadline_ends_at_local_midnight_not_utc_midnight():
    # 2026-10-24 ends at 2026-10-25 00:00 PDT == 07:00Z
    assert timeutil.due_instant(None, "2026-10-24", LA) == "2026-10-25T07:00:00Z"
    # Across the DST change: 2026-11-01 ends at 2026-11-02 00:00 PST == 08:00Z
    assert timeutil.due_instant(None, "2026-11-01", LA) == "2026-11-02T08:00:00Z"


def test_due_instant_prefers_timestamp_and_handles_none():
    assert timeutil.due_instant("2026-10-24T17:00:00Z", None, LA) == "2026-10-24T17:00:00Z"
    assert timeutil.due_instant(None, None, LA) is None


def test_due_local_date_uses_local_calendar():
    # 06:30Z is 23:30 PDT the previous day
    assert timeutil.due_local_date("2026-10-25T06:30:00Z", None, LA) == "2026-10-24"
    assert timeutil.due_local_date(None, "2026-10-24", LA) == "2026-10-24"
    assert timeutil.due_local_date(None, None, LA) is None
