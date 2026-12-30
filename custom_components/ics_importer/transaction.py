"""Apply an import to a Local Calendar, all or nothing, and undo it.

Every change goes through the calendar entity's own event methods, one event
at a time. If one of them fails, the ones before it are reversed.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
import logging
import uuid
from zoneinfo import ZoneInfo

from homeassistant.components.calendar import CalendarEntity
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .calendar_events import REQUIRED_FEATURES, async_put, async_read
from .const import DOMAIN, LOCAL_CALENDAR
from .history import ImportEntry, ImportHistory
from .ics import ImportResult, OnExisting, plan_import, read_source
from .ics.model import Change, LiveEvent, as_datetime, group_live, shows

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class CalendarTarget:
    """A Local Calendar we can import into."""

    entity_id: str
    name: str
    # The ID of its config entry, which survives renames.
    calendar_id: str
    entity: CalendarEntity


def resolve_target(hass: HomeAssistant, entity_id: str) -> CalendarTarget:
    """Find the Local Calendar behind a calendar entity."""
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None:
        raise _invalid("calendar_not_found", entity_id=entity_id)
    if (
        registry_entry.platform != LOCAL_CALENDAR
        or registry_entry.config_entry_id is None
    ):
        raise _invalid("not_local_calendar", entity_id=entity_id)
    entry = hass.config_entries.async_get_entry(registry_entry.config_entry_id)
    component = hass.data.get(DATA_COMPONENT)
    entity = component.get_entity(entity_id) if component is not None else None
    if (
        entry is None
        or entry.state is not ConfigEntryState.LOADED
        or not isinstance(entity, CalendarEntity)
    ):
        raise _invalid("calendar_not_loaded", entity_id=entity_id)
    if (entity.supported_features or 0) & REQUIRED_FEATURES != REQUIRED_FEATURES:
        raise _invalid("calendar_not_supported", entity_id=entity_id)
    name = entry.title
    if (state := hass.states.get(entity_id)) is not None:
        name = state.name
    return CalendarTarget(entity_id, name, entry.entry_id, entity)


def _invalid(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def _failed(key: str, **placeholders: str) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders or None,
    )


def _is_restored(change: Change, shown: list[LiveEvent], until: datetime) -> bool:
    """Return True if the calendar already has what was there before."""
    details = {item.details for item in shown}
    return shows(change.before, shown, until) and all(
        item in details
        for event in change.before
        for item in (event.details, *(new for _, new in event.moved))
    )


def _untouched(changes: list[Change], live: dict[str, list[LiveEvent]]) -> bool:
    """Return True if nobody edited what the import wrote.

    Events that were deleted since are fine: undo has nothing to remove there.
    """
    return all(
        change.uid not in live or change.record.matches(live[change.uid])
        for change in changes
    )


class Importer:
    """Runs imports and undos, one at a time per calendar."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the importer."""
        self.hass = hass
        self.history = ImportHistory(hass)
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, calendar_id: str) -> asyncio.Lock:
        return self._locks.setdefault(calendar_id, asyncio.Lock())

    async def _async_local_tz(self) -> ZoneInfo:
        name = self.hass.config.time_zone
        if (local_tz := await dt_util.async_get_time_zone(name)) is None:
            raise _failed("unknown_time_zone", time_zone=name)
        return local_tz

    async def async_import(
        self,
        target: CalendarTarget,
        data: bytes,
        *,
        on_existing: OnExisting,
        dry_run: bool,
        max_bytes: int,
        user_id: str | None,
    ) -> tuple[ImportResult, str | None]:
        """Import `data` into the calendar. Returns the result and an import id."""
        local_tz = await self._async_local_tz()
        source = await self.hass.async_add_executor_job(
            partial(
                read_source,
                data,
                local_tz=local_tz,
                now=dt_util.utcnow(),
                max_bytes=max_bytes,
            )
        )
        async with self._lock(target.calendar_id):
            records = await self.history.async_records(target.calendar_id, local_tz)
            until = max(
                [
                    source.until,
                    *(record.until for record in records.values() if record.until),
                ]
            ).astimezone(local_tz)
            live = await async_read(target.entity, until)
            result = await self.hass.async_add_executor_job(
                partial(plan_import, source, live, records, on_existing=on_existing)
            )
            if dry_run or not result.changes:
                return result, None

            entry = ImportEntry(
                import_id=uuid.uuid4().hex,
                entity_id=target.entity_id,
                time=datetime.now(UTC).isoformat(),
                user_id=user_id,
                changes=[change.as_dict() for change in result.changes],
            )
            await self.history.async_save_entry(target.calendar_id, entry)
            try:
                await self._async_write(target, result.changes, until)
            except (Exception, asyncio.CancelledError) as err:
                _LOGGER.warning("Import into %s failed, reversing it", target.entity_id)
                await self._async_reverse(target, entry, result.changes, until, err)
                if isinstance(err, asyncio.CancelledError):
                    raise
                raise _failed("write_failed") from err
            await self.history.async_finish(target.calendar_id, entry, result.changes)
            return result, entry.import_id

    async def _async_write(
        self, target: CalendarTarget, changes: list[Change], until: datetime
    ) -> None:
        """Make the changes and check that the calendar shows them."""
        live = group_live(await async_read(target.entity, until))
        for change in changes:
            await async_put(
                target.entity, live.get(change.uid, []), change.record.events
            )
        live = group_live(await async_read(target.entity, until))

        def check() -> None:
            for change in changes:
                shown = live.get(change.uid, [])
                if not shows(change.record.events, shown, until):
                    raise _failed("write_failed")
                change.record.mark_written(shown, until)

        await self.hass.async_add_executor_job(check)

    async def _async_restore(
        self, target: CalendarTarget, changes: list[Change], until: datetime
    ) -> None:
        """Put back what was on the calendar before these changes."""
        live = group_live(await async_read(target.entity, until))
        for change in reversed(changes):
            shown = live.get(change.uid, [])
            if not await self.hass.async_add_executor_job(
                _is_restored, change, shown, until
            ):
                await async_put(target.entity, shown, change.before)

    async def _async_reverse(
        self,
        target: CalendarTarget,
        entry: ImportEntry,
        changes: list[Change],
        until: datetime,
        cause: BaseException,
    ) -> None:
        """Reverse an import that failed partway."""
        try:
            await self._async_restore(target, changes, until)
        except Exception:
            # The import stays in the history, so undo can try again.
            _LOGGER.exception("Could not reverse the import into %s", target.entity_id)
            raise _failed("reverse_failed", calendar=target.name) from cause
        await self.history.async_forget(target.calendar_id, entry)

    async def async_undo(self, target: CalendarTarget) -> str:
        """Reverse the last import into a calendar. Returns its import id."""
        local_tz = await self._async_local_tz()
        async with self._lock(target.calendar_id):
            entry = await self.history.async_last(target.calendar_id)
            if entry is None:
                raise _invalid("nothing_to_undo", calendar=target.name)
            changes = entry.load_changes(local_tz)
            now = dt_util.utcnow()
            until = max(
                [
                    now,
                    *(change.record.until for change in changes if change.record.until),
                    *(
                        as_datetime(event.details.end, now)
                        for change in changes
                        for event in (*change.before, *change.record.events)
                    ),
                ]
            ).astimezone(local_tz)
            if entry.finished:
                live = group_live(await async_read(target.entity, until))
                if not await self.hass.async_add_executor_job(
                    _untouched, changes, live
                ):
                    raise _invalid("changed_since_import", calendar=target.name)
                entry.finished = False
                await self.history.async_save_entry(target.calendar_id, entry)
            try:
                await self._async_restore(target, changes, until)
            except Exception as err:
                # Still in the history as unfinished, so undo can be repeated.
                _LOGGER.exception("Undo in %s failed", target.entity_id)
                raise _failed("undo_failed", calendar=target.name) from err
            await self.history.async_forget(target.calendar_id, entry, changes)
            return entry.import_id
