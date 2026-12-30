"""Split an uploaded file into its components.

Used when the file can't be parsed in one go, so that each event can be tried
on its own and one broken event doesn't sink the rest.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field


class SpliceError(ValueError):
    """The calendar text does not have the expected structure."""


@dataclass(slots=True)
class Block:
    """One top-level component (VEVENT, VTIMEZONE, ...) exactly as written."""

    kind: str
    text: str
    uid: str | None = None


@dataclass(slots=True)
class CalendarText:
    """A single VCALENDAR split into its components and loose properties."""

    segments: list[Block | str] = field(default_factory=list)

    @property
    def blocks(self) -> list[Block]:
        """Return the top-level components."""
        return [seg for seg in self.segments if isinstance(seg, Block)]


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
    segments: list[Block | str] = []
    state = "head"
    block_lines: list[str] = []
    block_depth = 0
    block: Block | None = None

    for logical, physical in _logical_lines(text):
        name, _, value = split_property(logical)
        raw = "".join(physical)
        if state == "head":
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
            elif block_depth == 1 and name == "UID":
                block.uid = value.strip()
            continue
        if name == "BEGIN":
            block = Block(kind=value.strip().upper(), text="")
            block_lines = [raw]
            block_depth = 1
        elif name == "END":
            if value.strip().upper() != "VCALENDAR":
                raise SpliceError(f"Unexpected END:{value.strip()}")
            state = "tail"
        else:
            segments.append(raw)

    if block is not None or state != "tail":
        raise SpliceError("The calendar file is incomplete")
    return CalendarText(segments=segments)
