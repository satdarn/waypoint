import pytest

from app.config import ConfigError, load_config


def test_defaults_are_safe():
    cfg = load_config({})
    assert cfg["HOST"] == "127.0.0.1"
    assert cfg["PORT"] == 8000
    assert cfg["TIMEZONE"] == "America/Los_Angeles"
    assert cfg["LOG_LEVEL"] == "INFO"
    assert cfg["DATABASE"].endswith("instance/waypoint.db")


def test_environment_overrides():
    cfg = load_config({
        "WAYPOINT_DATABASE": "/tmp/x.db",
        "WAYPOINT_TIMEZONE": "America/New_York",
        "WAYPOINT_HOST": "10.8.0.1",
        "WAYPOINT_PORT": "9001",
        "WAYPOINT_LOG_LEVEL": "debug",
    })
    assert cfg == {
        "DATABASE": "/tmp/x.db",
        "TIMEZONE": "America/New_York",
        "HOST": "10.8.0.1",
        "PORT": 9001,
        "LOG_LEVEL": "DEBUG",
    }


def test_empty_values_fall_back_to_defaults():
    assert load_config({"WAYPOINT_PORT": "", "WAYPOINT_HOST": ""})["PORT"] == 8000


@pytest.mark.parametrize("env", [
    {"WAYPOINT_TIMEZONE": "Mars/Olympus_Mons"},
    {"WAYPOINT_TIMEZONE": "../etc/passwd"},
    {"WAYPOINT_PORT": "abc"},
    {"WAYPOINT_PORT": "0"},
    {"WAYPOINT_PORT": "70000"},
    {"WAYPOINT_LOG_LEVEL": "loud"},
])
def test_invalid_values_raise(env):
    with pytest.raises(ConfigError):
        load_config(env)
