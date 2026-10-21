"""Environment-based configuration with safe development defaults."""

import logging
import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

BASE_DIR = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    pass


def resolve_timezone(name):
    """Return a ZoneInfo for an IANA name or raise ConfigError."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ConfigError(f"unknown IANA timezone: {name!r}") from exc


def load_config(env=None):
    """Read WAYPOINT_* variables. Empty values fall back to the default."""
    env = os.environ if env is None else env

    def get(name, default):
        return env.get(name) or default

    port_text = get("WAYPOINT_PORT", "8000")
    try:
        port = int(port_text)
    except ValueError:
        raise ConfigError(f"WAYPOINT_PORT must be an integer, got {port_text!r}") from None
    if not 1 <= port <= 65535:
        raise ConfigError(f"WAYPOINT_PORT must be 1-65535, got {port}")

    log_level = get("WAYPOINT_LOG_LEVEL", "INFO").upper()
    if log_level not in logging.getLevelNamesMapping():
        raise ConfigError(f"WAYPOINT_LOG_LEVEL is not a valid level: {log_level!r}")

    timezone_name = get("WAYPOINT_TIMEZONE", "America/Los_Angeles")
    resolve_timezone(timezone_name)  # fail fast on a bad value

    return {
        "DATABASE": get("WAYPOINT_DATABASE", str(BASE_DIR / "instance" / "waypoint.db")),
        "TIMEZONE": timezone_name,
        # Loopback by default. Never default to all interfaces.
        "HOST": get("WAYPOINT_HOST", "127.0.0.1"),
        "PORT": port,
        "LOG_LEVEL": log_level,
    }
