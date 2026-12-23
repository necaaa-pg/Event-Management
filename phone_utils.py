"""Temporary standalone phone normalization utility for F2.

Why this file lives at the repository root:
    The repository currently has a root ``app.py`` module. Creating an
    ``app/`` package right now would shadow ``app.py`` and break existing
    imports (``from app import app`` / ``uvicorn app:app``). Once the team
    approves moving ``app.py`` into ``app/main.py`` with F1, move this
    function into ``app/utils.py`` and delete this temporary module.

Exception note (temporary):
    Vigneshwara's F5 ``DomainError`` / ``ValidationError`` framework is not
    yet available in the repository. Until F5 lands, invalid inputs raise
    standard ``ValueError`` with clear messages. Do not create a competing
    custom exception hierarchy here.
"""

from __future__ import annotations

import re

# Standard ASCII E.164 calling code format: '+' followed by 1 to 3 digits
# (covers chapters in the repo such as +1, +44, +65, +91, +971).
# Note: DB schema defines VARCHAR(6) for isd_code; confirm with team if
# 4-5 digit codes (e.g. NANP area-style prefixes) or disallowing '+0...'
# should be enforced.
_ISD_PATTERN = re.compile(r"\+[0-9]{1,3}")
_NON_DIGIT_PATTERN = re.compile(r"[^0-9]")

MIN_MOBILE_DIGITS = 6
MAX_MOBILE_DIGITS = 15


def normalize_phone(isd: str, digits: str) -> tuple[str, str]:
    """Validate ISD code and normalize mobile digits for composite identity.

    Rules (per F2 specification):
        - Both ``isd`` and ``digits`` must be strings.
        - Validate ``isd`` against the ``+NN`` format (``+`` followed by
          1-3 ASCII digits) and preserve it **exactly as typed**.
        - Strip all non-digit ASCII characters from ``digits`` while
          preserving leading zeros.
        - Do **not** auto-convert ``00`` prefixes or apply country-specific
          mobile length/prefix rules.
        - Validate normalized mobile length is between 6 and 15 digits
          (inclusive).

    Returns:
        ``(isd_code, normalized_mobile)`` as a pair of strings.

    Raises:
        ValueError: Temporary exception until F5 ``ValidationError`` is
            available (``code='invalid_input'``).
    """
    if not isinstance(isd, str):
        raise ValueError("ISD code must be a string.")
    if not isinstance(digits, str):
        raise ValueError("Mobile number must be a string.")

    # Preserve ISD exactly as typed after strict format check (no strip / no 00 rewrite).
    if not _ISD_PATTERN.fullmatch(isd):
        raise ValueError(
            "Invalid ISD code. Expected '+' followed by 1 to 3 digits (e.g. +91, +65, +971)."
        )

    # Remove spaces, hyphens, parentheses, '+' and any other non-ASCII-digit chars.
    # Leading zeros are intentionally preserved.
    mobile = _NON_DIGIT_PATTERN.sub("", digits)

    if not mobile:
        raise ValueError("Mobile number is required.")
    if len(mobile) < MIN_MOBILE_DIGITS or len(mobile) > MAX_MOBILE_DIGITS:
        raise ValueError(
            f"Mobile number must contain between {MIN_MOBILE_DIGITS} and {MAX_MOBILE_DIGITS} digits."
        )

    return isd, mobile
