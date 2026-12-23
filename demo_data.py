"""Realistic NEC Alumni Association sample data for the component demo. Replace with real queries in production."""
from __future__ import annotations

from datetime import date, datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

TODAY = date.today()
CHAPTERS = [
    {"id": 1, "name": "Global", "code": "GL", "color": "bg-indigo-100 text-indigo-800", "country": "International", "city": "Online", "timezone": "UTC", "default_isd_code": "+91", "contact_name": "Maya Rao", "contact_whatsapp": "+9000000001", "contact_email": "maya.rao@example.com", "is_active": True},
    {"id": 2, "name": "Chennai", "code": "CH", "color": "bg-cyan-100 text-cyan-900", "country": "India", "city": "Chennai", "timezone": "Asia/Kolkata", "default_isd_code": "+91", "contact_name": "Arun Kumar", "contact_whatsapp": "+9000000002", "contact_email": "arun.kumar@example.com", "is_active": True},
    {"id": 3, "name": "Singapore", "code": "SG", "color": "bg-fuchsia-100 text-fuchsia-800", "country": "Singapore", "city": "Singapore", "timezone": "Asia/Singapore", "default_isd_code": "+65", "contact_name": "Nisha Lim", "contact_whatsapp": "+9000000003", "contact_email": "nisha.lim@example.com", "is_active": True},
    {"id": 4, "name": "Bangalore", "code": "BL", "color": "bg-emerald-100 text-emerald-900", "country": "India", "city": "Bangalore", "timezone": "Asia/Kolkata", "default_isd_code": "+91", "contact_name": "Vikram Shah", "contact_whatsapp": "+9000000004", "contact_email": "vikram.shah@example.com", "is_active": True},
    {"id": 5, "name": "Dubai", "code": "DX", "color": "bg-amber-100 text-amber-900", "country": "United Arab Emirates", "city": "Dubai", "timezone": "Asia/Dubai", "default_isd_code": "+971", "contact_name": "Sara Ahmed", "contact_whatsapp": "+9000000005", "contact_email": "sara.ahmed@example.com", "is_active": True},
]
CHAPTER_NAMES = []


def refresh_chapter_names() -> None:
    """Refresh the shared filter options without replacing their list identity."""
    CHAPTER_NAMES[:] = [c["name"] for c in CHAPTERS if c["is_active"] and c["name"] != "Global"]


refresh_chapter_names()
DEPARTMENTS = ["CSE", "ECE", "EEE", "Mechanical", "Civil", "IT"]
FOCUS_GROUPS = ["AI & Tech", "Entrepreneurship", "Mentorship", "Sustainability"]
VERIFICATION_STATUSES = ["Verified", "Pending", "Unverified"]


def _d(n: int) -> datetime:
    return datetime(TODAY.year, TODAY.month, TODAY.day, 9) + timedelta(days=n)


EVENTS = [
    {"id": 1, "title": "Walk & Talk 2026", "short": "Walk & Talk", "chapter": "Chennai", "type": "Community",
     "venue": "Cubbon Trail, Chennai", "online_url": "", "organizer": "Ananya Menon",
     "description": "Morning alumni walk followed by breakfast networking and chapter updates.",
     "date": _d(0), "deadline": _d(0), "cap": 150, "reg": 138, "checked": 64, "image": "walk", "tone": "cyan", "cancelled": False},
    {"id": 2, "title": "Singapore Annual Gala Dinner", "short": "Gala Dinner", "chapter": "Singapore", "type": "Social",
     "venue": "Marina Bay Sands, Singapore", "online_url": "https://meet.necaa.local/sg-gala", "organizer": "Divya Subramanian",
     "description": "Annual Singapore chapter celebration featuring keynote address and alumni awards.",
     "date": _d(4), "deadline": _d(3), "cap": 130, "reg": 102, "checked": 0, "image": "gala", "tone": "violet", "cancelled": False},
    {"id": 3, "title": "Bangalore Tech Summit", "short": "Tech Summit", "chapter": "Bangalore", "type": "Technology",
     "venue": "Bangalore International Centre", "online_url": "https://meet.necaa.local/blr-summit", "organizer": "Karthik Natarajan",
     "description": "Lightning talks on AI systems, cloud architecture, and alumni startup showcases.",
     "date": _d(9), "deadline": _d(8), "cap": 220, "reg": 170, "checked": 0, "image": "summit", "tone": "green", "cancelled": False},
    {"id": 4, "title": "Dubai Global Meetup", "short": "Global Meetup", "chapter": "Dubai", "type": "Community",
     "venue": "Dubai World Trade Centre", "online_url": "", "organizer": "Rajesh Kumar",
     "description": "Cross-chapter networking mixer for Gulf-region NEC alumni and visiting members.",
     "date": _d(15), "deadline": _d(14), "cap": 100, "reg": 76, "checked": 0, "image": "", "tone": "amber", "cancelled": False},
    {"id": 5, "title": "Mentorship Mixer", "short": "Mentorship", "chapter": "Chennai", "type": "Career",
     "venue": "NEC Alumni Hall, Kovilpatti", "online_url": "", "organizer": "Ananya Menon",
     "description": "1-on-1 career mentorship pairing final-year students with senior alumni leaders.",
     "date": _d(22), "deadline": _d(20), "cap": 60, "reg": 60, "checked": 0, "image": "", "tone": "cyan", "cancelled": False},
    {"id": 6, "title": "Chennai Alumni Meet 2026", "short": "Alumni Meet", "chapter": "Chennai", "type": "Community",
     "venue": "Taj Coromandel, Chennai", "online_url": "", "organizer": "Ananya Menon",
     "description": "Annual chapter reunion celebrating NEC alumni milestones and scholarships.",
     "date": _d(-12), "deadline": _d(-13), "cap": 120, "reg": 118, "checked": 109, "image": "", "tone": "violet", "cancelled": False},
]


def _add_event_admin_defaults(event: dict) -> None:
    chapter = next((c for c in CHAPTERS if c["name"] == event["chapter"]), CHAPTERS[0])
    event_date = event["date"].date()
    try:
        zone = ZoneInfo(chapter["timezone"])
    except ZoneInfoNotFoundError:
        # Keep the demo importable on Windows without silently adding a package.
        # event_logic reports this condition for real conversions/tests.
        zone = timezone.utc
    opens = datetime.combine(event_date, time.min, zone).astimezone(timezone.utc)
    closes = datetime.combine(event_date, time(17, 0), zone).astimezone(timezone.utc) + timedelta(hours=2)
    event.update({
        "slug": event["title"].lower().replace(" ", "-").replace("&", "and"),
        "status": "published", "party_mode": "with_family", "visibility": "chapter",
        "allow_choices": True, "max_selections": 1, "allow_spot_registration": False,
        "timezone": chapter["timezone"], "isd_code": chapter["default_isd_code"],
        "start_time": event["date"].strftime("%H:%M"), "end_time": "17:00",
        "checkin_open": True, "checkin_opens_at": opens, "checkin_closes_at": closes,
        "created_by": event["organizer"],
    })


for _event in EVENTS:
    _add_event_admin_defaults(_event)

REGISTERED_EVENT_IDS: set[int] = {6}  # events the signed-in user is already registered for


def event_status(e: dict) -> tuple[str, str, str]:
    """(key, label, tone) for the status indicator on event cards."""
    if e.get("cancelled"):
        return "cancelled", "Cancelled", "red"
    if e["date"].date() < TODAY:
        return "completed", "Completed", "slate"
    if e["date"].date() == TODAY and e["checked"] > 0:
        return "live", "Live now", "green"
    if e["id"] in REGISTERED_EVENT_IDS:
        return "registered", "You're registered", "indigo"
    if e.get("deadline") and e["deadline"].date() < TODAY:
        return "closed", "Registration closed", "slate"
    if e["cap"] - e["reg"] <= 0:
        return "sold_out", "Sold out", "red"
    if (e["cap"] - e["reg"]) <= 15:
        return "filling", "Filling fast", "amber"
    return "open", "Registration open", "indigo"


_FIRST = ["Priya", "Arjun", "Meera", "Karthik", "Divya", "Suresh", "Anitha", "Vignesh", "Lakshmi", "Harish", "Nandhini", "Gokul", "Revathi", "Prakash", "Sangeetha", "Ramesh", "Janani", "Balaji", "Kavya", "Naveen", "Deepa", "Saravanan"]
_LAST = ["Raman", "Menon", "Iyer", "Subramanian", "Krishnan", "Pillai", "Natarajan", "Venkatesh", "Chandran", "Ganesan", "Murugan", "Selvam"]
_ROLES = ["Member", "Member", "Member", "Volunteer", "Organizer", "Member", "Chapter Lead"]
_STATUS = ["Active", "Active", "Active", "Pending", "Active", "Inactive"]


def _build_alumni() -> list[dict]:
    rows = []
    for i in range(38):
        first, last = _FIRST[i % len(_FIRST)], _LAST[(i * 5 + 3) % len(_LAST)]
        rows.append({
            "id": i + 1, "name": f"{first} {last}", "email": f"{first}.{last}@example.com".lower(),
            "batch": 2008 + (i * 7) % 17, "dept": DEPARTMENTS[(i * 3) % len(DEPARTMENTS)],
            "chapter": CHAPTER_NAMES[(i * 2 + i // 3) % len(CHAPTER_NAMES)],
            "focus_group": FOCUS_GROUPS[i % len(FOCUS_GROUPS)],
            "verification": VERIFICATION_STATUSES[(i * 2) % len(VERIFICATION_STATUSES)],
            "role": _ROLES[i % len(_ROLES)], "status": _STATUS[(i * 5) % len(_STATUS)],
            "joined": (TODAY - timedelta(days=37 * (i + 3))).isoformat(),
        })
    return rows


ALUMNI = _build_alumni()

# ---- user & role management ----
PERMISSIONS = [
    ("events.view", "View events", "See events and calendars"),
    ("events.create", "Create events", "Publish new events for a chapter"),
    ("events.manage", "Manage events", "Edit, cancel or archive events"),
    ("registrations.view", "View registrations", "See who registered"),
    ("registrations.export", "Export registrations", "Download rosters as CSV"),
    ("checkin.operate", "Operate check-in desk", "Check guests in at the venue"),
    ("users.manage", "Manage users", "Invite, suspend or remove users"),
    ("roles.assign", "Assign roles", "Change another user's role"),
    ("settings.edit", "Edit settings", "Change association-wide settings"),
]
ROLES = {
    "super_admin": {"label": "Super Admin", "perms": {p[0] for p in PERMISSIONS}},
    "admin": {"label": "Chapter Admin", "perms": {p[0] for p in PERMISSIONS} - {"settings.edit", "roles.assign"}},
    "organizer": {"label": "Event Organizer", "perms": {"events.view", "events.create", "events.manage", "registrations.view", "registrations.export", "checkin.operate"}},
    "volunteer": {"label": "Check-in Volunteer", "perms": {"events.view", "registrations.view", "checkin.operate"}},
    "member": {"label": "Member", "perms": {"events.view"}},
}


def _user(i, name, email, role, status, chapter, last, scope=None):
    return {
        "id": i, "name": name, "email": email, "role": role, "status": status,
        "chapter": chapter, "scope": scope or f"{chapter} Chapter",
        "last_active": last, "permissions": set(ROLES[role]["perms"]),
    }


USERS = [
    _user(1, "Ananya Menon", "ananya.menon@example.com", "organizer", "active", "Chennai", "Active now", "Chennai · Community Events"),
    _user(2, "Rajesh Kumar", "rajesh.kumar@example.com", "super_admin", "active", "Global", "12 minutes ago", "Global · All Chapters & Focus Groups"),
    _user(3, "Divya Subramanian", "divya.subramanian@example.com", "admin", "active", "Singapore", "2 hours ago", "Singapore · Chapter & AI Focus Group"),
    _user(4, "Karthik Natarajan", "karthik.natarajan@example.com", "volunteer", "pending", "Bangalore", "Invitation sent 2 days ago", "Bangalore · Check-in Desk"),
    _user(5, "Meera Pillai", "meera.pillai@example.com", "member", "suspended", "Dubai", "3 weeks ago", "Dubai · Alumni Member"),
    _user(6, "Suresh Venkatesh", "suresh.venkatesh@example.com", "member", "inactive", "Chennai", "5 months ago", "Chennai · Alumni Member"),
]
CURRENT_USER_ID = 1

AUDIT_LOG = [
    {"when": "Today, 10:15 AM", "actor": "Rajesh Kumar", "action": "Role assigned", "target": "Divya Subramanian", "detail": "Set role to Chapter Admin (Singapore)"},
    {"when": "Yesterday, 4:40 PM", "actor": "Rajesh Kumar", "action": "Invitation sent", "target": "Karthik Natarajan", "detail": "Invited as Check-in Volunteer (Bangalore)"},
    {"when": "2 days ago", "actor": "Divya Subramanian", "action": "Status updated", "target": "Meera Pillai", "detail": "Changed status to Suspended"},
]


def log_audit(actor: str, action: str, target: str, detail: str) -> None:
    now = datetime.now().strftime("%I:%M %p").lstrip("0")
    AUDIT_LOG.insert(0, {"when": f"Today, {now}", "actor": actor, "action": action, "target": target, "detail": detail})
