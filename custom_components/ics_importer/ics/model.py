"""Events as plain data: what we ask the calendar to store, and what it shows."""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
import hashlib
import json
from typing import Any, Self

from dateutil.rrule import rrulestr

# Separate events made from one source event share its UID, plus this and a date.
EXPANDED_UID_SEPARATOR = "/ics-importer/"

type When = date | datetime
type Occurrence = tuple[str, str, str]


@dataclass(slots=True, frozen=True)
class Details:
    """The parts of an event that Home Assistant's calendar methods accept.

    Times are dates for all-day events, otherwise datetimes in Home
    Assistant's own time zone, because that is how Local Calendar stores them.
    """

    summary: str
    start: When
    end: When
    description: str = ""
    location: str = ""


@dataclass(slots=True, frozen=True)
class EventData:
    """One event to put on the calendar, with the exceptions to its repeat rule."""

    uid: str
    details: Details
    rrule: str | None = None
    excluded: tuple[When, ...] = ()
    # Occurrences that differ from the series: (original start, new details).
    moved: tuple[tuple[When, Details], ...] = ()

    def base_occurrences(self, until: datetime) -> Iterable[tuple[When, When]]:
        """Yield each (start, end) from the repeat rule, ignoring exceptions."""
        start, end = self.details.start, self.details.end
        if self.rrule is None:
            yield start, end
            return
        if isinstance(start, datetime) and isinstance(end, datetime):
            zone = start.tzinfo
            size = end.replace(tzinfo=None) - start.replace(tzinfo=None)
            for value in rrulestr(self.rrule, dtstart=start.replace(tzinfo=None)):
                occurrence = value.replace(tzinfo=zone)
                if occurrence > until:
                    return
                yield occurrence, (value + size).replace(tzinfo=zone)
            return
        size = length(self.details)
        for value in rrulestr(self.rrule, dtstart=datetime.combine(start, time(0))):
            if value.date() > until.date():
                return
            yield value.date(), value.date() + size

    def occurrences(self, until: datetime) -> list[Occurrence]:
        """Return what the calendar should show for this event up to `until`."""
        replaced = {
            instant(value)
            for value in (*self.excluded, *(original for original, _ in self.moved))
        }
        result = [
            (self.details.summary, instant(start), instant(end))
            for start, end in self.base_occurrences(until)
            if instant(start) not in replaced
        ]
        result.extend(
            (details.summary, instant(details.start), instant(details.end))
            for _, details in self.moved
        )
        return sorted(result, key=lambda item: (item[1], item[0], item[2]))

    def without(self, original: When) -> Self:
        """Return this series with one occurrence removed."""
        return replace(
            self,
            excluded=(*self.excluded, original),
            moved=tuple(m for m in self.moved if instant(m[0]) != instant(original)),
        )

    def with_moved(self, original: When, details: Details) -> Self:
        """Return this series with one occurrence changed."""
        key = instant(original)
        return replace(
            self,
            excluded=tuple(value for value in self.excluded if instant(value) != key),
            moved=(
                *(m for m in self.moved if instant(m[0]) != key),
                (original, details),
            ),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly copy."""
        return {
            "uid": self.uid,
            **_details_dict(self.details),
            "rrule": self.rrule,
            "excluded": [value.isoformat() for value in self.excluded],
            "moved": [
                {"original": original.isoformat(), **_details_dict(details)}
                for original, details in self.moved
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], local_tz: tzinfo) -> Self:
        """Read back what `as_dict` returned."""
        return cls(
            uid=data["uid"],
            details=_details_from(data, local_tz),
            rrule=data["rrule"],
            excluded=tuple(_when(value, local_tz) for value in data["excluded"]),
            moved=tuple(
                (_when(item["original"], local_tz), _details_from(item, local_tz))
                for item in data["moved"]
            ),
        )


@dataclass(slots=True, frozen=True)
class LiveEvent:
    """One occurrence as the calendar shows it now."""

    uid: str
    details: Details
    rrule: str | None = None
    recurrence_id: str | None = None

    @property
    def recurring(self) -> bool:
        """Return True if this is part of a repeating event."""
        return self.rrule is not None or self.recurrence_id is not None


@dataclass(slots=True)
class Record:
    """What we remember about an event we imported."""

    sequence: int
    dtstamp: datetime | None
    events: list[EventData] = field(default_factory=list)
    # What the calendar showed right after the import, up to `until`.
    fingerprint: str = ""
    until: datetime | None = None

    def mark_written(self, live: list[LiveEvent], until: datetime) -> None:
        """Remember what the calendar shows now, to notice later edits."""
        self.until = until
        self.fingerprint = fingerprint(live, until)

    def matches(self, live: list[LiveEvent]) -> bool:
        """Return True if the event still looks the way the import left it."""
        return self.until is not None and self.fingerprint == fingerprint(
            live, self.until
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly copy."""
        return {
            "sequence": self.sequence,
            "dtstamp": self.dtstamp.isoformat() if self.dtstamp else None,
            "events": [event.as_dict() for event in self.events],
            "fingerprint": self.fingerprint,
            "until": self.until.astimezone(UTC).isoformat() if self.until else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], local_tz: tzinfo) -> Self:
        """Read back what `as_dict` returned."""
        return cls(
            sequence=data["sequence"],
            dtstamp=datetime.fromisoformat(data["dtstamp"])
            if data["dtstamp"]
            else None,
            events=[EventData.from_dict(event, local_tz) for event in data["events"]],
            fingerprint=data["fingerprint"],
            until=datetime.fromisoformat(data["until"]) if data["until"] else None,
        )


@dataclass(slots=True)
class Change:
    """Everything that happens to one source event (one UID) in an import."""

    uid: str
    # What was on the calendar, and what we knew about it. Undo goes back to these.
    before: list[EventData]
    previous: Record | None
    # What the import puts there instead (`record.events`).
    record: Record

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly copy."""
        return {
            "uid": self.uid,
            "before": [event.as_dict() for event in self.before],
            "previous": self.previous.as_dict() if self.previous else None,
            "record": self.record.as_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], local_tz: tzinfo) -> Self:
        """Read back what `as_dict` returned."""
        return cls(
            uid=data["uid"],
            before=[EventData.from_dict(event, local_tz) for event in data["before"]],
            previous=Record.from_dict(data["previous"], local_tz)
            if data["previous"]
            else None,
            record=Record.from_dict(data["record"], local_tz),
        )


def group_live(live: Iterable[LiveEvent]) -> dict[str, list[LiveEvent]]:
    """Group what the calendar shows by source event."""
    groups: dict[str, list[LiveEvent]] = {}
    for event in live:
        groups.setdefault(base_uid(event.uid), []).append(event)
    return groups


def shows(events: list[EventData], live: list[LiveEvent], until: datetime) -> bool:
    """Return True if the calendar shows exactly these events up to `until`."""
    until = until.astimezone(UTC)
    limit = instant(until)
    wanted = [
        (summary, start, _shown_end(start, end))
        for event in events
        for summary, start, end in event.occurrences(until)
    ]
    found = [
        (item.details.summary, instant(item.details.start), instant(item.details.end))
        for item in live
    ]
    return sorted(row for row in wanted if row[1] < limit) == sorted(
        row for row in found if row[1] < limit
    )


def _shown_end(start: str, end: str) -> str:
    """Home Assistant shows an event without a length as half an hour."""
    if end > start:
        return end
    return instant(datetime.fromisoformat(start) + timedelta(minutes=30))


def base_uid(uid: str) -> str:
    """Return the source event's UID for an event we may have split up."""
    return uid.split(EXPANDED_UID_SEPARATOR, 1)[0]


def instant(value: When) -> str:
    """Return a comparable form of a time that doesn't depend on its zone."""
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return value.isoformat()


def fingerprint(live: list[LiveEvent], until: datetime) -> str:
    """Return a hash of what the calendar shows for an event up to `until`."""
    until = until.astimezone(UTC)
    rows = sorted(
        [
            event.uid,
            event.details.summary,
            instant(event.details.start),
            instant(event.details.end),
            event.details.description,
            event.details.location,
        ]
        for event in live
        if as_datetime(event.details.start, until) < until
    )
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def as_datetime(value: When, like: datetime) -> datetime:
    """Return a date as midnight in the zone of `like`; datetimes unchanged."""
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, time(0), tzinfo=like.tzinfo)


def is_exact(value: When) -> bool:
    """Return True if a local time still means the same moment once stored.

    Local Calendar stores local wall-clock times. In the hour that repeats when
    clocks go back, the second pass can't be told from the first.
    """
    if not isinstance(value, datetime) or not value.fold:
        return True
    return value.utcoffset() == value.replace(fold=0).utcoffset()


def length(details: Details) -> timedelta:
    """Return how long an event lasts."""
    start, end = details.start, details.end
    if isinstance(start, datetime) and isinstance(end, datetime):
        return end.astimezone(UTC) - start.astimezone(UTC)
    return date(end.year, end.month, end.day) - date(start.year, start.month, start.day)


def end_or_default(start: When, end: When | None) -> When:
    """Return the end, or the length iCalendar gives an event without one."""
    if end is not None:
        return end
    return start if isinstance(start, datetime) else start + timedelta(days=1)


def _details_dict(details: Details) -> dict[str, Any]:
    return {
        "summary": details.summary,
        "start": details.start.isoformat(),
        "end": details.end.isoformat(),
        "description": details.description,
        "location": details.location,
    }


def _details_from(data: dict[str, Any], local_tz: tzinfo) -> Details:
    return Details(
        summary=data["summary"],
        start=_when(data["start"], local_tz),
        end=_when(data["end"], local_tz),
        description=data["description"],
        location=data["location"],
    )


def _when(value: str, local_tz: tzinfo) -> When:
    if "T" not in value:
        return date.fromisoformat(value)
    return datetime.fromisoformat(value).astimezone(local_tz)
