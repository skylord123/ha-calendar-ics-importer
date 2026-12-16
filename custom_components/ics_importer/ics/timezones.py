"""Work out which real time zone a source event uses.

Files from Outlook, Exchange, Lotus Notes and others often name time zones in
ways that are not IANA names ("Eastern Standard Time", "(UTC-07:00) Mountain
Time (US & Canada)", "/mozilla.org/.../America/Denver") and describe the rules
in a VTIMEZONE. We map them to an IANA zone whenever the rules match exactly,
because Local Calendar handles IANA zones reliably and nothing else.
"""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from enum import StrEnum
from functools import cache
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from dateutil.rrule import rrulestr
from icalendar.cal import Component
from icalendar.timezone.windows_to_olson import WINDOWS_TO_OLSON


class ZoneKind(StrEnum):
    """How a source datetime is anchored."""

    FLOATING = "floating"
    UTC = "utc"
    FIXED = "fixed"
    IANA = "iana"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Zone:
    """The resolved zone of a source datetime."""

    kind: ZoneKind
    tz: tzinfo | None = None

    @property
    def key(self) -> str | None:
        """Return the IANA key for IANA zones."""
        if self.kind is ZoneKind.IANA and isinstance(self.tz, ZoneInfo):
            return self.tz.key
        return None


FLOATING = Zone(ZoneKind.FLOATING)
UTC_ZONE = Zone(ZoneKind.UTC, UTC)

_UTC_NAMES = {
    "utc",
    "etc/utc",
    "gmt",
    "etc/gmt",
    "z",
    "zulu",
    "universal",
    "etc/universal",
}
_PATH_PREFIX = re.compile(r"^/(?:[^/]+/)*?(?=[A-Z][a-z]+/)")
_DISPLAY_NAME = re.compile(r"^\(UTC([+-]\d{1,2}:\d{2})?\)\s*(.+)$")
# Zones we would rather pick when several IANA zones share the same rules.
_PREFERRED = (
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Phoenix",
    "America/Los_Angeles",
    "America/Anchorage",
    "Pacific/Honolulu",
    "America/Halifax",
    "America/St_Johns",
    "America/Toronto",
    "America/Vancouver",
    "America/Mexico_City",
    "America/Sao_Paulo",
    "Europe/London",
    "Europe/Dublin",
    "Europe/Lisbon",
    "Europe/Paris",
    "Europe/Berlin",
    "Europe/Amsterdam",
    "Europe/Madrid",
    "Europe/Rome",
    "Europe/Athens",
    "Europe/Helsinki",
    "Europe/Moscow",
    "Asia/Dubai",
    "Asia/Kolkata",
    "Asia/Shanghai",
    "Asia/Singapore",
    "Asia/Tokyo",
    "Asia/Seoul",
    "Australia/Sydney",
    "Australia/Brisbane",
    "Australia/Adelaide",
    "Australia/Perth",
    "Pacific/Auckland",
)


def zone_of(
    value: datetime,
    tzid: str | None = None,
    x_lic_location: str | None = None,
    vtimezone: Component | None = None,
) -> Zone:
    """Resolve the zone of a datetime parsed by icalendar."""
    tz = value.tzinfo
    if tz is None:
        return FLOATING
    if isinstance(tz, ZoneInfo):
        if tz.key.lower() in _UTC_NAMES:
            return UTC_ZONE
        return Zone(ZoneKind.IANA, tz)
    if tz is UTC or (isinstance(tz, timezone) and tz.utcoffset(None) == timedelta(0)):
        return UTC_ZONE
    if isinstance(tz, timezone):
        return Zone(ZoneKind.FIXED, tz)
    # A custom VTIMEZONE. dateutil evaluates these rules from their DTSTART
    # (often the year 1601) on every lookup, so use our own transition table.
    source: tzinfo = tz
    if (
        vtimezone is not None
        and (table := TransitionTable.from_vtimezone(vtimezone, value)) is not None
    ):
        source = table
    for name in (x_lic_location, tzid):
        if name and (iana := iana_from_name(name)) is not None:
            if iana.key.lower() in _UTC_NAMES:
                return UTC_ZONE
            if _same_rules(source, iana, value):
                return Zone(ZoneKind.IANA, iana)
    if (iana := iana_from_rules(source, value)) is not None:
        if iana.key.lower() in _UTC_NAMES:
            return UTC_ZONE
        return Zone(ZoneKind.IANA, iana)
    if _is_constant_offset(source, value):
        offset = value.replace(tzinfo=None).replace(
            tzinfo=source
        ).utcoffset() or timedelta(0)
        if offset == timedelta(0):
            return UTC_ZONE
        return Zone(ZoneKind.FIXED, timezone(offset))
    return Zone(ZoneKind.UNKNOWN, tz)


class TransitionTable(tzinfo):
    """A fast, read-only view of a VTIMEZONE over a window of years.

    Only `fromutc` (used by astimezone) is exact; it is used to compare a
    custom zone's rules with IANA zones, never to store times.
    """

    def __init__(
        self, transitions: list[tuple[datetime, timedelta]], initial: timedelta
    ) -> None:
        """Initialize with sorted (UTC instant, new offset) pairs."""
        self._instants = [instant for instant, _ in transitions]
        self._offsets = [offset for _, offset in transitions]
        self._initial = initial

    @classmethod
    def from_vtimezone(
        cls, vtimezone: Component, around: datetime
    ) -> TransitionTable | None:
        """Build the table for the years around a date, or None if unreadable."""
        first_year = max(1971, around.year - 3)
        last_year = min(2038, around.year + 8)
        transitions: list[tuple[datetime, timedelta, timedelta]] = []
        try:
            for observance in vtimezone.subcomponents:
                if observance.name not in ("STANDARD", "DAYLIGHT"):
                    continue
                start = observance["DTSTART"].dt
                offset_from = observance["TZOFFSETFROM"].td
                offset_to = observance["TZOFFSETTO"].td
                local_starts: list[datetime] = []
                rules = observance.get("RRULE")
                for rule in (
                    rules
                    if isinstance(rules, list)
                    else ([rules] if rules is not None else [])
                ):
                    text = rule.to_ical().decode()
                    shifted = start.replace(
                        year=max(start.year, first_year - 1), tzinfo=None
                    )
                    until = datetime(last_year + 1, 1, 1)
                    local_starts.extend(
                        moment
                        for moment in rrulestr(
                            text, dtstart=shifted, ignoretz=True, forceset=False
                        ).between(datetime(first_year - 1, 1, 1), until, inc=True)
                    )
                rdates = observance.get("RDATE")
                for prop in (
                    rdates
                    if isinstance(rdates, list)
                    else ([rdates] if rdates is not None else [])
                ):
                    local_starts.extend(
                        item.dt.replace(tzinfo=None)
                        for item in prop.dts
                        if isinstance(item.dt, datetime)
                    )
                if not local_starts:
                    local_starts.append(start.replace(tzinfo=None))
                transitions.extend(
                    ((local - offset_from).replace(tzinfo=UTC), offset_from, offset_to)
                    for local in local_starts
                )
        except KeyError, AttributeError, ValueError, TypeError:
            return None
        if not transitions:
            return None
        transitions.sort(key=lambda item: item[0])
        return cls([(instant, to) for instant, _, to in transitions], transitions[0][1])

    def _offset_at(self, instant: datetime) -> timedelta:
        index = bisect_right(self._instants, instant) - 1
        return self._initial if index < 0 else self._offsets[index]

    def fromutc(self, dt: datetime) -> datetime:
        """Convert a UTC wall time (tzinfo=self) to local wall time."""
        instant = dt.replace(tzinfo=UTC)
        return (instant + self._offset_at(instant)).replace(tzinfo=self)

    def utcoffset(self, dt: datetime | None) -> timedelta | None:
        """Return the offset for a local wall time (first match on overlaps)."""
        if dt is None:
            return None
        local = dt.replace(tzinfo=None)
        for offset in (self._initial, *self._offsets):
            if (
                self.fromutc((local - offset).replace(tzinfo=self)).replace(tzinfo=None)
                == local
            ):
                return offset
        return self._offset_at((local - self._initial).replace(tzinfo=UTC))

    def dst(self, dt: datetime | None) -> timedelta | None:
        """Return None: DST is not tracked separately."""
        return None

    def tzname(self, dt: datetime | None) -> str | None:
        """Return no name."""
        return None


def iana_from_name(name: str) -> ZoneInfo | None:
    """Map a TZID name to an IANA zone, if it clearly names one."""
    cleaned = name.strip().strip('"').strip()
    if not cleaned:
        return None
    candidates = [cleaned, _PATH_PREFIX.sub("", cleaned)]
    if (olson := WINDOWS_TO_OLSON.get(cleaned)) is not None:
        candidates.append(olson)
    if (match := _DISPLAY_NAME.match(cleaned)) is not None:
        # "(UTC-07:00) Mountain Time (US & Canada)" -> Windows "Mountain Standard Time"
        # is not derivable from the text, so these resolve through the rules instead.
        candidates.append(match.group(2))
    for candidate in candidates:
        if candidate in _available():
            try:
                return ZoneInfo(candidate)
            except ZoneInfoNotFoundError:
                continue
    return None


@cache
def _available() -> frozenset[str]:
    return frozenset(available_timezones())


def _offsets(tz: tzinfo, instants: list[datetime]) -> list[timedelta | None]:
    if isinstance(tz, TransitionTable):
        return [tz._offset_at(instant) for instant in instants]  # noqa: SLF001
    return [instant.astimezone(tz).utcoffset() for instant in instants]


def _sample_instants(
    around: datetime, years_before: int, years_after: int, step: timedelta
) -> list[datetime]:
    base = around.astimezone(UTC) if around.tzinfo else around.replace(tzinfo=UTC)
    start = base.replace(month=1, day=1, hour=12, minute=0, second=0, microsecond=0)
    start = start.replace(year=min(2036, max(1971, start.year - years_before)))
    stop = start.replace(year=min(2037, base.year + years_after + 1))
    instants = []
    current = start
    while current <= stop:
        instants.append(current)
        current += step
    return instants


def _fine_instants(tz: tzinfo, around: datetime) -> list[datetime]:
    """Daily samples, plus every 15 minutes on days the offset changes.

    That pins down each DST transition to the quarter hour without sampling
    every hour of every day.
    """
    daily = _sample_instants(around, 2, 6, timedelta(days=1))
    offsets = _offsets(tz, daily)
    instants = list(daily)
    for i in range(1, len(daily)):
        if offsets[i] != offsets[i - 1]:
            step = daily[i - 1]
            while step < daily[i]:
                step += timedelta(minutes=15)
                instants.append(step)
    return instants


def _same_rules(tz: tzinfo, candidate: tzinfo, around: datetime) -> bool:
    instants = _fine_instants(tz, around)
    return _offsets(tz, instants) == _offsets(candidate, instants)


def _is_constant_offset(tz: tzinfo, around: datetime) -> bool:
    offsets = set(_offsets(tz, _sample_instants(around, 1, 2, timedelta(days=7))))
    return len(offsets) == 1


def iana_from_rules(tz: tzinfo, around: datetime) -> ZoneInfo | None:
    """Find an IANA zone whose offsets and transitions match tz exactly.

    The match is checked daily from two years before to six years after the
    event, and every 15 minutes across each DST change, so transitions must
    happen at the same moment with the same offsets.
    """
    fine = _fine_instants(tz, around)
    wanted = _offsets(tz, fine)
    # Same samples and same offsets means the same rules, so reuse the answer.
    cache_key = tuple(zip(fine, wanted, strict=True))
    if cache_key in _RULES_CACHE:
        return _RULES_CACHE[cache_key]
    coarse = _sample_instants(around, 1, 1, timedelta(days=30))
    target = _offsets(tz, coarse)
    matches = []
    for key in _available():
        try:
            candidate = ZoneInfo(key)
        except ZoneInfoNotFoundError, ValueError:
            continue
        if _offsets(candidate, coarse) == target:
            matches.append(candidate)
    result = None
    for zone in sorted(matches, key=_preference):
        if _offsets(zone, fine) == wanted:
            result = zone
            break
    if len(_RULES_CACHE) > 64:
        _RULES_CACHE.clear()
    _RULES_CACHE[cache_key] = result
    return result


_RULES_CACHE: dict[tuple[tuple[datetime, timedelta | None], ...], ZoneInfo | None] = {}


@cache
def _windows_targets() -> frozenset[str]:
    return frozenset(WINDOWS_TO_OLSON.values())


def _preference(zone: ZoneInfo) -> tuple[int, int, str]:
    key = zone.key
    preferred = _PREFERRED.index(key) if key in _PREFERRED else len(_PREFERRED)
    canonical = 0 if key in _windows_targets() else 1
    return (preferred, canonical, key)


def has_dst(zone: ZoneInfo, around: datetime) -> bool:
    """Return True if the zone's offset changes during the years around a date."""
    return not _is_constant_offset(zone, around)
