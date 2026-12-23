"""Pure business rules for event administration.

This module intentionally has no FastAPI or template dependencies so the event
rules can be exercised independently from the demo application.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


PRESETS = {
    "walk_talk": {
        "party_mode": "with_family", "allow_choices": True,
        "max_selections": 1, "allow_spot_registration": False,
    },
    # TODO(owner): confirm the dinner preset values with the product owner.
    "dinner": {
        "party_mode": "with_spouse", "allow_choices": True,
        "max_selections": 1, "allow_spot_registration": False,
    },
    # TODO(owner): confirm the workshop preset values with the product owner.
    "workshop": {
        "party_mode": "alumni_only", "allow_choices": True,
        "max_selections": 2, "allow_spot_registration": True,
    },
    "custom": {},
}

ALLOWED_MOVES = {
    "draft": {"published", "archived"},
    "published": {"draft", "archived"},
    "archived": set(),
}
PARTY_MODES = {"alumni_only", "with_spouse", "with_family"}
VISIBILITIES = {"chapter", "global"}
STATUS_VALUES = set(ALLOWED_MOVES)


def make_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return slug[:80].rstrip("-") or "event"


def unique_slug(name: str, existing_slugs) -> str:
    base = make_slug(name)
    used = set(existing_slugs)
    if base not in used:
        return base
    n = 2
    while f"{base}-{n}" in used:
        n += 1
    return f"{base}-{n}"


def move_status(current: str, target: str) -> str | None:
    if target not in ALLOWED_MOVES.get(current, set()):
        return "This event can't be moved to that status."
    return None


def _parse_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or ""))
    except ValueError:
        return None


def default_checkin_window(event_date, end_time: str, tz: str):
    day = _parse_date(event_date)
    if not day:
        raise ValueError("Choose a valid event date.")
    if tz == "UTC":
        zone = timezone.utc
    else:
        try:
            zone = ZoneInfo(tz)
        except ZoneInfoNotFoundError:
            raise
    opens_local = datetime.combine(day, time.min, zone)
    if end_time:
        try:
            closes_local = datetime.combine(day, time.fromisoformat(end_time), zone) + timedelta(hours=2)
        except ValueError as exc:
            raise ValueError("Enter a valid end time.") from exc
    else:
        # TODO(owner): confirm the 23:59 fallback with the product owner.
        closes_local = datetime.combine(day, time(23, 59), zone)
    return opens_local.astimezone(timezone.utc), closes_local.astimezone(timezone.utc)


def fmt_tz(dt_utc, tz_name: str) -> str:
    if not dt_utc:
        return ""
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    try:
        zone = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        # Rendering remains available when Windows has no tzdata package;
        # conversion APIs still expose the missing-data condition to callers.
        zone = timezone.utc
    local = dt_utc.astimezone(zone)
    return local.strftime("%d %b %Y, %H:%M %Z (UTC%z)")


def validate_event(values: dict, user: dict, existing_event: dict | None = None):
    """Return ``(clean_values, errors)`` for fields independent of storage."""
    clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in values.items()}
    errors: dict[str, str] = {}
    if len(clean.get("title", "")) < 3:
        errors["title"] = "Enter an event title (at least 3 characters)."
    if clean.get("type") not in {"Community", "Social", "Technology", "Career"}:
        errors["type"] = "Select an event category."
    if len(clean.get("venue", "")) < 3:
        errors["venue"] = "Enter a venue."
    try:
        capacity = int(clean.get("cap", ""))
        minimum = int(existing_event.get("reg", 0)) if existing_event else 10
        if not minimum <= capacity <= 2000:
            raise ValueError
        clean["cap"] = capacity
    except (TypeError, ValueError):
        errors["cap"] = f"Capacity must be between {minimum if 'minimum' in locals() else 10} and 2000."
    event_date = _parse_date(clean.get("date"))
    if not event_date:
        errors["date"] = "Choose a valid event date."
    elif not isinstance(clean.get("date"), datetime):
        clean["date"] = event_date
    if existing_event and existing_event.get("status") == "archived":
        errors["status"] = "Archived events can't be edited."
    if clean.get("party_mode") not in PARTY_MODES:
        errors["party_mode"] = "Choose who can attend."
    if clean.get("visibility") not in VISIBILITIES:
        errors["visibility"] = "Choose an event visibility."
    try:
        clean["max_selections"] = max(1, int(clean.get("max_selections", 1)))
    except (TypeError, ValueError):
        errors["max_selections"] = "Enter at least one selection."
    if not clean.get("allow_choices"):
        clean["max_selections"] = 1
    if clean.get("visibility") == "global" and user.get("chapter") != "Global":
        errors["visibility"] = "Only a global administrator can use global visibility."
    if user.get("chapter") != "Global" and clean.get("chapter") and clean["chapter"] != user.get("chapter"):
        errors["chapter"] = "Choose a chapter in your scope."
    tz = clean.get("timezone")
    if not tz:
        errors["timezone"] = "Choose a timezone."
    if clean.get("isd_code") and not re.fullmatch(r"\+\d{1,4}", clean["isd_code"]):
        errors["isd_code"] = "Enter a country code such as +91."
    start, end = clean.get("start_time", ""), clean.get("end_time", "")
    if start and end:
        try:
            if time.fromisoformat(start) >= time.fromisoformat(end):
                errors["end_time"] = "End time must be after the start time."
        except ValueError:
            errors["start_time"] = "Enter a valid time."
    if event_date and tz and not errors.get("timezone"):
        try:
            opens, closes = default_checkin_window(event_date, end, tz)
            clean.setdefault("checkin_opens_at", opens)
            clean.setdefault("checkin_closes_at", closes)
        except (ValueError, ZoneInfoNotFoundError):
            errors["timezone"] = "Choose a supported timezone."
    if clean.get("checkin_opens_at") and clean.get("checkin_closes_at"):
        try:
            opens = clean["checkin_opens_at"]
            closes = clean["checkin_closes_at"]
            if isinstance(opens, str):
                opens = datetime.fromisoformat(opens.replace("Z", "+00:00"))
            if isinstance(closes, str):
                closes = datetime.fromisoformat(closes.replace("Z", "+00:00"))
            if opens >= closes:
                errors["checkin_closes_at"] = "Check-in closing time must be after opening time."
            clean["checkin_opens_at"], clean["checkin_closes_at"] = opens, closes
        except ValueError:
            errors["checkin_opens_at"] = "Enter a valid check-in window."
    return clean, errors


def clone_event(event: dict, actor: dict, existing_slugs) -> dict:
    copy = dict(event)
    copy.update({
        "id": max(int(event.get("id", 0)), 0),
        "title": f"{event['title']} (copy)"[:120],
        "slug": unique_slug(f"{event['title']} (copy)", existing_slugs),
        "status": "draft", "organizer": actor["name"], "created_by": actor["name"],
        "reg": 0, "checked": 0, "cancelled": False,
    })
    # Event choices do not exist yet; task B2 can copy them here when added.
    return copy
