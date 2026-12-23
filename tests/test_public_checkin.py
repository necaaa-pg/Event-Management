"""Tests for Phase 3A public event check-in page, mock service, and flow rules."""

import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app as app_module
import checkin_service
from demo_checkin_store import DEMO_CHECKIN_STORE

H = {"HX-Request": "true"}


@pytest.fixture(autouse=True)
def reset_store():
    DEMO_CHECKIN_STORE.reset()
    yield
    DEMO_CHECKIN_STORE.reset()


@pytest.fixture()
def client():
    return TestClient(app_module.app)


# ---------------- Page & Responsive Markup ----------------

def test_public_checkin_page_renders_with_branding_and_local_assets(client):
    resp = client.get("/e/walk-talk-2026/checkin")
    assert resp.status_code == 200
    body = resp.text
    assert "NEC Alumni Association" in body
    assert "Walk &amp; Talk 2026" in body
    assert "Cubbon Trail, Chennai" in body
    assert "Demo Mode" not in body
    assert "demo" not in body.lower()
    assert "Verify Registration" in body
    assert 'name="isd_code"' in body
    assert 'name="mobile"' in body
    assert 'name="viewport"' in body
    assert "max-w-2xl" in body  # mobile-friendly centered layout
    assert "Need help checking in?" in body
    assert 'src="http' not in body and 'href="http' not in body  # zero CDN assets


def test_unknown_event_slug_returns_404_friendly_page(client):
    resp = client.get("/e/does-not-exist/checkin")
    assert resp.status_code == 404
    assert "We couldn&#39;t find that event." in resp.text or "couldn't find that event" in resp.text


# ---------------- Service & Endpoint Scenarios ----------------

def test_valid_registration_lookup_shows_choices_and_seats(client):
    resp = client.post(
        "/e/walk-talk-2026/checkin/lookup",
        data={"isd_code": "+91", "mobile": "90000 00001"},
        headers=H,
    )
    assert resp.status_code == 200
    assert resp.headers["X-Checkin-Code"] == "ok"
    assert "Priya Raman" in resp.text
    assert "5K Heritage Walk" in resp.text
    assert "Breakfast Networking" in resp.text
    assert "Full" in resp.text  # Photography Walk (5/5)
    assert "Internal Volunteer Briefing" not in resp.text  # inactive choice hidden


def test_invalid_mobile_number_rejected(client):
    resp = client.post(
        "/e/walk-talk-2026/checkin/lookup",
        data={"isd_code": "+91", "mobile": "123"},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "invalid_input"
    assert "valid country code and mobile number" in resp.text


def test_unregistered_mobile_number_rejected(client):
    resp = client.post(
        "/e/walk-talk-2026/checkin/lookup",
        data={"isd_code": "+91", "mobile": "9999999999"},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "not_registered"


def test_inactive_registration_rejected(client):
    resp = client.post(
        "/e/walk-talk-2026/checkin/lookup",
        data={"isd_code": "+91", "mobile": "9000000003"},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "registration_inactive"


def test_duplicate_checkin_prevented(client):
    # Arjun (+91 9000000002) is pre-seeded as checked in.
    r1 = client.post(
        "/e/walk-talk-2026/checkin/lookup",
        data={"isd_code": "+91", "mobile": "9000000002"},
        headers=H,
    )
    assert r1.status_code == 422
    assert r1.headers["X-Checkin-Code"] == "already_checked_in"

    # Also prevented when submitting directly (revalidation on final POST).
    r2 = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+91", "mobile": "9000000002", "choice_ids": ["201"]},
        headers=H,
    )
    assert r2.status_code == 422
    assert r2.headers["X-Checkin-Code"] == "already_checked_in"


def test_closed_checkin_window_rejected(client):
    resp = client.post(
        "/e/dubai-closed-window/checkin/lookup",
        data={"isd_code": "+971", "mobile": "500000001"},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "window_closed"


def test_checkin_manually_disabled_rejected(client):
    resp = client.post(
        "/e/chennai-paused-meet/checkin/lookup",
        data={"isd_code": "+91", "mobile": "9000000001"},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "checkin_off"


def test_archived_event_rejected(client):
    resp = client.post(
        "/e/archived-reunion-2025/checkin/lookup",
        data={"isd_code": "+91", "mobile": "9000000001"},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "event_archived"


def test_choice_full_rejected_on_submit(client):
    resp = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+91", "mobile": "9000000001", "choice_ids": ["203"]},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "choice_full"


@pytest.mark.parametrize("bad_choice", ["204", "205", "9999", "abc"])
def test_invalid_or_cross_event_choice_rejected(client, bad_choice):
    resp = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+91", "mobile": "9000000001", "choice_ids": [bad_choice]},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "choice_invalid"


def test_too_many_choices_rejected(client):
    resp = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+91", "mobile": "9000000001", "choice_ids": ["201", "202", "203"]},
        headers=H,
    )
    assert resp.status_code == 422
    assert resp.headers["X-Checkin-Code"] == "too_many_picks"


def test_successful_checkin_with_choices_updates_remaining_seats(client):
    before = {c["id"]: c["remaining"] for c in DEMO_CHECKIN_STORE.get_choices_for_event(101)}
    resp = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+91", "mobile": "90000-00001", "choice_ids": ["201", "202"]},
        headers=H,
    )
    assert resp.status_code == 200
    assert resp.headers["X-Checkin-Code"] == "ok"
    assert "nec:toast" in resp.headers["HX-Trigger"]
    assert "Check-in confirmed!" in resp.text
    assert "5K Heritage Walk" in resp.text
    assert "Breakfast Networking" in resp.text

    after = {c["id"]: c["remaining"] for c in DEMO_CHECKIN_STORE.get_choices_for_event(101)}
    assert after[201] == before[201] - 1
    assert after[202] == before[202] - 1

    # Submitting a second time must now fail as already checked in.
    dup = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+91", "mobile": "9000000001", "choice_ids": ["201"]},
        headers=H,
    )
    assert dup.status_code == 422
    assert dup.headers["X-Checkin-Code"] == "already_checked_in"


def test_direct_checkin_without_choices_and_same_phone_different_events(client):
    # Check in Priya (+91 9000000001) to event 101 first.
    r1 = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+91", "mobile": "9000000001", "choice_ids": ["201"]},
        headers=H,
    )
    assert r1.status_code == 200

    # Same phone on DIFFERENT event (singapore-gala-2026, no choices) must STILL succeed.
    lookup = client.post(
        "/e/singapore-gala-2026/checkin/lookup",
        data={"isd_code": "+91", "mobile": "9000000001"},
        headers=H,
    )
    assert lookup.status_code == 200
    assert "Ready for direct check-in" in lookup.text

    r2 = client.post(
        "/e/singapore-gala-2026/checkin",
        data={"isd_code": "+91", "mobile": "9000000001"},
        headers=H,
    )
    assert r2.status_code == 200
    assert "Check-in confirmed!" in r2.text

    # Same digits (9000000001) with DIFFERENT ISD (+65) on event 101 must ALSO succeed.
    r3 = client.post(
        "/e/walk-talk-2026/checkin",
        data={"isd_code": "+65", "mobile": "9000000001", "choice_ids": ["202"]},
        headers=H,
    )
    assert r3.status_code == 200
    assert "Kavya Subramanian" in r3.text


def test_no_pii_written_to_logs(caplog):
    with caplog.at_level(logging.INFO, logger="checkin_service"):
        checkin_service.lookup_registration(DEMO_CHECKIN_STORE, "walk-talk-2026", "+91", "9000000001")
        checkin_service.submit_checkin(DEMO_CHECKIN_STORE, "walk-talk-2026", "+91", "9000000001", ["201"])
        checkin_service.lookup_registration(DEMO_CHECKIN_STORE, "walk-talk-2026", "+91", "9000000001")
    text = caplog.text
    assert "9000000001" not in text
    assert "Priya" not in text
    assert "event=101" in text
    assert "already_checked_in" in text


def test_window_helper_boundaries():
    t0 = datetime(2026, 12, 26, 8, 0, tzinfo=timezone.utc)
    ev = {"status": "published", "checkin_open": True, "checkin_opens_at": t0, "checkin_closes_at": t0 + timedelta(hours=2)}
    assert checkin_service.check_event_availability(ev, t0 - timedelta(seconds=1)) == (False, "window_closed")
    assert checkin_service.check_event_availability(ev, t0) == (True, "ok")
    assert checkin_service.check_event_availability(ev, t0 + timedelta(hours=1)) == (True, "ok")
    assert checkin_service.check_event_availability(ev, t0 + timedelta(hours=2)) == (True, "ok")
    assert checkin_service.check_event_availability(ev, t0 + timedelta(hours=2, seconds=1)) == (False, "window_closed")
    ev["checkin_open"] = False
    assert checkin_service.check_event_availability(ev, t0 + timedelta(hours=1)) == (False, "checkin_off")
    ev_open_ended = {"status": "published", "checkin_open": True, "checkin_opens_at": None, "checkin_closes_at": None}
    assert checkin_service.check_event_availability(ev_open_ended, t0) == (True, "ok")
