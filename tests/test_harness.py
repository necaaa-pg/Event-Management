"""Tests proving that the shared harness isolates mutable demo state."""

import app
import demo_data as data
from tests.conftest import ORIGINAL_AUDIT_LOG, ORIGINAL_EVENT_COUNT
from tests.helpers import (
    assert_no_external_assets,
    assert_toast,
    assert_unique_ids,
    valid_event_form,
    valid_invite,
)


def test_state_mutating_actions(hx, super_admin):
    created = hx.post("/demo/events/new", data=valid_event_form())
    assert created.status_code == 200
    assert hx.post("/demo/events/1/cancel").status_code == 200
    assert hx.post("/demo/events/3/register").status_code == 200
    assert hx.post("/demo/alumni/bulk?action=remove", data={"ids": "1"}).status_code == 200
    assert hx.post("/demo/invite", data=valid_invite()).status_code == 200
    assert hx.put("/demo/users/6/role", data={"role": "volunteer"}).status_code == 200
    assert hx.post("/demo/users/viewer/5").status_code == 200
    assert app.VIEWER["id"] == 5


def test_state_is_pristine():
    assert len(data.EVENTS) == ORIGINAL_EVENT_COUNT
    assert next(event for event in data.EVENTS if event["id"] == 1)["cancelled"] is False
    assert data.REGISTERED_EVENT_IDS == {6}
    assert app.VIEWER["id"] == data.CURRENT_USER_ID
    assert data.AUDIT_LOG == ORIGINAL_AUDIT_LOG


def test_helper_assertions():
    import pytest

    with pytest.raises(AssertionError):
        assert_unique_ids('<div id="same"></div><span id="same"></span>')
    with pytest.raises(AssertionError):
        assert_no_external_assets('<script src="https://example.com/app.js"></script>')
    with pytest.raises(AssertionError):
        assert_toast(type("Response", (), {"headers": {}, "text": ""})(), "success")


def test_role_fixtures(super_admin, organizer, volunteer, member):
    assert super_admin["role"] == "super_admin"
    assert organizer["role"] == "organizer"
    assert volunteer["role"] == "volunteer"
    assert member["role"] == "member"
