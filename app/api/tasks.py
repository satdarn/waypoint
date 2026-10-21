from flask import Blueprint, current_app, jsonify, request

from .. import db
from ..errors import ValidationError
from ..services import tasks as service
from . import json_body, now

bp = Blueprint("tasks", __name__, url_prefix="/api/v1")


def _tz():
    return current_app.config["TZ"]


def _query_params():
    params = {}
    for key in request.args:
        values = request.args.getlist(key)
        if len(values) > 1:
            raise ValidationError(f"query parameter {key!r} was given more than once")
        params[key] = values[0]
    return params


@bp.get("/tasks")
def list_tasks():
    return jsonify(service.list_tasks(db.get_db(), _query_params()))


@bp.post("/tasks")
def create_task():
    return jsonify(service.create_task(db.get_db(), json_body(), now(), _tz())), 201


@bp.get("/tasks/<int:task_id>")
def get_task(task_id):
    return jsonify(service.get_task(db.get_db(), task_id))


@bp.patch("/tasks/<int:task_id>")
def update_task(task_id):
    return jsonify(service.update_task(db.get_db(), task_id, json_body(), now(), _tz()))


@bp.delete("/tasks/<int:task_id>")
def delete_task(task_id):
    service.delete_task(db.get_db(), task_id)
    return jsonify({"deleted": True, "id": task_id})


@bp.post("/tasks/<int:task_id>/complete")
def complete_task(task_id):
    return jsonify(service.complete_task(db.get_db(), task_id, now()))


@bp.post("/tasks/<int:task_id>/reopen")
def reopen_task(task_id):
    return jsonify(service.reopen_task(db.get_db(), task_id, now()))
