"""Split a calendar file into its components without re-serializing it.

The importer only ever adds or swaps whole top-level components. Everything
else in the Local Calendar file is copied through byte for byte, so events the
user already has are never rewritten by us.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

EMPTY_CALENDAR = (
    "BEGIN:VCALENDAR\n"
    "PRODID:-//homeassistant.io//local_calendar 1.0//EN\n"
    "VERSION:2.0\n"
    "END:VCALENDAR\n"
)


class SpliceError(ValueError):
    """The calendar text does not have the expected structure."""


@dataclass(slots=True)
class Block:
    """One top-level component (VEVENT, VTIMEZONE, ...) exactly as written."""

    kind: str
    text: str
    uid: str | None = None
    recurrence_id: str | None = None
    tzid: str | None = None


@dataclass(slots=True)
class CalendarText:
    """A single VCALENDAR split into head, segments and tail."""

    head: str
    segments: list[Block | str] = field(default_factory=list)
    tail: str = ""
    newline: str = "\n"

    @property
    def blocks(self) -> list[Block]:
        """Return the top-level components."""
        return [seg for seg in self.segments if isinstance(seg, Block)]

    def render(
        self,
        drop: Callable[[Block], bool] | None = None,
        add: list[str] | None = None,
    ) -> str:
        """Return the calendar text with some blocks dropped and others added.

        Added block text may use LF line endings; it is converted to the file's
        own line ending. Kept segments are copied unchanged.
        """
        out = [self.head]
        for seg in self.segments:
            if isinstance(seg, Block) and drop is not None and drop(seg):
                continue
            out.append(seg.text if isinstance(seg, Block) else seg)
        for text in add or ():
            if self.newline != "\n":
                text = text.replace("\r\n", "\n").replace("\n", self.newline)
            out.append(text)
        out.append(self.tail)
        return "".join(out)


def split_property(line: str) -> tuple[str, str, str]:
    """Split an unfolded content line into (NAME, params, value).

    Colons and semicolons inside double-quoted parameter values are skipped,
    e.g. TZID="(UTC-07:00) Mountain Time".
    """
    in_quotes = False
    name_end = None
    for i, char in enumerate(line):
        if char == '"':
            in_quotes = not in_quotes
        elif not in_quotes and char in ";:" and name_end is None:
            name_end = i
            if char == ":":
                return line[:i].upper(), "", line[i + 1 :]
        elif not in_quotes and char == ":" and name_end is not None:
            return line[:name_end].upper(), line[name_end + 1 : i], line[i + 1 :]
    return line.upper(), "", ""


def _logical_lines(text: str) -> Iterator[tuple[str, list[str]]]:
    """Yield (unfolded line, physical lines with their endings)."""
    current: list[str] = []
    for physical in text.splitlines(keepends=True):
        if physical[:1] in (" ", "\t") and current:
            current.append(physical)
            continue
        if current:
            yield _unfold(current), current
        current = [physical]
    if current:
        yield _unfold(current), current


def _unfold(physical: list[str]) -> str:
    first = physical[0].rstrip("\r\n")
    rest = "".join(p.rstrip("\r\n")[1:] for p in physical[1:])
    return first + rest


def split_calendar(text: str) -> CalendarText:
    """Split the text of a calendar file that holds exactly one VCALENDAR."""
    if not text.strip():
        text = EMPTY_CALENDAR

    head: list[str] = []
    segments: list[Block | str] = []
    tail: list[str] = []
    newline = "\r\n" if "\r\n" in text else "\n"

    state = "head"
    block_lines: list[str] = []
    block_depth = 0
    block: Block | None = None

    for logical, physical in _logical_lines(text):
        name, _, value = split_property(logical)
        raw = "".join(physical)
        if state == "head":
            head.append(raw)
            if name == "BEGIN" and value.strip().upper() == "VCALENDAR":
                state = "body"
            elif logical.strip():
                raise SpliceError(
                    "The calendar file does not start with BEGIN:VCALENDAR"
                )
            continue
        if state == "tail":
            if name == "BEGIN" and value.strip().upper() == "VCALENDAR":
                raise SpliceError("The calendar file holds more than one calendar")
            tail.append(raw)
            continue
        if block is not None:
            block_lines.append(raw)
            if name == "BEGIN":
                block_depth += 1
            elif name == "END":
                block_depth -= 1
                if block_depth == 0:
                    if value.strip().upper() != block.kind:
                        raise SpliceError(
                            f"END:{value.strip()} does not close BEGIN:{block.kind}"
                        )
                    block.text = "".join(block_lines)
                    segments.append(block)
                    block = None
            elif block_depth == 1:
                if name == "UID":
                    block.uid = value.strip()
                elif name == "RECURRENCE-ID":
                    block.recurrence_id = value.strip()
                elif name == "TZID":
                    block.tzid = value.strip()
            continue
        if name == "BEGIN":
            block = Block(kind=value.strip().upper(), text="")
            block_lines = [raw]
            block_depth = 1
        elif name == "END":
            if value.strip().upper() != "VCALENDAR":
                raise SpliceError(f"Unexpected END:{value.strip()}")
            tail.append(raw)
            state = "tail"
        else:
            segments.append(raw)

    if block is not None or state != "tail":
        raise SpliceError("The calendar file is incomplete")
    tail_text = "".join(tail)
    if not tail_text.endswith(("\n", "\r")):
        tail_text += newline
    return CalendarText(
        head="".join(head), segments=segments, tail=tail_text, newline=newline
    )
