"""Merging into a calendar that already has events."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.ics_importer.ics import Action, OnExisting, prepare_import
from custom_components.ics_importer.ics.errors import TargetCalendarError

from .helpers import fixture, stored_view

DENVER = ZoneInfo("America/Denver")
NOW = datetime(2026, 6, 1, tzinfo=UTC)

# What a Local Calendar file looks like after events were added in Home
# Assistant: floating local times, a VTIMEZONE, ical's PRODID and layout.
HA_CALENDAR = """BEGIN:VCALENDAR
PRODID:-//homeassistant.io//local_calendar 1.0//EN
VERSION:2.0
BEGIN:VEVENT
DTSTAMP:20261201T170000
UID:4a87478a-f8d4-11f1-9d49-96391ec2da09
DTSTART:20261220T090000
DTEND:20261220T100000
SUMMARY:Dentist
DESCRIPTION:Bring the forms\\, and the card
END:VEVENT
BEGIN:VEVENT
DTSTAMP:20261201T170000
UID:5b98589b-f8d4-11f1-9d49-96391ec2da09
DTSTART;VALUE=DATE:20261225
DTEND;VALUE=DATE:20261226
SUMMARY:Christmas
RRULE:FREQ=YEARLY
END:VEVENT
END:VCALENDAR
"""


def _import(name: str, existing: str = HA_CALENDAR, **kwargs: object):
    return prepare_import(fixture(name), existing, local_tz=DENVER, now=NOW, **kwargs)  # type: ignore[arg-type]


def test_existing_events_are_kept_byte_for_byte() -> None:
    """Existing events are copied through exactly; new ones are appended."""
    result = _import("mychart_request.ics")
    assert result.new_text is not None
    assert result.new_text.startswith(HA_CALENDAR.removesuffix("END:VCALENDAR\n"))
    assert result.new_text.endswith("END:VCALENDAR\n")
    assert result.count(Action.ADD) == 1


def test_reimport_is_skipped() -> None:
    """Importing the same file twice changes nothing the second time."""
    first = _import("mychart_request.ics")
    assert first.new_text is not None
    second = _import("mychart_request.ics", first.new_text)
    assert second.new_text is None
    assert second.count(Action.SKIP) == 1


def test_rescheduled_appointment_updates() -> None:
    """A higher SEQUENCE replaces the earlier version of the event."""
    first = _import("mychart_request.ics")
    assert first.new_text is not None
    second = _import("mychart_rescheduled.ics", first.new_text)
    assert second.count(Action.UPDATE) == 1
    assert second.new_text is not None
    assert second.new_text.count("7F3A9C21E5B44D0A9E6F1C2B3A4D5E6F") == 1
    assert "DTSTART:20261218T170000Z" in second.new_text
    assert "Dentist" in second.new_text


def test_older_version_does_not_overwrite_newer() -> None:
    """With update_if_newer, an older SEQUENCE is skipped."""
    first = _import("mychart_rescheduled.ics")
    assert first.new_text is not None
    second = _import("mychart_request.ics", first.new_text)
    assert second.new_text is None
    assert second.events[0].reason == "already on this calendar and up to date"


@pytest.mark.parametrize(
    ("on_existing", "expected"),
    [
        pytest.param(OnExisting.SKIP, Action.SKIP, id="skip"),
        pytest.param(OnExisting.REPLACE, Action.UPDATE, id="replace"),
    ],
)
def test_on_existing_modes(on_existing: OnExisting, expected: Action) -> None:
    """Skip and replace modes behave as named, regardless of SEQUENCE."""
    first = _import("mychart_rescheduled.ics")
    assert first.new_text is not None
    second = _import("mychart_request.ics", first.new_text, on_existing=on_existing)
    assert second.events[0].action is expected


def test_cancel_hides_the_event() -> None:
    """METHOD:CANCEL marks the event cancelled, so Home Assistant hides it."""
    first = _import("mychart_request.ics")
    assert first.new_text is not None
    second = _import("mychart_cancel.ics", first.new_text)
    assert second.count(Action.CANCEL) == 1
    assert second.new_text is not None
    assert "STATUS:CANCELLED" in second.new_text
    window = (datetime(2026, 12, 1, tzinfo=DENVER), datetime(2027, 1, 1, tzinfo=DENVER))
    summaries = [o[0] for o in stored_view(second.new_text, DENVER, *window)]
    assert not any("Alex Example" in summary for summary in summaries)
    assert "Dentist" in summaries


def test_cancel_for_unknown_event_is_skipped() -> None:
    """Cancelling something that is not on the calendar does nothing."""
    result = _import("mychart_cancel.ics")
    assert result.new_text is None
    assert result.events[0].reason == "cancelled, and not on this calendar"


def test_cancel_single_occurrence() -> None:
    """A CANCEL with only a RECURRENCE-ID removes just that occurrence."""
    first = _import("google_recurring.ics")
    assert first.new_text is not None
    window = (datetime(2026, 5, 1, tzinfo=DENVER), datetime(2026, 5, 31, tzinfo=DENVER))
    before = stored_view(first.new_text, DENVER, *window)
    second = _import("cancel_instance.ics", first.new_text)
    assert second.count(Action.CANCEL) == 1
    assert second.new_text is not None
    after = stored_view(second.new_text, DENVER, *window)
    removed = [o for o in before if o not in after]
    assert removed == [
        ("Team standup", "2026-05-04T16:30:00+00:00", "2026-05-04T17:00:00+00:00")
    ]


def test_expanded_series_is_replaced_as_a_whole() -> None:
    """Re-importing a newer expanded series replaces every expanded event."""
    first = prepare_import(
        fixture("london_weekly.ics"), HA_CALENDAR, local_tz=DENVER, now=NOW
    )
    assert first.new_text is not None
    newer = fixture("london_weekly.ics").replace(
        b"DTSTAMP:20260101T000000Z", b"DTSTAMP:20260301T000000Z"
    )
    second = prepare_import(newer, first.new_text, local_tz=DENVER, now=NOW)
    assert second.new_text is not None
    assert second.new_text.count("london-weekly@example.com/ics-importer/") == 20
    assert second.count(Action.UPDATE) == 2


def test_unreadable_target_is_refused() -> None:
    """A calendar file that Local Calendar itself could not load is never touched."""
    with pytest.raises(TargetCalendarError):
        _import("mychart_request.ics", "BEGIN:VCALENDAR\nBEGIN:VEVENT\nEND:VCALENDAR\n")


def test_crlf_target_keeps_crlf() -> None:
    """A file with CRLF line endings stays CRLF, including the new events."""
    crlf = HA_CALENDAR.replace("\n", "\r\n")
    result = _import("mychart_request.ics", crlf)
    assert result.new_text is not None
    assert result.new_text.startswith(crlf.removesuffix("END:VCALENDAR\r\n"))
    assert "\n" not in result.new_text.replace("\r\n", "")


def test_vtimezone_added_once() -> None:
    """A VTIMEZONE for a zone used by new events is added only if missing."""
    first = _import("outlook_windows_tz.ics")
    assert first.new_text is not None
    assert first.new_text.count("TZID:America/Denver") == 1
    again = _import("rdate.ics", first.new_text)
    assert again.new_text is not None
    assert again.new_text.count("TZID:America/Denver") == 1
    assert again.new_text.count("TZID:America/New_York") == 1
