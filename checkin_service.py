"""Temporary F2 check-in business logic service for Phase 3A demo mode.

Architecture separation:
    - Templates / UI: ``templates/public/checkin.html`` & partials
    - Routes: thin FastAPI handlers in ``app.py``
    - Phone normalization: ``phone_utils.normalize_phone(isd, digits)``
    - Business logic: this module
    - Temporary storage: ``demo_checkin_store.DemoCheckinStore``

F5 alignment note:
    Vigneshwara's F5 ``app/exceptions.py`` is NOT yet implemented in the repo.
    Instead of creating a competing ``DomainError`` hierarchy, this module
    returns a plain ``CheckinOutcome`` result carrying the exact documented
    error ``code``, friendly ``message``, ``http_status``, and ``log_level``
    from ``Exceptions and Logging(1).pdf`` (§5.3 C-01..C-12).

Open spec conflicts (left documented for mentor approval — NOT silently changed):
    1. Phone letters: Plan F2 strips all non-digits vs F5 C-05 says reject letters.
       Currently calls existing ``phone_utils.normalize_phone`` unchanged.
    2. ``invalid_input`` type: Plan §6.3 uses ``ValidationError`` vs F5 PDF uses
       base ``DomainError``.
    3. Lock timeout ``busy`` type: Plan §6.3 uses ``BusyError`` vs F5 PDF C-12
       uses ``CheckinError · busy``.
    4. Delivery status: Plan §6.3 uses true HTTP statuses vs F5 PDF §6/§11 #1
       proposes 303 redirects for form/button flows.

Privacy rule (§8.5):
    Never log mobile numbers, names, email addresses, raw form payloads, or
    SQL parameters. Logs record IDs and error codes only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from demo_checkin_store import DemoCheckinStore
from phone_utils import normalize_phone

logger = logging.getLogger(__name__)

# Common ISD options shown on the public check-in selector.
ISD_OPTIONS: list[list[str]] = [
    ["+91", "+91 (India)"],
    ["+65", "+65 (Singapore)"],
    ["+971", "+971 (UAE)"],
    ["+44", "+44 (UK)"],
    ["+1", "+1 (USA / Canada)"],
    ["+60", "+60 (Malaysia)"],
    ["+61", "+61 (Australia)"],
]

# Exact documented friendly messages and codes from Exceptions and Logging(1).pdf (§5.3).
MESSAGES = {
    "event_missing": ("We couldn't find that event.", 404, "INFO"),
    "event_archived": ("Check-in for this event has closed.", 409, "INFO"),
    "window_closed": ("Check-in for this event is not open right now.", 409, "INFO"),
    "checkin_off": ("Check-in has been paused by the organisers.", 409, "INFO"),
    "invalid_input": ("Please enter a valid country code and mobile number.", 400, "INFO"),
    "not_registered": (
        "We couldn't find that number. Please see the desk.",
        404,
        "INFO",
    ),
    "registration_inactive": (
        "This registration is no longer active. Please see the desk.",
        404,
        "INFO",
    ),
    "already_checked_in": ("You're already checked in. Welcome!", 409, "INFO"),
    "choice_full": ("Sorry, that choice is full. Please pick another.", 409, "INFO"),
    "too_many_picks": (
        "Please pick no more than the allowed number of choices.",
        409,
        "INFO",
    ),
    "choice_invalid": ("That choice isn't available.", 409, "WARNING"),
}


@dataclass(frozen=True)
class CheckinOutcome:
    """Plain result object returned by demo check-in operations (not an exception class)."""

    ok: bool
    code: str = "ok"
    message: str = ""
    http_status: int = 200
    log_level: str = "INFO"
    event: dict | None = None
    registration: dict | None = None
    choices: list[dict] = field(default_factory=list)
    checkin: dict | None = None
    selected_choices: list[dict] = field(default_factory=list)
    normalized_isd: str = ""
    normalized_mobile: str = ""


def _refusal(code: str, *, event: dict | None = None, registration_id: int | None = None, choice_id: int | None = None) -> CheckinOutcome:
    message, status, level = MESSAGES[code]
    event_id = event["id"] if event else "none"
    parts = [f"event={event_id}", f"refused code={code}"]
    if registration_id is not None:
        parts.append(f"registration={registration_id}")
    if choice_id is not None:
        parts.append(f"choice={choice_id}")
    log_msg = " ".join(parts)
    if level == "WARNING":
        logger.warning(log_msg)
    else:
        logger.info(log_msg)
    return CheckinOutcome(
        ok=False,
        code=code,
        message=message,
        http_status=status,
        log_level=level,
        event=event,
    )


def _to_utc(dt: datetime) -> datetime:
    """Ensure aware UTC comparison; naive timestamps are treated as UTC in demo mode."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def check_event_availability(event: dict | None, now: datetime | None = None) -> tuple[bool, str]:
    """Validate event existence, archived status, manual toggle, and §6.2 time window.

    Returns ``(is_allowed, code)`` where code is ``'ok'``, ``'event_missing'``,
    ``'event_archived'``, ``'checkin_off'``, or ``'window_closed'``.
    """
    if event is None or event.get("status") == "draft":
        return False, "event_missing"
    if event.get("status") == "archived":
        return False, "event_archived"

    # §6.2 master switch: closes check-in anytime inside the window.
    if not event.get("checkin_open", False):
        return False, "checkin_off"

    current = _to_utc(now or datetime.now(timezone.utc))
    opens_at = event.get("checkin_opens_at")
    closes_at = event.get("checkin_closes_at")
    if opens_at is not None and current < _to_utc(opens_at):
        return False, "window_closed"
    if closes_at is not None and current > _to_utc(closes_at):
        return False, "window_closed"
    return True, "ok"


def _parse_choice_ids(raw_choice_ids: list[str] | list[int] | None) -> list[int] | None:
    if not raw_choice_ids:
        return []
    parsed: list[int] = []
    seen: set[int] = set()
    for raw in raw_choice_ids:
        text_val = str(raw).strip()
        if not text_val:
            continue
        if not text_val.isdigit():
            return None
        cid = int(text_val)
        if cid not in seen:
            seen.add(cid)
            parsed.append(cid)
    return parsed


def lookup_registration(
    store: DemoCheckinStore,
    slug: str,
    isd_code: str,
    digits: str,
    *,
    now: datetime | None = None,
) -> CheckinOutcome:
    """Step 1 of the check-in flow: validate availability, phone, and registration."""
    event = store.get_event_by_slug(slug)
    allowed, avail_code = check_event_availability(event, now=now)
    if not allowed:
        return _refusal(avail_code, event=event)

    try:
        norm_isd, norm_mobile = normalize_phone(isd_code, digits)
    except ValueError:
        return _refusal("invalid_input", event=event)

    reg = store.get_registration(event["id"], norm_isd, norm_mobile)
    if not reg:
        return _refusal("not_registered", event=event)
    if not reg.get("is_active", False):
        return _refusal("registration_inactive", event=event, registration_id=reg["id"])
    if store.get_checkin(event["id"], norm_isd, norm_mobile):
        return _refusal("already_checked_in", event=event, registration_id=reg["id"])

    choices = store.get_choices_for_event(event["id"], active_only=True) if event.get("allow_choices") else []
    logger.info("event=%s lookup ok registration=%s", event["id"], reg["id"])
    return CheckinOutcome(
        ok=True,
        code="ok",
        event=event,
        registration=reg,
        choices=choices,
        normalized_isd=norm_isd,
        normalized_mobile=norm_mobile,
    )


def submit_checkin(
    store: DemoCheckinStore,
    slug: str,
    isd_code: str,
    digits: str,
    selected_choice_ids: list[str] | list[int] | None = None,
    *,
    now: datetime | None = None,
) -> CheckinOutcome:
    """Step 2 of the check-in flow: REVALIDATE ALL RULES before recording check-in.

    NOTE: In Phase 3A demo mode, a single-process ``threading.Lock`` guards
    the demo check-then-write block. Production MySQL ``GET_LOCK``/``RELEASE_LOCK``
    and DB unique constraints will replace this once Brightton's F1 lands.
    """
    current = _to_utc(now or datetime.now(timezone.utc))
    with store.lock:
        event = store.get_event_by_slug(slug)
        allowed, avail_code = check_event_availability(event, now=current)
        if not allowed:
            return _refusal(avail_code, event=event)

        try:
            norm_isd, norm_mobile = normalize_phone(isd_code, digits)
        except ValueError:
            return _refusal("invalid_input", event=event)

        reg = store.get_registration(event["id"], norm_isd, norm_mobile)
        if not reg:
            return _refusal("not_registered", event=event)
        if not reg.get("is_active", False):
            return _refusal("registration_inactive", event=event, registration_id=reg["id"])
        if store.get_checkin(event["id"], norm_isd, norm_mobile):
            return _refusal("already_checked_in", event=event, registration_id=reg["id"])

        parsed_ids = _parse_choice_ids(selected_choice_ids)
        if parsed_ids is None:
            return _refusal("choice_invalid", event=event, registration_id=reg["id"])

        selected_choices: list[dict] = []
        if event.get("allow_choices"):
            max_sel = int(event.get("max_selections") or 0)
            if max_sel > 0 and len(parsed_ids) > max_sel:
                return _refusal("too_many_picks", event=event, registration_id=reg["id"])

            # Validate every submitted choice against event ownership, active flag, and capacity.
            for cid in parsed_ids:
                choice = store.get_choice_by_id(cid)
                if not choice or choice["event_id"] != event["id"] or not choice.get("is_active", False):
                    return _refusal(
                        "choice_invalid",
                        event=event,
                        registration_id=reg["id"],
                        choice_id=cid,
                    )
                if choice["remaining"] <= 0:
                    return _refusal(
                        "choice_full",
                        event=event,
                        registration_id=reg["id"],
                        choice_id=cid,
                    )
                selected_choices.append(choice)
        else:
            # Event does not use choices; reject any tampered choice submission.
            if parsed_ids:
                return _refusal("choice_invalid", event=event, registration_id=reg["id"])

        # Perform demo write via store API (inline duplicate guard under the same lock).
        try:
            checkin = store.atomic_create_checkin(
                event_id=event["id"],
                registration_id=reg["id"],
                isd_code=norm_isd,
                mobile=norm_mobile,
                choice_ids=parsed_ids,
                checked_in_at=current,
            )
        except RuntimeError:
            return _refusal("already_checked_in", event=event, registration_id=reg["id"])

    logger.info("event=%s check-in ok registration=%s checkin=%s", event["id"], reg["id"], checkin["id"])
    return CheckinOutcome(
        ok=True,
        code="ok",
        message="You're checked in! Welcome to the event.",
        http_status=200,
        event=event,
        registration=reg,
        checkin=checkin,
        selected_choices=selected_choices,
        normalized_isd=norm_isd,
        normalized_mobile=norm_mobile,
    )
