"""Turn source events into events Home Assistant's calendar methods can store.

Those methods take a title, a start and end, a description, a location and a
repeat rule, and Local Calendar keeps the times as local wall-clock time. So:

* one-off events are converted to Home Assistant's time zone;
* a repeating event stays one repeating event only if its rule, read in Home
  Assistant's time zone, gives exactly the occurrences the file describes;
* any other repeating event becomes one event per occurrence, which keeps every
  time exact;
* a time that can't be told apart once stored (the second pass through the hour
  that repeats when clocks go back) is left out, with a warning.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
import re
from typing import Any
from zoneinfo import ZoneInfo

from icalendar import Calendar, vRecur
from icalendar.cal import Component
import recurring_ical_events

from .errors import Notice
from .model import (
    EXPANDED_UID_SEPARATOR,
    Details,
    EventData,
    Occurrence,
    When,
    as_datetime,
    end_or_default,
    instant,
    is_exact,
    length,
)
from .parse import SourceGroup
from .timezones import ZoneKind, iana_from_name, zone_of

SUB_DAILY = {"HOURLY", "MINUTELY", "SECONDLY"}
RULE_PARTS = {
    "FREQ",
    "INTERVAL",
    "COUNT",
    "UNTIL",
    "BYDAY",
    "BYMONTHDAY",
    "BYMONTH",
    "BYSETPOS",
    "WKST",
}
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
# How far ahead a repeating event is compared with the file.
CHECK_FUTURE = timedelta(days=366 * 3)
# The part of a never-ending event that is written as separate events.
EXPAND_PAST = timedelta(days=30)
EXPAND_FUTURE = timedelta(days=366)
EXPAND_SUB_DAILY = timedelta(days=30)
MAX_EXPANDED = 400
MAX_TEXT = 20000
NO_TITLE = "(no title)"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_REPEATED_HOUR = (
    "it falls in the hour that repeats when clocks go back, "
    "which Local Calendar can't store exactly"
)


@dataclass(slots=True)
class Context:
    """Settings for one import."""

    local_tz: ZoneInfo
    now: datetime
    method: str | None = None


@dataclass(slots=True)
class NormalizedGroup:
    """One source event (with its changed occurrences), ready to import."""

    uid: str
    summary: str
    events: list[EventData] = field(default_factory=list)
    start: When | None = None
    end: When | None = None
    recurring: bool = False
    sequence: int = 0
    dtstamp: datetime | None = None
    status_cancelled: bool = False
    # Cancelled or changed occurrences of a series the file doesn't include.
    cancel_instances: list[When] = field(default_factory=list)
    change_instances: list[tuple[When, Details]] = field(default_factory=list)
    problem: str | None = None
    notices: list[Notice] = field(default_factory=list)

    @property
    def all_day(self) -> bool:
        """Return True for an all-day event."""
        return self.start is not None and not isinstance(self.start, datetime)


class _CannotRepeatError(Exception):
    """The repeat rule has to be written as separate events."""


@dataclass(slots=True)
class _SourceOccurrence:
    details: Details
    # When the occurrence falls in the series, before it was moved.
    original: When


def normalize_group(group: SourceGroup, ctx: Context) -> NormalizedGroup:
    """Normalize one UID group."""
    return _GroupNormalizer(group, ctx).run()


class _GroupNormalizer:
    def __init__(self, group: SourceGroup, ctx: Context) -> None:
        self.group = group
        self.ctx = ctx
        self.x_wr_zone: ZoneInfo | None = None
        if group.x_wr_timezone:
            self.x_wr_zone = iana_from_name(group.x_wr_timezone)
        self.tz_map: dict[int, ZoneInfo] = {}
        first = group.master or next(iter(group.overrides), None)
        self.result = NormalizedGroup(
            uid=group.uid,
            summary=_text(first, "SUMMARY") or NO_TITLE,
            sequence=max(
                (
                    _int(component.get("SEQUENCE"))
                    for component in (
                        [group.master] if group.master is not None else group.overrides
                    )
                ),
                default=0,
            ),
            dtstamp=self._stamp(first) if first is not None else None,
            status_cancelled=ctx.method == "CANCEL"
            or str(_first(first, "STATUS") or "").strip().upper() == "CANCELLED",
        )

    # -- entry point -----------------------------------------------------

    def run(self) -> NormalizedGroup:
        result = self.result
        master = self.group.master
        if master is None:
            return self._instances_only()
        start = self._value(master, "DTSTART")
        if start is None:
            if self.ctx.method != "CANCEL":
                self._notice("no_start", "Skipped: the event has no start time")
                result.problem = "it has no start time"
            return result
        self._map_zone(master, start)
        start = self._value(master, "DTSTART")
        assert start is not None

        rules = _as_list(master.get("RRULE"))
        if len(rules) > 1:
            self._notice("multiple_rrules", "Only the first repeat rule was kept")
            master["RRULE"] = rules[0]
        result.recurring = bool(rules) or master.get("RDATE") is not None
        details = self._details(master)
        result.start, result.end = details.start, details.end
        if result.status_cancelled:
            return result

        if not result.recurring:
            if is_exact(details.start) and is_exact(details.end):
                result.events = [EventData(self.group.uid, details)]
            else:
                self._notice("repeated_hour", f"Skipped: {_REPEATED_HOUR}")
                result.problem = _REPEATED_HOUR
            return result

        rule = rules[0] if rules else None
        freq = str(rule.get("FREQ", [""])[0]).upper() if rule is not None else ""
        try:
            result.events = [self._series(master, rule, freq, start, details)]
        except _CannotRepeatError as err:
            self._expand(str(err), freq, start)
        except ValueError, TypeError, OverflowError:
            self._expand("Local Calendar can't store how it repeats", freq, start)
        return result

    # -- repeating events --------------------------------------------------

    def _series(
        self,
        master: Component,
        rule: vRecur | None,
        freq: str,
        start: When,
        details: Details,
    ) -> EventData:
        """Return the series as one repeating event, or raise _CannotRepeatError."""
        if freq in SUB_DAILY:
            raise _CannotRepeatError(
                "Home Assistant calendars can't repeat more often than daily"
            )
        if rule is None or master.get("RDATE") is not None:
            raise _CannotRepeatError("it repeats on a list of extra dates")
        if any(_range_future(override) for override in self.group.overrides):
            raise _CannotRepeatError(
                "it changes all later occurrences from one date on"
            )
        event = EventData(
            self.group.uid, details, rrule=self._rule(rule, start, details)
        )
        excluded = {
            instant(value): value
            for value in (
                self._local(item, isinstance(start, datetime), like=start)
                for item in self._dates(master, "EXDATE")
            )
        }
        moved: dict[str, tuple[When, Details]] = {}
        for override in self.group.overrides:
            raw = self._value(override, "RECURRENCE-ID")
            if raw is None:
                continue
            original = self._local(raw, isinstance(start, datetime), like=start)
            if _is_cancelled(override):
                excluded[instant(original)] = original
            else:
                moved[instant(original)] = (
                    original,
                    self._details(self._complete(override)),
                )

        until = max(self.ctx.now, as_datetime(details.start, self.ctx.now))
        until += CHECK_FUTURE
        dates = {instant(value) for value, _ in event.base_occurrences(until)}
        event = replace(
            event,
            excluded=tuple(
                value
                for key, value in sorted(excluded.items())
                if key in dates and key not in moved
            ),
            moved=tuple(moved[key] for key in sorted(moved)),
        )
        # The real test: does it show exactly what the file describes?
        if event.occurrences(until) != self._expected(details.start, until):
            raise _CannotRepeatError(self._why_different(start))
        if not all(
            is_exact(value)
            for original, new in event.moved
            for value in (original, new.start, new.end)
        ):
            raise _CannotRepeatError(_REPEATED_HOUR)
        return event

    def _expected(self, start: When, until: datetime) -> list[Occurrence]:
        """Return the file's own occurrences, computed independently."""
        result = {
            (
                item.details.summary,
                instant(item.details.start),
                instant(item.details.end),
            )
            for item in self._source_occurrences(
                as_datetime(start, until.astimezone(self.ctx.local_tz))
                - timedelta(days=366),
                until,
            )
        }
        return sorted(result, key=lambda item: (item[1], item[0], item[2]))

    def _why_different(self, start: When) -> str:
        if isinstance(start, datetime) and start.tzinfo is not None:
            gaps = {
                (start.tzinfo.utcoffset(day) or timedelta(0))
                - (self.ctx.local_tz.utcoffset(day) or timedelta(0))
                for day in (
                    datetime(start.year, 1, 1) + timedelta(days=5 * n)
                    for n in range(74)
                )
            }
            if len(gaps) > 1:
                return (
                    "its time zone changes its clocks on different dates than "
                    "Home Assistant's"
                )
        return "Local Calendar can't store how it repeats"

    def _rule(self, rule: vRecur, start: When, details: Details) -> str:
        """Return the repeat rule in Home Assistant's time zone."""
        parts = {str(key).upper(): list(values) for key, values in rule.items()}
        if isinstance(start, datetime):
            # Exporters sometimes repeat the start's own time in the rule.
            for name, value in (
                ("BYHOUR", start.hour),
                ("BYMINUTE", start.minute),
                ("BYSECOND", start.second),
            ):
                if [int(item) for item in parts.get(name, ())] == [value]:
                    del parts[name]
        if unknown := set(parts) - RULE_PARTS:
            raise _CannotRepeatError(
                f"its repeat rule uses {', '.join(sorted(unknown))}"
            )
        if isinstance(start, datetime):
            days = (details.start.toordinal() - start.toordinal()) % 7
            if days and "BYDAY" in parts:
                # The local weekday differs, such as Monday 00:30 in New York.
                parts["BYDAY"] = [_shift_day(day, days) for day in parts["BYDAY"]]
                parts["WKST"] = [
                    _shift_day(day, days) for day in parts.get("WKST", ["MO"])
                ]
        if "UNTIL" in parts:
            until = self._map_tz(parts["UNTIL"][0])
            if isinstance(start, datetime):
                if not isinstance(until, datetime):
                    # A date means "through that day".
                    until = datetime.combine(
                        until, time(23, 59, 59), tzinfo=start.tzinfo
                    )
                local = self._local(until, timed=True, like=start)
                assert isinstance(local, datetime)
                until = local.replace(tzinfo=None)
            else:
                until = self._local(until, timed=False)
            parts["UNTIL"] = [until]
            parts.pop("COUNT", None)
        text: str = vRecur(parts).to_ical().decode()
        return text

    def _source_occurrences(
        self, window_start: datetime, window_end: datetime
    ) -> Iterator[_SourceOccurrence]:
        """Yield the file's occurrences, as recurring-ical-events reads them."""
        calendar = Calendar()
        for vtimezone in self.group.vtimezones.values():
            calendar.add_component(vtimezone)
        if self.group.master is not None:
            calendar.add_component(self.group.master)
        for override in self.group.overrides:
            calendar.add_component(self._complete(override))
        query = recurring_ical_events.of(calendar)
        for occurrence in query.between(window_start, window_end):
            start = self._value(occurrence, "DTSTART")
            if start is None or _is_cancelled(occurrence):
                continue
            details = self._details(occurrence)
            original = self._value(occurrence, "RECURRENCE-ID")
            yield _SourceOccurrence(
                details,
                self._local(original, isinstance(details.start, datetime), like=start)
                if original is not None
                else details.start,
            )

    def _expand(self, reason: str, freq: str, start: When) -> None:
        """Write each occurrence as its own event, with exact times."""
        master = self.group.master
        assert master is not None
        now = self.ctx.now
        first = as_datetime(
            self._local(start, isinstance(start, datetime)),
            now.astimezone(self.ctx.local_tz),
        )
        if finite := _is_finite(master):
            window = (first - timedelta(days=366), max(now, first) + timedelta(3660))
        else:
            ahead = EXPAND_SUB_DAILY if freq in SUB_DAILY else EXPAND_FUTURE
            behind = timedelta(days=1) if freq in SUB_DAILY else EXPAND_PAST
            window = (max(now - behind, first), max(now, first) + ahead)
        occurrences = sorted(
            self._source_occurrences(*window),
            key=lambda item: instant(item.details.start),
        )
        capped = len(occurrences) > MAX_EXPANDED
        events: dict[str, EventData] = {}
        for item in occurrences[:MAX_EXPANDED]:
            if not is_exact(item.details.start) or not is_exact(item.details.end):
                self._notice(
                    "repeated_hour",
                    f"Skipped the occurrence on {item.details.start:%Y-%m-%d}: "
                    f"{_REPEATED_HOUR}",
                )
                continue
            uid = self._occurrence_uid(item.original)
            if uid in events:
                uid = self._occurrence_uid(item.details.start)
            events[uid] = EventData(uid, item.details)
        result = self.result
        result.events = list(events.values())
        if not result.events:
            result.problem = "it has no occurrences to import"
            return
        result.start = result.events[0].details.start
        result.end = result.events[0].details.end
        last = result.events[-1].details.start
        through = "" if finite and not capped else f", through {last:%Y-%m-%d} only,"
        self._notice(
            "expanded",
            f"Imported as {len(result.events)} separate events{through} "
            f"because {reason}",
        )

    def _occurrence_uid(self, original: When) -> str:
        stamp = (
            original.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
            if isinstance(original, datetime)
            else original.strftime("%Y%m%d")
        )
        return f"{self.group.uid}{EXPANDED_UID_SEPARATOR}{stamp}"

    # -- occurrences without their series ------------------------------------

    def _instances_only(self) -> NormalizedGroup:
        """Read changed or cancelled occurrences sent without the series."""
        result = self.result
        for override in self.group.overrides:
            raw = self._value(override, "RECURRENCE-ID")
            if raw is None:
                continue
            original = self._local(raw, isinstance(raw, datetime))
            if self.ctx.method == "CANCEL" or _is_cancelled(override):
                result.cancel_instances.append(original)
                continue
            details = self._details(self._complete(override))
            if is_exact(details.start) and is_exact(details.end):
                result.change_instances.append((original, details))
                result.events.append(EventData(self._occurrence_uid(original), details))
            else:
                self._notice("repeated_hour", f"Skipped: {_REPEATED_HOUR}")
                result.problem = _REPEATED_HOUR
        result.status_cancelled = not result.events and bool(result.cancel_instances)
        if result.events:
            result.start = result.events[0].details.start
            result.end = result.events[0].details.end
        elif result.cancel_instances:
            result.start = result.cancel_instances[0]
            result.recurring = True
        return result

    def _complete(self, override: Component) -> Component:
        """Fill in what some exporters leave out of a changed occurrence."""
        if override.get("DTSTART") is None:
            override = override.copy()
            override.add("DTSTART", override["RECURRENCE-ID"].dt)
        if (
            self.group.master is not None
            and override.get("DTEND") is None
            and override.get("DURATION") is None
        ):
            master = self._details(self.group.master)
            override = override.copy()
            override.add("DURATION", length(master))
        return override

    # -- reading values ------------------------------------------------------

    def _notice(self, code: str, message: str) -> None:
        self.result.notices.append(Notice(code, message, self.result.summary))

    def _map_zone(self, component: Component, value: When) -> None:
        """Use the real IANA zone behind a custom zone with the same rules."""
        if not isinstance(value, datetime) or value.tzinfo is None:
            return
        params = getattr(component.get("DTSTART"), "params", {})
        tzid = params.get("TZID")
        vtimezone = self.group.vtimezones.get(str(tzid)) if tzid else None
        location = vtimezone.get("X-LIC-LOCATION") if vtimezone is not None else None
        zone = zone_of(
            value,
            str(tzid) if tzid else None,
            str(location) if location is not None else None,
            vtimezone,
        )
        if zone.kind is ZoneKind.IANA and value.tzinfo is not zone.tz:
            self.tz_map[id(value.tzinfo)] = zone.tz  # type: ignore[assignment]

    def _value(self, component: Component, name: str) -> When | None:
        value = getattr(_first(component, name), "dt", None)
        if isinstance(value, date):
            mapped: When = self._map_tz(value)
            return mapped
        return None

    def _map_tz(self, value: Any) -> Any:
        if not isinstance(value, datetime):
            return value
        if value.tzinfo is None:
            return value.replace(tzinfo=self.x_wr_zone or self.ctx.local_tz)
        if (mapped := self.tz_map.get(id(value.tzinfo))) is not None:
            return value.replace(tzinfo=mapped)
        return value

    def _dates(self, component: Component, name: str) -> Iterable[When]:
        for prop in _as_list(component.get(name)):
            for item in getattr(prop, "dts", ()):
                if isinstance(item.dt, date):
                    yield self._map_tz(item.dt)

    def _local(self, value: When, timed: bool, like: When | None = None) -> When:
        """Convert a source time to Home Assistant's time zone."""
        if not timed:
            if isinstance(value, datetime):
                return value.astimezone(self.ctx.local_tz).date()
            return value
        if not isinstance(value, datetime):
            # A date where a time is expected: use the series' time of day.
            clock = like if isinstance(like, datetime) else None
            value = datetime.combine(
                value,
                clock.time() if clock is not None else time(0),
                tzinfo=clock.tzinfo if clock is not None else self.ctx.local_tz,
            )
        if value.tzinfo is self.ctx.local_tz:
            return value
        return value.astimezone(self.ctx.local_tz)

    def _details(self, source: Component) -> Details:
        start = self._value(source, "DTSTART")
        assert start is not None
        timed = isinstance(start, datetime)
        end = self._value(source, "DTEND")
        duration = getattr(_first(source, "DURATION"), "dt", None)
        if end is None and isinstance(duration, timedelta):
            end = _after(start, duration)
        elif end is not None and isinstance(end, datetime) is not timed:
            end = self._local(end, timed, like=start) if timed else end
        new_start = self._local(start, timed)
        new_end = end_or_default(
            new_start, self._local(end, timed, like=start) if end is not None else None
        )
        if instant(new_end) < instant(new_start) or (
            not timed and new_end == new_start
        ):
            if new_end != new_start:
                self._notice(
                    "end_before_start",
                    "The end was before the start; ends at the start time instead"
                    if timed
                    else "The end was before the start; made it a one-day event",
                )
            new_end = end_or_default(new_start, None)
        return Details(
            summary=_text(source, "SUMMARY") or NO_TITLE,
            start=new_start,
            end=new_end,
            description=_text(source, "DESCRIPTION") or "",
            location=_text(source, "LOCATION") or "",
        )

    def _stamp(self, component: Component) -> datetime | None:
        value = getattr(_first(component, "DTSTAMP"), "dt", None)
        if not isinstance(value, datetime):
            return None
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def _after(start: When, duration: timedelta) -> When:
    """Add a length: whole days keep the time of day, hours are exact."""
    if not isinstance(start, datetime) or duration % timedelta(days=1) == timedelta(0):
        return start + duration
    return (start.astimezone(UTC) + duration).astimezone(start.tzinfo)


def _shift_day(day: Any, days: int) -> str:
    text = str(day).upper()
    if text not in WEEKDAYS:
        # "First Monday of the month" doesn't shift to one fixed weekday.
        raise _CannotRepeatError(
            "it repeats on different weekdays in Home Assistant's time zone"
        )
    return WEEKDAYS[(WEEKDAYS.index(text) + days) % 7]


def _is_cancelled(component: Component) -> bool:
    return str(_first(component, "STATUS") or "").strip().upper() == "CANCELLED"


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _first(component: Component | None, name: str) -> Any:
    values = _as_list(component.get(name)) if component is not None else []
    return values[0] if values else None


def _text(component: Component | None, name: str) -> str | None:
    value = _first(component, name)
    if value is None:
        return None
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL.sub("", text).strip()[:MAX_TEXT].rstrip() or None


def _int(value: Any) -> int:
    try:
        return max(0, int(str(value).strip()))
    except TypeError, ValueError:
        return 0


def _range_future(override: Component) -> bool:
    params = getattr(override.get("RECURRENCE-ID"), "params", {}) or {}
    return str(params.get("RANGE", "")).upper() == "THISANDFUTURE"


def _is_finite(master: Component) -> bool:
    rules = _as_list(master.get("RRULE"))
    return not rules or "COUNT" in rules[0] or "UNTIL" in rules[0]
