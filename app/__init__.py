"""Waypoint Flask application factory."""

import logging
import sqlite3
from datetime import datetime, timezone

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from .config import load_config, resolve_timezone
from .errors import AppError


def _error_response(status, code, message):
    return jsonify({"error": {"code": code, "message": message}}), status


def create_app(test_config=None):
    # Imported here (not at module top) so `python -m app.db` can run app/db.py
    # as __main__ without it also being imported as app.db.
    from . import db
    from .api import register_blueprints

    app = Flask(__name__)
    app.config.from_mapping(load_config())
    app.config.update(
        BUSY_TIMEOUT_MS=5000,
        # Injectable clock: a callable returning an aware UTC datetime.
        CLOCK=lambda: datetime.now(timezone.utc),
    )
    if test_config:
        app.config.update(test_config)
    app.config["TZ"] = resolve_timezone(app.config["TIMEZONE"])
    app.json.sort_keys = False
    app.logger.setLevel(app.config["LOG_LEVEL"])
    if not logging.getLogger().handlers:
        logging.basicConfig(level=app.config["LOG_LEVEL"])

    db.init_app(app)
    register_blueprints(app)

    @app.errorhandler(AppError)
    def handle_app_error(exc):
        return _error_response(exc.status, exc.code, exc.message)

    @app.errorhandler(HTTPException)
    def handle_http_error(exc):
        return _error_response(exc.code, exc.name.lower().replace(" ", "_"), exc.description)

    @app.errorhandler(sqlite3.OperationalError)
    def handle_db_operational_error(exc):
        if "locked" in str(exc).lower() or "busy" in str(exc).lower():
            app.logger.warning("database busy: %s", exc)
            response, status = _error_response(
                503, "database_busy", "database is busy; retry shortly"
            )
            response.headers["Retry-After"] = "1"
            return response, status
        return handle_unexpected(exc)

    @app.errorhandler(Exception)
    def handle_unexpected(exc):
        app.logger.exception("unhandled error")
        return _error_response(500, "internal_error", "internal server error")

    return app
