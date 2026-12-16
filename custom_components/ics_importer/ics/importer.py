"""Plan, merge and verify an import. Pure functions: no Home Assistant here."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
import logging
from typing import Any
from zoneinfo import ZoneInfo

from ical.event import Event as IcalEvent, EventStatus

from .decode import decode_ics
from .errors import IcsImportError, Notice, TargetCalendarError
from .normalize import EXPANDED_UID_SEPARATOR, Context, NormalizedGroup, normalize_group
from .parse import IGNORED_KINDS, parse_source
from .render import (
    RenderError,
    new_calendar,
    render_events,
    render_group,
    render_timezone,
)
from .splice import Block, CalendarText, SpliceError, split_calendar
from .verify import load_calendar, verify_merge

_LOGGER = logging.getLogger(__name__)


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
class ImportResult:
    """The outcome of planning an import."""

    new_text: str | None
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


@dataclass(slots=True)
class _Existing:
    events: list[IcalEvent] = field(default_factory=list)

    @property
    def master(self) -> IcalEvent | None:
        for event in self.events:
            if event.recurrence_id is None:
                return event
        return self.events[0] if self.events else None

    @property
    def sequence(self) -> int:
        return max((event.sequence or 0 for event in self.events), default=0)

    @property
    def dtstamp(self) -> datetime | None:
        stamps = [
            event.dtstamp
            for event in self.events
            if isinstance(event.dtstamp, datetime)
        ]
        return max((_utc(s) for s in stamps), default=None)


def prepare_import(
    data: bytes,
    existing_text: str,
    *,
    local_tz: ZoneInfo,
    on_existing: OnExisting = OnExisting.UPDATE_IF_NEWER,
    now: datetime | None = None,
    max_bytes: int | None = None,
) -> ImportResult:
    """Work out the new calendar text for importing `data`.

    Raises IcsImportError (or a subclass) when the import cannot go ahead.
    `new_text` is None when nothing would change.
    """
    now = now or datetime.now(UTC)
    text, notices = decode_ics(data, max_bytes)
    source = parse_source(text)
    notices.extend(source.notices)

    try:
        original = split_calendar(existing_text)
        current = load_calendar(original.render())
    except (SpliceError, Exception) as err:
        raise TargetCalendarError(
            f"The calendar's own file could not be read: {err}"
        ) from err

    existing: dict[str, _Existing] = {}
    for event in current.events:
        base = _base_uid(event.uid or "")
        existing.setdefault(base, _Existing()).events.append(event)

    ctx = Context(local_tz=local_tz, now=now, method=source.method)
    result = ImportResult(new_text=None, ignored=sum(source.ignored.values()))
    for kind, count in source.ignored.items():
        label = IGNORED_KINDS.get(kind, kind.lower())
        notices.append(
            Notice(
                "ignored",
                f"Ignored {count} {label}{'s' if count != 1 else ''} (only events are imported)",
            )
        )

    drop_ids: set[int] = set()
    dropped: list[Block] = []
    added: list[str] = []
    expected_events: list[IcalEvent] = []
    touched: set[str] = set()

    for group_source in source.groups:
        try:
            group = normalize_group(group_source, ctx)
        except Exception as err:
            _LOGGER.debug("Could not normalize %s", group_source.uid, exc_info=True)
            result.errors.append(f"{group_source.uid}: could not be read ({err})")
            continue
        if group is None:
            continue
        notices.extend(group.notices)
        outcome = _plan_group(group, existing.get(group.uid), on_existing, ctx)
        if outcome.action is Action.SKIP or outcome.blocks is None:
            result.events.append(
                _event_result(group, outcome.action, outcome.reason, local_tz)
            )
            if outcome.error:
                result.errors.append(f"{group.summary}: {outcome.error}")
            continue
        for block in original.blocks:
            if (
                block.kind == "VEVENT"
                and outcome.drops(block)
                and id(block) not in drop_ids
            ):
                drop_ids.add(id(block))
                dropped.append(block)
        added.extend(outcome.blocks)
        expected_events.extend(outcome.events)
        touched.update(event.uid for event in outcome.events if event.uid)
        notices.extend(outcome.notices)
        result.events.append(
            _event_result(group, outcome.action, outcome.reason, local_tz)
        )

    result.warnings = _unique(str(notice) for notice in notices)
    if not added:
        return result

    timezone_blocks = _missing_timezones(original, added)
    new_text = original.render(
        drop=lambda block: id(block) in drop_ids, add=[*added, *timezone_blocks]
    )
    # Existing parts of a series we only partly changed (e.g. one cancelled
    # occurrence) stay, so they belong in the expected result too.
    dropped_keys = {(block.uid, block.recurrence_id) for block in dropped}
    kept = [
        event
        for event in current.events
        if event.uid in touched and (event.uid, event.recurrence_id) not in dropped_keys
    ]
    verify_merge(
        original=original,
        new_text=new_text,
        dropped=dropped,
        added_blocks=added,
        expected=new_calendar(events=[*kept, *expected_events]),
        touched_uids=touched,
        local_tz=local_tz,
        now=now,
        timezone_blocks=len(timezone_blocks),
    )
    result.new_text = new_text
    return result


@dataclass(slots=True)
class _Outcome:
    action: Action
    reason: str | None = None
    blocks: list[str] | None = None
    events: list[IcalEvent] = field(default_factory=list)
    drop_uid: str | None = None
    drop_recurrence_ids: set[str | None] | None = None
    notices: list[Notice] = field(default_factory=list)
    error: str | None = None

    def drops(self, block: Block) -> bool:
        if self.drop_uid is None or block.uid is None:
            return False
        if _base_uid(block.uid) != self.drop_uid:
            return False
        if self.drop_recurrence_ids is None:
            return True
        return block.recurrence_id in self.drop_recurrence_ids


def _plan_group(
    group: NormalizedGroup,
    existing: _Existing | None,
    on_existing: OnExisting,
    ctx: Context,
) -> _Outcome:
    if group.cancel_whole:
        if existing is None:
            return _Outcome(Action.SKIP, "not on this calendar, nothing to cancel")
        # Only the series master is rewritten; its overrides stay as they are.
        events = [
            _cancelled(event)
            for event in existing.events
            if event.recurrence_id is None
        ]
        return _Outcome(
            Action.CANCEL,
            blocks=render_events(events),
            events=events,
            drop_uid=group.uid,
            drop_recurrence_ids={None},
        )
    if group.cancel_instances:
        return _cancel_instances(group, existing, ctx)
    if not group.components:
        return _Outcome(Action.SKIP, "could not be read")

    if existing is None:
        if group.status_cancelled:
            return _Outcome(Action.SKIP, "cancelled, and not on this calendar")
        action = Action.ADD
    elif on_existing is OnExisting.SKIP:
        return _Outcome(Action.SKIP, "already on this calendar")
    elif on_existing is OnExisting.UPDATE_IF_NEWER and not _is_newer(group, existing):
        return _Outcome(Action.SKIP, "already on this calendar and up to date")
    else:
        action = Action.CANCEL if group.status_cancelled else Action.UPDATE

    try:
        rendered, notices = render_group(group)
    except RenderError as err:
        return _Outcome(Action.SKIP, "could not be imported safely", error=str(err))
    return _Outcome(
        action,
        blocks=rendered.blocks,
        events=rendered.events,
        drop_uid=group.uid if existing is not None else None,
        notices=notices,
    )


def _cancelled(event: IcalEvent) -> IcalEvent:
    return event.model_copy(
        update={"status": EventStatus.CANCELLED, "sequence": (event.sequence or 0) + 1}
    )


def _cancel_instances(
    group: NormalizedGroup, existing: _Existing | None, ctx: Context
) -> _Outcome:
    master = existing.master if existing is not None else None
    if master is None or master.dtstart is None:
        return _Outcome(Action.SKIP, "not on this calendar, nothing to cancel")
    length = (
        (master.end - master.start)
        if master.dtend is not None or master.duration is not None
        else timedelta(0)
    )
    events: list[IcalEvent] = []
    recurrence_ids: set[str | None] = set()
    for instance in group.cancel_instances:
        value = _like(instance, master.dtstart, ctx.local_tz)
        recurrence_id = _recurrence_id(value)
        recurrence_ids.add(recurrence_id)
        events.append(
            IcalEvent(
                uid=master.uid,
                dtstamp=group.dtstamp or ctx.now,
                recurrence_id=recurrence_id,
                dtstart=value,
                dtend=value + length
                if length
                else (
                    value + timedelta(days=1)
                    if not isinstance(value, datetime)
                    else value
                ),
                summary=master.summary,
                status=EventStatus.CANCELLED,
                sequence=group.sequence,
            )
        )
    return _Outcome(
        Action.CANCEL,
        blocks=render_events(events),
        events=events,
        drop_uid=master.uid,
        drop_recurrence_ids=recurrence_ids,
    )


def _like(
    value: date | datetime, model: date | datetime, local_tz: ZoneInfo
) -> date | datetime:
    """Express an occurrence time the same way as the series it belongs to."""
    if not isinstance(model, datetime):
        if isinstance(value, datetime):
            return (value.astimezone(local_tz) if value.tzinfo else value).date()
        return value
    if not isinstance(value, datetime):
        value = datetime.combine(value, model.timetz())
    if model.tzinfo is None:
        return (
            value.astimezone(local_tz).replace(tzinfo=None) if value.tzinfo else value
        )
    if value.tzinfo is None:
        value = value.replace(tzinfo=model.tzinfo)
    return value.astimezone(model.tzinfo)


def _recurrence_id(value: date | datetime) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y%m%dT%H%M%S")
    return value.strftime("%Y%m%d")


def _is_newer(group: NormalizedGroup, existing: _Existing) -> bool:
    if group.sequence != existing.sequence:
        return group.sequence > existing.sequence
    old, new = existing.dtstamp, group.dtstamp
    if old is None or new is None:
        return False
    return _utc(new) > old


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def _base_uid(uid: str) -> str:
    return uid.split(EXPANDED_UID_SEPARATOR, 1)[0]


def _missing_timezones(original: CalendarText, added: list[str]) -> list[str]:
    present = {block.tzid for block in original.blocks if block.kind == "VTIMEZONE"}
    needed: list[str] = []
    for text in added:
        for line in text.splitlines():
            if ";TZID=" in line.upper():
                key = (
                    line.split("TZID=", 1)[1]
                    .split(":", 1)[0]
                    .split(";", 1)[0]
                    .strip('"')
                )
                if key not in present and key not in needed:
                    needed.append(key)
    rendered = (render_timezone(key) for key in needed)
    return [block for block in rendered if block is not None]


def _event_result(
    group: NormalizedGroup, action: Action, reason: str | None, local_tz: ZoneInfo
) -> EventResult:
    return EventResult(
        uid=group.uid,
        summary=group.summary,
        start=_iso(group.start, local_tz),
        end=_iso(group.end, local_tz),
        all_day=group.all_day,
        recurring=group.recurring,
        action=action,
        reason=reason,
    )


def _iso(value: date | datetime | None, local_tz: ZoneInfo) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=local_tz)
        return value.astimezone(local_tz).isoformat()
    return value.isoformat()


def _unique(items: Any) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


__all__ = ["Action", "IcsImportError", "ImportResult", "OnExisting", "prepare_import"]
