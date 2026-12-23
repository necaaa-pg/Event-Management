from datetime import date

from tests.helpers import assert_toast
import demo_data as data


def event_form(**overrides):
    values = {
        "title": "B1 Test Event", "chapter": "Chennai", "type": "Community",
        "date": date.today().isoformat(), "venue": "Test Hall", "cap": "100",
        "party_mode": "with_family", "visibility": "chapter", "allow_choices": "yes",
        "max_selections": "1", "timezone": "UTC", "isd_code": "+91",
        "start_time": "09:00", "end_time": "17:00", "checkin_open": "yes",
    }
    values.update(overrides)
    return values


def test_admin_create_is_draft_and_scoped(hx, super_admin, as_viewer):
    response = hx.post("/admin/events/new", data=event_form(chapter="Singapore", timezone="UTC"))
    assert response.status_code == 200
    created = next(e for e in data.EVENTS if e["title"] == "B1 Test Event")
    assert created["status"] == "draft"
    assert created["reg"] == 0
    assert_toast(response, "success", "Event created")
    as_viewer("organizer")
    assert hx.post(f"/admin/events/{created['id']}/edit", data=event_form(chapter="Chennai")).status_code == 403


def test_lifecycle_and_public_visibility(hx, super_admin):
    response = hx.post("/admin/events/new", data=event_form(title="Lifecycle Event"))
    assert response.status_code == 200
    event = next(e for e in data.EVENTS if e["title"] == "Lifecycle Event")
    assert "Lifecycle Event" not in hx.get("/demo/events").text
    assert hx.post(f"/admin/events/{event['id']}/publish").status_code == 200
    assert "Lifecycle Event" in hx.get("/demo/events").text
    assert hx.post(f"/admin/events/{event['id']}/archive").status_code == 200
    assert "Lifecycle Event" not in hx.get("/demo/events").text


def test_clone_is_clean_draft(hx, super_admin):
    original = data.EVENTS[0]
    original["reg"] = 7
    response = hx.post(f"/admin/events/{original['id']}/clone")
    assert response.status_code == 200
    clone = next(e for e in data.EVENTS if e["title"] == f"{original['title']} (copy)")
    assert clone["status"] == "draft"
    assert clone["reg"] == 0 and clone["checked"] == 0
    assert clone["slug"] != original["slug"]
    assert_toast(response, "success", "Event cloned")


def test_non_admin_cannot_unpublish(hx, organizer):
    event = next(e for e in data.EVENTS if e["status"] == "published" and e["chapter"] == "Chennai")
    assert hx.post(f"/admin/events/{event['id']}/unpublish").status_code == 403

