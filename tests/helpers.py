"""Small assertions and valid fake form data shared by endpoint tests."""

import json
import re
from datetime import date


def html(resp):
    return resp.text


def toast_events(resp):
    trigger = resp.headers.get("HX-Trigger")
    assert trigger, "response has no HX-Trigger header"
    return json.loads(trigger)


def assert_toast(resp, kind, title_contains=None):
    events = toast_events(resp)
    assert "nec:toast" in events
    toast = events["nec:toast"]
    assert toast["type"] == kind
    if title_contains is not None:
        assert title_contains in toast["title"]
    return toast


def assert_trigger(resp, name):
    events = toast_events(resp)
    assert name in events
    return events[name]


def assert_no_external_assets(page_html):
    assert not re.findall(r'(?:src|href)="https?://', page_html), "no external assets allowed"


def assert_unique_ids(page_html):
    ids = re.findall(r'\sid="([^"]+)"', page_html)
    assert len(ids) == len(set(ids)), "duplicate ids found"


def _fake(defaults, overrides):
    values = dict(defaults)
    values.update(overrides)
    return values


def valid_registration(**overrides):
    return _fake({
        "full_name": "Test User N",
        "email": "test@example.com",
        "mobile": "9000000001",
        "batch": str(date.today().year),
        "dept": "CSE",
        "chapter": "Chennai",
        "guests": "0",
        "consent": "yes",
    }, overrides)


def valid_invite(**overrides):
    return _fake({"name": "Test User N", "email": "test@example.com", "role": "volunteer"}, overrides)


def valid_event_form(**overrides):
    return _fake({
        "title": "Test Event N",
        "chapter": "Chennai",
        "type": "Community",
        "date": date.today().isoformat(),
        "venue": "Test Venue",
        "cap": "100",
    }, overrides)


def valid_checkin(**overrides):
    return _fake({"event_id": "1", "attendee": "Test User N"}, overrides)
