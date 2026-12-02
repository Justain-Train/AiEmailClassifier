"""Domain errors mapped to the API.md §4 error codes."""


class ApiError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(ApiError):
    status_code = 404
    code = "not_found"


class ConflictError(ApiError):
    status_code = 409
    code = "conflict"


class ModelUnavailableError(ApiError):
    status_code = 503
    code = "model_unavailable"
