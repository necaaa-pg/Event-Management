"""Server-side checks for every endpoint using FastAPI TestClient:  pytest -q"""
import re

H = {"HX-Request": "true"}


def test_index_and_tabs_render_without_cdn_or_duplicate_ids(client):
    for tab, needle in [
        ("dashboard", "At a glance"),
        ("calendar", "Calendar &amp; Events"),
        ("checkins", "My Check-ins"),
        ("alumni", "Alumni Directory"),
        ("notifications", "Notifications"),
        ("settings", "Settings &amp; Team Roles"),
    ]:
        html = client.get(f"/?tab={tab}").text
        assert needle in html
        assert not re.findall(r'(?:src|href)="https?://', html), "no external assets allowed"
        ids = re.findall(r'\sid="([^"]+)"', html)
        assert len(ids) == len(set(ids)), f"duplicate ids on tab={tab}"


def test_stat_states(client):
    assert 'id="stat-registrations"' in client.get("/demo/stats/registrations", headers=H).text
    assert "No data for this period" in client.get("/demo/stats/registrations?state=empty", headers=H).text
    assert 'role="alert"' in client.get("/demo/stats/registrations?state=error", headers=H).text
    assert 'aria-busy="true"' in client.get("/demo/stats/registrations/reload", headers=H).text


def test_table_sort_filter_paginate_and_states(client):
    assert 'aria-sort="descending"' in client.get("/demo/alumni?sort=batch&dir=desc", headers=H).text
    assert "Chapter: Chennai" in client.get("/demo/alumni?chapter=Chennai", headers=H).text
    assert "No alumni match" in client.get("/demo/alumni?q=zzzz", headers=H).text
    assert client.get("/demo/alumni?state=error", headers=H).status_code == 503
    assert 'aria-current="page"' in client.get("/demo/alumni?page=2", headers=H).text


def test_registration_validation_and_success(client):
    r = client.post("/demo/register", data={"full_name": "", "email": "bad"}, headers=H)
    assert r.status_code == 422 and "Full name is required" in r.text
    ok = {"full_name": "Ananya Menon", "email": "ananya@example.com", "mobile": "9876543210", "batch": "2014", "dept": "CSE", "chapter": "Chennai", "consent": "yes"}
    r = client.post("/demo/register", data=ok, headers=H)
    assert r.status_code == 200 and "nec:toast" in r.headers["HX-Trigger"]


def test_calendar_and_event_registration(client):
    assert "January" in client.get("/demo/calendar?month=2027-01", headers=H).text
    assert 'id="cal"' in client.get("/demo/calendar?month=garbage", headers=H).text
    assert "No events on this day" in client.get("/demo/calendar/day/2030-01-01", headers=H).text
    r = client.post("/demo/events/3/register?prefix=ev-x&compact=1", headers=H)
    assert 'id="ev-x-3"' in r.text and "nec:toast" in r.headers["HX-Trigger"]


def test_modal_forms_and_toasts(client):
    assert client.post("/demo/invite", data={"name": "x", "email": "y"}, headers=H).status_code == 422
    r = client.post("/demo/invite", data={"name": "Karthik N", "email": "k@example.com", "role": "volunteer"}, headers=H)
    assert "nec:modal-close" in r.headers["HX-Trigger"]
    for kind in ("success", "error", "warning", "info"):
        assert client.post(f"/demo/toast/{kind}", headers=H).status_code == 204


def test_permission_gating(client):
    client.post("/demo/users/viewer/1", headers=H)  # organizer: no users.manage / roles.assign
    assert client.put("/demo/users/3/role", data={"role": "member"}, headers=H).status_code == 403
    assert client.post("/demo/users/3/permissions/events.create", headers=H).status_code == 403
    client.post("/demo/users/viewer/2", headers=H)  # super admin
    assert client.post("/demo/users/3/permissions/events.create", headers=H).status_code == 200
    client.post("/demo/users/viewer/1", headers=H)
