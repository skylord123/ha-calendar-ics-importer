"""The safety checks refuse anything that would damage the calendar."""

from datetime import UTC, date, datetime, timedelta
import os
from zoneinfo import ZoneInfo

from hypothesis import HealthCheck, given, settings, strategies as st
from ical.calendar_stream import IcsCalendarStream
import pytest

from custom_components.ics_importer.ics import normalize, prepare_import
from custom_components.ics_importer.ics.errors import VerificationError
from custom_components.ics_importer.ics.splice import split_calendar, split_property

from .helpers import fixture, oracle_view, stored_view

DENVER = ZoneInfo("America/Denver")
NOW = datetime(2026, 6, 1, tzinfo=UTC)


def test_gate_catches_the_utc_zero_bug(monkeypatch: pytest.MonkeyPatch) -> None:
    """If we wrote a winter London series with its zone, the times would shift.

    Force the unsafe representation and check the import is refused rather
    than written with summer occurrences an hour off.
    """
    original = normalize._GroupNormalizer._choose

    def unsafe(self, start, source, recurring, freq):  # type: ignore[no-untyped-def]
        if source.key == "Europe/London":
            return normalize.Rep(normalize.Shape.ZONED, source.tz, source), None
        return original(self, start, source, recurring, freq)

    monkeypatch.setattr(normalize._GroupNormalizer, "_choose", unsafe)
    with pytest.raises(VerificationError):
        prepare_import(fixture("london_weekly.ics"), "", local_tz=DENVER, now=NOW)


def test_gate_catches_unloadable_rdate(monkeypatch: pytest.MonkeyPatch) -> None:
    """An RDATE written with a TZID would stop the calendar loading: refused."""
    monkeypatch.setattr(normalize, "UTC", ZoneInfo("America/New_York"))
    with pytest.raises(VerificationError):
        prepare_import(fixture("rdate.ics"), "", local_tz=DENVER, now=NOW)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("UID:abc", ("UID", "", "abc"), id="plain"),
        pytest.param(
            'DTSTART;TZID="(UTC-07:00) Mountain Time":20260101T090000',
            ("DTSTART", 'TZID="(UTC-07:00) Mountain Time"', "20260101T090000"),
            id="quoted-colon",
        ),
        pytest.param(
            "x-thing;a=1;b=2:v:w", ("X-THING", "a=1;b=2", "v:w"), id="colon-in-value"
        ),
    ],
)
def test_split_property(line: str, expected: tuple[str, str, str]) -> None:
    """Content lines split on the first unquoted colon."""
    assert split_property(line) == expected


def test_split_round_trips_exactly() -> None:
    """Rendering a split calendar unchanged gives back the same bytes."""
    text = fixture("google_recurring.ics").decode()
    assert split_calendar(text).render() == text


# Property-based check: random events in random zones. Either the import is
# refused, or it loads and every occurrence matches the oracle.

ZONES = [
    "America/Denver",
    "America/New_York",
    "Europe/London",
    "Europe/Berlin",
    "Asia/Kolkata",
    "Australia/Sydney",
    "UTC",
    None,
]


@st.composite
def ics_files(draw: st.DrawFn) -> bytes:
    """Draw a small calendar file with random events."""
    events = []
    for index in range(draw(st.integers(1, 4))):
        zone = draw(st.sampled_from(ZONES))
        all_day = draw(st.booleans())
        start_day = date(2026, 1, 1) + timedelta(days=draw(st.integers(0, 360)))
        lines = [
            f"UID:fuzz-{index}@example.com",
            "DTSTAMP:20260101T000000Z",
            f"SUMMARY:Fuzz {index}",
        ]
        if all_day:
            lines.append(f"DTSTART;VALUE=DATE:{start_day:%Y%m%d}")
            lines.append(
                f"DTEND;VALUE=DATE:{start_day + timedelta(days=draw(st.integers(1, 3))):%Y%m%d}"
            )
        else:
            moment = datetime.combine(start_day, datetime.min.time()) + timedelta(
                minutes=15 * draw(st.integers(0, 95))
            )
            stamp = f"{moment:%Y%m%dT%H%M%S}"
            if zone == "UTC":
                lines.append(f"DTSTART:{stamp}Z")
            elif zone is None:
                lines.append(f"DTSTART:{stamp}")
            else:
                lines.append(f"DTSTART;TZID={zone}:{stamp}")
            lines.append(f"DURATION:PT{draw(st.integers(0, 180))}M")
        if draw(st.booleans()):
            freq = draw(st.sampled_from(["DAILY", "WEEKLY", "MONTHLY", "YEARLY"]))
            lines.append(f"RRULE:FREQ={freq};COUNT={draw(st.integers(1, 15))}")
        events.append("BEGIN:VEVENT\n" + "\n".join(lines) + "\nEND:VEVENT\n")
    return (
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//fuzz//EN\n"
        + "".join(events)
        + "END:VCALENDAR\n"
    ).encode()


@settings(
    max_examples=int(os.environ.get("ICS_FUZZ_EXAMPLES", "60")),
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    data=ics_files(),
    local=st.sampled_from(["America/Denver", "Europe/London", "Australia/Sydney"]),
)
def test_fuzz_imports_are_exact_or_refused(data: bytes, local: str) -> None:
    """Whatever we write loads in Local Calendar and matches the oracle."""
    local_tz = ZoneInfo(local)
    try:
        result = prepare_import(data, "", local_tz=local_tz, now=NOW)
    except VerificationError:
        return
    assert result.new_text is not None
    IcsCalendarStream.calendar_from_ics(result.new_text)
    start = datetime(2025, 12, 1, tzinfo=local_tz)
    end = datetime(2028, 6, 1, tzinfo=local_tz)
    assert stored_view(result.new_text, local_tz, start, end) == oracle_view(
        data, local_tz, start, end
    )
