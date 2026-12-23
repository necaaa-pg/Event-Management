"""Temporary in-memory data store for the Phase 3A public check-in demo.

IMPORTANT — DEMO MODE ONLY:
    This module holds fictional events, choices, registrations, and check-ins
    in memory so the public ``/e/{slug}/checkin`` flow can be previewed before
    Brightton's F1 SQLModel/MySQL database foundation is ready.

    It uses a Python ``threading.Lock`` only to keep demo mutations tidy in a
    single process. It does **NOT** provide production-grade multi-worker or
    multi-desk database concurrency safety (MySQL ``GET_LOCK`` / ``RELEASE_LOCK``
    and DB ``UNIQUE(event_id, isd_code, mobile)`` will replace this in F1+F2).

Future replacement:
    When F1 lands, replace the functions in this class/module with SQLModel
    queries over ``Session(engine)`` without changing the templates or route
    signatures.
"""

from __future__ import annotations

import threading
from copy import deepcopy
from datetime import datetime, timedelta, timezone


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _build_seed_data(now: datetime | None = None) -> dict:
    base = now or _utc_now()
    # Keep demo windows relative to startup so previews always work reliably.
    open_start = base - timedelta(hours=2)
    open_end = base + timedelta(hours=6)
    past_start = base - timedelta(days=3, hours=4)
    past_end = base - timedelta(days=3)

    events = [
        {
            "id": 101,
            "slug": "walk-talk-2026",
            "title": "Walk & Talk 2026",
            "chapter": "Chennai",
            "venue": "Cubbon Trail, Chennai",
            "date_label": "Saturday, 26 December 2026",
            "time_label": "08:30 AM – 11:30 AM",
            "timezone": "Asia/Kolkata",
            "default_isd_code": "+91",
            "announcement": "Please verify using your registered ISD code and mobile number. Volunteers are available at Gate A.",
            "contact_name": "Chennai Chapter Desk",
            "contact_email": "chennai@necaa.org",
            "status": "published",
            "allow_choices": True,
            "max_selections": 2,
            "checkin_open": True,
            "checkin_opens_at": open_start,
            "checkin_closes_at": open_end,
            "tone": "cyan",
        },
        {
            "id": 102,
            "slug": "singapore-gala-2026",
            "title": "Singapore Annual Gala Dinner",
            "chapter": "Singapore",
            "venue": "Marina Bay Sands, Singapore",
            "date_label": "Wednesday, 30 December 2026",
            "time_label": "06:30 PM – 10:00 PM",
            "timezone": "Asia/Singapore",
            "default_isd_code": "+65",
            "announcement": "No activity choices required for this event — verify your number to check in directly.",
            "contact_name": "Singapore Chapter Desk",
            "contact_email": "singapore@necaa.org",
            "status": "published",
            "allow_choices": False,
            "max_selections": 0,
            "checkin_open": True,
            "checkin_opens_at": open_start,
            "checkin_closes_at": open_end,
            "tone": "violet",
        },
        {
            "id": 103,
            "slug": "chennai-paused-meet",
            "title": "Chennai Mentorship Mixer",
            "chapter": "Chennai",
            "venue": "NEC Alumni Hall, Kovilpatti",
            "date_label": "Sunday, 27 December 2026",
            "time_label": "10:00 AM – 01:00 PM",
            "timezone": "Asia/Kolkata",
            "default_isd_code": "+91",
            "announcement": "Check-in is temporarily paused by the organisers.",
            "contact_name": "Chennai Chapter Desk",
            "contact_email": "chennai@necaa.org",
            "status": "published",
            "allow_choices": True,
            "max_selections": 1,
            "checkin_open": False,
            "checkin_opens_at": open_start,
            "checkin_closes_at": open_end,
            "tone": "amber",
        },
        {
            "id": 104,
            "slug": "dubai-closed-window",
            "title": "Dubai Global Meetup",
            "chapter": "Dubai",
            "venue": "Dubai World Trade Centre",
            "date_label": "Sunday, 20 December 2026",
            "time_label": "05:00 PM – 08:30 PM",
            "timezone": "Asia/Dubai",
            "default_isd_code": "+971",
            "announcement": "Check-in window for this event has closed.",
            "contact_name": "Dubai Chapter Desk",
            "contact_email": "dubai@necaa.org",
            "status": "published",
            "allow_choices": False,
            "max_selections": 0,
            "checkin_open": True,
            "checkin_opens_at": past_start,
            "checkin_closes_at": past_end,
            "tone": "green",
        },
        {
            "id": 105,
            "slug": "archived-reunion-2025",
            "title": "Annual Alumni Reunion 2025",
            "chapter": "Chennai",
            "venue": "Taj Coromandel, Chennai",
            "date_label": "Saturday, 20 December 2025",
            "time_label": "09:00 AM – 04:00 PM",
            "timezone": "Asia/Kolkata",
            "default_isd_code": "+91",
            "announcement": "This event has ended and check-in is permanently closed.",
            "contact_name": "Chennai Chapter Desk",
            "contact_email": "chennai@necaa.org",
            "status": "archived",
            "allow_choices": False,
            "max_selections": 0,
            "checkin_open": False,
            "checkin_opens_at": past_start,
            "checkin_closes_at": past_end,
            "tone": "slate",
        },
    ]

    choices = [
        {
            "id": 201,
            "event_id": 101,
            "title": "5K Heritage Walk",
            "tagline": "Guided morning walk around the trail loop",
            "capacity": 10,
            "base_taken": 4,
            "tone": "cyan",
            "is_active": True,
            "sort_order": 1,
        },
        {
            "id": 202,
            "event_id": 101,
            "title": "Breakfast Networking",
            "tagline": "South Indian breakfast & batch table catch-up",
            "capacity": 20,
            "base_taken": 12,
            "tone": "green",
            "is_active": True,
            "sort_order": 2,
        },
        {
            "id": 203,
            "event_id": 101,
            "title": "Campus Photography Walk",
            "tagline": "Small-group trail photo session",
            "capacity": 5,
            "base_taken": 5,
            "tone": "amber",
            "is_active": True,
            "sort_order": 3,
        },
        {
            "id": 204,
            "event_id": 101,
            "title": "Internal Volunteer Briefing",
            "tagline": "Inactive choice (hidden from attendees)",
            "capacity": 10,
            "base_taken": 1,
            "tone": "slate",
            "is_active": False,
            "sort_order": 4,
        },
        {
            "id": 205,
            "event_id": 103,
            "title": "Resume Review Booth",
            "tagline": "1-on-1 career review",
            "capacity": 15,
            "base_taken": 3,
            "tone": "violet",
            "is_active": True,
            "sort_order": 1,
        },
    ]

    # Fictional registrations keyed conceptually by (event_id, isd_code, mobile).
    registrations = [
        {"id": 301, "event_id": 101, "isd_code": "+91", "mobile": "9000000001", "display_name": "Priya Raman", "batch": "2014", "dept": "CSE", "is_active": True},
        {"id": 302, "event_id": 101, "isd_code": "+91", "mobile": "9000000002", "display_name": "Arjun Iyer", "batch": "2012", "dept": "ECE", "is_active": True},
        {"id": 303, "event_id": 101, "isd_code": "+91", "mobile": "9000000003", "display_name": "Meera Pillai", "batch": "2016", "dept": "IT", "is_active": False},
        # Same digits as Priya (9000000001) but different ISD (+65) -> distinct person!
        {"id": 304, "event_id": 101, "isd_code": "+65", "mobile": "9000000001", "display_name": "Kavya Subramanian", "batch": "2015", "dept": "EEE", "is_active": True},
        # Same phone registered on a DIFFERENT event (Singapore Gala, no choices)
        {"id": 305, "event_id": 102, "isd_code": "+91", "mobile": "9000000001", "display_name": "Priya Raman", "batch": "2014", "dept": "CSE", "is_active": True},
        {"id": 306, "event_id": 102, "isd_code": "+65", "mobile": "9000000001", "display_name": "Kavya Subramanian", "batch": "2015", "dept": "EEE", "is_active": True},
        # Paused, closed-window, and archived event registrations
        {"id": 307, "event_id": 103, "isd_code": "+91", "mobile": "9000000001", "display_name": "Priya Raman", "batch": "2014", "dept": "CSE", "is_active": True},
        {"id": 308, "event_id": 104, "isd_code": "+971", "mobile": "500000001", "display_name": "Rajesh Kumar", "batch": "2010", "dept": "Mechanical", "is_active": True},
        {"id": 309, "event_id": 105, "isd_code": "+91", "mobile": "9000000001", "display_name": "Priya Raman", "batch": "2014", "dept": "CSE", "is_active": True},
    ]

    # Seed one existing check-in so duplicate prevention can be tested immediately.
    checkins = [
        {
            "id": 401,
            "event_id": 101,
            "registration_id": 302,
            "isd_code": "+91",
            "mobile": "9000000002",
            "choice_ids": [201],
            "checked_in_at": base - timedelta(minutes=25),
        }
    ]

    return {
        "events": events,
        "choices": choices,
        "registrations": registrations,
        "checkins": checkins,
        "next_checkin_id": 402,
    }


class DemoCheckinStore:
    """In-memory demo repository mirroring the future SQLModel/MySQL interface."""

    def __init__(self) -> None:
        # RLock avoids self-deadlock when the demo service runs checks and
        # writes inside the same single-process critical section.
        self._lock = threading.RLock()
        self._state = _build_seed_data()

    def reset(self, now: datetime | None = None) -> None:
        with self._lock:
            self._state = _build_seed_data(now=now)

    def list_demo_events(self) -> list[dict]:
        with self._lock:
            return [deepcopy(e) for e in self._state["events"]]

    def get_event_by_slug(self, slug: str) -> dict | None:
        with self._lock:
            ev = next(
                (e for e in self._state["events"] if e["slug"] == slug and e["status"] != "draft"),
                None,
            )
            return deepcopy(ev) if ev else None

    def get_registration(self, event_id: int, isd_code: str, mobile: str) -> dict | None:
        key = (event_id, isd_code, mobile)
        with self._lock:
            reg = next(
                (
                    r
                    for r in self._state["registrations"]
                    if (r["event_id"], r["isd_code"], r["mobile"]) == key
                ),
                None,
            )
            return deepcopy(reg) if reg else None

    def get_checkin(self, event_id: int, isd_code: str, mobile: str) -> dict | None:
        key = (event_id, isd_code, mobile)
        with self._lock:
            ci = next(
                (
                    c
                    for c in self._state["checkins"]
                    if (c["event_id"], c["isd_code"], c["mobile"]) == key
                ),
                None,
            )
            return deepcopy(ci) if ci else None

    def get_choices_for_event(self, event_id: int, *, active_only: bool = True) -> list[dict]:
        with self._lock:
            items = [
                c
                for c in self._state["choices"]
                if c["event_id"] == event_id and (not active_only or c["is_active"])
            ]
            items.sort(key=lambda c: c["sort_order"])
            result = []
            for c in items:
                taken = c["base_taken"] + sum(
                    1
                    for ci in self._state["checkins"]
                    if ci["event_id"] == event_id and c["id"] in ci["choice_ids"]
                )
                row = deepcopy(c)
                row["taken"] = taken
                row["remaining"] = max(c["capacity"] - taken, 0)
                row["is_full"] = taken >= c["capacity"]
                result.append(row)
            return result

    def get_choice_by_id(self, choice_id: int) -> dict | None:
        with self._lock:
            c = next((item for item in self._state["choices"] if item["id"] == choice_id), None)
            if not c:
                return None
            taken = c["base_taken"] + sum(
                1
                for ci in self._state["checkins"]
                if ci["event_id"] == c["event_id"] and c["id"] in ci["choice_ids"]
            )
            row = deepcopy(c)
            row["taken"] = taken
            row["remaining"] = max(c["capacity"] - taken, 0)
            row["is_full"] = taken >= c["capacity"]
            return row

    def atomic_create_checkin(
        self,
        *,
        event_id: int,
        registration_id: int,
        isd_code: str,
        mobile: str,
        choice_ids: list[int],
        checked_in_at: datetime,
    ) -> dict:
        """Demo-only single-process check-in write (NOT MySQL GET_LOCK!)."""
        key = (event_id, isd_code, mobile)
        with self._lock:
            # Final in-memory duplicate safety check (mirrors DB UNIQUE key).
            if any((c["event_id"], c["isd_code"], c["mobile"]) == key for c in self._state["checkins"]):
                raise RuntimeError("already_checked_in")
            checkin_id = self._state["next_checkin_id"]
            self._state["next_checkin_id"] += 1
            record = {
                "id": checkin_id,
                "event_id": event_id,
                "registration_id": registration_id,
                "isd_code": isd_code,
                "mobile": mobile,
                "choice_ids": list(choice_ids),
                "checked_in_at": checked_in_at,
            }
            self._state["checkins"].append(record)
            return deepcopy(record)

    @property
    def lock(self) -> threading.RLock:
        """Demo-only in-process reentrant mutex used to guard check-then-write in Phase 3A."""
        return self._lock


# Module-level singleton used by the FastAPI demo routes.
DEMO_CHECKIN_STORE = DemoCheckinStore()
