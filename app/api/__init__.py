"""HTTP layer: thin routes that validate input, call a service, serialize the result."""

from flask import current_app, request

from ..errors import ValidationError


def register_blueprints(app):
    from . import categories, health, tasks

    for module in (health, categories, tasks):
        app.register_blueprint(module.bp)


def json_body():
    """The request body as a JSON object, or a 400."""
    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):
        raise ValidationError("request body must be a JSON object", code="invalid_json")
    return data


def now():
    """Current time from the app's injectable clock (aware UTC datetime)."""
    return current_app.config["CLOCK"]()
