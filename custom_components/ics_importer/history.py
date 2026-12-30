"""What we imported, kept in our own storage, for undo and "update if newer"."""

from dataclasses import asdict, dataclass
from datetime import tzinfo
from typing import Any, override

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    HISTORY_PER_CALENDAR,
    HISTORY_STORAGE_KEY,
    HISTORY_STORAGE_VERSION,
    LOCAL_CALENDAR,
)
from .ics.model import Change, Record


@dataclass(slots=True)
class ImportEntry:
    """One import that can be undone."""

    import_id: str
    entity_id: str
    time: str
    user_id: str | None
    changes: list[dict[str, Any]]
    # False while events are being written, so an interrupted import or undo
    # can still be put right with undo.
    finished: bool = False

    def load_changes(self, local_tz: tzinfo) -> list[Change]:
        """Return what the import changed."""
        return [Change.from_dict(change, local_tz) for change in self.changes]


class _HistoryStore(Store[dict[str, dict[str, Any]]]):
    @override
    async def _async_migrate_func(
        self,
        old_major_version: int,
        old_minor_version: int,
        old_data: dict[str, Any],
    ) -> dict[str, dict[str, Any]]:
        """Start over: version 1 pointed at file backups, which we no longer use."""
        return {}


class ImportHistory:
    """The events we imported and the recent imports, for each calendar.

    Calendars are identified by the ID of their config entry.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the history."""
        self.hass = hass
        self._store = _HistoryStore(
            hass, HISTORY_STORAGE_VERSION, HISTORY_STORAGE_KEY, private=True
        )
        self._data: dict[str, dict[str, Any]] | None = None

    async def _async_calendar(self, calendar_id: str) -> dict[str, Any]:
        if self._data is None:
            self._data = await self._store.async_load() or {}
        calendar: dict[str, Any] = self._data.setdefault(
            calendar_id, {"events": {}, "imports": []}
        )
        return calendar

    async def _async_save(self) -> None:
        assert self._data is not None
        # Forget calendars that were removed from Home Assistant.
        known = {
            entry.entry_id
            for entry in self.hass.config_entries.async_entries(LOCAL_CALENDAR)
        }
        for calendar_id in set(self._data) - known:
            del self._data[calendar_id]
        await self._store.async_save(self._data)

    async def async_records(
        self, calendar_id: str, local_tz: tzinfo
    ) -> dict[str, Record]:
        """Return what we know about the events we imported, by UID."""
        calendar = await self._async_calendar(calendar_id)
        return {
            uid: Record.from_dict(data, local_tz)
            for uid, data in calendar["events"].items()
        }

    async def async_last(self, calendar_id: str) -> ImportEntry | None:
        """Return the most recent import into a calendar."""
        imports = (await self._async_calendar(calendar_id))["imports"]
        return ImportEntry(**imports[-1]) if imports else None

    async def async_save_entry(self, calendar_id: str, entry: ImportEntry) -> None:
        """Add an import, or update it if it is already there."""
        calendar = await self._async_calendar(calendar_id)
        imports = [
            item for item in calendar["imports"] if item["import_id"] != entry.import_id
        ]
        imports.append(asdict(entry))
        calendar["imports"] = imports[-HISTORY_PER_CALENDAR:]
        await self._async_save()

    async def async_finish(
        self, calendar_id: str, entry: ImportEntry, changes: list[Change]
    ) -> None:
        """Remember a completed import and the events it wrote."""
        calendar = await self._async_calendar(calendar_id)
        for change in changes:
            calendar["events"][change.uid] = change.record.as_dict()
        entry.changes = [change.as_dict() for change in changes]
        entry.finished = True
        await self.async_save_entry(calendar_id, entry)

    async def async_forget(
        self, calendar_id: str, entry: ImportEntry, changes: list[Change] | None = None
    ) -> None:
        """Drop an import, going back to what we knew before its `changes`."""
        calendar = await self._async_calendar(calendar_id)
        for change in changes or ():
            if change.previous is not None:
                calendar["events"][change.uid] = change.previous.as_dict()
            else:
                calendar["events"].pop(change.uid, None)
        calendar["imports"] = [
            item for item in calendar["imports"] if item["import_id"] != entry.import_id
        ]
        await self._async_save()
