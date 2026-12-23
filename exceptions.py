"""Expected application errors with safe, structured context."""

import logging

from messages import MESSAGES


class DomainError(Exception):
    http_status = 400
    log_level = logging.INFO

    def __init__(self, code: str, public_message: str | None = None, *, level: int | None = None, **context):
        self.code = code
        self.public_message = public_message or MESSAGES.get(code, MESSAGES["invalid_input"])
        self.http_status = type(self).http_status
        self.log_level = type(self).log_level if level is None else level
        self.context = {key: value for key, value in context.items() if isinstance(value, (int, float, str, bool))}
        super().__init__(self.public_message)


class NotFoundError(DomainError):
    http_status = 404
    log_level = logging.INFO


class ScopeDeniedError(DomainError):
    http_status = 403
    log_level = logging.WARNING


class ConflictError(DomainError):
    http_status = 409
    log_level = logging.INFO


class CheckinError(ConflictError):
    pass


class SyncError(DomainError):
    http_status = 502
    log_level = logging.ERROR


class ExternalServiceError(SyncError):
    pass
