from flask import Blueprint, jsonify

from .. import db
from ..errors import UnavailableError

bp = Blueprint("health", __name__, url_prefix="/api/v1")


@bp.get("/health")
def health():
    version = db.schema_version(db.get_db())
    if version is None:
        raise UnavailableError(
            "database has not been migrated; run: python -m app.db migrate",
            code="database_not_migrated",
        )
    return jsonify({"status": "ok", "schema_version": version})
