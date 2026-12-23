"""The only source of user-facing refusal and error messages."""

GENERIC = "Something went wrong on our side. Please try again."
MESSAGES = {
    "event_missing": "We couldn\u2019t find that event.",
    "page_missing": "We couldn\u2019t find that page.",
    "member_missing": "We couldn\u2019t find that member.",
    "user_missing": "We couldn\u2019t find that item.",
    "out_of_scope": "You don\u2019t have access to this action.",
    "invalid_input": "Please check the details and try again.",
    "registration_closed": "Registration for this event has closed.",
    "event_cancelled": "This event has been cancelled.",
    "event_full": "Sorry, this event is full.",
    "already_registered": "You\u2019re already registered for this event.",
    "window_closed": "Check-in for this event is not open right now.",
    "user_exists": "That email address is already in use.",
    "self_scope_edit": "You can\u2019t change your own access.",
    "last_global_admin": "There must be at least one global administrator.",
}
messages = MESSAGES
