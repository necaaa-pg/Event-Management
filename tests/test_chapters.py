"""A1 chapter administration coverage."""

from copy import deepcopy

import pytest

import app
import demo_data as data
from tests.helpers import assert_no_external_assets, assert_toast, assert_unique_ids


@pytest.fixture(autouse=True)
def chapter_state():
    chapters = deepcopy(data.CHAPTERS)
    names = list(data.CHAPTER_NAMES)
    yield
    data.CHAPTERS[:] = chapters
    data.CHAPTER_NAMES[:] = names
    app.VIEWER["id"] = data.CURRENT_USER_ID


def valid_chapter(name="Colombo"):
    return {
        "name": name,
        "country": "Sri Lanka",
        "city": "Colombo",
        "timezone": "Asia/Colombo",
        "default_isd_code": "+94",
        "contact_name": "Nila Perera",
        "contact_whatsapp": "+9000000094",
        "contact_email": "nila.perera@example.com",
    }


def test_chapter_create_updates_filters_and_audit(hx, super_admin):
    response = hx.post("/admin/chapters/new", data=valid_chapter())
    assert response.status_code == 200
    chapter = next(c for c in data.CHAPTERS if c["name"] == "Colombo")
    assert chapter["id"] > 5 and chapter["code"] and chapter["is_active"] is True
    assert "Colombo" in data.CHAPTER_NAMES
    assert any(f["options"] is data.CHAPTER_NAMES for f in app.ALUMNI_FILTERS + app.EVENT_FILTERS)
    assert data.AUDIT_LOG[0]["action"] == "Chapter created"
    assert_toast(response, "success")
    assert "nec:modal-close" in response.headers["HX-Trigger"]


@pytest.mark.parametrize("field", ("name", "country", "city", "timezone", "default_isd_code", "contact_name", "contact_whatsapp", "contact_email"))
def test_required_chapter_fields(field, hx, super_admin):
    values = valid_chapter()
    values[field] = "   "
    response = hx.post("/admin/chapters/new", data=values)
    assert response.status_code == 422
    assert field.replace("_", " ") in response.text.lower() or field in response.text


@pytest.mark.parametrize("isd", ("91", "+", "+ab", "+12345"))
def test_bad_isd_is_rejected(isd, hx, super_admin):
    values = valid_chapter()
    values["default_isd_code"] = isd
    assert hx.post("/admin/chapters/new", data=values).status_code == 422


def test_timezone_duplicate_and_escaping(hx, super_admin):
    values = valid_chapter()
    values["timezone"] = "Mars/Colombo"
    assert hx.post("/admin/chapters/new", data=values).status_code == 422
    values = valid_chapter("chennai")
    assert hx.post("/admin/chapters/new", data=values).status_code == 422
    values = valid_chapter("Escaped")
    values["contact_name"] = "<b>Contact</b>"
    assert hx.post("/admin/chapters/new", data=values).status_code == 200
    page = hx.get("/admin/chapters")
    assert "&lt;b&gt;Contact&lt;/b&gt;" in page.text
    assert_no_external_assets(page.text)
    assert_unique_ids(page.text)


def test_edit_preserves_name_and_audits(hx, super_admin):
    response = hx.post("/admin/chapters/2/edit", data={**valid_chapter("Not used"), "city": "Madras"})
    assert response.status_code == 200
    chapter = next(c for c in data.CHAPTERS if c["id"] == 2)
    assert chapter["name"] == "Chennai"
    assert chapter["city"] == "Madras"
    assert data.AUDIT_LOG[0]["action"] == "Chapter updated"


def test_deactivation_rules_and_active_filters(hx, super_admin):
    refused = hx.post("/admin/chapters/2/deactivate")
    assert refused.status_code == 422
    assert "still has events" in refused.headers["HX-Trigger"]
    assert next(c for c in data.CHAPTERS if c["id"] == 2)["is_active"] is True
    assert hx.post("/admin/chapters/1/deactivate").status_code == 422
    created = hx.post("/admin/chapters/new", data=valid_chapter())
    assert created.status_code == 200
    new_id = next(c["id"] for c in data.CHAPTERS if c["name"] == "Colombo")
    assert hx.post(f"/admin/chapters/{new_id}/deactivate").status_code == 200
    assert "Colombo" not in data.CHAPTER_NAMES
    assert 'href="/?tab=dashboard&amp;chapter=Colombo"' not in hx.get("/").text
    assert data.AUDIT_LOG[0]["action"] == "Chapter deactivated"


@pytest.mark.parametrize("role", ("organizer", "volunteer", "member", "admin"))
def test_only_global_admin_can_access_chapter_routes(hx, as_viewer, role):
    as_viewer(role)
    assert hx.get("/admin/chapters").status_code == 403
    assert hx.get("/admin/chapters/new").status_code == 403
    assert hx.post("/admin/chapters/new", data=valid_chapter()).status_code == 403
    assert hx.get("/admin/chapters/2/edit").status_code == 403
    assert hx.post("/admin/chapters/2/edit", data=valid_chapter()).status_code == 403
    assert hx.post("/admin/chapters/2/deactivate").status_code == 403


def test_chapters_link_is_super_admin_only(hx, as_viewer, super_admin):
    as_viewer("admin")
    assert "/admin/chapters" not in hx.get("/?tab=settings").text
    as_viewer("super_admin")
    assert "/admin/chapters" in hx.get("/?tab=settings").text

