"""Shared test harness.

Fixtures:
    ``client``: ``client.get('/')``
    ``hx``: ``hx.post('/demo/toast/success')``
    ``as_viewer``: ``as_viewer('organizer')``
    ``super_admin``, ``organizer``, ``volunteer``, ``member``: ``super_admin['role']``

Helpers:
    ``html``: ``html(response)``
    ``toast_events``: ``toast_events(response)['nec:toast']``
    ``assert_toast``: ``assert_toast(response, 'success')``
    ``assert_trigger``: ``assert_trigger(response, 'nec:modal-close')``
    ``assert_no_external_assets``: ``assert_no_external_assets(page_html)``
    ``assert_unique_ids``: ``assert_unique_ids(page_html)``
    ``valid_registration``: ``valid_registration(email='test@example.com')``
    ``valid_invite``: ``valid_invite(role='volunteer')``
    ``valid_event_form``: ``valid_event_form(title='Test Event N')``
    ``valid_checkin``: ``valid_checkin(event_id='1')``
"""

import os
import warnings
from copy import deepcopy

import pytest

import app
import demo_data as data

_SNAPSHOTS = {
    "EVENTS": deepcopy(data.EVENTS),
    "ALUMNI": deepcopy(data.ALUMNI),
    "USERS": deepcopy(data.USERS),
    "AUDIT_LOG": deepcopy(data.AUDIT_LOG),
    "REGISTERED_EVENT_IDS": deepcopy(data.REGISTERED_EVENT_IDS),
}
ORIGINAL_EVENT_COUNT = len(_SNAPSHOTS["EVENTS"])
ORIGINAL_AUDIT_LOG = deepcopy(_SNAPSHOTS["AUDIT_LOG"])


def _restore_state() -> None:
    data.EVENTS[:] = deepcopy(_SNAPSHOTS["EVENTS"])
    data.ALUMNI[:] = deepcopy(_SNAPSHOTS["ALUMNI"])
    data.USERS[:] = deepcopy(_SNAPSHOTS["USERS"])
    data.AUDIT_LOG[:] = deepcopy(_SNAPSHOTS["AUDIT_LOG"])
    data.REGISTERED_EVENT_IDS.clear()
    data.REGISTERED_EVENT_IDS.update(deepcopy(_SNAPSHOTS["REGISTERED_EVENT_IDS"]))
    app.VIEWER["id"] = data.CURRENT_USER_ID


@pytest.fixture(autouse=True)
def pristine_state():
    _restore_state()
    yield


@pytest.fixture()
def client():
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="Using `httpx` with `starlette.testclient` is deprecated.*",
        )
        from fastapi.testclient import TestClient

    return TestClient(app.app)


class HXClient:
    def __init__(self, client):
        self._client = client

    def _headers(self, headers=None):
        merged = dict(headers or {})
        merged["HX-Request"] = "true"
        return merged

    def get(self, url, **kwargs):
        kwargs["headers"] = self._headers(kwargs.get("headers"))
        return self._client.get(url, **kwargs)

    def post(self, url, **kwargs):
        kwargs["headers"] = self._headers(kwargs.get("headers"))
        return self._client.post(url, **kwargs)

    def put(self, url, **kwargs):
        kwargs["headers"] = self._headers(kwargs.get("headers"))
        return self._client.put(url, **kwargs)

    def delete(self, url, **kwargs):
        kwargs["headers"] = self._headers(kwargs.get("headers"))
        return self._client.delete(url, **kwargs)


@pytest.fixture()
def hx(client):
    return HXClient(client)


@pytest.fixture()
def as_viewer(hx):
    def switch(role_or_id):
        if isinstance(role_or_id, str):
            user = next(u for u in data.USERS if u["role"] == role_or_id)
        else:
            user = next(u for u in data.USERS if u["id"] == role_or_id)
        response = hx.post(f"/demo/users/viewer/{user['id']}")
        assert response.status_code == 200
        return user

    return switch


@pytest.fixture()
def super_admin(as_viewer):
    return as_viewer("super_admin")


@pytest.fixture()
def organizer(as_viewer):
    return as_viewer("organizer")


@pytest.fixture()
def volunteer(as_viewer):
    return as_viewer("volunteer")


@pytest.fixture()
def member(as_viewer):
    return as_viewer("member")


def pytest_collection_modifyitems(items):
    if os.environ.get("REVERSE_TESTS") == "1":
        items.reverse()
