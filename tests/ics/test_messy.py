"""Badly formed files from the real world still import cleanly."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.ics_importer.ics import Action, prepare_import
from custom_components.ics_importer.ics.errors import (
    FileTooLargeError,
    InvalidFileError,
    TruncatedFileError,
)

from .helpers import fixture, stored_view

DENVER = ZoneInfo("America/Denver")
NOW = datetime(2026, 6, 1, tzinfo=UTC)
WINDOW = (datetime(2026, 1, 1, tzinfo=DENVER), datetime(2027, 1, 1, tzinfo=DENVER))

MESSY = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:2.0\r\n"
    "PRODID:-//Messy//Exporter//EN\r\n"
    "BEGIN:VEVENT\r\n"
    "uid:messy-1@example.com\r\n"
    "dtstamp:20260101T000000Z\r\n"
    "DTSTART;tzid=America/Denver:20260715T180000\r\n"
    "DTEND;tzid=America/Denver:20260715T190000\r\n"
    "SUMMARY:Café meetup with a very long title that keeps going so that it has to be\r\n"
    "  folded across lines — with multi-byte characters\r\n"
    "SUMMARY:A second summary that should be ignored\r\n"
    "status:Confirmed\r\n"
    "PRIORITY:12\r\n"
    "GEO:not;valid\r\n"
    "CATEGORIES:Work\\, Urgent,Personal\r\n"
    "RELATED-TO;RELTYPE=SIBLING:other@example.com\r\n"
    "ATTACH;ENCODING=BASE64;VALUE=BINARY;FMTTYPE=text/plain:SGVsbG8=\r\n"
    "X-CUSTOM-FIELD:kept\r\n"
    "BEGIN:VALARM\r\n"
    "ACTION:DISPLAY\r\n"
    "TRIGGER:-PT30M\r\n"
    "END:VALARM\r\n"
    "BEGIN:VALARM\r\n"
    "ACTION:DISPLAY\r\n"
    "DESCRIPTION:At the end\r\n"
    "TRIGGER;RELATED=END:-PT5M\r\n"
    "END:VALARM\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VEVENT\r\n"
    "UID:backwards@example.com\r\n"
    "DTSTAMP:20260101T000000Z\r\n"
    "DTSTART:20260801T180000Z\r\n"
    "DTEND:20260801T170000Z\r\n"
    "SUMMARY:Ends before it starts\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VEVENT\r\n"
    "DTSTAMP:20260101T000000Z\r\n"
    "DTSTART:20260802T180000Z\r\n"
    "SUMMARY:No UID and no end\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VEVENT\r\n"
    "UID:no-start@example.com\r\n"
    "DTSTAMP:20260101T000000Z\r\n"
    "SUMMARY:No start time\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VTODO\r\n"
    "UID:task@example.com\r\n"
    "DTSTAMP:20260101T000000Z\r\n"
    "SUMMARY:A task\r\n"
    "END:VTODO\r\n"
    "END:VCALENDAR\r\n"
)


def test_messy_file_imports() -> None:
    """BOM, CRLF, lowercase names, duplicates and bad values are all handled."""
    data = b"\xef\xbb\xbf" + MESSY.encode()
    result = prepare_import(data, "", local_tz=DENVER, now=NOW)
    assert result.new_text is not None
    text = result.new_text
    assert result.count(Action.ADD) == 3
    assert result.ignored == 1
    assert "STATUS:CONFIRMED" in text
    assert "PRIORITY:9" in text
    assert "GEO" not in text
    assert "RELATED-TO" not in text
    assert "ATTACH" not in text
    assert "X-CUSTOM-FIELD:kept" in text
    assert "A second summary" not in text
    assert "DESCRIPTION:Caf" in text  # the first alarm got a description
    summaries = {o[0] for o in stored_view(text, DENVER, *WINDOW)}
    assert any(
        s.startswith("Café meetup") and s.endswith("multi-byte characters")
        for s in summaries
    )
    assert "No UID and no end" in summaries
    warnings = " ".join(result.warnings)
    assert "no start time" in warnings
    assert "Ignored 1 task" in warnings


def test_alarm_related_to_end_becomes_start_relative() -> None:
    """A reminder 5 minutes before the end of a 1-hour event fires 55 minutes in."""
    result = prepare_import(MESSY.encode(), "", local_tz=DENVER, now=NOW)
    assert result.new_text is not None
    assert "TRIGGER:PT55M" in result.new_text


def test_reimporting_uidless_event_is_idempotent() -> None:
    """An event without a UID gets the same stand-in UID every time."""
    first = prepare_import(MESSY.encode(), "", local_tz=DENVER, now=NOW)
    assert first.new_text is not None
    second = prepare_import(MESSY.encode(), first.new_text, local_tz=DENVER, now=NOW)
    assert second.new_text is None


def test_windows_1252_file() -> None:
    """A file that is not UTF-8 is read as Windows-1252, with a warning."""
    data = fixture("mychart_request.ics").replace(
        b"New Patient", "Résumé review".encode("cp1252")
    )
    result = prepare_import(data, "", local_tz=DENVER, now=NOW)
    assert result.new_text is not None
    assert "Résumé review" in result.new_text
    assert any("Windows-1252" in warning for warning in result.warnings)


@pytest.mark.parametrize(
    ("data", "error"),
    [
        pytest.param(b"", InvalidFileError, id="empty"),
        pytest.param(b"hello, this is not a calendar", InvalidFileError, id="not-ics"),
        pytest.param(fixture("truncated.ics"), TruncatedFileError, id="truncated"),
    ],
)
def test_bad_files_are_refused(data: bytes, error: type[Exception]) -> None:
    """Unusable files raise a clear error instead of importing nothing."""
    with pytest.raises(error):
        prepare_import(data, "", local_tz=DENVER, now=NOW)


def test_size_limit() -> None:
    """Files over the limit are refused before parsing."""
    with pytest.raises(FileTooLargeError):
        prepare_import(
            fixture("google_recurring.ics"), "", local_tz=DENVER, now=NOW, max_bytes=100
        )


def test_one_broken_event_does_not_sink_the_file() -> None:
    """An event icalendar cannot parse is skipped and the rest import."""
    broken = (
        "BEGIN:VCALENDAR\nVERSION:2.0\n"
        "BEGIN:VEVENT\nUID:good@example.com\nDTSTAMP:20260101T000000Z\n"
        "DTSTART:20260301T150000Z\nDTEND:20260301T160000Z\nSUMMARY:Good\nEND:VEVENT\n"
        "BEGIN:VEVENT\nUID:bad@example.com\nDTSTAMP:20260101T000000Z\n"
        "DTSTART:2026-03-01 not a date\nSUMMARY:Bad\nEND:VEVENT\n"
        "END:VCALENDAR\n"
    )
    result = prepare_import(broken.encode(), "", local_tz=DENVER, now=NOW)
    assert result.new_text is not None
    assert "SUMMARY:Good" in result.new_text
    assert "SUMMARY:Bad" not in result.new_text


def test_large_file_performance() -> None:
    """5,000 events import in a reasonable time."""
    events = "".join(
        f"BEGIN:VEVENT\nUID:bulk-{i}@example.com\nDTSTAMP:20260101T000000Z\n"
        f"DTSTART:2026{(i % 12) + 1:02d}{(i % 28) + 1:02d}T{i % 24:02d}0000Z\n"
        f"DURATION:PT30M\nSUMMARY:Bulk {i}\nEND:VEVENT\n"
        for i in range(5000)
    )
    data = f"BEGIN:VCALENDAR\nVERSION:2.0\n{events}END:VCALENDAR\n".encode()
    started = datetime.now()
    result = prepare_import(data, "", local_tz=DENVER, now=NOW)
    assert result.count(Action.ADD) == 5000
    assert (datetime.now() - started).total_seconds() < 60
