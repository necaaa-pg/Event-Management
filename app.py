"""NEC AA Events — Alumni Association web application (FastAPI + Jinja2)."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import demo_data as data
from necaa_ui import init_jinja, toast_trigger

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="NEC AA Events")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
init_jinja(templates.env, static_prefix="/static")

PER_PAGE = 8
VIEWER = {"id": data.CURRENT_USER_ID}
ROLE_OPTIONS = [[k, r["label"]] for k, r in data.ROLES.items()]
EVENT_TYPES = ["Community", "Social", "Technology", "Career"]
STATUS_LABELS = {
    "open": "Registration open",
    "filling": "Filling fast",
    "registered": "Registered",
    "sold_out": "Sold out",
    "closed": "Registration closed",
    "cancelled": "Cancelled",
    "completed": "Completed",
    "live": "Live now",
}
VALID_TABS = {"dashboard", "calendar", "checkins", "alumni", "notifications", "settings"}
CHAPTER_TONES = {"Chennai": "cyan", "Singapore": "violet", "Bangalore": "green", "Dubai": "amber"}

ALUMNI_COLUMNS = [
    {"key": "name", "label": "Alumnus", "sortable": True, "type": "user", "sub": "email"},
    {"key": "batch", "label": "Batch", "sortable": True, "hide": "sm"},
    {"key": "dept", "label": "Dept.", "sortable": True, "hide": "md"},
    {"key": "chapter", "label": "Chapter", "sortable": True, "hide": "sm"},
    {"key": "focus_group", "label": "Focus group", "sortable": True, "hide": "lg"},
    {"key": "verification", "label": "Verified", "sortable": True, "type": "badge", "tones": {"Verified": "green", "Pending": "amber", "Unverified": "slate"}, "hide": "md"},
    {"key": "role", "label": "Role", "type": "badge", "tones": {"Member": "slate", "Volunteer": "green", "Organizer": "cyan", "Chapter Lead": "violet"}, "hide": "lg"},
    {"key": "status", "label": "Status", "sortable": True, "type": "badge", "tones": {"Active": "green", "Pending": "amber", "Inactive": "slate"}},
]
ALUMNI_FILTERS = [
    {"name": "chapter", "label": "Chapter", "options": data.CHAPTER_NAMES},
    {"name": "dept", "label": "Department", "options": data.DEPARTMENTS, "all": "All departments"},
    {"name": "focus_group", "label": "Focus group", "options": data.FOCUS_GROUPS, "all": "All focus groups"},
    {"name": "verification", "label": "Verification", "options": data.VERIFICATION_STATUSES, "all": "All verification"},
    {"name": "batch", "label": "Batch", "options": [str(y) for y in range(2024, 2007, -1)]},
    {"name": "status", "label": "Status", "options": ["Active", "Pending", "Inactive"]},
]
EVENT_FILTERS = [
    {"name": "chapter", "label": "Chapter", "options": data.CHAPTER_NAMES},
    {"name": "type", "label": "Type", "options": EVENT_TYPES, "all": "All types"},
    {"name": "status", "label": "Registration", "options": [[k, v] for k, v in STATUS_LABELS.items()], "all": "Any registration status"},
]


def render(request: Request, template_name: str, /, status_code: int = 200, headers: dict[str, str] | None = None, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name=template_name, context=ctx, status_code=status_code, headers=headers)


async def _form_dict(request: Request) -> dict[str, str]:
    form = await request.form()
    return {k: v for k, v in form.items() if isinstance(v, str)}


def _nav_groups(chapter: str, viewer: dict | None = None) -> list[dict]:
    perms = viewer.get("permissions", set()) if viewer else set()
    items = [
        {"label": "Dashboard", "href": f"/?tab=dashboard&chapter={chapter}", "icon": "layout-dashboard", "key": "dashboard"},
        {"label": "Calendar", "href": f"/?tab=calendar&chapter={chapter}", "icon": "calendar-days", "key": "calendar"},
        {"label": "My Check-ins", "href": f"/?tab=checkins&chapter={chapter}", "icon": "clipboard-check", "key": "checkins"},
    ]
    if "registrations.view" in perms:
        items.append({"label": "Alumni", "href": f"/?tab=alumni&chapter={chapter}", "icon": "users", "key": "alumni"})
    items.append({"label": "Notifications", "href": f"/?tab=notifications&chapter={chapter}", "icon": "bell", "key": "notifications", "badge": 2})
    if "events.manage" in perms or "users.manage" in perms or "roles.assign" in perms:
        items.append({"label": "Settings", "href": f"/?tab=settings&chapter={chapter}", "icon": "settings", "key": "settings"})
    return [{"title": "Workspace", "items": items}]


def _dashboard_ctx(chapter: str) -> dict:
    today = date.today()
    scoped = [e for e in data.EVENTS if chapter == "Global" or e["chapter"] == chapter]
    upcoming_open = [e for e in scoped if e["date"].date() >= today and e["cap"] > e["reg"]]
    upcoming_all = [e for e in scoped if e["date"].date() >= today]
    today_events = [e for e in scoped if e["date"].date() == today]
    turnout_cap = sum(e["cap"] for e in today_events) or sum(e["cap"] for e in upcoming_open[:1]) or 1
    turnout_checked = sum(e["checked"] for e in today_events)
    turnout_pct = min(100, round(turnout_checked / turnout_cap * 100)) if today_events else 0
    return {
        "upcoming": len(upcoming_open),
        "upcoming_note": "Across all chapters" if chapter == "Global" else f"{chapter} chapter",
        "registrations": sum(e["reg"] for e in upcoming_open),
        "checkins": turnout_checked,
        "slots": sum(max(e["cap"] - e["reg"], 0) for e in upcoming_open),
        "active_events": [(e, data.event_status(e)) for e in (upcoming_open or upcoming_all)[:3]],
        "turnout_pct": turnout_pct,
        "turnout_checked": turnout_checked,
        "turnout_cap": turnout_cap if today_events else 0,
    }


def hx_trigger(*events: tuple[str, object]) -> dict[str, str]:
    return {"HX-Trigger": json.dumps({k: v for k, v in events})}


def toast(kind, title, message=""):
    return ("nec:toast", {"type": kind, "title": title, "message": message})


def events_with_status():
    return [(e, data.event_status(e)) for e in data.EVENTS]


def current_user():
    return next(u for u in data.USERS if u["id"] == VIEWER["id"])


def _alumni_stats(chapter: str) -> dict:
    scoped = [a for a in data.ALUMNI if chapter == "Global" or a["chapter"] == chapter]
    return {
        "total": len(scoped),
        "verified": sum(1 for a in scoped if a["verification"] == "Verified"),
        "pending": sum(1 for a in scoped if a["verification"] == "Pending" or a["status"] == "Pending"),
        "focus_groups": len(data.FOCUS_GROUPS),
        "chapters": len(data.CHAPTER_NAMES),
    }


# ---------------- page ----------------
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    args = request.query_params
    tab = args.get("tab", "dashboard")
    if tab not in VALID_TABS:
        tab = "dashboard"
    chapter = args.get("chapter", "Global")
    if chapter not in {c["name"] for c in data.CHAPTERS}:
        chapter = "Global"
    cal = _calendar(args.get("month"), chapter=chapter)
    users_ctx = _users_ctx()
    filter_args = dict(args)
    if chapter != "Global" and "chapter" not in filter_args:
        filter_args["chapter"] = chapter
    today = date.today()
    today_label = f"{today.strftime('%A')}, {today.day} {today.strftime('%B')} {today.year}"
    return render(
        request,
        "demo/index.html",
        active_tab=tab,
        nav_groups=_nav_groups(chapter, current_user()),
        chapters=data.CHAPTERS,
        active_chapter=chapter,
        today_label=today_label,
        dash=_dashboard_ctx(chapter),
        alumni=_alumni_ctx(filter_args),
        alumni_stats=_alumni_stats(chapter),
        alumni_filters=ALUMNI_FILTERS,
        alumni_columns=ALUMNI_COLUMNS,
        event_filters=EVENT_FILTERS,
        events_ctx=_events_ctx(filter_args),
        cal=cal,
        day_events=_day_events(today.isoformat(), chapter=chapter),
        form=_form_ctx({}, {}),
        all_events=events_with_status(),
        departments=data.DEPARTMENTS,
        **users_ctx,
    )


@app.get("/demo/nav", response_class=HTMLResponse)
def demo_nav(request: Request):
    key = request.query_params.get("active", "dashboard")
    groups = [{"title": "Workspace", "items": [
        {"label": "Dashboard", "href": "/demo/nav?active=dashboard", "icon": "layout-dashboard", "key": "dashboard"},
        {"label": "Calendar", "href": "/demo/nav?active=calendar", "icon": "calendar-days", "key": "calendar", "badge": 4},
        {"label": "My Check-ins", "href": "/demo/nav?active=checkins", "icon": "clipboard-check", "key": "checkins"},
        {"label": "Settings", "href": "/demo/nav?active=settings", "icon": "settings", "key": "settings"}]}]
    return render(request, "partials/nav_preview.html", groups=groups, active=key, chapters=data.CHAPTERS, active_chapter=request.query_params.get("chapter", "Chennai"))


# ---------------- 1. stat cards ----------------
def _stat(key):
    ev = data.EVENTS
    upcoming = [e for e in ev if e["date"].date() >= date.today()]
    today = [e for e in ev if e["date"].date() == date.today()]
    return {
        "events": dict(label="Upcoming Events", value=len(upcoming), note="Across all chapters", icon_name="calendar-days", tone="violet"),
        "registrations": dict(label="Registrations", value=sum(e["reg"] for e in ev), note="Total registrations", icon_name="users", tone="cyan", trend="+12 this week"),
        "checkins": dict(label="Live Check-ins", value=sum(e["checked"] for e in today), note="Checked in today", icon_name="qr-code", tone="green", status="Live", status_tone="green"),
        "slots": dict(label="Open Slots", value=sum(max(e["cap"] - e["reg"], 0) for e in ev), note="Seats remaining", icon_name="ticket", tone="amber"),
    }[key]


@app.get("/demo/stats/{key}", response_class=HTMLResponse)
async def demo_stat(request: Request, key: str):
    if key not in {"events", "registrations", "checkins", "slots"}:
        return Response(status_code=404)
    state = request.query_params.get("state", "ok")
    delay = request.query_params.get("delay")
    if delay:
        await asyncio.sleep(min(float(delay), 3))
    return render(request, "partials/stat.html", key=key, state=state, stat=_stat(key), refresh=30 if key == "checkins" else 0)


@app.get("/demo/stats/{key}/reload", response_class=HTMLResponse)
def demo_stat_reload(request: Request, key: str):
    if key not in {"events", "registrations", "checkins", "slots"}:
        return Response(status_code=404)
    return render(request, "partials/stat.html", key=key, state="loading", stat=_stat(key), refresh=0)


# ---------------- 3/4. alumni table + filters ----------------
def _alumni_ctx(args):
    q = (args.get("q") or "").strip().lower()
    rows = [a for a in data.ALUMNI
            if (not q or q in a["name"].lower() or q in a["email"].lower() or q in a["dept"].lower() or q in a["focus_group"].lower())
            and all(not args.get(f) or str(a[f]) == args.get(f) for f in ("chapter", "dept", "focus_group", "verification", "batch", "status"))]
    sort = args.get("sort") if args.get("sort") in {c["key"] for c in ALUMNI_COLUMNS if c.get("sortable")} else "name"
    direction = "desc" if args.get("dir") == "desc" else "asc"
    rows.sort(key=lambda a: str(a[sort]).lower(), reverse=direction == "desc")
    total = len(rows)
    pages = max(1, -(-total // PER_PAGE))
    page = min(max(int(args.get("page", 1) or 1), 1), pages)
    values = {k: v for k, v in args.items() if k in {"q", "chapter", "dept", "focus_group", "verification", "batch", "status"} and v}
    return {"rows": rows[(page - 1) * PER_PAGE: page * PER_PAGE], "total": total, "page": page, "pages": pages, "sort": sort, "dir": direction, "values": values}


@app.get("/demo/alumni", response_class=HTMLResponse)
async def demo_alumni(request: Request):
    state = request.query_params.get("state", "ok")
    if state == "slow":
        await asyncio.sleep(1.2)
    ctx = _alumni_ctx(request.query_params)
    return render(
        request,
        "partials/alumni_region.html",
        status_code=503 if state == "error" else 200,
        state=state,
        columns=ALUMNI_COLUMNS,
        filters=ALUMNI_FILTERS,
        per_page=PER_PAGE,
        **ctx,
    )


# ---------------- 4. event search ----------------
def _events_ctx(args):
    q = (args.get("q") or "").strip().lower()
    items = []
    for e, st in events_with_status():
        if q and q not in f"{e['title']} {e['venue']} {e['chapter']}".lower():
            continue
        if args.get("chapter") and e["chapter"] != args["chapter"]:
            continue
        if args.get("type") and e["type"] != args["type"]:
            continue
        if args.get("status") and st[0] != args["status"]:
            continue
        items.append((e, st))
    return {"items": items, "values": {k: v for k, v in args.items() if k in {"q", "chapter", "type", "status"} and v}}


@app.post("/demo/alumni/bulk", response_class=HTMLResponse)
async def demo_alumni_bulk(request: Request):
    form = await _form_dict(request)
    action = request.query_params.get("action") or form.get("action")
    ids_raw = form.get("ids") or request.query_params.get("ids") or ""
    ids = {int(x) for x in ids_raw.split(",") if x.strip().isdigit()}
    if not ids:
        return Response(status_code=400)
    if action == "verify":
        if "registrations.view" not in current_user()["permissions"]:
            return Response(status_code=403)
        for a in data.ALUMNI:
            if a["id"] in ids:
                a["verification"] = "Verified"
        msg = f"Marked {len(ids)} alumni as Verified."
    elif action == "remove":
        if "users.manage" not in current_user()["permissions"]:
            return Response(status_code=403)
        data.ALUMNI[:] = [a for a in data.ALUMNI if a["id"] not in ids]
        data.log_audit(current_user()["name"], "Bulk removal", f"{len(ids)} alumni", "Removed selected alumni records")
        msg = f"Removed {len(ids)} selected alumni."
    else:
        return Response(status_code=400)
    ctx = _alumni_ctx(request.query_params)
    return render(
        request,
        "partials/alumni_region.html",
        headers=toast_trigger("success", "Bulk action complete", msg),
        state="ok",
        columns=ALUMNI_COLUMNS,
        filters=ALUMNI_FILTERS,
        per_page=PER_PAGE,
        **ctx,
    )


@app.get("/demo/events", response_class=HTMLResponse)
def demo_events(request: Request):
    return render(request, "partials/events_region.html", filters=EVENT_FILTERS, **_events_ctx(request.query_params))


# ---------------- 5. registration form ----------------
FORM_LABELS = {"full_name": "Full name", "email": "Email address", "mobile": "Mobile number", "batch": "Graduation year", "dept": "Department", "chapter": "Chapter", "guests": "Additional guests", "consent": "Consent"}


def _form_ctx(values, errors):
    return {"values": values, "errors": errors, "labels": FORM_LABELS}


def _validate_registration(v):
    e = {}
    if len(v.get("full_name", "").strip()) < 3:
        e["full_name"] = "Full name is required (at least 3 characters)."
    email = v.get("email", "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        e["email"] = "Enter a valid email address, like name@example.com."
    elif email == "priya.raman@example.com":
        e["email"] = "This email is already registered for the event. Use a different one or contact the chapter."
    if not re.fullmatch(r"\+?[0-9 ]{10,14}", v.get("mobile", "").strip()):
        e["mobile"] = "Enter a 10-digit mobile number."
    if not v.get("batch", "").isdigit() or not 1990 <= int(v["batch"]) <= date.today().year:
        e["batch"] = f"Enter a graduation year between 1990 and {date.today().year}."
    if not v.get("dept"):
        e["dept"] = "Select your department."
    if not v.get("chapter"):
        e["chapter"] = "Select the chapter you will attend with."
    if v.get("guests") and (not v["guests"].isdigit() or int(v["guests"]) > 5):
        e["guests"] = "You can bring up to 5 guests."
    if v.get("consent") != "yes":
        e["consent"] = "Please confirm so we can contact you about this event."
    return e


@app.post("/demo/register", response_class=HTMLResponse)
async def demo_register(request: Request):
    values = await _form_dict(request)
    await asyncio.sleep(0.6)
    errors = _validate_registration(values)
    if errors:
        return render(request, "partials/register_form.html", status_code=422, **_form_ctx(values, errors), departments=data.DEPARTMENTS)
    first = values["full_name"].split()[0]
    return render(
        request,
        "partials/register_success.html",
        headers=hx_trigger(toast("success", "Registration confirmed", f"Thanks {first}! A confirmation is on its way.")),
        name=values["full_name"].strip(),
        guests=int(values.get("guests") or 0),
    )


# ---------------- 6. calendar + event cards ----------------
def _chapter_events(chapter: str = "Global") -> list[dict]:
    if not chapter or chapter == "Global":
        return data.EVENTS
    return [e for e in data.EVENTS if e["chapter"] == chapter]


def _calendar(month: str | None, selected: str = "", chapter: str = "Global"):
    try:
        y, m = (int(x) for x in (month or "").split("-"))
        date(y, m, 1)
    except ValueError:
        y, m = date.today().year, date.today().month
    return data_cal(y, m, selected, chapter)


def data_cal(y, m, selected="", chapter="Global"):
    from necaa_ui import calendar_days
    return calendar_days(y, m, _chapter_events(chapter), selected)


def _day_events(iso: str, chapter: str = "Global"):
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        d = date.today()
    return {"date": d, "items": [(e, data.event_status(e)) for e in _chapter_events(chapter) if e["date"].date() == d]}


@app.get("/demo/calendar/mini", response_class=HTMLResponse)
def demo_mini_calendar(request: Request):
    chapter = request.query_params.get("chapter", "Global")
    return render(request, "partials/mini_calendar.html", cal=_calendar(request.query_params.get("month"), chapter=chapter), active_chapter=chapter)


@app.get("/demo/calendar/week", response_class=HTMLResponse)
def demo_calendar_week(request: Request):
    chapter = request.query_params.get("chapter", "Global")
    scoped = _chapter_events(chapter)
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    week_days = []
    for i in range(7):
        d = monday + timedelta(days=i)
        evs = [e for e in scoped if e["date"].date() == d]
        week_days.append({"date": d, "iso": d.isoformat(), "num": d.day, "is_today": d == today, "events": evs})
    return render(request, "partials/calendar_week.html", week_days=week_days, active_chapter=chapter)


@app.get("/demo/calendar", response_class=HTMLResponse)
def demo_calendar(request: Request):
    chapter = request.query_params.get("chapter", "Global")
    return render(request, "partials/calendar.html", cal=_calendar(request.query_params.get("month"), chapter=chapter), active_chapter=chapter)


@app.get("/demo/events/{event_id}/detail", response_class=HTMLResponse)
def demo_event_detail(request: Request, event_id: int):
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        return Response(status_code=404)
    return render(request, "partials/event_detail.html", event=e, status=data.event_status(e), viewer=current_user())


@app.post("/demo/events/{event_id}/cancel")
def demo_event_cancel(event_id: int):
    if "events.manage" not in current_user()["permissions"]:
        return Response(status_code=403)
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        return Response(status_code=404)
    e["cancelled"] = True
    data.log_audit(current_user()["name"], "Event cancelled", e["title"], f"Cancelled {e['chapter']} chapter event")
    headers = {"HX-Refresh": "true", **toast_trigger("warning", "Event cancelled", f"{e['title']} is now marked cancelled.")}
    return Response(content="", status_code=200, headers=headers)


@app.get("/demo/events/{event_id}/edit", response_class=HTMLResponse)
def demo_event_edit_form(request: Request, event_id: int):
    if "events.manage" not in current_user()["permissions"]:
        return Response(status_code=403)
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        return Response(status_code=404)
    return render(request, "partials/edit_event_form.html", event=e, values={}, errors={})


@app.post("/demo/events/{event_id}/edit", response_class=HTMLResponse)
async def demo_event_edit(request: Request, event_id: int):
    if "events.manage" not in current_user()["permissions"]:
        return Response(status_code=403)
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        return Response(status_code=404)
    v = await _form_dict(request)
    errors = {}
    if len(v.get("title", "").strip()) < 3:
        errors["title"] = "Enter an event title (at least 3 characters)."
    if len(v.get("venue", "").strip()) < 3:
        errors["venue"] = "Enter a venue."
    if not v.get("cap", "").isdigit() or not e["reg"] <= int(v["cap"]) <= 2000:
        errors["cap"] = f"Capacity must be between {e['reg']} and 2000."
    dl = None
    if v.get("deadline"):
        try:
            dl = datetime.fromisoformat(f"{v['deadline']}T23:59:00")
        except ValueError:
            errors["deadline"] = "Enter a valid deadline date."
    if errors:
        return render(request, "partials/edit_event_form.html", status_code=422, event=e, values=v, errors=errors)
    e["title"] = v["title"].strip()
    e["short"] = e["title"][:16]
    e["venue"] = v["venue"].strip()
    e["cap"] = int(v["cap"])
    if dl:
        e["deadline"] = dl
    data.log_audit(current_user()["name"], "Event updated", e["title"], f"Updated venue/capacity ({e['cap']} seats)")
    headers = {"HX-Refresh": "true", **hx_trigger(toast("success", "Event updated", f"{e['title']} changes have been saved."), ("nec:modal-close", "edit-event-modal"))}
    return Response(content="", status_code=200, headers=headers)


@app.get("/demo/calendar/day/{iso}", response_class=HTMLResponse)
def demo_calendar_day(request: Request, iso: str):
    chapter = request.query_params.get("chapter", "Global")
    return render(request, "partials/day_events.html", day_events=_day_events(iso, chapter=chapter))


@app.post("/demo/events/{event_id}/register", response_class=HTMLResponse)
async def demo_event_register(request: Request, event_id: int):
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        return Response(status_code=404)
    if request.query_params.get("waitlist"):
        return Response(status_code=204, headers=toast_trigger("info", "Added to the waitlist", f"We'll email you if a seat opens for {e['title']}."))
    await asyncio.sleep(0.5)
    if e["reg"] < e["cap"] and event_id not in data.REGISTERED_EVENT_IDS:
        e["reg"] += 1
        data.REGISTERED_EVENT_IDS.add(event_id)
    return render(
        request,
        "partials/event_card.html",
        headers=toast_trigger("success", "You're registered", f"{e['title']} · {e['date'].day} {e['date'].strftime('%b')}"),
        event=e,
        status=data.event_status(e),
        compact=request.query_params.get("compact", "1") == "1",
        prefix=request.query_params.get("prefix", "event"),
    )


# ---------------- 7. modals ----------------
@app.get("/demo/events/new", response_class=HTMLResponse)
def demo_new_event_form(request: Request):
    return render(
        request,
        "partials/new_event_form.html",
        values={},
        errors={},
        chapters=data.CHAPTER_NAMES,
        event_types=EVENT_TYPES,
        default_date=date.today().isoformat(),
    )


@app.post("/demo/events/new", response_class=HTMLResponse)
async def demo_new_event(request: Request):
    if "events.create" not in current_user()["permissions"]:
        return Response(status_code=403)
    v = await _form_dict(request)
    errors = {}
    if len(v.get("title", "").strip()) < 3:
        errors["title"] = "Enter an event title (at least 3 characters)."
    if v.get("chapter") not in data.CHAPTER_NAMES:
        errors["chapter"] = "Select a chapter."
    if v.get("type") not in EVENT_TYPES:
        errors["type"] = "Select an event category."
    try:
        ev_date = datetime.fromisoformat(f"{v.get('date', '')}T09:00:00")
    except ValueError:
        ev_date = None
        errors["date"] = "Choose a valid event date."
    if len(v.get("venue", "").strip()) < 3:
        errors["venue"] = "Enter a venue."
    if not v.get("cap", "").isdigit() or not 10 <= int(v["cap"]) <= 2000:
        errors["cap"] = "Enter a capacity between 10 and 2000."
    if errors:
        return render(
            request,
            "partials/new_event_form.html",
            status_code=422,
            values=v,
            errors=errors,
            chapters=data.CHAPTER_NAMES,
            event_types=EVENT_TYPES,
            default_date=date.today().isoformat(),
        )
    new_id = max(e["id"] for e in data.EVENTS) + 1
    title = v["title"].strip()
    data.EVENTS.insert(0, {
        "id": new_id,
        "title": title,
        "short": title[:16],
        "chapter": v["chapter"],
        "type": v["type"],
        "venue": v["venue"].strip(),
        "online_url": "",
        "organizer": current_user()["name"],
        "description": f"{v['type']} gathering hosted by the {v['chapter']} chapter.",
        "date": ev_date,
        "deadline": ev_date,
        "cap": int(v["cap"]),
        "reg": 1,
        "checked": 0,
        "image": "",
        "tone": CHAPTER_TONES.get(v["chapter"], "indigo"),
        "cancelled": False,
    })
    data.log_audit(current_user()["name"], "Event created", title, f"Published in {v['chapter']} ({v['cap']} seats)")
    headers = {"HX-Refresh": "true", **hx_trigger(toast("success", "Event published", f"{title} has been added to {v['chapter']}."), ("nec:modal-close", "new-event-modal"))}
    return Response(content="", status_code=200, headers=headers)


@app.get("/demo/checkin/quick", response_class=HTMLResponse)
def demo_quick_checkin_form(request: Request):
    opts = [[str(e["id"]), f"{e['title']} ({e['chapter']})"] for e in data.EVENTS if e["date"].date() >= date.today()]
    return render(request, "partials/quick_checkin_form.html", values={}, errors={}, event_options=opts, default_event_id=opts[0][0] if opts else "")


@app.post("/demo/checkin/quick", response_class=HTMLResponse)
async def demo_quick_checkin(request: Request):
    v = await _form_dict(request)
    opts = [[str(e["id"]), f"{e['title']} ({e['chapter']})"] for e in data.EVENTS if e["date"].date() >= date.today()]
    errors = {}
    ev = next((e for e in data.EVENTS if str(e["id"]) == v.get("event_id")), None)
    if not ev:
        errors["event_id"] = "Select an event."
    if len(v.get("attendee", "").strip()) < 2:
        errors["attendee"] = "Enter an attendee name or pass ID."
    if errors:
        return render(request, "partials/quick_checkin_form.html", status_code=422, values=v, errors=errors, event_options=opts, default_event_id=opts[0][0] if opts else "")
    ev["checked"] += 1
    headers = {"HX-Refresh": "true", **hx_trigger(toast("success", "Checked in", f"{v['attendee'].strip()} checked in for {ev['title']}."), ("nec:modal-close", "quick-checkin-modal"))}
    return Response(content="", status_code=200, headers=headers)


@app.get("/demo/export/registrations")
def demo_export_registrations():
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Event", "Chapter", "Date", "Venue", "Registered", "Capacity", "Checked In"])
    for e in data.EVENTS:
        writer.writerow([e["title"], e["chapter"], e["date"].strftime("%Y-%m-%d %H:%M"), e["venue"], e["reg"], e["cap"], e["checked"]])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=necaa-registrations.csv"},
    )


@app.post("/demo/viewer/{uid}")
def switch_viewer(uid: int):
    if any(u["id"] == uid for u in data.USERS):
        VIEWER["id"] = uid
    return Response(content="", status_code=200, headers={"HX-Refresh": "true"})


@app.get("/demo/register/form", response_class=HTMLResponse)
def demo_register_form(request: Request):
    return render(request, "partials/register_form.html", **_form_ctx({}, {}), departments=data.DEPARTMENTS)


@app.get("/demo/modal/invite", response_class=HTMLResponse)
def demo_invite_form(request: Request):
    return render(request, "partials/invite_form.html", values={}, errors={}, role_options=ROLE_OPTIONS)


@app.post("/demo/invite", response_class=HTMLResponse)
async def demo_invite(request: Request):
    v = await _form_dict(request)
    errors = {}
    if len(v.get("name", "").strip()) < 3:
        errors["name"] = "Enter the person's full name."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v.get("email", "")):
        errors["email"] = "Enter a valid email address."
    if not v.get("role"):
        errors["role"] = "Choose a role for this user."
    if errors:
        return render(request, "partials/invite_form.html", status_code=422, values=v, errors=errors, role_options=ROLE_OPTIONS)
    data.log_audit(current_user()["name"], "Invitation sent", v["name"].strip(), f"Invited as {data.ROLES.get(v['role'], {}).get('label', v['role'])}")
    headers = hx_trigger(toast("success", "Invitation sent", f"{v['name'].strip()} will receive an email at {v['email']}."), ("nec:modal-close", "invite-user"))
    return Response(content="", status_code=200, headers=headers)


@app.delete("/demo/alumni/{alumnus_id}")
def demo_remove(alumnus_id: int):
    if "users.manage" not in current_user()["permissions"] and "events.manage" not in current_user()["permissions"]:
        return Response(status_code=403)
    a = next((x for x in data.ALUMNI if x["id"] == alumnus_id), None)
    if a:
        data.ALUMNI[:] = [x for x in data.ALUMNI if x["id"] != alumnus_id]
        data.log_audit(current_user()["name"], "Alumnus removed", a["name"], f"Removed from {a['chapter']} chapter")
    return Response(status_code=204, headers=toast_trigger("success", "Removed from chapter", f"{a['name'] if a else 'Alumnus'} was removed from the chapter."))


# ---------------- 8. notifications ----------------
TOASTS = {
    "success": ("Registration saved", "Priya Raman is confirmed for Walk & Talk 2026."),
    "error": ("Couldn't send the email", "The mail server didn't respond. Try again in a minute."),
    "warning": ("Seats are almost gone", "Only 12 seats are left for Walk & Talk 2026."),
    "info": ("Check-in opens at 8:30 AM", "Volunteers should arrive by 8:00 AM."),
}


@app.post("/demo/toast/{kind}")
def demo_toast(kind: str):
    if kind not in TOASTS:
        return Response(status_code=404)
    return Response(status_code=204, headers=toast_trigger(kind, *TOASTS[kind]))


# ---------------- 9. users & roles ----------------
def _users_ctx(uq: str = "", urole: str = ""):
    q = uq.strip().lower()
    filtered = [
        u for u in data.USERS
        if (not q or q in u["name"].lower() or q in u["email"].lower() or q in u["chapter"].lower())
        and (not urole or u["role"] == urole)
    ]
    return {
        "users": data.USERS,
        "filtered_users": filtered,
        "uq": uq,
        "urole": urole,
        "roles": data.ROLES,
        "permissions": data.PERMISSIONS,
        "viewer": current_user(),
        "viewers": [u for u in data.USERS if u["id"] in (1, 2, 3)],
        "audit_log": data.AUDIT_LOG,
    }


@app.get("/demo/users", response_class=HTMLResponse)
def demo_users_list(request: Request):
    return render(request, "partials/users_region.html", **_users_ctx(request.query_params.get("uq", ""), request.query_params.get("urole", "")))


@app.post("/demo/users/viewer/{uid}", response_class=HTMLResponse)
def demo_viewer(request: Request, uid: int):
    if any(u["id"] == uid for u in data.USERS):
        VIEWER["id"] = uid
    return render(request, "partials/users_region.html", **_users_ctx())


@app.put("/demo/users/{uid}/role", response_class=HTMLResponse)
async def demo_role(request: Request, uid: int):
    user = next((u for u in data.USERS if u["id"] == uid), None)
    v = await _form_dict(request)
    role = v.get("role")
    if not user or role not in data.ROLES or "roles.assign" not in current_user()["permissions"]:
        return Response(status_code=403)
    user["role"], user["permissions"] = role, set(data.ROLES[role]["perms"])
    data.log_audit(current_user()["name"], "Role assigned", user["name"], f"Set role to {data.ROLES[role]['label']}")
    return render(
        request,
        "partials/user_card.html",
        headers=toast_trigger("success", "Role updated", f"{user['name']} is now {data.ROLES[role]['label']}."),
        user=user,
        **_users_ctx(),
        oob=True,
    )


@app.post("/demo/users/{uid}/status", response_class=HTMLResponse)
async def demo_user_status(request: Request, uid: int):
    user = next((u for u in data.USERS if u["id"] == uid), None)
    v = await _form_dict(request)
    status = v.get("status")
    if not user or status not in {"active", "inactive", "suspended"} or "users.manage" not in current_user()["permissions"]:
        return Response(status_code=403)
    user["status"] = status
    data.log_audit(current_user()["name"], "Status updated", user["name"], f"Changed account status to {status.capitalize()}")
    return render(
        request,
        "partials/user_card.html",
        headers=toast_trigger("success", "Account updated", f"{user['name']} is now {status}."),
        user=user,
        **_users_ctx(),
        oob=True,
    )


@app.post("/demo/users/{uid}/scope", response_class=HTMLResponse)
async def demo_user_scope(request: Request, uid: int):
    user = next((u for u in data.USERS if u["id"] == uid), None)
    v = await _form_dict(request)
    scope = (v.get("scope") or "").strip()
    if not user or not scope or "roles.assign" not in current_user()["permissions"]:
        return Response(status_code=403)
    user["scope"] = scope
    data.log_audit(current_user()["name"], "Scope updated", user["name"], f"Set access scope to {scope}")
    return render(
        request,
        "partials/user_card.html",
        headers=toast_trigger("success", "Scope updated", f"Updated access scope for {user['name']}."),
        user=user,
        **_users_ctx(),
        oob=True,
    )


@app.post("/demo/users/{uid}/permissions/{perm}", response_class=HTMLResponse)
def demo_permission(request: Request, uid: int, perm: str):
    user = next((u for u in data.USERS if u["id"] == uid), None)
    if not user or perm not in {p[0] for p in data.PERMISSIONS} or "users.manage" not in current_user()["permissions"]:
        return Response(status_code=403)
    user["permissions"] ^= {perm}
    state_label = "granted" if perm in user["permissions"] else "revoked"
    data.log_audit(current_user()["name"], "Permission updated", user["name"], f"{perm} {state_label}")
    return render(request, "partials/permissions.html", user=user, **_users_ctx())


# ---------------- F2 Phase 3A: Public Event Check-in (Demo Mode) ----------------
import checkin_service as _checkin_svc
from demo_checkin_store import DEMO_CHECKIN_STORE as _CHECKIN_STORE


def _event_status_badge(event: dict | None, code: str) -> tuple[str, str, str]:
    if not event or code == "event_missing":
        return "missing", "Not found", "red"
    if code == "event_archived":
        return "archived", "Archived", "slate"
    if code == "checkin_off":
        return "paused", "Paused", "amber"
    if code == "window_closed":
        return "closed", "Window closed", "slate"
    return "open", "Check-in open", "green"


@app.get("/e/{slug}/checkin", response_class=HTMLResponse)
def public_checkin_page(request: Request, slug: str):
    event = _CHECKIN_STORE.get_event_by_slug(slug)
    allowed, avail_code = _checkin_svc.check_event_availability(event)
    status_key, status_label, status_tone = _event_status_badge(event, avail_code)
    if allowed:
        flow_ctx = {
            "state": "lookup",
            "isd_options": _checkin_svc.ISD_OPTIONS,
            "selected_isd": event["default_isd_code"],
            "entered_mobile": "",
            "error_message": "",
            "error_code": "",
        }
        page_status = 200
    else:
        msg, http_status, _ = _checkin_svc.MESSAGES[avail_code]
        titles = {
            "event_missing": "Event not found",
            "event_archived": "Event archived",
            "checkin_off": "Check-in paused",
            "window_closed": "Check-in not open",
        }
        flow_ctx = {
            "state": "unavailable",
            "code": avail_code,
            "title": titles.get(avail_code, "Check-in unavailable"),
            "error_message": msg,
        }
        page_status = 404 if avail_code == "event_missing" else 200
    return render(
        request,
        "public/checkin.html",
        status_code=page_status,
        event=event,
        status_key=status_key,
        status_label=status_label,
        status_tone=status_tone,
        **flow_ctx,
    )


@app.post("/e/{slug}/checkin/lookup", response_class=HTMLResponse)
async def public_checkin_lookup(request: Request, slug: str):
    form = await request.form()
    isd_code = str(form.get("isd_code") or "")
    mobile = str(form.get("mobile") or "")
    outcome = _checkin_svc.lookup_registration(_CHECKIN_STORE, slug, isd_code, mobile)
    headers = {"X-Checkin-Code": outcome.code}
    if not outcome.ok:
        if outcome.code in ("event_missing", "event_archived", "checkin_off", "window_closed"):
            titles = {
                "event_missing": "Event not found",
                "event_archived": "Event archived",
                "checkin_off": "Check-in paused",
                "window_closed": "Check-in not open",
            }
            return render(
                request,
                "public/partials/checkin_flow.html",
                status_code=422,
                headers=headers,
                state="unavailable",
                code=outcome.code,
                title=titles.get(outcome.code, "Check-in unavailable"),
                error_message=outcome.message,
                event=outcome.event,
            )
        return render(
            request,
            "public/partials/checkin_flow.html",
            status_code=422,
            headers=headers,
            state="lookup",
            event=outcome.event,
            isd_options=_checkin_svc.ISD_OPTIONS,
            selected_isd=isd_code,
            entered_mobile=mobile,
            error_message=outcome.message,
            error_code=outcome.code,
        )
    return render(
        request,
        "public/partials/checkin_flow.html",
        headers=headers,
        state="choices",
        event=outcome.event,
        registration=outcome.registration,
        choices=outcome.choices,
        normalized_isd=outcome.normalized_isd,
        normalized_mobile=outcome.normalized_mobile,
        selected_choice_ids=[],
        error_message="",
        error_code="",
    )


@app.post("/e/{slug}/checkin", response_class=HTMLResponse)
async def public_checkin_submit(request: Request, slug: str):
    form = await request.form()
    isd_code = str(form.get("isd_code") or "")
    mobile = str(form.get("mobile") or "")
    raw_choices = [str(v) for v in form.getlist("choice_ids")]
    outcome = _checkin_svc.submit_checkin(
        _CHECKIN_STORE, slug, isd_code, mobile, raw_choices
    )
    headers = {"X-Checkin-Code": outcome.code}
    if not outcome.ok:
        if outcome.code in ("choice_full", "too_many_picks", "choice_invalid") and outcome.event:
            # Reload current verified context + refreshed remaining seats for friendly retry.
            refreshed = _checkin_svc.lookup_registration(_CHECKIN_STORE, slug, isd_code, mobile)
            if refreshed.ok:
                return render(
                    request,
                    "public/partials/checkin_flow.html",
                    status_code=422,
                    headers=headers,
                    state="choices",
                    event=refreshed.event,
                    registration=refreshed.registration,
                    choices=refreshed.choices,
                    normalized_isd=refreshed.normalized_isd,
                    normalized_mobile=refreshed.normalized_mobile,
                    selected_choice_ids=raw_choices,
                    error_message=outcome.message,
                    error_code=outcome.code,
                )
        if outcome.code in ("event_missing", "event_archived", "checkin_off", "window_closed"):
            titles = {
                "event_missing": "Event not found",
                "event_archived": "Event archived",
                "checkin_off": "Check-in paused",
                "window_closed": "Check-in not open",
            }
            return render(
                request,
                "public/partials/checkin_flow.html",
                status_code=422,
                headers=headers,
                state="unavailable",
                code=outcome.code,
                title=titles.get(outcome.code, "Check-in unavailable"),
                error_message=outcome.message,
                event=outcome.event,
            )
        return render(
            request,
            "public/partials/checkin_flow.html",
            status_code=422,
            headers=headers,
            state="lookup",
            event=outcome.event,
            isd_options=_checkin_svc.ISD_OPTIONS,
            selected_isd=isd_code,
            entered_mobile=mobile,
            error_message=outcome.message,
            error_code=outcome.code,
        )

    headers.update(toast_trigger("success", "Checked in", f"Welcome to {outcome.event['title']}!"))
    return render(
        request,
        "public/partials/checkin_flow.html",
        headers=headers,
        state="success",
        event=outcome.event,
        registration=outcome.registration,
        checkin=outcome.checkin,
        selected_choices=outcome.selected_choices,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=5000, reload=True)
