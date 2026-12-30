"""Apply an import to a Local Calendar without ever leaving it broken.

The calendar entity keeps its calendar in memory and rewrites its file on every
edit. So we change both together, under the entity's own lock, exactly the way
Local Calendar's own "add event" does. If a future Home Assistant changes those
internals, we fall back to unloading the calendar, writing the file and loading
it again, and raise a Repairs issue.
"""

import asyncio
from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
import logging
from pathlib import Path
from typing import Any
import uuid

from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from homeassistant.util.file import write_utf8_file_atomic

from .const import DOMAIN, LOCAL_CALENDAR
from .history import ImportHistory, ImportRecord, text_hash
from .ics import ImportResult, OnExisting, prepare_import
from .ics.errors import VerificationError
from .ics.verify import load_calendar

_LOGGER = logging.getLogger(__name__)

try:
    from homeassistant.components.local_calendar.const import (
        CONF_STORAGE_KEY,
        STORAGE_PATH,
    )
except ImportError:  # pragma: no cover - checked by async_check_compatibility
    CONF_STORAGE_KEY = None  # type: ignore[assignment]
    STORAGE_PATH = None  # type: ignore[assignment]

try:
    from homeassistant.components.local_calendar.calendar import PRODID
except ImportError:  # pragma: no cover
    PRODID = "-//homeassistant.io//local_calendar 1.0//EN"

type PlanFn = Callable[[str | None], ImportResult]

ISSUE_INTERNALS_CHANGED = "local_calendar_changed"
ISSUE_UNSUPPORTED = "local_calendar_unsupported"


@dataclass(slots=True)
class CalendarTarget:
    """A Local Calendar we can import into."""

    entity_id: str
    name: str
    entry: ConfigEntry
    storage_key: str
    path: Path
    entity: Any


def async_check_compatibility(hass: HomeAssistant) -> bool:
    """Return True if Local Calendar looks the way we expect."""
    if STORAGE_PATH is None or CONF_STORAGE_KEY is None or "{key}" not in STORAGE_PATH:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_UNSUPPORTED,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_UNSUPPORTED,
        )
        return False
    ir.async_delete_issue(hass, DOMAIN, ISSUE_UNSUPPORTED)
    return True


def resolve_target(hass: HomeAssistant, entity_id: str) -> CalendarTarget:
    """Find the Local Calendar behind a calendar entity."""
    if not async_check_compatibility(hass):
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="unsupported_version"
        )
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="calendar_not_found",
            translation_placeholders={"entity_id": entity_id},
        )
    if (
        registry_entry.platform != LOCAL_CALENDAR
        or registry_entry.config_entry_id is None
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="not_local_calendar",
            translation_placeholders={"entity_id": entity_id},
        )
    entry = hass.config_entries.async_get_entry(registry_entry.config_entry_id)
    if (
        entry is None
        or entry.domain != LOCAL_CALENDAR
        or entry.state is not ConfigEntryState.LOADED
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="calendar_not_loaded",
            translation_placeholders={"entity_id": entity_id},
        )
    storage_key = entry.data.get(CONF_STORAGE_KEY)
    if not storage_key:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="calendar_not_loaded",
            translation_placeholders={"entity_id": entity_id},
        )
    path = Path(hass.config.path(STORAGE_PATH.format(key=storage_key)))
    component = hass.data.get(DATA_COMPONENT)
    entity = component.get_entity(entity_id) if component is not None else None
    name = entry.title
    if (state := hass.states.get(entity_id)) is not None:
        name = state.name
    return CalendarTarget(entity_id, name, entry, str(storage_key), path, entity)


def _live_ready(entity: Any) -> bool:
    """Return True if we can update the entity in place."""
    if entity is None:
        return False
    lock = getattr(entity, "_calendar_lock", None)
    calendar = getattr(entity, "_calendar", None)
    return (
        isinstance(lock, asyncio.Lock)
        and calendar is not None
        and hasattr(calendar, "events")
        and hasattr(entity, "async_update_ha_state")
    )


def _read(path: Path) -> str | None:
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_utf8_file_atomic(str(path), text)


def _restore(path: Path, text: str | None) -> None:
    if text is None:
        path.unlink(missing_ok=True)
    else:
        write_utf8_file_atomic(str(path), text)


def _load(text: str) -> Any:
    calendar = load_calendar(text)
    calendar.prodid = PRODID
    return calendar


class Importer:
    """Runs imports and undos, one at a time per calendar."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the importer."""
        self.hass = hass
        self.history = ImportHistory(hass)
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, storage_key: str) -> asyncio.Lock:
        return self._locks.setdefault(storage_key, asyncio.Lock())

    async def async_import(
        self,
        target: CalendarTarget,
        data: bytes,
        *,
        on_existing: OnExisting,
        dry_run: bool,
        max_bytes: int,
        backups_to_keep: int,
        user_id: str | None,
    ) -> tuple[ImportResult, str | None]:
        """Import `data` into the calendar. Returns the result and an import id."""
        time_zone = self.hass.config.time_zone
        if (local_tz := await dt_util.async_get_time_zone(time_zone)) is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unknown_time_zone",
                translation_placeholders={"time_zone": time_zone},
            )

        def plan(existing: str | None) -> ImportResult:
            return prepare_import(
                data,
                existing or "",
                local_tz=local_tz,
                on_existing=on_existing,
                now=dt_util.utcnow(),
                max_bytes=max_bytes,
            )

        async with self._lock(target.storage_key):
            if _live_ready(target.entity):
                return await self._async_import_live(
                    target, plan, dry_run, backups_to_keep, user_id
                )
            return await self._async_import_reload(
                target, plan, dry_run, backups_to_keep, user_id
            )

    async def _async_import_live(
        self,
        target: CalendarTarget,
        plan: PlanFn,
        dry_run: bool,
        backups_to_keep: int,
        user_id: str | None,
    ) -> tuple[ImportResult, str | None]:
        entity = target.entity
        async with entity._calendar_lock:  # noqa: SLF001
            existing = await self.hass.async_add_executor_job(_read, target.path)
            result = await self._async_plan(plan, existing)
            if dry_run or result.new_text is None:
                return result, None
            import_id = await self._async_write(
                target, existing, result.new_text, backups_to_keep, user_id, result
            )
            try:
                calendar = await self.hass.async_add_executor_job(
                    _load, result.new_text
                )
            except Exception:
                await self.hass.async_add_executor_job(_restore, target.path, existing)
                raise
            entity._calendar = calendar  # noqa: SLF001
        await entity.async_update_ha_state(force_refresh=True)
        return result, import_id

    async def _async_import_reload(
        self,
        target: CalendarTarget,
        plan: PlanFn,
        dry_run: bool,
        backups_to_keep: int,
        user_id: str | None,
    ) -> tuple[ImportResult, str | None]:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_INTERNALS_CHANGED,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_INTERNALS_CHANGED,
        )
        existing = await self.hass.async_add_executor_job(_read, target.path)
        result = await self._async_plan(plan, existing)
        if dry_run or result.new_text is None:
            return result, None
        entry_id = target.entry.entry_id
        if not await self.hass.config_entries.async_unload(entry_id):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="write_failed"
            )
        import_id = None
        written = False
        async with AsyncExitStack() as stack:
            stack.push_async_callback(
                self._async_setup_again, target, existing, lambda: written
            )
            current = await self.hass.async_add_executor_job(_read, target.path)
            if text_hash(current) != text_hash(existing):
                # The file changed while we were planning: plan again on the new text.
                existing = current
                result = await self._async_plan(plan, existing)
                if result.new_text is None:
                    return result, None
            new_text = result.new_text
            if new_text is None:
                return result, None
            import_id = await self._async_write(
                target, existing, new_text, backups_to_keep, user_id, result
            )
            written = True
        return result, import_id

    async def _async_setup_again(
        self, target: CalendarTarget, previous: str | None, written: Any
    ) -> None:
        entry_id = target.entry.entry_id
        if await self.hass.config_entries.async_setup(entry_id):
            return
        if written():
            _LOGGER.error(
                "%s did not load after the import; restoring it", target.entity_id
            )
            await self.hass.async_add_executor_job(_restore, target.path, previous)
            await self.hass.config_entries.async_setup(entry_id)
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="write_failed"
        )

    async def _async_plan(self, plan: PlanFn, existing: str | None) -> ImportResult:
        try:
            return await self.hass.async_add_executor_job(plan, existing)
        except VerificationError as err:
            _LOGGER.warning("Import refused by a safety check: %s", err.message)
            raise

    async def _async_write(
        self,
        target: CalendarTarget,
        existing: str | None,
        new_text: str,
        backups_to_keep: int,
        user_id: str | None,
        result: ImportResult,
    ) -> str:
        backup = await self.hass.async_add_executor_job(
            self.history.write_backup,
            target.storage_key,
            existing or "",
            backups_to_keep,
        )
        try:
            await self.hass.async_add_executor_job(_write, target.path, new_text)
        except OSError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="write_failed"
            ) from err
        import_id = uuid.uuid4().hex
        counts = result.as_dict()
        await self.history.async_record(
            target.storage_key,
            ImportRecord(
                import_id=import_id,
                entity_id=target.entity_id,
                time=datetime.now(UTC).isoformat(),
                user_id=user_id,
                backup=str(backup),
                before_existed=existing is not None,
                after_hash=text_hash(new_text),
                added=counts["added"],
                updated=counts["updated"],
                cancelled=counts["cancelled"],
            ),
        )
        return import_id

    async def async_undo(
        self, target: CalendarTarget, backups_to_keep: int
    ) -> ImportRecord:
        """Put the calendar back the way it was before its last import."""
        async with self._lock(target.storage_key):
            record = await self.history.async_last(target.storage_key)
            if record is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="nothing_to_undo",
                    translation_placeholders={"calendar": target.name},
                )
            live = _live_ready(target.entity)
            async with AsyncExitStack() as stack:
                if live:
                    await stack.enter_async_context(target.entity._calendar_lock)  # noqa: SLF001
                current = await self.hass.async_add_executor_job(_read, target.path)
                if text_hash(current) != record.after_hash:
                    raise ServiceValidationError(
                        translation_domain=DOMAIN,
                        translation_key="changed_since_import",
                        translation_placeholders={"calendar": target.name},
                    )
                try:
                    previous = await self.hass.async_add_executor_job(
                        Path(record.backup).read_text, "utf-8"
                    )
                except OSError as err:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="backup_missing"
                    ) from err
                restored: str | None = previous if record.before_existed else None
                await self.hass.async_add_executor_job(
                    self.history.write_backup,
                    target.storage_key,
                    current or "",
                    backups_to_keep,
                )
                calendar = await self.hass.async_add_executor_job(_load, restored or "")
                if live:
                    await self.hass.async_add_executor_job(
                        _restore, target.path, restored
                    )
                    target.entity._calendar = calendar  # noqa: SLF001
                else:
                    if not await self.hass.config_entries.async_unload(
                        target.entry.entry_id
                    ):
                        raise HomeAssistantError(
                            translation_domain=DOMAIN, translation_key="write_failed"
                        )
                    try:
                        await self.hass.async_add_executor_job(
                            _restore, target.path, restored
                        )
                    finally:
                        await self.hass.config_entries.async_setup(
                            target.entry.entry_id
                        )
            if live:
                await target.entity.async_update_ha_state(force_refresh=True)
            await self.history.async_pop(target.storage_key, record.import_id)
            return record
