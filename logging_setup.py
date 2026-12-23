"""Safe request logging configuration for the demo application."""

import contextvars
import logging
import logging.handlers
import os
from pathlib import Path

event_context = contextvars.ContextVar("necaa_event", default="-")
user_context = contextvars.ContextVar("necaa_user", default="-")


def set_log_context(*, event: object = "-", user: object = "-") -> None:
    event_context.set(str(event) if event not in (None, "") else "-")
    user_context.set(str(user) if user not in (None, "") else "-")


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.event = event_context.get()
        record.user = user_context.get()
        return True


def configure_logging() -> logging.Logger:
    logger = logging.getLogger()
    level_name = os.getenv("NECAA_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logger.setLevel(level)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    formatter = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s event=%(event)s user=%(user)s %(message)s")

    for handler in logger.handlers:
        handler.setLevel(level)
        handler.setFormatter(formatter)
        if not any(isinstance(f, RequestContextFilter) for f in handler.filters):
            handler.addFilter(RequestContextFilter())

    if not any(getattr(handler, "_necaa_console", False) for handler in logger.handlers):
        console = logging.StreamHandler()
        console._necaa_console = True
        console.setLevel(level)
        console.setFormatter(formatter)
        console.addFilter(RequestContextFilter())
        logger.addHandler(console)

    log_dir = os.getenv("NECAA_LOG_DIR", "logs")
    desired_log = str(Path(log_dir) / "app.log") if log_dir else ""
    for handler in list(logger.handlers):
        if getattr(handler, "_necaa_file", False) and str(getattr(handler, "baseFilename", "")) != desired_log:
            logger.removeHandler(handler)
            handler.close()
    if log_dir and not any(getattr(handler, "_necaa_file", False) for handler in logger.handlers):
        try:
            Path(log_dir).mkdir(parents=True, exist_ok=True)
            file_handler = logging.handlers.RotatingFileHandler(Path(log_dir) / "app.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
            file_handler._necaa_file = True
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            file_handler.addFilter(RequestContextFilter())
            logger.addHandler(file_handler)
        except OSError as exc:
            logger.warning("could not create log directory; using console only: %s", type(exc).__name__)
    return logger

