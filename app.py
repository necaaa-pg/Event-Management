"""NEC AA Events — Alumni Association web application (FastAPI + Jinja2)."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import demo_data as data
from necaa_ui import can, init_jinja, toast_trigger
from event_logic import ALLOWED_MOVES, PRESETS, default_checkin_window, fmt_tz, move_status, unique_slug, validate_event
from exceptions import CheckinError, ConflictError, DomainError, NotFoundError, ScopeDeniedError
from logging_setup import configure_logging, set_log_context
from messages import GENERIC, MESSAGES

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="NEC AA Events")
logger = logging.getLogger(__name__)
configure_logging()
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
init_jinja(templates.env, static_prefix="/static")
templates.env.globals["fmt_tz"] = fmt_tz


def _is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request", "").lower() == "true"


def _wants_html(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "")


def _error_title(code: str) -> str:
    if code == "out_of_scope":
        return "Not allowed"
    if code in {"event_missing", "page_missing", "member_missing", "user_missing"}:
        return "Not found"
    if code == "invalid_input":
        return "Please check the details"
    return "Couldn’t complete that"


def _log_refusal(exc: DomainError, request: Request) -> None:
    context = " ".join(f"{key}={value}" for key, value in exc.context.items())
    logger.log(exc.log_level, "refused code=%s status=%s route=%s%s", exc.code, exc.http_status, request.url.path, f" {context}" if context else "")


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    event_match = re.search(r"/events/(\d+)", request.url.path)
    user = next((u for u in data.USERS if u["id"] == VIEWER["id"]), None)
    set_log_context(event=event_match.group(1) if event_match else "-", user=f"{user['id']}:{user['role']}" if user else "-")
    started = asyncio.get_running_loop().time()
    response = await call_next(request)
    duration = round((asyncio.get_running_loop().time() - started) * 1000, 2)
    level = logging.DEBUG if request.url.path.startswith("/static/") else logging.INFO
    logger.log(level, "%s %s %s %.2fms", request.method, request.url.path, response.status_code, duration)
    return response


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError):
    _log_refusal(exc, request)
    if _is_htmx(request):
        return Response(status_code=exc.http_status, headers=toast_trigger("error", _error_title(exc.code), exc.public_message, code=exc.code))
    if _wants_html(request) or request.headers.get("accept", "") in {"", "*/*"}:
        return render(request, "error.html", status_code=exc.http_status, message=exc.public_message)
    return PlainTextResponse(exc.public_message, status_code=exc.http_status)


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    logger.exception("unexpected failure route=%s", request.url.path)
    if _is_htmx(request):
        return Response(status_code=500, headers=toast_trigger("error", "Couldn’t complete that", GENERIC, code="unexpected_error"))
    if _wants_html(request) or request.headers.get("accept", "") in {"", "*/*"}:
        return render(request, "error.html", status_code=500, message=GENERIC)
    return PlainTextResponse(GENERIC, status_code=500)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return await domain_error_handler(request, NotFoundError("page_missing"))
    if exc.status_code == 405:
        return await domain_error_handler(request, DomainError("invalid_input", "That action is not available.", level=logging.INFO))
    return await domain_error_handler(request, DomainError("invalid_input", status_code_message := "Please check the details and try again.", level=logging.INFO))


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    path_error = any(error.get("loc", ())[0] == "path" for error in exc.errors())
    return await domain_error_handler(request, NotFoundError("page_missing") if path_error else DomainError("invalid_input"))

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
TIMEZONES = ["Asia/Kolkata", "Asia/Singapore", "Asia/Dubai", "Asia/Colombo", "Europe/London", "Europe/Paris", "America/New_York", "America/Chicago", "America/Los_Angeles", "Australia/Sydney", "UTC"]
CHAPTER_COLORS = [c["color"] for c in data.CHAPTERS]
CHAPTER_FIELDS = ("name", "country", "city", "timezone", "default_isd_code", "contact_name", "contact_whatsapp", "contact_email")
CHAPTER_LABELS = {"name": "Chapter name", "country": "Country", "city": "City", "timezone": "Timezone", "default_isd_code": "Default country code", "contact_name": "Contact name", "contact_whatsapp": "WhatsApp number", "contact_email": "Contact email"}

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
    if "settings.edit" in perms:
        items.append({"label": "Chapters", "href": "/admin/chapters", "icon": "settings", "key": "chapters"})
    if "events.create" in perms or "events.manage" in perms:
        items.append({"label": "Events admin", "href": "/admin/events", "icon": "calendar-check", "key": "events-admin"})
    return [{"title": "Workspace", "items": items}]


def _dashboard_ctx(chapter: str) -> dict:
    today = date.today()
    scoped = [e for e in data.EVENTS if e.get("status", "published") == "published" and (chapter == "Global" or e["chapter"] == chapter)]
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
    return [(e, data.event_status(e)) for e in data.EVENTS if e.get("status", "published") == "published"]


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
    if chapter not in {"Global", *data.CHAPTER_NAMES}:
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
        chapters=[c for c in data.CHAPTERS if c["is_active"]],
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
    return render(request, "partials/nav_preview.html", groups=groups, active=key, chapters=[c for c in data.CHAPTERS if c["is_active"]], active_chapter=request.query_params.get("chapter", "Chennai"))


# ---------------- 1. stat cards ----------------
def _stat(key):
    ev = [e for e in data.EVENTS if e.get("status", "published") == "published"]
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
        raise NotFoundError("page_missing")
    state = request.query_params.get("state", "ok")
    if state not in {"ok", "slow", "empty", "error"}:
        raise DomainError("invalid_input")
    delay = request.query_params.get("delay")
    if delay:
        try:
            await asyncio.sleep(min(float(delay), 3))
        except ValueError:
            raise DomainError("invalid_input")
    return render(request, "partials/stat.html", key=key, state=state, stat=_stat(key), refresh=30 if key == "checkins" else 0)


@app.get("/demo/stats/{key}/reload", response_class=HTMLResponse)
def demo_stat_reload(request: Request, key: str):
    if key not in {"events", "registrations", "checkins", "slots"}:
        raise NotFoundError("page_missing")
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
        raise DomainError("invalid_input")
    if action == "verify":
        if "registrations.view" not in current_user()["permissions"]:
            raise ScopeDeniedError("out_of_scope")
        if not all(any(a["id"] == item_id for a in data.ALUMNI) for item_id in ids):
            raise NotFoundError("member_missing")
        for a in data.ALUMNI:
            if a["id"] in ids:
                a["verification"] = "Verified"
        msg = f"Marked {len(ids)} alumni as Verified."
    elif action == "remove":
        if "users.manage" not in current_user()["permissions"]:
            raise ScopeDeniedError("out_of_scope")
        if not all(any(a["id"] == item_id for a in data.ALUMNI) for item_id in ids):
            raise NotFoundError("member_missing")
        data.ALUMNI[:] = [a for a in data.ALUMNI if a["id"] not in ids]
        data.log_audit(current_user()["name"], "Bulk removal", f"{len(ids)} alumni", "Removed selected alumni records")
        msg = f"Removed {len(ids)} selected alumni."
    else:
        raise DomainError("invalid_input")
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
    published = [e for e in data.EVENTS if e.get("status", "published") == "published"]
    if not chapter or chapter == "Global":
        return published
    return [e for e in published if e["chapter"] == chapter]


def _calendar(month: str | None, selected: str = "", chapter: str = "Global"):
    try:
        y, m = (int(x) for x in (month or "").split("-"))
        date(y, m, 1)
    except ValueError:
        logger.debug("ignored invalid calendar month=%s; using today", month)
        y, m = date.today().year, date.today().month
    return data_cal(y, m, selected, chapter)


def data_cal(y, m, selected="", chapter="Global"):
    from necaa_ui import calendar_days
    return calendar_days(y, m, _chapter_events(chapter), selected)


def _day_events(iso: str, chapter: str = "Global"):
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        logger.debug("ignored invalid calendar day; using today")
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
        raise NotFoundError("event_missing", event_id=event_id)
    if e.get("status", "published") != "published":
        user = current_user()
        if not (can(user, "events.manage") and (user["chapter"] == "Global" or user["chapter"] == e["chapter"])):
            raise NotFoundError("event_missing", event_id=event_id)
    return render(request, "partials/event_detail.html", event=e, status=data.event_status(e), viewer=current_user())


@app.post("/demo/events/{event_id}/cancel")
def demo_event_cancel(event_id: int):
    if "events.manage" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        raise NotFoundError("event_missing", event_id=event_id)
    e["cancelled"] = True
    data.log_audit(current_user()["name"], "Event cancelled", e["title"], f"Cancelled {e['chapter']} chapter event")
    headers = {"HX-Refresh": "true", **toast_trigger("warning", "Event cancelled", f"{e['title']} is now marked cancelled.")}
    return Response(content="", status_code=200, headers=headers)


@app.get("/demo/events/{event_id}/edit", response_class=HTMLResponse)
def demo_event_edit_form(request: Request, event_id: int):
    if "events.manage" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        raise NotFoundError("event_missing", event_id=event_id)
    return render(request, "partials/edit_event_form.html", event=e, values={}, errors={})


@app.post("/demo/events/{event_id}/edit", response_class=HTMLResponse)
async def demo_event_edit(request: Request, event_id: int):
    if "events.manage" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    e = next((x for x in data.EVENTS if x["id"] == event_id), None)
    if not e:
        raise NotFoundError("event_missing", event_id=event_id)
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
        raise NotFoundError("event_missing", event_id=event_id)
    if e.get("cancelled"):
        raise ConflictError("event_cancelled", event_id=event_id)
    if e.get("status") in {"closed", "completed"} or (e.get("deadline") and e["deadline"].date() < date.today()):
        raise ConflictError("registration_closed", event_id=event_id)
    if event_id in data.REGISTERED_EVENT_IDS:
        raise ConflictError("already_registered", event_id=event_id)
    if e["reg"] >= e["cap"] and not request.query_params.get("waitlist"):
        raise ConflictError("event_full", event_id=event_id)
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
        raise ScopeDeniedError("out_of_scope")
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
        "cancelled": False, "slug": unique_slug(title, (e.get("slug", "") for e in data.EVENTS)),
        "status": "published", "party_mode": "with_family", "visibility": "chapter", "allow_choices": True,
        "max_selections": 1, "allow_spot_registration": False, "timezone": next((c["timezone"] for c in data.CHAPTERS if c["name"] == v["chapter"]), "UTC"),
        "isd_code": next((c["default_isd_code"] for c in data.CHAPTERS if c["name"] == v["chapter"]), "+91"),
        "start_time": "09:00", "end_time": "", "checkin_open": True, "checkin_opens_at": None,
        "checkin_closes_at": None, "created_by": current_user()["name"],
    })
    data.log_audit(current_user()["name"], "Event created", title, f"Published in {v['chapter']} ({v['cap']} seats)")
    headers = {"HX-Refresh": "true", **hx_trigger(toast("success", "Event published", f"{title} has been added to {v['chapter']}."), ("nec:modal-close", "new-event-modal"))}
    return Response(content="", status_code=200, headers=headers)


# ---------------- B1. event administration ----------------
def _event_scope(user: dict) -> list[str]:
    active = [c["name"] for c in data.CHAPTERS if c["is_active"]]
    return active if user.get("chapter") == "Global" else [user["chapter"]] if user["chapter"] in active else []


def _event_in_scope(event: dict, user: dict) -> bool:
    return user.get("chapter") == "Global" or event.get("chapter") == user.get("chapter")


def _event_permission(permission: str, event: dict | None = None) -> Response | None:
    user = current_user()
    if permission not in user.get("permissions", set()):
        raise ScopeDeniedError("out_of_scope")
    if event is not None and not _event_in_scope(event, user):
        raise ScopeDeniedError("out_of_scope")
    return None


def _event_values(form: dict[str, str], existing: dict | None = None) -> dict:
    values = dict(form)
    values["allow_choices"] = form.get("allow_choices") in {"yes", "on", "true", "1"}
    values["allow_spot_registration"] = form.get("allow_spot_registration") in {"yes", "on", "true", "1"}
    values["checkin_open"] = form.get("checkin_open") in {"yes", "on", "true", "1"}
    values["max_selections"] = form.get("max_selections", "1")
    return values


def _event_form_context(values: dict, errors: dict, action_url: str, editing: bool = False) -> dict:
    values = dict(values)
    if isinstance(values.get("date"), datetime):
        values["date"] = values["date"].date().isoformat()
    elif isinstance(values.get("date"), date):
        values["date"] = values["date"].isoformat()
    for key in ("checkin_opens_at", "checkin_closes_at"):
        if isinstance(values.get(key), datetime):
            values[key] = values[key].strftime("%Y-%m-%dT%H:%M")
    return {
        "values": values, "errors": errors, "action_url": action_url, "editing": editing,
        "chapters": _event_scope(current_user()), "event_types": EVENT_TYPES,
        "timezones": TIMEZONES, "presets": PRESETS,
    }


def _event_checkin_values(values: dict, clean: dict) -> None:
    event_date = clean.get("date")
    if not event_date:
        return
    opens_raw = values.get("checkin_opens_at", "")
    closes_raw = values.get("checkin_closes_at", "")
    if opens_raw and closes_raw:
        try:
            opens = datetime.fromisoformat(opens_raw.replace("Z", "+00:00"))
            closes = datetime.fromisoformat(closes_raw.replace("Z", "+00:00"))
            if opens.tzinfo is None:
                opens = opens.replace(tzinfo=timezone.utc)
            if closes.tzinfo is None:
                closes = closes.replace(tzinfo=timezone.utc)
            clean["checkin_opens_at"], clean["checkin_closes_at"] = opens, closes
        except ValueError:
            clean["_checkin_error"] = True


def _admin_event_rows(user: dict) -> list[dict]:
    return [e for e in data.EVENTS if _event_in_scope(e, user)]


@app.get("/admin/events", response_class=HTMLResponse)
def admin_events(request: Request):
    user = current_user()
    if not can(user, "events.create") and not can(user, "events.manage"):
        raise ScopeDeniedError("out_of_scope")
    return render(request, "admin_events.html", events=_admin_event_rows(user))


@app.get("/admin/events/new", response_class=HTMLResponse)
def admin_new_event_form(request: Request):
    denied = _event_permission("events.create")
    if denied:
        return denied
    user = current_user()
    values = {"chapter": user["chapter"] if user["chapter"] != "Global" else "", "date": date.today().isoformat(), "timezone": "", "isd_code": ""}
    return render(request, "partials/admin_event_form.html", **_event_form_context(values, {}, "/admin/events/new"))


@app.post("/admin/events/new", response_class=HTMLResponse)
async def admin_create_event(request: Request):
    denied = _event_permission("events.create")
    if denied:
        return denied
    user = current_user()
    posted = await _form_dict(request)
    values = _event_values(posted)
    chapter = next((c for c in data.CHAPTERS if c["name"] == values.get("chapter")), None)
    if not chapter or not chapter["is_active"] or chapter["name"] not in _event_scope(user):
        values["chapter"] = values.get("chapter", "")
        errors = {"chapter": "Choose an active chapter in your scope."}
    else:
        if not values.get("timezone"):
            values["timezone"] = chapter["timezone"]
        if not values.get("isd_code"):
            values["isd_code"] = chapter["default_isd_code"]
        if "party_mode" not in posted:
            values["party_mode"] = "with_family"
        if "visibility" not in posted:
            values["visibility"] = "chapter"
        if "allow_choices" not in posted:
            values["allow_choices"] = True
        if "checkin_open" not in posted:
            values["checkin_open"] = True
        if "max_selections" not in posted:
            values["max_selections"] = "1"
        errors = {}
    clean, validation_errors = validate_event(values, user)
    errors.update(validation_errors)
    if values.get("timezone") not in TIMEZONES:
        errors["timezone"] = "Choose a timezone from the list."
    if errors:
        return render(request, "partials/admin_event_form.html", status_code=422, **_event_form_context(values, errors, "/admin/events/new"))
    new_id = max((e["id"] for e in data.EVENTS), default=0) + 1
    title = clean["title"]
    event = {
        "id": new_id, "title": title, "short": title[:16], "slug": unique_slug(title, (e.get("slug", "") for e in data.EVENTS)),
        "chapter": clean["chapter"], "type": clean["type"], "venue": clean["venue"], "online_url": "",
        "organizer": user["name"], "created_by": user["name"], "description": clean.get("description", ""),
        "date": datetime.combine(clean["date"], datetime.min.time()).replace(hour=9), "deadline": None,
        "cap": clean["cap"], "reg": 0, "checked": 0, "image": "", "tone": CHAPTER_TONES.get(clean["chapter"], "indigo"), "cancelled": False,
        "status": "draft", "party_mode": clean["party_mode"], "visibility": clean["visibility"],
        "allow_choices": clean["allow_choices"], "max_selections": clean["max_selections"], "allow_spot_registration": clean["allow_spot_registration"],
        "timezone": clean["timezone"], "isd_code": clean["isd_code"], "start_time": clean.get("start_time", ""), "end_time": clean.get("end_time", ""),
        "checkin_open": clean["checkin_open"], "checkin_opens_at": clean.get("checkin_opens_at"), "checkin_closes_at": clean.get("checkin_closes_at"),
    }
    data.EVENTS.insert(0, event)
    data.log_audit(user["name"], "Event created", title, f"Created {clean['chapter']} chapter event")
    return Response(content="", headers={"HX-Refresh": "true", **toast_trigger("success", "Event created", f"{title} is saved as a draft.")})


def _admin_event_or_404(event_id: int):
    event = next((e for e in data.EVENTS if e["id"] == event_id), None)
    return event


@app.get("/admin/events/{event_id}/edit", response_class=HTMLResponse)
def admin_edit_event_form(request: Request, event_id: int):
    event = _admin_event_or_404(event_id)
    if not event:
        raise NotFoundError("event_missing", event_id=event_id)
    denied = _event_permission("events.manage", event)
    if denied:
        return denied
    if event.get("status") == "archived":
        return Response(status_code=422, headers=toast_trigger("error", "Event not editable", "Archived events can't be edited."))
    return render(request, "partials/admin_event_form.html", **_event_form_context(dict(event), {}, f"/admin/events/{event_id}/edit", True))


@app.post("/admin/events/{event_id}/edit", response_class=HTMLResponse)
async def admin_edit_event(request: Request, event_id: int):
    event = _admin_event_or_404(event_id)
    if not event:
        raise NotFoundError("event_missing", event_id=event_id)
    denied = _event_permission("events.manage", event)
    if denied:
        return denied
    if event.get("status") == "archived":
        return Response(status_code=422, headers=toast_trigger("error", "Event not editable", "Archived events can't be edited."))
    posted = await _form_dict(request)
    values = _event_values(posted, event)
    if event.get("status") != "draft":
        values["slug"] = event.get("slug", "")
    clean, errors = validate_event(values, current_user(), event)
    if values.get("timezone") not in TIMEZONES:
        errors["timezone"] = "Choose a timezone from the list."
    if errors:
        return render(request, "partials/admin_event_form.html", status_code=422, **_event_form_context(values, errors, f"/admin/events/{event_id}/edit", True))
    protected = {"id", "reg", "checked", "cancelled", "status"}
    for key, value in clean.items():
        if key not in protected and not key.startswith("_"):
            event[key] = value
    event["short"] = event["title"][:16]
    if event.get("status") == "draft":
        proposed_slug = clean.get("slug") or event.get("slug") or event["title"]
        other_slugs = (e.get("slug", "") for e in data.EVENTS if e is not event)
        event["slug"] = unique_slug(proposed_slug, other_slugs)
    data.log_audit(current_user()["name"], "Event updated", event["title"], f"Updated {event['chapter']} chapter event")
    return Response(content="", headers={"HX-Refresh": "true", **toast_trigger("success", "Event updated", "The event changes were saved.")})


@app.post("/admin/events/{event_id}/clone", response_class=HTMLResponse)
def admin_clone_event(event_id: int):
    event = _admin_event_or_404(event_id)
    if not event:
        raise NotFoundError("event_missing", event_id=event_id)
    denied = _event_permission("events.create", event)
    if denied:
        return denied
    cloned = dict(event)
    cloned.update({"id": max((e["id"] for e in data.EVENTS), default=0) + 1, "title": f"{event['title']} (copy)"[:120], "slug": unique_slug(f"{event['title']} (copy)", (e.get("slug", "") for e in data.EVENTS)), "status": "draft", "organizer": current_user()["name"], "created_by": current_user()["name"], "reg": 0, "checked": 0, "cancelled": False})
    data.EVENTS.insert(0, cloned)
    data.log_audit(current_user()["name"], "Event cloned", cloned["title"], f"Cloned {cloned['chapter']} chapter event")
    return Response(content="", headers={"HX-Refresh": "true", **toast_trigger("success", "Event cloned", "The copy is saved as a draft.")})


def _move_admin_event(event_id: int, target: str):
    event = _admin_event_or_404(event_id)
    if not event:
        raise NotFoundError("event_missing", event_id=event_id)
    denied = _event_permission("events.manage", event)
    if denied:
        return denied
    if target == "draft" and current_user().get("role") not in {"admin", "super_admin"}:
        raise ScopeDeniedError("out_of_scope")
    error = move_status(event.get("status", "draft"), target)
    if error:
        return Response(status_code=422, headers=toast_trigger("error", "Event not updated", error))
    event["status"] = target
    action = {"published": "Event published", "draft": "Event unpublished", "archived": "Event archived"}[target]
    data.log_audit(current_user()["name"], action, event["title"], f"Moved {event['chapter']} chapter event to {target}")
    return Response(content="", headers={"HX-Refresh": "true", **toast_trigger("success", action, event["title"])})


@app.post("/admin/events/{event_id}/publish")
def admin_publish_event(event_id: int):
    return _move_admin_event(event_id, "published")


@app.post("/admin/events/{event_id}/unpublish")
def admin_unpublish_event(event_id: int):
    return _move_admin_event(event_id, "draft")


@app.post("/admin/events/{event_id}/archive")
def admin_archive_event(event_id: int):
    return _move_admin_event(event_id, "archived")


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
        raise NotFoundError("event_missing", event_id=v.get("event_id", "-"))
    set_log_context(event=ev["id"])
    if ev.get("cancelled"):
        raise CheckinError("event_cancelled", event_id=ev["id"])
    if ev["date"].date() < date.today():
        raise CheckinError("window_closed", event_id=ev["id"])
    if len(v.get("attendee", "").strip()) < 2:
        errors["attendee"] = "Enter an attendee name or pass ID."
    if errors:
        return render(request, "partials/quick_checkin_form.html", status_code=422, values=v, errors=errors, event_options=opts, default_event_id=opts[0][0] if opts else "")
    ev["checked"] += 1
    headers = {"HX-Refresh": "true", **hx_trigger(toast("success", "Checked in", f"{v['attendee'].strip()} checked in for {ev['title']}."), ("nec:modal-close", "quick-checkin-modal"))}
    return Response(content="", status_code=200, headers=headers)


@app.get("/demo/export/registrations")
def demo_export_registrations():
    if "registrations.export" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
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
    if not any(u["id"] == uid for u in data.USERS):
        raise NotFoundError("user_missing", user_id=uid)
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
    if any(u["email"].casefold() == v["email"].strip().casefold() for u in data.USERS):
        raise ConflictError("user_exists")
    data.log_audit(current_user()["name"], "Invitation sent", v["name"].strip(), f"Invited as {data.ROLES.get(v['role'], {}).get('label', v['role'])}")
    headers = hx_trigger(toast("success", "Invitation sent", f"{v['name'].strip()} will receive an email at {v['email']}."), ("nec:modal-close", "invite-user"))
    return Response(content="", status_code=200, headers=headers)


# ---------------- association chapters ----------------
def _require_global_admin() -> Response | None:
    if not can(current_user(), "settings.edit"):
        raise ScopeDeniedError("out_of_scope")
    return None


def _chapter_values(form: dict[str, str]) -> dict[str, str]:
    return {key: form.get(key, "").strip() for key in CHAPTER_FIELDS}


def _validate_chapter(values: dict[str, str], editing: dict | None = None) -> dict[str, str]:
    errors = {key: "Please fill in all required fields." for key in CHAPTER_FIELDS if not values.get(key)}
    if not editing and values.get("name") and not 3 <= len(values["name"]) <= 60:
        errors["name"] = "Use a chapter name between 3 and 60 characters."
    if not editing and values.get("name", "").casefold() == "global":
        errors["name"] = "Choose a different chapter name."
    if values.get("name") and not editing and any(c["name"].casefold() == values["name"].casefold() for c in data.CHAPTERS):
        errors["name"] = "A chapter with this name already exists."
    if values.get("default_isd_code") and not re.fullmatch(r"\+\d{1,4}", values["default_isd_code"]):
        errors["default_isd_code"] = "Enter a country code such as +91."
    if values.get("timezone") and values["timezone"] not in TIMEZONES:
        errors["timezone"] = "Choose a timezone from the list."
    if values.get("contact_email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", values["contact_email"]):
        errors["contact_email"] = "Enter a valid email address."
    if values.get("contact_whatsapp") and not re.fullmatch(r"\+?\d{7,15}", values["contact_whatsapp"]):
        errors["contact_whatsapp"] = "Enter a WhatsApp number with 7 to 15 digits."
    return errors


def _chapter_form_context(values: dict[str, str], errors: dict[str, str], action_url: str, editing: bool = False) -> dict:
    return {"values": values, "errors": errors, "action_url": action_url, "editing": editing, "timezones": TIMEZONES}


def _chapter_table_response(request: Request, *, oob: bool = False, status_code: int = 200, headers: dict[str, str] | None = None) -> HTMLResponse:
    return render(request, "partials/chapters_region.html", chapters=data.CHAPTERS, oob=oob, status_code=status_code, headers=headers)


def _new_chapter_code(name: str) -> str:
    letters = "".join(ch for ch in name.upper() if ch.isalpha())
    alnum = "".join(ch for ch in name.upper() if ch.isalnum()) or "CH"
    candidates = []
    if len(letters) >= 2:
        candidates.append(letters[:2])
    candidates.extend(a + b for a in alnum for b in alnum if a != b)
    candidates.extend(f"{a}{b}" for a in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" for b in "0123456789")
    used = {c["code"].upper() for c in data.CHAPTERS}
    return next((code for code in candidates if code not in used), "CH")


@app.get("/admin/chapters", response_class=HTMLResponse)
def admin_chapters(request: Request):
    denied = _require_global_admin()
    if denied:
        return denied
    return render(request, "admin_chapters.html", chapters=data.CHAPTERS)


@app.get("/admin/chapters/new", response_class=HTMLResponse)
def new_chapter_form(request: Request):
    denied = _require_global_admin()
    if denied:
        return denied
    return render(request, "partials/chapter_form.html", **_chapter_form_context({}, {}, "/admin/chapters/new"))


@app.post("/admin/chapters/new", response_class=HTMLResponse)
async def create_chapter(request: Request):
    denied = _require_global_admin()
    if denied:
        return denied
    values = _chapter_values(await _form_dict(request))
    errors = _validate_chapter(values)
    if errors:
        return render(request, "partials/chapter_form.html", status_code=422, **_chapter_form_context(values, errors, "/admin/chapters/new"))
    chapter = {"id": max((c["id"] for c in data.CHAPTERS), default=0) + 1, **values, "code": _new_chapter_code(values["name"]), "color": CHAPTER_COLORS[(len(data.CHAPTERS)) % len(CHAPTER_COLORS)], "is_active": True}
    data.CHAPTERS.append(chapter)
    data.refresh_chapter_names()
    data.log_audit(current_user()["name"], "Chapter created", chapter["name"], f"Created {chapter['city']} chapter")
    headers = hx_trigger(toast("success", "Chapter created", "The new chapter is ready."), ("nec:modal-close", "chapter-modal"))
    body = _chapter_table_response(request, oob=True).body.decode()
    return Response(content=body, status_code=200, headers=headers, media_type="text/html")


@app.get("/admin/chapters/{chapter_id}/edit", response_class=HTMLResponse)
def edit_chapter_form(request: Request, chapter_id: int):
    denied = _require_global_admin()
    if denied:
        return denied
    chapter = next((c for c in data.CHAPTERS if c["id"] == chapter_id), None)
    if not chapter:
        raise NotFoundError("page_missing", chapter_id=chapter_id)
    return render(request, "partials/chapter_form.html", **_chapter_form_context(dict(chapter), {}, f"/admin/chapters/{chapter_id}/edit", True))


@app.post("/admin/chapters/{chapter_id}/edit", response_class=HTMLResponse)
async def edit_chapter(request: Request, chapter_id: int):
    denied = _require_global_admin()
    if denied:
        return denied
    chapter = next((c for c in data.CHAPTERS if c["id"] == chapter_id), None)
    if not chapter:
        raise NotFoundError("page_missing", chapter_id=chapter_id)
    posted = _chapter_values(await _form_dict(request))
    values = {**posted, "name": chapter["name"]}
    errors = _validate_chapter(values, editing=chapter)
    if errors:
        return render(request, "partials/chapter_form.html", status_code=422, **_chapter_form_context(values, errors, f"/admin/chapters/{chapter_id}/edit", True))
    for key in CHAPTER_FIELDS[1:]:
        chapter[key] = values[key]
    data.refresh_chapter_names()
    data.log_audit(current_user()["name"], "Chapter updated", chapter["name"], "Updated chapter details")
    headers = hx_trigger(toast("success", "Chapter updated", "The chapter details were saved."), ("nec:modal-close", "chapter-modal"))
    body = _chapter_table_response(request, oob=True).body.decode()
    return Response(content=body, status_code=200, headers=headers, media_type="text/html")


@app.post("/admin/chapters/{chapter_id}/deactivate", response_class=HTMLResponse)
def deactivate_chapter(request: Request, chapter_id: int):
    denied = _require_global_admin()
    if denied:
        return denied
    chapter = next((c for c in data.CHAPTERS if c["id"] == chapter_id), None)
    if not chapter:
        raise NotFoundError("page_missing", chapter_id=chapter_id)
    message = ""
    if chapter["name"] == "Global":
        message = "The global chapter can't be deactivated."
    elif any(event["chapter"] == chapter["name"] for event in data.EVENTS):
        message = "This chapter still has events, so it can't be deactivated yet."
    if message:
        headers = toast_trigger("error", "Chapter not deactivated", message)
        body = _chapter_table_response(request, oob=True, status_code=422).body.decode()
        return Response(content=body, status_code=422, headers=headers, media_type="text/html")
    chapter["is_active"] = False
    data.refresh_chapter_names()
    data.log_audit(current_user()["name"], "Chapter deactivated", chapter["name"], "Deactivated chapter")
    headers = toast_trigger("success", "Chapter deactivated", "The chapter is no longer active.")
    body = _chapter_table_response(request, oob=True).body.decode()
    return Response(content=body, status_code=200, headers=headers, media_type="text/html")


@app.delete("/demo/alumni/{alumnus_id}")
def demo_remove(alumnus_id: int):
    if "users.manage" not in current_user()["permissions"] and "events.manage" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    a = next((x for x in data.ALUMNI if x["id"] == alumnus_id), None)
    if not a:
        raise NotFoundError("member_missing", member_id=alumnus_id)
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
        raise NotFoundError("page_missing")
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
    if not any(u["id"] == uid for u in data.USERS):
        raise NotFoundError("user_missing", user_id=uid)
    VIEWER["id"] = uid
    return render(request, "partials/users_region.html", **_users_ctx())


@app.put("/demo/users/{uid}/role", response_class=HTMLResponse)
async def demo_role(request: Request, uid: int):
    user = next((u for u in data.USERS if u["id"] == uid), None)
    v = await _form_dict(request)
    role = v.get("role")
    if "roles.assign" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    if not user:
        raise NotFoundError("user_missing", user_id=uid)
    if role not in data.ROLES:
        raise DomainError("invalid_input")
    if user["id"] == current_user()["id"]:
        raise ScopeDeniedError("self_scope_edit")
    if role != "super_admin" and user.get("role") == "super_admin" and sum(1 for item in data.USERS if item.get("role") == "super_admin") == 1:
        raise ConflictError("last_global_admin")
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
    if "users.manage" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    if not user:
        raise NotFoundError("user_missing", user_id=uid)
    if status not in {"active", "inactive", "suspended"}:
        raise DomainError("invalid_input")
    if user["id"] == current_user()["id"]:
        raise ScopeDeniedError("self_scope_edit")
    if user.get("role") == "super_admin" and status != "active" and sum(1 for item in data.USERS if item.get("role") == "super_admin" and item.get("status") == "active") == 1:
        raise ConflictError("last_global_admin")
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
    if "roles.assign" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    if not user:
        raise NotFoundError("user_missing", user_id=uid)
    if not scope:
        raise DomainError("invalid_input")
    if scope not in {"Global", *data.CHAPTER_NAMES}:
        raise DomainError("invalid_input")
    if user["id"] == current_user()["id"]:
        raise ScopeDeniedError("self_scope_edit")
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
    if "users.manage" not in current_user()["permissions"]:
        raise ScopeDeniedError("out_of_scope")
    if not user:
        raise NotFoundError("user_missing", user_id=uid)
    if perm not in {p[0] for p in data.PERMISSIONS}:
        raise DomainError("invalid_input")
    if user["id"] == current_user()["id"]:
        raise ScopeDeniedError("self_scope_edit")
    user["permissions"] ^= {perm}
    state_label = "granted" if perm in user["permissions"] else "revoked"
    data.log_audit(current_user()["name"], "Permission updated", user["name"], f"{perm} {state_label}")
    return render(request, "partials/permissions.html", user=user, **_users_ctx())


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=5000, reload=True)
