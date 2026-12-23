from datetime import date

import pytest

from event_logic import ALLOWED_MOVES, PRESETS, default_checkin_window, fmt_tz, make_slug, move_status, unique_slug


@pytest.mark.parametrize("value, expected", [
    ("Walk & Talk 2026", "walk-talk-2026"),
    ("  A__B  ", "a-b"),
    ("!!!", "event"),
])
def test_make_slug(value, expected):
    assert make_slug(value) == expected


def test_slug_is_limited_and_unique():
    slug = make_slug("x" * 200)
    assert len(slug) == 80
    assert unique_slug("Event", {"event", "event-2"}) == "event-3"


def test_presets_and_status_moves():
    assert PRESETS["walk_talk"]["party_mode"] == "with_family"
    assert PRESETS["workshop"]["max_selections"] == 2
    assert PRESETS["custom"] == {}
    assert move_status("draft", "published") is None
    assert move_status("archived", "draft")
    assert ALLOWED_MOVES["archived"] == set()


def test_checkin_window_and_format():
    opens, closes = default_checkin_window(date(2026, 12, 23), "17:00", "UTC")
    assert opens < closes
    assert "UTC" in fmt_tz(opens, "UTC")

