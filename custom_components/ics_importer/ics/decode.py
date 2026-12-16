"""Turn the raw bytes of an uploaded file into iCalendar text."""

import codecs
import re

from .errors import FileTooLargeError, InvalidFileError, Notice, TruncatedFileError

_BEGIN = re.compile(r"^BEGIN:VCALENDAR[ \t]*$", re.IGNORECASE | re.MULTILINE)
_END = re.compile(r"^END:VCALENDAR[ \t]*$", re.IGNORECASE | re.MULTILINE)
# Control characters are not allowed in iCalendar values (RFC 5545 3.3.11),
# except tab. Some exporters leave stray NULs or form feeds behind.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def decode_ics(data: bytes, max_bytes: int | None = None) -> tuple[str, list[Notice]]:
    """Decode an uploaded .ics file to text with LF line endings.

    Raises InvalidFileError when the content is not an iCalendar file, and
    TruncatedFileError when a calendar is opened but never closed, so a cut-off
    download is never mistaken for an empty calendar.
    """
    notices: list[Notice] = []
    if max_bytes is not None and len(data) > max_bytes:
        raise FileTooLargeError(
            f"The file is {len(data) // 1024} KB, over the {max_bytes // 1024} KB limit",
            size_kb=str(len(data) // 1024),
            limit_kb=str(max_bytes // 1024),
        )
    if not data.strip():
        raise InvalidFileError("The file is empty")

    text = _decode_bytes(data, notices)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if _CONTROL.search(text):
        text = _CONTROL.sub("", text)
        notices.append(
            Notice("control_characters", "Removed invalid control characters")
        )

    begins = len(_BEGIN.findall(text))
    ends = len(_END.findall(text))
    if begins == 0:
        raise InvalidFileError("This is not an iCalendar (.ics) file")
    if ends < begins:
        raise TruncatedFileError("The file is incomplete: the calendar is never closed")
    return text, notices


def _decode_bytes(data: bytes, notices: list[Notice]) -> str:
    for bom, encoding in (
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ):
        if data.startswith(bom):
            try:
                return data[len(bom) :].decode(encoding)
            except UnicodeDecodeError as err:
                raise InvalidFileError("The file's text encoding is damaged") from err
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # Older Outlook and Lotus Notes exports use the Windows code page.
    try:
        text = data.decode("cp1252")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    notices.append(
        Notice(
            "not_utf8",
            "The file is not UTF-8; it was read as Windows-1252, so check accented characters",
        )
    )
    return text
