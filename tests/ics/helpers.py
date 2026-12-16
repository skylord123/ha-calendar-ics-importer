"""Helpers that compare what Home Assistant would show with an independent oracle."""

from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

from ical.calendar_stream import IcsCalendarStream
from ical.event import EventStatus
from icalendar import Calendar
import recurring_ical_events

FIXTURES = Path(__file__).parent.parent / "fixtures" / "ics"

type Occurrence = tuple[str, str, str]


def fixture(name: str) -> bytes:
    """Return the bytes of a fixture file."""
    return (FIXTURES / name).read_bytes()


def _key(value: date | datetime, local_tz: tzinfo) -> str:
    if not isinstance(value, datetime):
        return value.isoformat()
    if value.tzinfo is None:
        value = value.replace(tzinfo=local_tz)
    return value.astimezone(UTC).isoformat()


def _end(start: date | datetime, end: date | datetime | None) -> date | datetime:
    if end is None:
        return start if isinstance(start, datetime) else start + timedelta(days=1)
    if not isinstance(start, datetime) and end <= start:
        return start + timedelta(days=1)
    return end


def stored_view(
    text: str, local_tz: tzinfo, start: datetime, end: datetime
) -> list[Occurrence]:
    """Occurrences as Local Calendar loads them from its file (cancelled ones hidden)."""
    calendar = IcsCalendarStream.calendar_from_ics(text)
    result = []
    for event in calendar.timeline_tz(local_tz).overlapping(start, end):
        if event.status == EventStatus.CANCELLED:
            continue
        result.append(
            (
                event.summary or "",
                _key(event.start, local_tz),
                _key(_end(event.start, event.end), local_tz),
            )
        )
    return sorted(result, key=lambda o: (o[1], o[0]))


def oracle_view(
    data: bytes, local_tz: tzinfo, start: datetime, end: datetime
) -> list[Occurrence]:
    """Occurrences computed straight from the source file by recurring-ical-events."""
    result = []
    for calendar in Calendar.from_ical(data.decode("utf-8-sig"), multiple=True):
        for event in recurring_ical_events.of(calendar).between(start, end):
            if str(event.get("STATUS", "")).upper() == "CANCELLED":
                continue
            event_start = event["DTSTART"].dt
            event_end = event["DTEND"].dt if "DTEND" in event else None
            if event_end is None and "DURATION" in event:
                event_end = event_start + event["DURATION"].dt
            summary = str(event.get("SUMMARY", "")).strip() or "(no title)"
            result.append(
                (
                    summary,
                    _key(event_start, local_tz),
                    _key(_end(event_start, event_end), local_tz),
                )
            )
    return sorted(result, key=lambda o: (o[1], o[0]))
