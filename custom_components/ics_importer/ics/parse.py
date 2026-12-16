"""Read the uploaded file leniently with the `icalendar` library."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
import hashlib
import logging

from icalendar import Calendar, Component
from icalendar.cal import Event as IcalEvent

from .errors import InvalidFileError, Notice
from .splice import SpliceError, split_calendar

_LOGGER = logging.getLogger(__name__)

IGNORED_KINDS = {
    "VTODO": "task",
    "VJOURNAL": "journal entry",
    "VFREEBUSY": "free/busy block",
}


@dataclass(slots=True)
class SourceGroup:
    """All VEVENTs that share a UID: the series master and its overrides."""

    uid: str
    master: IcalEvent | None = None
    overrides: list[IcalEvent] = field(default_factory=list)
    x_wr_timezone: str | None = None
    vtimezones: dict[str, Component] = field(default_factory=dict)


@dataclass(slots=True)
class ParsedSource:
    """Everything we took from the uploaded file."""

    groups: list[SourceGroup]
    method: str | None
    ignored: Counter[str]
    notices: list[Notice]


def parse_source(text: str) -> ParsedSource:
    """Parse the uploaded text into groups of events.

    The whole file is parsed in one go when possible. If icalendar rejects it,
    each VEVENT is parsed on its own, so one broken event never sinks the rest.
    """
    notices: list[Notice] = []
    try:
        calendars = Calendar.from_ical(text, multiple=True)
    except (ValueError, KeyError, IndexError, TypeError) as err:
        _LOGGER.debug("Whole-file parse failed, parsing events one by one: %s", err)
        calendars = _parse_piecewise(text, notices)
    if not calendars:
        raise InvalidFileError("No calendar was found in the file")

    groups: dict[str, SourceGroup] = {}
    ignored: Counter[str] = Counter()
    methods: set[str] = set()
    for calendar in calendars:
        if method := calendar.get("METHOD"):
            methods.add(str(method).strip().upper())
        x_wr = calendar.get("X-WR-TIMEZONE")
        x_wr_timezone = str(x_wr).strip() if x_wr else None
        vtimezones = {
            str(comp.get("TZID")): comp
            for comp in calendar.subcomponents
            if comp.name == "VTIMEZONE" and comp.get("TZID")
        }
        for component in calendar.subcomponents:
            if component.name in IGNORED_KINDS:
                ignored[component.name] += 1
                continue
            if component.name != "VEVENT":
                if component.name != "VTIMEZONE":
                    ignored[component.name] += 1
                continue
            notices.extend(
                Notice(
                    "property_error",
                    f"Ignored an unreadable property ({error[0]})",
                    _summary(component),
                )
                for error in getattr(component, "errors", ())
            )
            uid = _uid(component)
            group = groups.get(uid)
            if group is None:
                group = groups[uid] = SourceGroup(
                    uid=uid, x_wr_timezone=x_wr_timezone, vtimezones=vtimezones
                )
            if component.get("RECURRENCE-ID") is not None:
                group.overrides.append(component)
            elif group.master is None:
                group.master = component
            else:
                group.master = _newer(group.master, component, notices)

    method = None
    if len(methods) == 1:
        method = methods.pop()
    elif methods:
        notices.append(
            Notice(
                "mixed_methods",
                "The file mixes several METHOD values; treating it as a normal calendar",
            )
        )
    return ParsedSource(
        groups=list(groups.values()), method=method, ignored=ignored, notices=notices
    )


def _parse_piecewise(text: str, notices: list[Notice]) -> list[Calendar]:
    """Parse each VEVENT separately, together with the file's VTIMEZONEs."""
    try:
        calendar_text = split_calendar(text)
    except SpliceError as err:
        raise InvalidFileError("The file could not be read as a calendar") from err
    head_props = "".join(s for s in calendar_text.segments if isinstance(s, str))
    timezones = "".join(b.text for b in calendar_text.blocks if b.kind == "VTIMEZONE")
    calendars: list[Calendar] = []
    for block in calendar_text.blocks:
        if block.kind == "VTIMEZONE":
            continue
        wrapped = f"BEGIN:VCALENDAR\n{head_props}{timezones}{block.text}END:VCALENDAR\n"
        try:
            calendars.extend(Calendar.from_ical(wrapped, multiple=True))
        except ValueError, KeyError, IndexError, TypeError:
            notices.append(
                Notice(
                    "unreadable_event",
                    f"Skipped an unreadable {block.kind.lower()} (UID {block.uid or 'unknown'})",
                )
            )
    return calendars


def _uid(component: Component) -> str:
    if (uid := component.get("UID")) and str(uid).strip():
        return str(uid).strip()
    # A stable stand-in, so importing the same file twice finds the same event.
    parts = [
        str(component.get("SUMMARY", "")),
        _raw(component, "DTSTART"),
        _raw(component, "DTEND"),
        _raw(component, "DURATION"),
        str(component.get("LOCATION", "")),
        str(component.get("RRULE", "")),
    ]
    digest = hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:24]
    return f"{digest}@ics-importer"


def _raw(component: Component, name: str) -> str:
    value = component.get(name)
    if value is None:
        return ""
    try:
        return str(value.to_ical().decode())
    except AttributeError:
        return str(value)


def _sequence(component: Component) -> int:
    try:
        return int(component.get("SEQUENCE", 0))
    except TypeError, ValueError:
        return 0


def _stamp(component: Component) -> datetime | date | None:
    value = component.get("DTSTAMP") or component.get("LAST-MODIFIED")
    return getattr(value, "dt", None)


def _newer(
    current: IcalEvent, candidate: IcalEvent, notices: list[Notice]
) -> IcalEvent:
    notices.append(
        Notice(
            "duplicate_uid",
            "The file lists this event more than once; using the newest version",
            _summary(candidate),
        )
    )
    if _sequence(candidate) != _sequence(current):
        return candidate if _sequence(candidate) > _sequence(current) else current
    a, b = _stamp(current), _stamp(candidate)
    if isinstance(a, datetime) and isinstance(b, datetime) and a.tzinfo and b.tzinfo:
        return candidate if b > a else current
    return candidate


def _summary(component: Component) -> str | None:
    summary = component.get("SUMMARY")
    if isinstance(summary, list):
        summary = summary[0] if summary else None
    return str(summary) if summary else None
