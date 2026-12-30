"""Badly formed files from the real world still import cleanly."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.ics_importer.ics import Action, plan_import, read_source
from custom_components.ics_importer.ics.errors import (
    FileTooLargeError,
    InvalidFileError,
    TooManyChangesError,
    TruncatedFileError,
)

from .harness import NOW, Harness
from .helpers import fixture, stored_view

DENVER = ZoneInfo("America/Denver")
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
    calendar = Harness(DENVER)
    result = calendar.run(data)
    text = calendar.text
    assert result.count(Action.ADD) == 3
    assert result.ignored == 1
    assert "A second summary" not in text
    summaries = {o[0] for o in stored_view(text, DENVER, *WINDOW)}
    assert any(
        s.startswith("Café meetup") and s.endswith("multi-byte characters")
        for s in summaries
    )
    assert "No UID and no end" in summaries
    warnings = " ".join(result.warnings)
    assert "no start time" in warnings
    assert "Ignored 1 task" in warnings


def test_reimporting_uidless_event_is_idempotent() -> None:
    """An event without a UID gets the same stand-in UID every time."""
    calendar = Harness(DENVER)
    calendar.run(MESSY.encode())
    assert calendar.run(MESSY.encode()).changes == []


def test_windows_1252_file() -> None:
    """A file that is not UTF-8 is read as Windows-1252, with a warning."""
    data = fixture("mychart_request.ics").replace(
        b"New Patient", "Résumé review".encode("cp1252")
    )
    calendar = Harness(DENVER)
    result = calendar.run(data)
    assert "Résumé review" in calendar.text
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
        read_source(data, local_tz=DENVER, now=NOW)


def test_size_limit() -> None:
    """Files over the limit are refused before parsing."""
    with pytest.raises(FileTooLargeError):
        read_source(
            fixture("google_recurring.ics"), local_tz=DENVER, now=NOW, max_bytes=100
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
    calendar = Harness(DENVER)
    calendar.run(broken.encode())
    assert "SUMMARY:Good" in calendar.text
    assert "SUMMARY:Bad" not in calendar.text


def test_text_survives_a_restart() -> None:
    """Line breaks and odd characters read back the same after a restart."""
    data = (
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:text@example.com\n"
        "DTSTAMP:20260101T000000Z\nDTSTART:20260301T150000Z\nSUMMARY:Text\n"
        "DESCRIPTION: One\\r\\nTwo\x0b\\, \\; \\\\ three\\n\\n\n"
        "END:VEVENT\nEND:VCALENDAR\n"
    )
    # The harness checks that nothing looks edited after a reload.
    Harness(DENVER).run(data.encode())


def _bulk(count: int) -> bytes:
    events = "".join(
        f"BEGIN:VEVENT\nUID:bulk-{i}@example.com\nDTSTAMP:20260101T000000Z\n"
        f"DTSTART:2026{(i % 12) + 1:02d}{(i % 28) + 1:02d}T{i % 24:02d}0000Z\n"
        f"DURATION:PT30M\nSUMMARY:Bulk {i}\nEND:VEVENT\n"
        for i in range(count)
    )
    return f"BEGIN:VCALENDAR\nVERSION:2.0\n{events}END:VCALENDAR\n".encode()


def test_too_many_changes_are_refused() -> None:
    """Every event is saved separately, so there is a limit per import."""
    source = read_source(_bulk(1001), local_tz=DENVER, now=NOW)
    with pytest.raises(TooManyChangesError):
        plan_import(source, [], {})
    source = read_source(_bulk(1000), local_tz=DENVER, now=NOW)
    assert plan_import(source, [], {}).count(Action.ADD) == 1000
