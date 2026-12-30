"""Importing into a calendar that already has events."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.ics_importer.ics import Action, OnExisting

from .harness import Harness
from .helpers import Occurrence, fixture, stored_view

DENVER = ZoneInfo("America/Denver")

# A Local Calendar file with events added in Home Assistant.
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


@pytest.fixture
def calendar() -> Harness:
    """Return a calendar with two events of its own."""
    return Harness(DENVER, HA_CALENDAR)


def _shown(calendar: Harness, month: int, year: int = 2026) -> list[Occurrence]:
    end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=DENVER)
    return stored_view(
        calendar.text, DENVER, datetime(year, month, 1, tzinfo=DENVER), end
    )


def test_other_events_are_left_alone(calendar: Harness) -> None:
    """Events that aren't in the file stay as they were."""
    before = _shown(calendar, 12)
    result = calendar.run(fixture("mychart_request.ics"))
    assert result.count(Action.ADD) == 1
    after = _shown(calendar, 12)
    assert len(after) == len(before) + 1
    assert set(before) < set(after)
    assert "Bring the forms\\, and the card" in calendar.text


def test_reimport_is_skipped(calendar: Harness) -> None:
    """Importing the same file twice changes nothing the second time."""
    calendar.run(fixture("mychart_request.ics"))
    second = calendar.run(fixture("mychart_request.ics"))
    assert second.changes == []
    assert second.count(Action.SKIP) == 1


def test_rescheduled_appointment_updates(calendar: Harness) -> None:
    """A higher SEQUENCE replaces the earlier version of the event."""
    calendar.run(fixture("mychart_request.ics"))
    second = calendar.run(fixture("mychart_rescheduled.ics"))
    assert second.count(Action.UPDATE) == 1
    assert calendar.text.count("7F3A9C21E5B44D0A9E6F1C2B3A4D5E6F") == 1
    assert "2026-12-18T17:00:00+00:00" in {o[1] for o in _shown(calendar, 12)}


def test_older_version_does_not_overwrite_newer(calendar: Harness) -> None:
    """With update_if_newer, an older SEQUENCE is skipped."""
    calendar.run(fixture("mychart_rescheduled.ics"))
    second = calendar.run(fixture("mychart_request.ics"))
    assert second.changes == []
    assert second.events[0].reason == "already on this calendar and up to date"


@pytest.mark.parametrize(
    ("on_existing", "expected"),
    [
        pytest.param(OnExisting.SKIP, Action.SKIP, id="skip"),
        pytest.param(OnExisting.REPLACE, Action.UPDATE, id="replace"),
    ],
)
def test_on_existing_modes(
    calendar: Harness, on_existing: OnExisting, expected: Action
) -> None:
    """Skip and replace modes behave as named, regardless of SEQUENCE."""
    calendar.run(fixture("mychart_rescheduled.ics"))
    second = calendar.run(fixture("mychart_request.ics"), on_existing)
    assert second.events[0].action is expected


def test_event_with_unknown_version(calendar: Harness) -> None:
    """An event we have no record of changes only when asked to replace it."""
    calendar.run(fixture("mychart_request.ics"))
    calendar.records.clear()
    second = calendar.run(fixture("mychart_rescheduled.ics"))
    assert second.changes == []
    assert "Choose Replace" in (second.events[0].reason or "")
    third = calendar.run(fixture("mychart_rescheduled.ics"), OnExisting.REPLACE)
    assert third.count(Action.UPDATE) == 1


def test_series_without_a_record_is_left_alone(calendar: Harness) -> None:
    """A series we didn't import can't be put back by undo, so it isn't changed."""
    calendar.run(fixture("google_recurring.ics"))
    calendar.records.clear()
    before = calendar.text
    second = calendar.run(fixture("google_recurring.ics"), OnExisting.REPLACE)
    standup = next(e for e in second.events if e.uid.startswith("standup"))
    assert standup.action is Action.SKIP
    assert any("could not be undone" in warning for warning in second.warnings)
    assert before.count("RRULE") == calendar.text.count("RRULE")


def test_cancel_removes_the_event(calendar: Harness) -> None:
    """METHOD:CANCEL removes the event, and an older invite can't bring it back."""
    calendar.run(fixture("mychart_request.ics"))
    second = calendar.run(fixture("mychart_cancel.ics"))
    assert second.count(Action.CANCEL) == 1
    assert {o[0] for o in _shown(calendar, 12)} == {"Dentist", "Christmas"}
    third = calendar.run(fixture("mychart_request.ics"))
    assert third.changes == []
    assert third.events[0].reason == "this event was cancelled by a newer file"


def test_cancel_for_unknown_event_is_skipped(calendar: Harness) -> None:
    """Cancelling something that is not on the calendar does nothing."""
    result = calendar.run(fixture("mychart_cancel.ics"))
    assert result.changes == []
    assert result.events[0].reason == "cancelled, and not on this calendar"


def test_cancel_single_occurrence(calendar: Harness) -> None:
    """A CANCEL with only a RECURRENCE-ID removes just that occurrence."""
    calendar.run(fixture("google_recurring.ics"))
    before = _shown(calendar, 5)
    second = calendar.run(fixture("cancel_instance.ics"))
    assert second.count(Action.CANCEL) == 1
    after = _shown(calendar, 5)
    assert [o for o in before if o not in after] == [
        ("Team standup", "2026-05-04T16:30:00+00:00", "2026-05-04T17:00:00+00:00")
    ]


# One occurrence of the fixture's weekly series, moved by a later email.
MOVED = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:standup-weekly@google.com
RECURRENCE-ID;TZID=America/Los_Angeles:%s
DTSTART;TZID=America/Los_Angeles:20260512T150000
DTEND;TZID=America/Los_Angeles:20260512T153000
DTSTAMP:20260501T000000Z
SEQUENCE:3
SUMMARY:Team standup (late)
END:VEVENT
END:VCALENDAR
"""


def test_moved_occurrence_without_its_series(calendar: Harness) -> None:
    """A file with only a changed occurrence changes that one and keeps the rest."""
    calendar.run(fixture("google_recurring.ics"))
    before = _shown(calendar, 5)
    result = calendar.run(MOVED % b"20260511T093000")
    assert result.count(Action.UPDATE) == 1
    after = _shown(calendar, 5)
    assert len(after) == len(before)
    assert [o for o in after if o not in before] == [
        (
            "Team standup (late)",
            "2026-05-12T22:00:00+00:00",
            "2026-05-12T22:30:00+00:00",
        )
    ]


def test_moved_occurrence_that_is_not_in_the_series(calendar: Harness) -> None:
    """A changed occurrence on a date the series doesn't have is skipped."""
    calendar.run(fixture("google_recurring.ics"))
    result = calendar.run(MOVED % b"20260513T093000")
    assert result.changes == []
    assert result.events[0].reason == "that date isn't part of the series"


def test_moved_occurrence_of_an_expanded_series(calendar: Harness) -> None:
    """The same works for a series that was imported as separate events."""
    calendar.run(fixture("london_weekly.ics"))
    uid = "london-weekly@example.com/ics-importer/"
    stamp = calendar.text.split(uid)[3][:16]
    moved = MOVED.replace(b"standup-weekly@google.com", b"london-weekly@example.com")
    moved = moved.replace(b";TZID=America/Los_Angeles:%s", b":%s") % stamp.encode()
    result = calendar.run(moved)
    assert result.count(Action.UPDATE) == 1
    assert calendar.text.count(uid) == 20
    assert "Team standup (late)" in {o[0] for o in _shown(calendar, 5)}


def test_expanded_series_is_replaced_as_a_whole(calendar: Harness) -> None:
    """Re-importing a newer expanded series replaces every expanded event."""
    calendar.run(fixture("london_weekly.ics"))
    newer = fixture("london_weekly.ics").replace(
        b"DTSTAMP:20260101T000000Z", b"DTSTAMP:20260301T000000Z"
    )
    second = calendar.run(newer)
    assert calendar.text.count("london-weekly@example.com/ics-importer/") == 20
    assert second.count(Action.UPDATE) == 2


def test_hidden_cancelled_event_is_not_duplicated() -> None:
    """Version 0.1.0 left cancelled events in the file, hidden. They make way."""
    hidden = Harness(DENVER, HA_CALENDAR)
    hidden.run(fixture("mychart_request.ics"))
    text = hidden.text.replace(
        "UID:7F3A9C21E5B44D0A9E6F1C2B3A4D5E6F",
        "STATUS:CANCELLED\nUID:7F3A9C21E5B44D0A9E6F1C2B3A4D5E6F",
    )
    assert text != hidden.text
    calendar = Harness(DENVER, text)
    result = calendar.run(fixture("mychart_request.ics"))
    assert result.count(Action.ADD) == 1
    assert calendar.text.count("7F3A9C21E5B44D0A9E6F1C2B3A4D5E6F") == 1
    assert len(_shown(calendar, 12)) == 3


def test_repeated_hour_is_skipped() -> None:
    """The second 1:30 on the night clocks go back can't be stored, so it's skipped."""
    calendar = Harness(DENVER)
    data = (
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:late@example.com\n"
        "DTSTAMP:20260101T000000Z\nDTSTART:20261101T083000Z\n"
        "DTEND:20261101T090000Z\nSUMMARY:Late\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    result = calendar.run(data.encode())
    assert result.changes == []
    assert any("hour that repeats" in warning for warning in result.warnings)
    earlier = calendar.run(data.replace("T08", "T07").encode())
    assert earlier.count(Action.ADD) == 1
