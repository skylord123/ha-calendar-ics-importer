"""Backups and a short history of imports, for undo."""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import hashlib
import logging
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util.file import write_utf8_file_atomic

from .const import (
    BACKUP_DIR,
    HISTORY_PER_CALENDAR,
    HISTORY_STORAGE_KEY,
    HISTORY_STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)


def text_hash(text: str | None) -> str:
    """Return a stable hash of a calendar file's text (None means no file)."""
    if text is None:
        return "missing"
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(slots=True)
class ImportRecord:
    """One import that can be undone."""

    import_id: str
    entity_id: str
    time: str
    user_id: str | None
    backup: str
    before_existed: bool
    after_hash: str
    added: int
    updated: int
    cancelled: int


class ImportHistory:
    """Keeps backups on disk and a list of recent imports in HA storage."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the history."""
        self.hass = hass
        self._store: Store[dict[str, list[dict[str, Any]]]] = Store(
            hass, HISTORY_STORAGE_VERSION, HISTORY_STORAGE_KEY, private=True
        )
        self._data: dict[str, list[dict[str, Any]]] | None = None

    async def _async_data(self) -> dict[str, list[dict[str, Any]]]:
        if self._data is None:
            self._data = await self._store.async_load() or {}
        return self._data

    def backup_dir(self, storage_key: str) -> Path:
        """Return the folder holding a calendar's backups."""
        return Path(self.hass.config.path(BACKUP_DIR, storage_key))

    def write_backup(self, storage_key: str, text: str, keep: int) -> Path:
        """Save a copy of a calendar file and prune old copies (executor)."""
        folder = self.backup_dir(storage_key)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        path = folder / f"{stamp}.ics"
        write_utf8_file_atomic(str(path), text, private=True)
        backups = sorted(folder.glob("*.ics"))
        for old in backups[: max(0, len(backups) - max(1, keep))]:
            try:
                old.unlink()
            except OSError as err:
                _LOGGER.debug("Could not remove old backup %s: %s", old, err)
        return path

    async def async_record(self, storage_key: str, record: ImportRecord) -> None:
        """Remember an import."""
        data = await self._async_data()
        records = data.setdefault(storage_key, [])
        records.append(asdict(record))
        del records[: max(0, len(records) - HISTORY_PER_CALENDAR)]
        await self._store.async_save(data)

    async def async_last(self, storage_key: str) -> ImportRecord | None:
        """Return the most recent import into a calendar."""
        data = await self._async_data()
        records = data.get(storage_key) or []
        if not records:
            return None
        return ImportRecord(**records[-1])

    async def async_pop(self, storage_key: str, import_id: str) -> None:
        """Forget an import after it was undone."""
        data = await self._async_data()
        records = data.get(storage_key) or []
        data[storage_key] = [r for r in records if r.get("import_id") != import_id]
        await self._store.async_save(data)
