"""Errors and notices raised while preparing an import."""

from dataclasses import dataclass


class IcsImportError(Exception):
    """An import that cannot go ahead.

    `key` matches a translation key under `exceptions` in translations/en.json,
    so the Home Assistant side can show a translated message.
    """

    key = "import_failed"

    def __init__(self, message: str, **placeholders: str) -> None:
        """Initialize the error."""
        super().__init__(message)
        self.message = message
        self.placeholders = placeholders


class InvalidFileError(IcsImportError):
    """The file is not a readable iCalendar file."""

    key = "invalid_file"


class TruncatedFileError(InvalidFileError):
    """The file ends before the calendar does."""

    key = "truncated_file"


class FileTooLargeError(InvalidFileError):
    """The file is bigger than the configured limit."""

    key = "file_too_large"


class TooManyChangesError(IcsImportError):
    """The file would change more events than we can save one at a time."""

    key = "too_many_changes"


@dataclass(frozen=True, slots=True)
class Notice:
    """Something the user should know about an import (a warning)."""

    code: str
    message: str
    summary: str | None = None

    def __str__(self) -> str:
        """Return the notice as one line of text."""
        if self.summary:
            return f"{self.summary}: {self.message}"
        return self.message
