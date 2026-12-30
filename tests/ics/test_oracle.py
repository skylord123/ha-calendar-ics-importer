"""Imported event times must match an independent reading of the source file."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from .harness import Harness
from .helpers import fixture, oracle_view, stored_view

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
    harness = Harness(local_tz)
    harness.run(data)
    start = datetime(2025, 12, 1, tzinfo=local_tz)
    end = datetime(2027, 6, 1, tzinfo=local_tz)
    assert stored_view(harness.text, local_tz, start, end) == oracle_view(
        data, local_tz, start, end
    )


def test_london_series_in_london_stays_a_series() -> None:
    """A winter-start London series is kept as one repeating event when HA is in London."""
    harness = Harness(LONDON)
    harness.run(fixture("london_weekly.ics"))
    assert harness.text.count("BEGIN:VEVENT") == 2
    assert "RRULE:FREQ=WEEKLY;COUNT=20" in harness.text


def test_london_series_elsewhere_is_expanded() -> None:
    """Outside London, the winter-start series becomes separate exact events."""
    harness = Harness(DENVER)
    result = harness.run(fixture("london_weekly.ics"))
    assert harness.text.count("london-weekly@example.com/ics-importer/") == 20
    assert any("separate events" in warning for warning in result.warnings)


@pytest.mark.parametrize(
    "name", ["outlook_windows_tz.ics", "outlook_display_name_tz.ics"]
)
def test_outlook_zones_are_recognized(name: str) -> None:
    """Outlook's own zone names are matched, so the series stays one event."""
    harness = Harness(DENVER)
    result = harness.run(fixture(name))
    assert harness.text.count("RRULE:") == 1
    assert "/ics-importer/" not in harness.text
    assert not any("separate events" in warning for warning in result.warnings)
