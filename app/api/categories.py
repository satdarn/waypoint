from flask import Blueprint, jsonify, request

from .. import db
from ..errors import ValidationError
from ..services import categories as service
from . import json_body, now

bp = Blueprint("categories", __name__, url_prefix="/api/v1")


@bp.get("/categories")
def list_categories():
    unknown = set(request.args) - {"type"}
    if unknown:
        raise ValidationError(f"unknown query parameter(s): {', '.join(sorted(unknown))}")
    return jsonify(service.list_categories(db.get_db(), request.args.get("type")))


@bp.post("/categories")
def create_category():
    return jsonify(service.create_category(db.get_db(), json_body(), now())), 201


@bp.get("/categories/<int:category_id>")
def get_category(category_id):
    return jsonify(service.get_category(db.get_db(), category_id))


@bp.patch("/categories/<int:category_id>")
def update_category(category_id):
    return jsonify(service.update_category(db.get_db(), category_id, json_body()))


@bp.delete("/categories/<int:category_id>")
def delete_category(category_id):
    service.delete_category(db.get_db(), category_id)
    return jsonify({"deleted": True, "id": category_id})
