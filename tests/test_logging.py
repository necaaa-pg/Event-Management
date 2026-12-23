import logging
import logging.handlers

from logging_setup import configure_logging


def test_logging_configuration_is_idempotent_and_rotating(monkeypatch, tmp_path):
    monkeypatch.setenv("NECAA_LOG_DIR", str(tmp_path))
    logger = configure_logging()
    logger_again = configure_logging()
    files = [h for h in logger_again.handlers if isinstance(h, logging.handlers.RotatingFileHandler)]
    assert logger is logger_again
    assert len(files) == 1
    assert files[0].maxBytes == 1_000_000


def test_refusal_logs_use_safe_context(caplog, client):
    with caplog.at_level(logging.INFO):
        response = client.get("/demo/events/999999/detail")
    assert response.status_code == 404
    assert "refused code=event_missing" in caplog.text
    assert "999999" in caplog.text
    assert "Priya" not in caplog.text
    assert "@example.com" not in caplog.text
