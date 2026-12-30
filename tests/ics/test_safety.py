"""Splitting files, and random files checked against the oracle."""

from datetime import date, datetime, timedelta
import os
from zoneinfo import ZoneInfo

from hypothesis import HealthCheck, given, settings, strategies as st
import pytest

from custom_components.ics_importer.ics.splice import split_calendar, split_property

from .harness import Harness
from .helpers import fixture, oracle_view, stored_view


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


def test_split_keeps_events_apart() -> None:
    """A file is split into its components, with their text unchanged."""
    text = fixture("google_recurring.ics").decode()
    blocks = split_calendar(text).blocks
    assert [block.kind for block in blocks].count("VEVENT") == text.count(
        "BEGIN:VEVENT"
    )
    assert all(block.text in text for block in blocks)


# Property-based check: random events in random zones, written to a real Local
# Calendar entity. Every occurrence must match the oracle.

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


DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _exceptions(draw: st.DrawFn, lines: list[str], index: int) -> str:
    """Remove one occurrence of a daily event and move another."""
    name, value = next(line for line in lines if line.startswith("DTSTART")).split(":")
    params = name.removeprefix("DTSTART")
    first = date.fromisoformat(value[:8])
    removed = first + timedelta(days=draw(st.integers(0, 5)))
    moved = removed + timedelta(days=1)
    if draw(st.booleans()):
        lines.append(f"EXDATE{params}:{removed:%Y%m%d}{value[8:]}")
    if not draw(st.booleans()):
        return ""
    count = next(int(x.rpartition("=")[2]) for x in lines if "COUNT=" in x)
    if (moved - first).days >= count:
        return ""
    target = moved + timedelta(days=draw(st.integers(-3, 40)))
    end = next(line for line in lines if line.startswith(("DTEND", "DURATION")))
    if end.startswith("DTEND"):
        end = f"DTEND{params}:{target + timedelta(days=1):%Y%m%d}"
    return (
        f"BEGIN:VEVENT\nUID:fuzz-{index}@example.com\nDTSTAMP:20260101T000000Z\n"
        f"RECURRENCE-ID{params}:{moved:%Y%m%d}{value[8:]}\n"
        f"DTSTART{params}:{target:%Y%m%d}{value[8:]}\n{end}\n"
        f"SUMMARY:Moved {index}\nEND:VEVENT\n"
    )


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
        override = ""
        if draw(st.booleans()):
            freq = draw(st.sampled_from(["DAILY", "WEEKLY", "MONTHLY", "YEARLY"]))
            rule = f"RRULE:FREQ={freq};COUNT={draw(st.integers(1, 15))}"
            if freq == "WEEKLY" and draw(st.booleans()):
                days = draw(st.sets(st.sampled_from(DAYS), min_size=1, max_size=3))
                # The first occurrence has to match the rule.
                days.add(DAYS[start_day.weekday()])
                rule += f";BYDAY={','.join(sorted(days))}"
                rule += f";INTERVAL={draw(st.integers(1, 3))}"
            lines.append(rule)
            if freq == "DAILY":
                override = _exceptions(draw, lines, index)
        events.append("BEGIN:VEVENT\n" + "\n".join(lines) + "\nEND:VEVENT\n" + override)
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
def test_fuzz_imports_are_exact(data: bytes, local: str) -> None:
    """Whatever we write loads in Local Calendar and matches the oracle."""
    local_tz = ZoneInfo(local)
    harness = Harness(local_tz)
    result = harness.run(data)
    assert not result.errors
    start = datetime(2025, 12, 1, tzinfo=local_tz)
    end = datetime(2028, 6, 1, tzinfo=local_tz)
    skipped = sum("hour that repeats" in warning for warning in result.warnings)
    stored = stored_view(harness.text, local_tz, start, end)
    expected = oracle_view(data, local_tz, start, end)
    assert set(stored) <= set(expected)
    assert (len(stored) == len(expected)) is (skipped == 0)
