"""Render clean events in the exact text dialect Local Calendar writes.

Each event is serialized with `icalendar`, parsed with `ical` the same strict
way Local Calendar loads its file, and serialized again with `ical`. The text
we splice into the calendar file is therefore what Local Calendar itself would
have written for that event.
"""

from dataclasses import dataclass

from ical.calendar import Calendar as IcalCalendar
from ical.calendar_stream import IcsCalendarStream
from ical.event import Event as IcalEvent
from ical.exceptions import CalendarParseError
from ical.timezone import Timezone
from icalendar import Calendar, Event

from .errors import Notice
from .normalize import NormalizedGroup
from .splice import split_calendar

PRODID = "-//ics-importer//Calendar ICS Importer//EN"

# Properties an event keeps when its full form will not load in Local Calendar.
_ESSENTIAL = {
    "UID",
    "DTSTAMP",
    "DTSTART",
    "DTEND",
    "DURATION",
    "SUMMARY",
    "DESCRIPTION",
    "LOCATION",
    "STATUS",
    "SEQUENCE",
    "RRULE",
    "RDATE",
    "EXDATE",
    "RECURRENCE-ID",
    "TRANSP",
}


def new_calendar(
    events: list[IcalEvent] | None = None, timezones: list[Timezone] | None = None
) -> IcalCalendar:
    """Build an `ical` calendar (pydantic fields are filled after creation)."""
    calendar = IcalCalendar()
    calendar.events.extend(events or [])
    calendar.timezones.extend(timezones or [])
    return calendar


class RenderError(Exception):
    """An event could not be turned into something Local Calendar can load."""


@dataclass(slots=True)
class Rendered:
    """The VEVENT text blocks for one group, and the parsed events."""

    blocks: list[str]
    events: list[IcalEvent]


def render_group(group: NormalizedGroup) -> tuple[Rendered, list[Notice]]:
    """Render one group, falling back to its essential properties if needed."""
    notices: list[Notice] = []
    try:
        return _render(group.components), notices
    except (CalendarParseError, ValueError, TypeError) as err:
        first_error = err
    reduced = [_essential(component) for component in group.components]
    try:
        rendered = _render(reduced)
    except (CalendarParseError, ValueError, TypeError) as err:
        raise RenderError(str(err)) from first_error
    notices.append(
        Notice(
            "reduced",
            "Some extra details (attendees, reminders or custom fields) could not be kept",
            group.summary,
        )
    )
    return rendered, notices


def _render(components: list[Event]) -> Rendered:
    if not components:
        return Rendered(blocks=[], events=[])
    source = Calendar()
    source.add("PRODID", PRODID)
    source.add("VERSION", "2.0")
    for component in components:
        source.add_component(component)
    text = source.to_ical().decode()
    parsed = IcsCalendarStream.calendar_from_ics(text)
    if len(parsed.events) != len(components):
        raise ValueError("An event was lost while rendering")
    output = IcsCalendarStream.calendar_to_ics(new_calendar(events=parsed.events))
    blocks = [
        block.text for block in split_calendar(output).blocks if block.kind == "VEVENT"
    ]
    if len(blocks) != len(components):
        raise ValueError("An event was lost while rendering")
    return Rendered(blocks=blocks, events=list(parsed.events))


def _essential(component: Event) -> Event:
    reduced = Event()
    for name in component:
        if name.upper() in _ESSENTIAL:
            for value in (
                component.get(name)
                if isinstance(component.get(name), list)
                else [component.get(name)]
            ):
                reduced.add(name, value, encode=False)
    return reduced


def render_events(events: list[IcalEvent]) -> list[str]:
    """Render already-parsed `ical` events (used for edits to existing events)."""
    if not events:
        return []
    output = IcsCalendarStream.calendar_to_ics(new_calendar(events=events))
    return [
        block.text for block in split_calendar(output).blocks if block.kind == "VEVENT"
    ]


def render_timezone(key: str) -> str | None:
    """Return a VTIMEZONE block for an IANA zone, as Local Calendar writes it."""
    try:
        timezone = Timezone.from_tzif(key)
    except ValueError, LookupError:
        return None
    output = IcsCalendarStream.calendar_to_ics(new_calendar(timezones=[timezone]))
    blocks = [
        block.text
        for block in split_calendar(output).blocks
        if block.kind == "VTIMEZONE"
    ]
    return blocks[0] if blocks else None
