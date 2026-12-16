"""Safety checks run on the merged calendar before anything is written."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta, tzinfo
import logging

from dateutil.rrule import rrulestr
from ical.calendar import Calendar as IcalCalendar
from ical.calendar_stream import IcsCalendarStream

from .errors import VerificationError
from .splice import Block, CalendarText, split_calendar

_LOGGER = logging.getLogger(__name__)

# Home Assistant calendars refuse repeat rules more frequent than daily.
VALID_FREQS = {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}
MAX_OCCURRENCES = 20000
WINDOW_FUTURE = timedelta(days=731)

type Occurrence = tuple[str, str | None, str, str, str]


def load_calendar(text: str) -> IcalCalendar:
    """Parse calendar text exactly the way Local Calendar loads its file."""
    return IcsCalendarStream.calendar_from_ics(text)


def verify_merge(
    *,
    original: CalendarText,
    new_text: str,
    dropped: list[Block],
    added_blocks: list[str],
    expected: IcalCalendar,
    touched_uids: set[str],
    local_tz: tzinfo,
    now: datetime,
    timezone_blocks: int = 0,
) -> None:
    """Refuse the import unless every safety check passes.

    1. The new file loads in Local Calendar's parser.
    2. Every component we did not deliberately replace is byte-identical.
    3. The number of events is exactly what we planned.
    4. Every occurrence of the imported events is where we expect it.
    5. The file still loads after Local Calendar saves it again on its next edit.
    """
    try:
        merged = load_calendar(new_text)
    except Exception as err:
        raise VerificationError(f"The merged calendar would not load: {err}") from err

    _check_preserved(original, new_text, dropped, len(added_blocks) + timezone_blocks)

    original_events = sum(1 for block in original.blocks if block.kind == "VEVENT")
    dropped_events = sum(1 for block in dropped if block.kind == "VEVENT")
    if len(merged.events) != original_events - dropped_events + len(added_blocks):
        raise VerificationError(
            "The merged calendar does not have the expected number of events"
        )

    start, end = _window(expected, local_tz, now)
    wanted = _occurrences(expected, touched_uids, local_tz, start, end)
    if _occurrences(merged, touched_uids, local_tz, start, end) != wanted:
        raise VerificationError(
            "Imported event times changed when merged into the calendar"
        )
    _check_whole_timeline(merged, local_tz, start, end)

    try:
        resaved = load_calendar(IcsCalendarStream.calendar_to_ics(merged))
    except Exception as err:
        raise VerificationError(
            f"The calendar would stop loading after its next edit: {err}"
        ) from err
    if _occurrences(resaved, touched_uids, local_tz, start, end) != wanted:
        raise VerificationError(
            "Imported event times would change after the calendar's next edit"
        )


def _check_preserved(
    original: CalendarText, new_text: str, dropped: list[Block], added: int
) -> None:
    try:
        result = split_calendar(new_text)
    except ValueError as err:
        raise VerificationError("The merged calendar could not be split again") from err
    dropped_ids = {id(block) for block in dropped}
    kept = [
        seg
        for seg in original.segments
        if not (isinstance(seg, Block) and id(seg) in dropped_ids)
    ]
    kept_text = [seg.text if isinstance(seg, Block) else seg for seg in kept]
    new_segments = [
        seg.text if isinstance(seg, Block) else seg for seg in result.segments
    ]
    if (
        result.head != original.head
        or result.tail != original.tail
        or new_segments[: len(kept_text)] != kept_text
        or len(new_segments) != len(kept_text) + added
    ):
        raise VerificationError("Existing calendar content would have changed")


def _window(
    expected: IcalCalendar, local_tz: tzinfo, now: datetime
) -> tuple[datetime, datetime]:
    starts = [
        _aware(event.dtstart, local_tz)
        for event in expected.events
        if event.dtstart is not None
    ]
    first = min(starts, default=now) - timedelta(days=1)
    last = max([*starts, now]) + WINDOW_FUTURE
    return first, last


def _aware(value: date | datetime, local_tz: tzinfo) -> datetime:
    if not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day, tzinfo=local_tz)
    if value.tzinfo is None:
        return value.replace(tzinfo=local_tz)
    return value


def _stamp(value: date | datetime, local_tz: tzinfo) -> str:
    if not isinstance(value, datetime):
        return value.isoformat()
    return _aware(value, local_tz).astimezone(UTC).isoformat()


def _occurrences(
    calendar: IcalCalendar,
    uids: set[str],
    local_tz: tzinfo,
    start: datetime,
    end: datetime,
) -> list[Occurrence]:
    result: list[Occurrence] = []
    try:
        timeline = calendar.timeline_tz(local_tz)
        for event in timeline.overlapping(start, end):
            if event.uid not in uids:
                continue
            _check_home_assistant_view(event)
            result.append(
                (
                    event.uid or "",
                    event.recurrence_id,
                    _stamp(event.start, local_tz),
                    _stamp(event.end, local_tz),
                    event.summary or "",
                )
            )
            if len(result) > MAX_OCCURRENCES:
                break
    except VerificationError:
        raise
    except Exception as err:
        raise VerificationError(
            f"The calendar's events could not be listed: {err}"
        ) from err
    return sorted(result, key=lambda o: (o[2], o[0], o[1] or ""))


def _check_home_assistant_view(event: object) -> None:
    """Mirror the checks Home Assistant runs when it shows an event."""
    rrule = getattr(event, "rrule", None)
    if rrule is None:
        return
    text = rrule.as_rrule_str()
    freq = (
        text.split("FREQ=", 1)[-1].split(";", 1)[0].upper() if "FREQ=" in text else ""
    )
    if freq not in VALID_FREQS:
        raise VerificationError(
            f"Home Assistant cannot show events that repeat {freq.lower() or 'like this'}"
        )
    try:
        rrulestr(text)
    except (ValueError, TypeError) as err:
        raise VerificationError(
            f"Home Assistant cannot read the repeat rule {text}"
        ) from err


def _check_whole_timeline(
    calendar: IcalCalendar, local_tz: tzinfo, start: datetime, end: datetime
) -> None:
    """Check every event in the window can be listed, as the Calendar page does."""
    try:
        for count, _ in enumerate(_iterate(calendar, local_tz, start, end)):
            if count > MAX_OCCURRENCES * 5:
                break
    except Exception as err:
        raise VerificationError(
            f"The calendar's events could not be listed: {err}"
        ) from err


def _iterate(
    calendar: IcalCalendar, local_tz: tzinfo, start: datetime, end: datetime
) -> Iterable[object]:
    return calendar.timeline_tz(local_tz).overlapping(start, end)
