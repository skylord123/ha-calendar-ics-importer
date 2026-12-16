"""Imported event times must match an independent reading of the source file."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.ics_importer.ics import prepare_import

from .helpers import fixture, oracle_view, stored_view

NOW = datetime(2026, 6, 1, tzinfo=UTC)
DENVER = ZoneInfo("America/Denver")
LONDON = ZoneInfo("Europe/London")
SYDNEY = ZoneInfo("Australia/Sydney")


@pytest.mark.parametrize(
    "local_tz", [DENVER, LONDON, SYDNEY], ids=["denver", "london", "sydney"]
)
@pytest.mark.parametrize(
    "name",
    [
        "mychart_request.ics",
        "google_recurring.ics",
        "outlook_windows_tz.ics",
        "outlook_display_name_tz.ics",
        "apple_allday.ics",
        "london_weekly.ics",
        "floating.ics",
        "custom_fixed_offset.ics",
        "rdate.ics",
        "thisandfuture.ics",
        "hourly.ics",
        "orphan_override.ics",
        "multi_calendar.ics",
    ],
)
def test_times_match_oracle(name: str, local_tz: ZoneInfo) -> None:
    """Every occurrence lands at the same instant as the oracle computes."""
    data = fixture(name)
    result = prepare_import(data, "", local_tz=local_tz, now=NOW)
    assert result.new_text is not None
    start = datetime(2025, 12, 1, tzinfo=local_tz)
    end = datetime(2027, 6, 1, tzinfo=local_tz)
    assert stored_view(result.new_text, local_tz, start, end) == oracle_view(
        data, local_tz, start, end
    )


def test_london_series_in_london_stays_a_series() -> None:
    """A winter-start London series is kept as one repeating event when HA is in London."""
    result = prepare_import(fixture("london_weekly.ics"), "", local_tz=LONDON, now=NOW)
    assert result.new_text is not None
    assert result.new_text.count("BEGIN:VEVENT") == 2
    assert "RRULE:FREQ=WEEKLY;COUNT=20" in result.new_text


def test_london_series_elsewhere_is_expanded() -> None:
    """Outside London, the winter-start series becomes separate exact events."""
    result = prepare_import(fixture("london_weekly.ics"), "", local_tz=DENVER, now=NOW)
    assert result.new_text is not None
    assert result.new_text.count("london-weekly@example.com/ics-importer/") == 20
    assert any("separate events" in warning for warning in result.warnings)


def test_windows_zone_is_mapped_to_iana() -> None:
    """Exchange's 'Mountain Standard Time' becomes America/Denver."""
    result = prepare_import(
        fixture("outlook_windows_tz.ics"), "", local_tz=DENVER, now=NOW
    )
    assert result.new_text is not None
    assert "DTSTART;TZID=America/Denver:20260205T140000" in result.new_text
    assert "BEGIN:VTIMEZONE" in result.new_text


def test_display_name_zone_is_mapped_by_rules() -> None:
    """Outlook's '(UTC-05:00) Eastern Time (US & Canada)' becomes America/New_York."""
    result = prepare_import(
        fixture("outlook_display_name_tz.ics"), "", local_tz=DENVER, now=NOW
    )
    assert result.new_text is not None
    assert "TZID=America/New_York" in result.new_text
    assert "(UTC-05:00)" not in result.new_text
