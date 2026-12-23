import json
import logging

import pytest
from fastapi.testclient import TestClient

import app
from exceptions import ConflictError, DomainError, NotFoundError, ScopeDeniedError
from messages import MESSAGES


def trigger(response):
    return json.loads(response.headers["HX-Trigger"])["nec:toast"]


def test_error_family_defaults_and_override():
    assert DomainError("invalid_input").http_status == 400
    assert NotFoundError("page_missing").http_status == 404
    assert ScopeDeniedError("out_of_scope").log_level == logging.WARNING
    assert ConflictError("event_full", level=logging.ERROR).log_level == logging.ERROR
    assert DomainError("invalid_input").public_message == MESSAGES["invalid_input"]


@pytest.mark.parametrize(
    ("method", "path", "expected_status", "code"),
    [
        ("get", "/demo/events/999999/detail", 404, "event_missing"),
        ("get", "/demo/stats/events?delay=abc", 400, "invalid_input"),
        ("post", "/demo/events/999999/cancel", 404, "event_missing"),
        ("post", "/demo/toast/nope", 404, "page_missing"),
    ],
)
def test_expected_refusals_are_safe_htmx_toasts(hx, method, path, expected_status, code):
    response = getattr(hx, method)(path)
    assert response.status_code == expected_status
    toast = trigger(response)
    assert toast["type"] == "error"
    assert toast["code"] == code
    assert toast["message"] == MESSAGES[code]


def test_unknown_url_is_a_friendly_page(client):
    response = client.get("/not-a-real-page")
    assert response.status_code == 404
    assert MESSAGES["page_missing"] in response.text
    assert "Traceback" not in response.text


def test_validation_path_is_a_friendly_page(client):
    response = client.get("/demo/events/abc/detail")
    assert response.status_code == 404
    assert MESSAGES["page_missing"] in response.text
    assert "detail" not in response.text.lower()


def test_unexpected_failure_is_generic_and_logged(client, caplog):
    async def explode():
        raise RuntimeError("secret detail")

    app.app.add_api_route("/__test/unexpected", explode, methods=["GET"])
    try:
        with caplog.at_level(logging.ERROR):
            response = TestClient(app.app, raise_server_exceptions=False).get("/__test/unexpected")
        assert response.status_code == 500
        assert "secret detail" not in response.text
        assert "Traceback" not in response.text
        assert "secret detail" in caplog.text
        assert any(record.exc_info for record in caplog.records if record.levelno >= logging.ERROR)
    finally:
        app.app.router.routes[:] = [route for route in app.app.router.routes if getattr(route, "path", None) != "/__test/unexpected"]
