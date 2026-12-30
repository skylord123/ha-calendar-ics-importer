"""Read a file and work out what to change. No Home Assistant imports here."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
import logging
from typing import Any
from zoneinfo import ZoneInfo

from .decode import decode_ics
from .errors import Notice, TooManyChangesError
from .model import (
    Change,
    Details,
    EventData,
    LiveEvent,
    Record,
    When,
    as_datetime,
    base_uid,
    group_live,
    instant,
)
from .normalize import Context, NormalizedGroup, normalize_group
from .parse import IGNORED_KINDS, parse_source

_LOGGER = logging.getLogger(__name__)

# Local Calendar saves its whole file for every event, so the time an import
# takes grows with the square of the number of events.
MAX_CHANGES = 1000
# How far ahead the calendar is read. One-off events later than this are only
# recognized if the file or our own records mention them.
LOOK_AHEAD = timedelta(days=366 * 5)


class OnExisting(StrEnum):
    """What to do when an imported event is already on the calendar."""

    UPDATE_IF_NEWER = "update_if_newer"
    SKIP = "skip"
    REPLACE = "replace"


class Action(StrEnum):
    """What the import does with one event."""

    ADD = "add"
    UPDATE = "update"
    CANCEL = "cancel"
    SKIP = "skip"


@dataclass(slots=True)
class EventResult:
    """One line of the import preview."""

    uid: str
    summary: str
    start: str | None
    end: str | None
    all_day: bool
    recurring: bool
    action: Action
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the result for an action response."""
        data: dict[str, Any] = {
            "uid": self.uid,
            "summary": self.summary,
            "start": self.start,
            "end": self.end,
            "all_day": self.all_day,
            "recurring": self.recurring,
            "action": str(self.action),
        }
        if self.reason:
            data["reason"] = self.reason
        return data


@dataclass(slots=True)
class Source:
    """The uploaded file, read and converted, before looking at the calendar."""

    groups: list[NormalizedGroup]
    notices: list[Notice]
    errors: list[str]
    ignored: int
    # The latest time the calendar has to be read up to.
    until: datetime


@dataclass(slots=True)
class ImportResult:
    """What an import changes, and what to tell the user."""

    changes: list[Change] = field(default_factory=list)
    events: list[EventResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    ignored: int = 0

    def count(self, action: Action) -> int:
        """Return how many events get this action."""
        return sum(1 for event in self.events if event.action is action)

    def as_dict(self) -> dict[str, Any]:
        """Return the counts and details for an action response."""
        return {
            "added": self.count(Action.ADD),
            "updated": self.count(Action.UPDATE),
            "cancelled": self.count(Action.CANCEL),
            "skipped": self.count(Action.SKIP),
            "ignored": self.ignored,
            "events": [event.as_dict() for event in self.events],
            "warnings": self.warnings,
            "errors": self.errors,
        }


def read_source(
    data: bytes,
    *,
    local_tz: ZoneInfo,
    now: datetime | None = None,
    max_bytes: int | None = None,
) -> Source:
    """Read an uploaded file. Raises IcsImportError if it can't be used."""
    now = (now or datetime.now(UTC)).astimezone(local_tz)
    text, notices = decode_ics(data, max_bytes)
    parsed = parse_source(text)
    notices.extend(parsed.notices)
    for kind, count in parsed.ignored.items():
        label = IGNORED_KINDS.get(kind, kind.lower())
        notices.append(
            Notice(
                "ignored",
                f"Ignored {count} {label}{'s' if count != 1 else ''} (only events are imported)",
            )
        )

    ctx = Context(local_tz=local_tz, now=now, method=parsed.method)
    groups: list[NormalizedGroup] = []
    errors: list[str] = []
    for source in parsed.groups:
        try:
            group = normalize_group(source, ctx)
        except Exception as err:  # One bad event must not stop the rest
            _LOGGER.debug("Could not read %s", source.uid, exc_info=True)
            errors.append(f"{source.uid}: could not be read ({err})")
            continue
        notices.extend(group.notices)
        groups.append(group)

    ends = [
        as_datetime(details.end, now)
        for group in groups
        for event in group.events
        for details in (event.details, *(new for _, new in event.moved))
    ]
    return Source(
        groups=groups,
        notices=notices,
        errors=errors,
        ignored=sum(parsed.ignored.values()),
        until=max([now + LOOK_AHEAD, *(end + timedelta(days=1) for end in ends)]),
    )


def plan_import(
    source: Source,
    live: list[LiveEvent],
    records: dict[str, Record],
    *,
    on_existing: OnExisting = OnExisting.UPDATE_IF_NEWER,
) -> ImportResult:
    """Compare the file with the calendar and decide what to change."""
    on_calendar = group_live(live)

    result = ImportResult(errors=list(source.errors), ignored=source.ignored)
    notices = list(source.notices)
    for group in source.groups:
        action, reason, change = _Planner(
            group, on_calendar.get(group.uid, []), records.get(group.uid), on_existing
        ).plan(notices)
        if change is not None:
            result.changes.append(change)
        result.events.append(_event_result(group, action, reason))
    result.warnings = list(dict.fromkeys(str(notice) for notice in notices))

    writes = sum(
        1 + len(event.excluded) + len(event.moved)
        for change in result.changes
        for event in change.record.events
    )
    if writes > MAX_CHANGES:
        raise TooManyChangesError(
            f"{writes} changes, over the limit of {MAX_CHANGES}",
            count=str(writes),
            limit=str(MAX_CHANGES),
        )
    return result


type _Plan = tuple[Action, str | None, Change | None]

_UNKNOWN_VERSION = (
    "already on this calendar, but not known which version is newer. "
    "Choose Replace to use the file's version"
)
_UNTRACKED = (
    "this repeating event was not added by Calendar ICS Importer, so changing it "
    "could not be undone. Delete it from the calendar first, then import again"
)


class _Planner:
    """Decides what happens to one source event."""

    def __init__(
        self,
        group: NormalizedGroup,
        live: list[LiveEvent],
        record: Record | None,
        on_existing: OnExisting,
    ) -> None:
        self.group = group
        self.live = live
        self.record = record
        self.on_existing = on_existing

    def plan(self, notices: list[Notice]) -> _Plan:
        """Return the action, the reason for it, and the change to make."""
        group = self.group
        if group.status_cancelled:
            return self._cancel(notices)
        if group.problem or not group.events:
            return Action.SKIP, group.problem or "could not be read", None
        if not self.live:
            if self._cancelled_before() and self.on_existing is not OnExisting.REPLACE:
                return Action.SKIP, "this event was cancelled by a newer file", None
            return self._change(Action.ADD, [], group.events)
        if self.on_existing is OnExisting.SKIP:
            return Action.SKIP, "already on this calendar", None
        replacing = self.on_existing is OnExisting.REPLACE
        if not replacing:
            if self.record is None:
                return Action.SKIP, _UNKNOWN_VERSION, None
            if not self._is_newer():
                return Action.SKIP, "already on this calendar and up to date", None
        before, problem = self._before(replacing, notices)
        if before is None:
            return Action.SKIP, problem, None
        after = group.events
        if group.change_instances:
            # Only some occurrences were sent: change those, keep the others.
            after = before
            for new, (original, details) in zip(
                group.events, group.change_instances, strict=True
            ):
                after, found = _edit_occurrence(after, original, details)
                if found:
                    continue
                if any(event.rrule for event in before):
                    return Action.SKIP, "that date isn't part of the series", None
                after = [*after, new]
        return self._change(Action.UPDATE, before, after)

    def _cancel(self, notices: list[Notice]) -> _Plan:
        group = self.group
        if not self.live:
            return Action.SKIP, "cancelled, and not on this calendar", None
        if group.cancel_instances:
            before, problem = self._before(
                self.on_existing is OnExisting.REPLACE, notices
            )
            if before is None:
                return Action.SKIP, problem, None
            after = before
            found = False
            for original in group.cancel_instances:
                after, changed = _edit_occurrence(after, original, None)
                found = found or changed
            if not found:
                return Action.SKIP, "cancelled, and not on this calendar", None
            return self._change(Action.CANCEL, before, after)
        if self.record is not None and group.sequence < self.record.sequence:
            return Action.SKIP, "the calendar has a newer version", None
        before, problem = self._before(True, notices)
        if before is None:
            return Action.SKIP, problem, None
        return self._change(Action.CANCEL, before, [])

    def _before(
        self, overwrite: bool, notices: list[Notice]
    ) -> tuple[list[EventData] | None, str | None]:
        """Return what is on the calendar now, in a form undo can put back."""
        if self.record is not None and self.record.matches(self.live):
            return self.record.events, None
        if not any(event.recurring for event in self.live):
            return [EventData(event.uid, event.details) for event in self.live], None
        if self.record is None or not self.record.events:
            notices.append(
                Notice("untracked", f"Skipped: {_UNTRACKED}", self.group.summary)
            )
            return None, _UNTRACKED
        if not overwrite:
            return None, (
                "this repeating event was changed on the calendar since it was "
                "imported. Choose Replace to use the file's version"
            )
        notices.append(
            Notice(
                "edited_series",
                "This repeating event was changed on the calendar since it was "
                "imported. Undo brings back the imported version, without "
                "those changes",
                self.group.summary,
            )
        )
        return self.record.events, None

    def _change(
        self, action: Action, before: list[EventData], after: list[EventData]
    ) -> _Plan:
        group, old = self.group, self.record
        record = Record(
            sequence=max(group.sequence, old.sequence if old and before else 0),
            dtstamp=group.dtstamp or (old.dtstamp if old else None),
            events=after,
        )
        return action, None, Change(group.uid, before, old, record)

    def _cancelled_before(self) -> bool:
        """Return True if a newer file already cancelled this event."""
        return (
            self.record is not None and not self.record.events and not self._is_newer()
        )

    def _is_newer(self) -> bool:
        assert self.record is not None
        if self.group.sequence != self.record.sequence:
            return self.group.sequence > self.record.sequence
        old, new = self.record.dtstamp, self.group.dtstamp
        return old is not None and new is not None and new > old


def _edit_occurrence(
    events: list[EventData], original: When, details: Details | None
) -> tuple[list[EventData], bool]:
    """Change (or with no details, remove) one occurrence of an event."""
    result: list[EventData] = []
    found = False
    for event in events:
        if event.rrule is None:
            if not _is_occurrence(event, original):
                result.append(event)
                continue
            found = True
            if details is not None:
                result.append(EventData(event.uid, details))
            continue
        value = _like(original, event.details.start)
        until = as_datetime(value, _MIDNIGHT) + timedelta(days=1)
        dates = {instant(start) for start, _ in event.base_occurrences(until)}
        gone = {instant(item) for item in event.excluded}
        if instant(value) not in dates or (details is None and instant(value) in gone):
            result.append(event)
            continue
        found = True
        result.append(
            event.without(value)
            if details is None
            else event.with_moved(value, details)
        )
    return result, found


_MIDNIGHT = datetime(2000, 1, 1, tzinfo=UTC)


def _is_occurrence(event: EventData, original: When) -> bool:
    """Return True if a separate event stands for this occurrence."""
    if event.uid != base_uid(event.uid):
        stamp = event.uid.rsplit("/", 1)[1]
        if isinstance(original, datetime):
            return stamp == original.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        return stamp[:8] == original.strftime("%Y%m%d")
    return instant(_like(original, event.details.start)) == instant(event.details.start)


def _like(value: When, model: When) -> When:
    """Express an occurrence the way its series does: as a date or a time."""
    if isinstance(model, datetime):
        if isinstance(value, datetime):
            return value.astimezone(model.tzinfo)
        return datetime.combine(value, model.timetz())
    return value.date() if isinstance(value, datetime) else value


def _event_result(
    group: NormalizedGroup, action: Action, reason: str | None
) -> EventResult:
    return EventResult(
        uid=group.uid,
        summary=group.summary,
        start=group.start.isoformat() if group.start is not None else None,
        end=group.end.isoformat() if group.end is not None else None,
        all_day=group.all_day,
        recurring=group.recurring,
        action=action,
        reason=reason,
    )
