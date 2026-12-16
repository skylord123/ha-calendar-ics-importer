"""Turn source events into clean events that Local Calendar stores safely.

Local Calendar reads and writes its file with the `ical` library, which has a
few serialization bugs (see the README in this folder). Every event we write is
first reduced to a shape that `ical` round-trips exactly:

* all-day events use DATE values;
* one-off timed events are stored in UTC;
* recurring events keep their IANA time zone (so DST is right), except for
  zones that sit at UTC+0 (written as UTC by `ical`), which are stored as
  floating local time when they are Home Assistant's own zone, or expanded
  into separate events otherwise;
* floating events stay floating, like events created in Home Assistant;
* anything that cannot be represented safely is expanded into one event per
  occurrence, which keeps every time exact.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum
import re
from typing import Any
from zoneinfo import ZoneInfo

from icalendar import Alarm, Calendar, Event, vCalAddress, vRecur
from icalendar.cal import Component
import recurring_ical_events

from .errors import Notice
from .parse import SourceGroup
from .timezones import FLOATING, Zone, ZoneKind, has_dst, iana_from_name, zone_of

SUB_DAILY = {"HOURLY", "MINUTELY", "SECONDLY"}
VALID_STATUS = {"CONFIRMED", "TENTATIVE", "CANCELLED"}
VALID_TRANSP = {"OPAQUE", "TRANSPARENT"}
EXPANDED_UID_SEPARATOR = "/ics-importer/"
MAX_EXPANDED = 1000
EXPAND_PAST = timedelta(days=365)
EXPAND_FUTURE = timedelta(days=730)
EXPAND_SUB_DAILY = timedelta(days=90)
MAX_TEXT = 20000
MAX_EXTRA = 4000
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Properties copied as they are (after the checks below). Anything else that
# is not an X- property is dropped, which keeps unknown IANA properties from
# tripping the stricter parser Local Calendar uses.
_TEXT_PROPS = ("SUMMARY", "DESCRIPTION", "LOCATION")


class Shape(StrEnum):
    """How an event's times are written to Local Calendar."""

    ALL_DAY = "all_day"
    UTC = "utc"
    ZONED = "zoned"
    FLOATING = "floating"


@dataclass(slots=True)
class Context:
    """Settings for one import."""

    local_tz: ZoneInfo
    now: datetime
    method: str | None = None


@dataclass(slots=True)
class Rep:
    """The chosen representation for one series."""

    shape: Shape
    zone: ZoneInfo | None = None  # the zone for ZONED, the wall-clock zone for FLOATING
    source: Zone = FLOATING


@dataclass(slots=True)
class NormalizedGroup:
    """One source event (with its overrides), ready to render."""

    uid: str
    components: list[Event]
    summary: str
    start: date | datetime | None
    end: date | datetime | None
    all_day: bool
    recurring: bool
    sequence: int = 0
    dtstamp: datetime | None = None
    status_cancelled: bool = False
    expanded: bool = False
    cancel_instances: list[date | datetime] = field(default_factory=list)
    cancel_whole: bool = False
    notices: list[Notice] = field(default_factory=list)


def normalize_group(group: SourceGroup, ctx: Context) -> NormalizedGroup | None:
    """Normalize one UID group. Returns None when there is nothing usable."""
    normalizer = _GroupNormalizer(group, ctx)
    return normalizer.run()


class _GroupNormalizer:
    def __init__(self, group: SourceGroup, ctx: Context) -> None:
        self.group = group
        self.ctx = ctx
        self.notices: list[Notice] = []
        self.x_wr_zone: ZoneInfo | None = None
        if group.x_wr_timezone:
            self.x_wr_zone = iana_from_name(group.x_wr_timezone)
        self.tz_map: dict[int, ZoneInfo] = {}

    # -- entry point -----------------------------------------------------

    def run(self) -> NormalizedGroup | None:
        master = self.group.master
        summary = _text(master, "SUMMARY") if master is not None else None
        if summary is None and self.group.overrides:
            summary = _text(self.group.overrides[0], "SUMMARY")
        self.summary = summary or "(no title)"
        cancel_file = self.ctx.method == "CANCEL"

        if master is None:
            if cancel_file:
                return self._cancel_instances_only()
            return self._orphan_overrides()

        start = self._value(master, "DTSTART")
        if start is None:
            if cancel_file:
                return NormalizedGroup(
                    uid=self.group.uid,
                    components=[],
                    summary=self.summary,
                    start=None,
                    end=None,
                    all_day=False,
                    recurring=False,
                    sequence=_int(master.get("SEQUENCE")),
                    dtstamp=self._stamp(master),
                    cancel_whole=True,
                    notices=self.notices,
                )
            self.notices.append(
                Notice("no_start", "Skipped: the event has no start time", self.summary)
            )
            return self._empty()

        rrules = _as_list(master.get("RRULE"))
        if len(rrules) > 1:
            self.notices.append(
                Notice(
                    "multiple_rrules",
                    "Only the first repeat rule was kept",
                    self.summary,
                )
            )
        rrule: vRecur | None = rrules[0] if rrules else None
        rdates = list(self._date_list(master, "RDATE"))
        recurring = rrule is not None or bool(rdates)
        freq = str(rrule.get("FREQ", [""])[0]).upper() if rrule is not None else ""

        source = self._zone(master, start)
        rep, why_expand = self._choose(start, source, recurring, freq)
        if recurring and why_expand is None:
            if any(isinstance(v, tuple) for v in rdates):
                why_expand = "it repeats on extra dates given as time periods"
            elif any(_range_future(o) for o in self.group.overrides):
                why_expand = "it changes all later occurrences from one date on"
        if why_expand is not None:
            return self._expand(why_expand, freq)

        components = [self._clean(master, rep, rrule=rrule, rdates=rdates)]
        overrides = (self._clean_override(o, rep, master) for o in self.group.overrides)
        components.extend(comp for comp in overrides if comp is not None)
        first = components[0]
        status = str(master.get("STATUS", "")).strip().upper()
        return NormalizedGroup(
            uid=self.group.uid,
            components=components,
            summary=self.summary,
            start=first["DTSTART"].dt,
            end=_end_of(first),
            all_day=rep.shape is Shape.ALL_DAY,
            recurring=recurring,
            sequence=_int(master.get("SEQUENCE")),
            dtstamp=self._stamp(master),
            status_cancelled=status == "CANCELLED" or cancel_file,
            notices=self.notices,
        )

    # -- representation ---------------------------------------------------

    def _zone(self, component: Component, value: date | datetime) -> Zone:
        if not isinstance(value, datetime):
            return FLOATING
        prop = component.get("DTSTART")
        tzid = None
        if prop is not None and hasattr(prop, "params"):
            tzid = prop.params.get("TZID")
        x_lic = None
        vtz = self.group.vtimezones.get(str(tzid)) if tzid else None
        if vtz is not None and (lic := vtz.get("X-LIC-LOCATION")) is not None:
            x_lic = str(lic)
        zone = zone_of(value, str(tzid) if tzid else None, x_lic, vtz)
        if (
            zone.kind is ZoneKind.IANA
            and value.tzinfo is not zone.tz
            and value.tzinfo is not None
        ):
            # The custom zone has exactly the IANA zone's rules: use the IANA
            # zone from here on (same wall-clock times, and much faster).
            self.tz_map[id(value.tzinfo)] = zone.tz  # type: ignore[assignment]
        return zone

    def _choose(
        self, start: date | datetime, source: Zone, recurring: bool, freq: str
    ) -> tuple[Rep, str | None]:
        if not isinstance(start, datetime):
            return Rep(Shape.ALL_DAY, source=source), None
        if recurring and freq in SUB_DAILY:
            return Rep(
                Shape.UTC, source=source
            ), "Home Assistant calendars cannot repeat more often than daily"
        kind = source.kind
        if not recurring:
            if kind is ZoneKind.FLOATING:
                return Rep(Shape.FLOATING, self.ctx.local_tz, source), None
            return Rep(Shape.UTC, source=source), None
        if kind is ZoneKind.FLOATING:
            return Rep(Shape.FLOATING, self.ctx.local_tz, source), None
        if kind in (ZoneKind.UTC, ZoneKind.FIXED):
            return Rep(Shape.UTC, source=source), None
        if kind is ZoneKind.UNKNOWN:
            return Rep(
                Shape.UTC, source=source
            ), "its time zone does not match any known zone"
        zone = source.tz
        assert isinstance(zone, ZoneInfo)
        if start.astimezone(zone).utcoffset() == timedelta(0):
            # Local Calendar's file format writes any time at UTC+0 as UTC,
            # which would move summer occurrences by an hour.
            if not has_dst(zone, start):
                return Rep(Shape.UTC, source=source), None
            if zone.key == self.ctx.local_tz.key:
                return Rep(Shape.FLOATING, zone, source), None
            return Rep(Shape.UTC, source=source), (
                f"its time zone ({zone.key}) is stored unreliably by Local Calendar in winter"
            )
        return Rep(Shape.ZONED, zone, source), None

    def _value(self, component: Component, name: str) -> date | datetime | None:
        prop = component.get(name)
        if isinstance(prop, list):
            prop = prop[0] if prop else None
        if prop is None:
            return None
        value = getattr(prop, "dt", None)
        if isinstance(value, (date, datetime)):
            mapped: date | datetime = self._map_tz(value)
            return mapped
        return None

    def _map_tz(self, value: Any) -> Any:
        if not isinstance(value, datetime):
            return value
        if value.tzinfo is None:
            if self.x_wr_zone is not None:
                return value.replace(tzinfo=self.x_wr_zone)
            return value
        if (mapped := self.tz_map.get(id(value.tzinfo))) is not None:
            return value.replace(tzinfo=mapped)
        return value

    def _date_list(self, component: Component, name: str) -> Iterable[Any]:
        for prop in _as_list(component.get(name)):
            for item in getattr(prop, "dts", ()):
                value = item.dt
                if isinstance(value, tuple):
                    yield tuple(self._map_tz(part) for part in value)
                else:
                    yield self._map_tz(value)

    def _convert(
        self, value: date | datetime, rep: Rep, like: date | datetime | None = None
    ) -> date | datetime:
        """Convert a source value to the series representation."""
        if rep.shape is Shape.ALL_DAY:
            if isinstance(value, datetime):
                if value.tzinfo is not None:
                    value = value.astimezone(self.ctx.local_tz)
                return value.date()
            return value
        if not isinstance(value, datetime):
            # A DATE where a DATE-TIME is expected: use the series' time of day.
            clock = like.timetz() if isinstance(like, datetime) else time(0)
            value = datetime.combine(value, clock.replace(tzinfo=None))
            if isinstance(like, datetime) and like.tzinfo is not None:
                value = value.replace(tzinfo=like.tzinfo)
        if rep.shape is Shape.FLOATING:
            if value.tzinfo is not None:
                return value.astimezone(rep.zone).replace(tzinfo=None)
            return value
        if value.tzinfo is None:
            # A floating value inside a zoned series means the series' zone.
            if isinstance(like, datetime) and like.tzinfo is not None:
                value = value.replace(tzinfo=like.tzinfo)
            else:
                value = value.replace(tzinfo=self.ctx.local_tz)
        if rep.shape is Shape.ZONED:
            return value.astimezone(rep.zone)
        return value.astimezone(UTC)

    # -- building clean components ----------------------------------------

    def _times(
        self, source: Component, rep: Rep
    ) -> tuple[date | datetime, date | datetime | None, timedelta | None]:
        start = self._value(source, "DTSTART")
        assert start is not None
        end = self._value(source, "DTEND")
        duration_prop = source.get("DURATION")
        duration = (
            getattr(duration_prop, "dt", None) if duration_prop is not None else None
        )
        if not isinstance(duration, timedelta):
            duration = None
        new_start = self._convert(start, rep)
        if end is not None and end == start and isinstance(start, datetime):
            return new_start, new_start, None
        if end is not None:
            new_end: date | datetime | None = self._convert(end, rep, like=start)
            if type(new_end) is not type(new_start):
                new_end = None
            if new_end is not None and new_end <= new_start:
                if rep.shape is Shape.ALL_DAY:
                    if new_end < new_start:
                        self.notices.append(
                            Notice(
                                "end_before_start",
                                "The end was before the start; made it a one-day event",
                                self.summary,
                            )
                        )
                    new_end = new_start + timedelta(days=1)
                else:
                    if new_end < new_start:
                        self.notices.append(
                            Notice(
                                "end_before_start",
                                "The end was before the start; ends at the start time instead",
                                self.summary,
                            )
                        )
                    new_end = new_start
            return new_start, new_end, None
        if duration is not None:
            if duration < timedelta(0):
                self.notices.append(
                    Notice(
                        "negative_duration",
                        "The length was negative; ends at the start time instead",
                        self.summary,
                    )
                )
                duration = timedelta(0)
            if rep.shape is Shape.ALL_DAY:
                days = max(1, duration.days)
                return new_start, new_start + timedelta(days=days), None
            return new_start, None, duration
        if rep.shape is Shape.ALL_DAY:
            return new_start, new_start + timedelta(days=1), None
        return new_start, None, None

    def _clean(
        self,
        source: Component,
        rep: Rep,
        *,
        rrule: vRecur | None = None,
        rdates: list[Any] | None = None,
        uid: str | None = None,
    ) -> Event:
        event = Event()
        event.add("UID", uid or self.group.uid)
        event.add("DTSTAMP", self._stamp(source) or self.ctx.now)
        start, end, duration = self._times(source, rep)
        event.add("DTSTART", start)
        if end is not None:
            event.add("DTEND", end)
        elif duration is not None:
            event.add("DURATION", duration)
        if rrule is not None:
            event.add("RRULE", self._rrule(rrule, rep, start))
            for exdate in self._date_list(source, "EXDATE"):
                event.add(
                    "EXDATE",
                    self._convert(exdate, rep, like=self._value(source, "DTSTART")),
                )
        if rdates:
            for rdate in rdates:
                value = self._convert(rdate, rep, like=self._value(source, "DTSTART"))
                # Local Calendar writes an RDATE with a TZID in a form it
                # cannot read back, so zoned extra dates are stored in UTC.
                if isinstance(value, datetime) and value.tzinfo is not None:
                    value = value.astimezone(UTC)
                event.add("RDATE", value)
        self._copy_details(source, event, start, end, duration)
        return event

    def _clean_override(
        self, override: Component, rep: Rep, master: Component
    ) -> Event | None:
        recurrence = self._value(override, "RECURRENCE-ID")
        if recurrence is None:
            return None
        master_start = self._value(master, "DTSTART")
        recurrence_id = self._convert(recurrence, rep, like=master_start)
        if self._value(override, "DTSTART") is None:
            # Some exporters leave DTSTART out of an override; it then starts at
            # the occurrence it replaces and keeps the series' length.
            override = override.copy()
            override.add("DTSTART", recurrence)
        event = self._clean(override, rep)
        if (
            "DTEND" not in event
            and "DURATION" not in event
            and (length := self._master_length(master, rep)) is not None
        ):
            if rep.shape is Shape.ALL_DAY:
                event.add("DTEND", event["DTSTART"].dt + max(length, timedelta(days=1)))
            else:
                event.add("DURATION", length)
        # Written without a zone: Local Calendar matches overrides to
        # occurrences by their wall-clock time in the series' zone.
        if isinstance(recurrence_id, datetime):
            recurrence_id = recurrence_id.replace(tzinfo=None)
        event.add("RECURRENCE-ID", recurrence_id)
        return event

    def _master_length(self, master: Component, rep: Rep) -> timedelta | None:
        start, end, duration = self._times(master, rep)
        if duration is not None:
            return duration
        if end is not None:
            return end - start
        return None

    def _rrule(self, rrule: vRecur, rep: Rep, start: date | datetime) -> vRecur:
        rule = vRecur({key: list(values) for key, values in rrule.items()})
        if "UNTIL" in rule:
            until = rule["UNTIL"][0]
            if (
                isinstance(until, datetime)
                and until.tzinfo is None
                and self.x_wr_zone is not None
            ):
                until = until.replace(tzinfo=self.x_wr_zone)
            if rep.shape is Shape.ALL_DAY:
                new_until: date | datetime = self._convert(until, rep)
            elif not isinstance(until, datetime):
                # A DATE UNTIL on a timed series means "through that day".
                new_until = self._convert(
                    datetime.combine(until, time(23, 59, 59)), rep, like=start
                )
            else:
                new_until = self._convert(until, rep, like=start)
            if rep.shape is Shape.ZONED and isinstance(new_until, datetime):
                new_until = new_until.astimezone(UTC)
            rule["UNTIL"] = [new_until]
            rule.pop("COUNT", None)
        return rule

    def _copy_details(
        self,
        source: Component,
        event: Event,
        start: date | datetime,
        end: date | datetime | None,
        duration: timedelta | None,
    ) -> None:
        for name in _TEXT_PROPS:
            if (text := _text(source, name)) is not None:
                event.add(name, text[:MAX_TEXT])
        status = str(source.get("STATUS", "")).strip().upper()
        if self.ctx.method == "CANCEL":
            status = "CANCELLED"
        if status in VALID_STATUS:
            event.add("STATUS", status)
        transp = str(source.get("TRANSP", "")).strip().upper()
        if transp in VALID_TRANSP:
            event.add("TRANSP", transp)
        if (klass := _text(source, "CLASS")) is not None:
            event.add("CLASS", klass.upper())
        if source.get("SEQUENCE") is not None:
            event.add("SEQUENCE", max(0, _int(source.get("SEQUENCE"))))
        if source.get("PRIORITY") is not None:
            event.add("PRIORITY", min(9, max(0, _int(source.get("PRIORITY")))))
        if (geo := _geo(source.get("GEO"))) is not None:
            event.add("GEO", geo)
        if (url := _text(source, "URL")) is not None and _is_uri(url):
            event.add("URL", url)
        categories = _categories(source)
        if categories:
            event.add("CATEGORIES", categories)
        for name in ("CREATED", "LAST-MODIFIED"):
            value = self._value(source, name)
            if isinstance(value, datetime):
                event.add(
                    name,
                    value.astimezone(UTC)
                    if value.tzinfo
                    else value.replace(tzinfo=UTC),
                )
        if (organizer := _address(source.get("ORGANIZER"))) is not None:
            event.add("ORGANIZER", organizer, encode=False)
        for attendee in _as_list(source.get("ATTENDEE")):
            if (address := _address(attendee)) is not None:
                event.add("ATTENDEE", address, encode=False)
        _copy_extras(source, event)
        for alarm in source.walk("VALARM"):
            if (clean := self._alarm(alarm, start, end, duration)) is not None:
                event.add_component(clean)

    def _alarm(
        self,
        alarm: Component,
        start: date | datetime,
        end: date | datetime | None,
        duration: timedelta | None,
    ) -> Alarm | None:
        action = str(alarm.get("ACTION", "")).strip().upper()
        trigger_prop = alarm.get("TRIGGER")
        trigger = getattr(trigger_prop, "dt", None)
        if action not in {"AUDIO", "DISPLAY", "EMAIL"} or trigger is None:
            return None
        clean = Alarm()
        clean.add("ACTION", action)
        if isinstance(trigger, timedelta):
            related = str(
                getattr(trigger_prop, "params", {}).get("RELATED", "START")
            ).upper()
            if related == "END":
                length = duration
                if length is None and end is not None:
                    length = end - start
                if length is None:
                    return None
                trigger = trigger + length
            clean.add("TRIGGER", trigger)
        elif isinstance(trigger, datetime):
            clean.add(
                "TRIGGER",
                trigger.astimezone(UTC)
                if trigger.tzinfo
                else trigger.replace(tzinfo=UTC),
            )
        else:
            return None
        description = _text(alarm, "DESCRIPTION") or self.summary or "Reminder"
        if action in {"DISPLAY", "EMAIL"}:
            clean.add("DESCRIPTION", description)
        if action == "EMAIL":
            attendees = [
                a
                for a in (_address(x) for x in _as_list(alarm.get("ATTENDEE")))
                if a is not None
            ]
            if not attendees:
                return None
            clean.add("SUMMARY", _text(alarm, "SUMMARY") or description)
            for attendee in attendees:
                clean.add("ATTENDEE", attendee, encode=False)
        repeat = alarm.get("REPEAT")
        repeat_duration = getattr(alarm.get("DURATION"), "dt", None)
        if (
            repeat is not None
            and isinstance(repeat_duration, timedelta)
            and _int(repeat) > 0
        ):
            clean.add("DURATION", repeat_duration)
            clean.add("REPEAT", _int(repeat))
        return clean

    def _stamp(self, component: Component) -> datetime | None:
        value = self._value(component, "DTSTAMP")
        if isinstance(value, datetime):
            return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
        return None

    # -- special cases ------------------------------------------------------

    def _expand(self, reason: str, freq: str) -> NormalizedGroup:
        """Write each occurrence as its own event, with exact times."""
        master = self.group.master
        assert master is not None
        calendar = Calendar()
        for vtz in self.group.vtimezones.values():
            calendar.add_component(vtz)
        calendar.add_component(master)
        for override in self.group.overrides:
            calendar.add_component(override)

        start = self._value(master, "DTSTART")
        assert start is not None
        now = self.ctx.now
        horizon = EXPAND_SUB_DAILY if freq in SUB_DAILY else EXPAND_FUTURE
        window_start = now - (timedelta(days=7) if freq in SUB_DAILY else EXPAND_PAST)
        start_utc = _as_utc(start, self.ctx.local_tz)
        window_start = max(window_start, start_utc)
        window_end = now + horizon
        if _is_finite(master):
            window_start = min(window_start, start_utc)
            window_end = max(window_end, start_utc + timedelta(days=366 * 5))

        query = recurring_ical_events.of(calendar)
        occurrences = []
        for occurrence in query.between(window_start, window_end):
            occurrences.append(occurrence)
            if len(occurrences) >= MAX_EXPANDED:
                self.notices.append(
                    Notice(
                        "expand_capped",
                        f"Only the first {MAX_EXPANDED} occurrences were imported",
                        self.summary,
                    )
                )
                break

        components = []
        for occurrence in occurrences:
            if str(occurrence.get("STATUS", "")).upper() == "CANCELLED":
                continue
            occurrence_start = self._value(occurrence, "DTSTART")
            if occurrence_start is None:
                continue
            rep = (
                Rep(Shape.ALL_DAY)
                if not isinstance(occurrence_start, datetime)
                else Rep(Shape.UTC)
            )
            stamp = (
                occurrence_start.strftime("%Y%m%d")
                if rep.shape is Shape.ALL_DAY
                else _as_utc(occurrence_start, self.ctx.local_tz).strftime(
                    "%Y%m%dT%H%M%SZ"
                )
            )
            for name in ("RRULE", "RDATE", "EXDATE", "RECURRENCE-ID"):
                occurrence.pop(name, None)
            components.append(
                self._clean(
                    occurrence,
                    rep,
                    uid=f"{self.group.uid}{EXPANDED_UID_SEPARATOR}{stamp}",
                )
            )

        self.notices.append(
            Notice(
                "expanded",
                f"Imported as {len(components)} separate events because {reason}",
                self.summary,
            )
        )
        first = components[0] if components else None
        return NormalizedGroup(
            uid=self.group.uid,
            components=components,
            summary=self.summary,
            start=first["DTSTART"].dt if first is not None else None,
            end=_end_of(first) if first is not None else None,
            all_day=first is not None and not isinstance(first["DTSTART"].dt, datetime),
            recurring=True,
            sequence=_int(master.get("SEQUENCE")),
            dtstamp=self._stamp(master),
            status_cancelled=str(master.get("STATUS", "")).upper() == "CANCELLED"
            or self.ctx.method == "CANCEL",
            expanded=True,
            notices=self.notices,
        )

    def _orphan_overrides(self) -> NormalizedGroup:
        """Import overrides that have no series as ordinary one-off events."""
        components = []
        for override in self.group.overrides:
            start = self._value(override, "DTSTART") or self._value(
                override, "RECURRENCE-ID"
            )
            if start is None:
                continue
            if self._value(override, "DTSTART") is None:
                override = override.copy()
                override.add("DTSTART", start)
            rep = (
                Rep(Shape.ALL_DAY)
                if not isinstance(start, datetime)
                else (
                    Rep(Shape.FLOATING, self.ctx.local_tz)
                    if start.tzinfo is None
                    else Rep(Shape.UTC)
                )
            )
            recurrence = self._value(override, "RECURRENCE-ID")
            stamp = _stamp_text(recurrence or start, self.ctx.local_tz)
            components.append(
                self._clean(
                    override,
                    rep,
                    uid=f"{self.group.uid}{EXPANDED_UID_SEPARATOR}{stamp}",
                )
            )
        if not components:
            return self._empty()
        self.notices.append(
            Notice(
                "orphan_override",
                "Changed occurrences without their series were imported as separate events",
                self.summary,
            )
        )
        first = components[0]
        return NormalizedGroup(
            uid=self.group.uid,
            components=components,
            summary=self.summary,
            start=first["DTSTART"].dt,
            end=_end_of(first),
            all_day=not isinstance(first["DTSTART"].dt, datetime),
            recurring=False,
            sequence=max(_int(o.get("SEQUENCE")) for o in self.group.overrides),
            dtstamp=self._stamp(self.group.overrides[0]),
            expanded=True,
            notices=self.notices,
        )

    def _cancel_instances_only(self) -> NormalizedGroup:
        """Cancel some occurrences of a series that may already be on the calendar."""
        instances = [
            value
            for override in self.group.overrides
            if (value := self._value(override, "RECURRENCE-ID")) is not None
        ]
        return NormalizedGroup(
            uid=self.group.uid,
            components=[],
            summary=self.summary,
            start=instances[0] if instances else None,
            end=None,
            all_day=bool(instances) and not isinstance(instances[0], datetime),
            recurring=True,
            sequence=max(
                (_int(o.get("SEQUENCE")) for o in self.group.overrides), default=0
            ),
            dtstamp=self._stamp(self.group.overrides[0])
            if self.group.overrides
            else None,
            cancel_instances=instances,
            notices=self.notices,
        )

    def _empty(self) -> NormalizedGroup:
        return NormalizedGroup(
            uid=self.group.uid,
            components=[],
            summary=self.summary,
            start=None,
            end=None,
            all_day=False,
            recurring=False,
            notices=self.notices,
        )


def _copy_extras(source: Component, event: Event) -> None:
    """Copy CONTACT, COMMENT and X- properties as plain text."""
    for name in ("CONTACT", "COMMENT"):
        for value in _as_list(source.get(name)):
            if text := _clean_text(str(value)):
                event.add(name, text[:MAX_TEXT])
    for name in list(source.keys()):
        upper = name.upper()
        if not upper.startswith("X-") or upper in event or not _is_name(upper):
            continue
        for value in _as_list(source[name]):
            text = _clean_text(str(value))
            if text and len(text) <= MAX_EXTRA:
                event.add(upper, text)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _text(component: Component | None, name: str) -> str | None:
    if component is None:
        return None
    values = _as_list(component.get(name))
    if not values:
        return None
    text = _clean_text(str(values[0]))
    return text or None


def _clean_text(text: str) -> str:
    return _CONTROL.sub("", text).strip()


def _int(value: Any) -> int:
    try:
        return int(str(value).strip())
    except TypeError, ValueError:
        return 0


def _range_future(override: Component) -> bool:
    prop = override.get("RECURRENCE-ID")
    params = getattr(prop, "params", {}) or {}
    return str(params.get("RANGE", "")).upper() == "THISANDFUTURE"


def _is_finite(master: Component) -> bool:
    rules = _as_list(master.get("RRULE"))
    if not rules:
        return True
    rule = rules[0]
    return "COUNT" in rule or "UNTIL" in rule


def _geo(prop: Any) -> tuple[float, float] | None:
    if prop is None:
        return None
    try:
        latitude, longitude = float(prop.latitude), float(prop.longitude)
    except AttributeError, TypeError, ValueError:
        return None
    if -90 <= latitude <= 90 and -180 <= longitude <= 180:
        return (latitude, longitude)
    return None


def _is_uri(text: str) -> bool:
    return re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:\S+$", text) is not None


def _is_name(name: str) -> bool:
    return re.fullmatch(r"X-[A-Z0-9-]+", name) is not None


def _categories(source: Component) -> list[str]:
    result: list[str] = []
    for prop in _as_list(source.get("CATEGORIES")):
        for category in getattr(prop, "cats", None) or [str(prop)]:
            # Local Calendar's parser splits CATEGORIES on commas before
            # unescaping them, so a comma inside one name would split it.
            text = _clean_text(str(category)).replace(",", " ")
            if text and text not in result:
                result.append(text)
    return result


_ADDRESS_PARAMS = (
    "CN",
    "CUTYPE",
    "DELEGATED-FROM",
    "DELEGATED-TO",
    "DIR",
    "MEMBER",
    "PARTSTAT",
    "ROLE",
    "RSVP",
    "SENT-BY",
)
_ENUM_PARAMS = {"CUTYPE", "PARTSTAT", "ROLE", "RSVP"}


def _address(prop: Any) -> vCalAddress | None:
    if prop is None:
        return None
    uri = _clean_text(str(prop))
    if not uri or not _is_uri(uri):
        return None
    address = vCalAddress(uri)
    for name in _ADDRESS_PARAMS:
        value = getattr(prop, "params", {}).get(name)
        if value is None:
            continue
        text = _clean_text(
            str(value) if not isinstance(value, list) else ",".join(map(str, value))
        )
        if not text:
            continue
        address.params[name] = text.upper() if name in _ENUM_PARAMS else text
    return address


def _end_of(component: Event | None) -> date | datetime | None:
    if component is None:
        return None
    start: date | datetime = component["DTSTART"].dt
    if "DTEND" in component:
        end: date | datetime = component["DTEND"].dt
        return end
    if "DURATION" in component:
        duration: timedelta = component["DURATION"].dt
        return start + duration
    if isinstance(start, datetime):
        return start
    return start + timedelta(days=1)


def _as_utc(value: date | datetime, local_tz: tzinfo) -> datetime:
    if not isinstance(value, datetime):
        value = datetime.combine(value, time(0))
    if value.tzinfo is None:
        value = value.replace(tzinfo=local_tz)
    return value.astimezone(UTC)


def _stamp_text(value: date | datetime, local_tz: tzinfo) -> str:
    if not isinstance(value, datetime):
        return value.strftime("%Y%m%d")
    return _as_utc(value, local_tz).strftime("%Y%m%dT%H%M%SZ")
