"""Domain errors raised by services and mapped to JSON responses in the app factory."""


class AppError(Exception):
    status = 500
    code = "internal_error"

    def __init__(self, message, code=None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class ValidationError(AppError):
    status = 400
    code = "validation_error"


class NotFoundError(AppError):
    status = 404
    code = "not_found"


class ConflictError(AppError):
    status = 409
    code = "conflict"


class UnavailableError(AppError):
    status = 503
    code = "service_unavailable"
