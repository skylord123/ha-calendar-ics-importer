"""A real Local Calendar entity, without a running Home Assistant around it."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.local_calendar.calendar import LocalCalendarEntity
from homeassistant.util import dt as dt_util
from ical.calendar_stream import IcsCalendarStream

from custom_components.ics_importer.calendar_events import async_put, async_read
from custom_components.ics_importer.ics import (
    ImportResult,
    OnExisting,
    plan_import,
    read_source,
)
from custom_components.ics_importer.ics.model import Record, group_live, shows

NOW = datetime(2026, 6, 1, tzinfo=UTC)


class _Hass:
    async def async_add_executor_job(self, func: Callable[..., Any], *args: Any) -> Any:
        return func(*args)


class _Store:
    text = ""

    async def async_store(self, text: str) -> None:
        self.text = text


class Entity(LocalCalendarEntity):
    """Local Calendar's own entity, minus its state in Home Assistant."""

    async def async_update_ha_state(self, force_refresh: bool = False) -> None:
        """Skip the state update."""


class Harness:
    """Imports files into a Local Calendar entity and remembers the records."""

    def __init__(self, local_tz: ZoneInfo, text: str = "") -> None:
        """Start with a calendar file's text."""
        dt_util.set_default_time_zone(local_tz)
        self.local_tz = local_tz
        self.store = _Store()
        self.store.text = text
        self.records: dict[str, Record] = {}
        self.reload()

    def reload(self) -> None:
        """Load the calendar from its file again, as a restart does."""
        calendar = IcsCalendarStream.calendar_from_ics(self.store.text)
        self.entity = Entity(self.store, calendar, "Test", "test")  # type: ignore[arg-type]
        self.entity.hass = _Hass()  # type: ignore[assignment]

    @property
    def text(self) -> str:
        """The calendar's file."""
        return self.store.text

    def run(
        self,
        data: bytes,
        on_existing: OnExisting = OnExisting.UPDATE_IF_NEWER,
        write: bool = True,
    ) -> ImportResult:
        """Import a file."""
        return asyncio.run(self._run(data, on_existing, write))

    async def _run(
        self, data: bytes, on_existing: OnExisting, write: bool
    ) -> ImportResult:
        source = read_source(data, local_tz=self.local_tz, now=NOW)
        until = source.until
        live = await async_read(self.entity, until)
        # Records are saved as JSON, so always use the round-tripped form.
        records = {
            uid: Record.from_dict(record.as_dict(), self.local_tz)
            for uid, record in self.records.items()
        }
        result = plan_import(source, live, records, on_existing=on_existing)
        if not write:
            return result
        groups = group_live(live)
        for change in result.changes:
            await async_put(
                self.entity, groups.get(change.uid, []), change.record.events
            )
        groups = group_live(await async_read(self.entity, until))
        for change in result.changes:
            shown = groups.get(change.uid, [])
            assert shows(change.record.events, shown, until), change.uid
            change.record.mark_written(shown, until)
            self.records[change.uid] = change.record
        # Nothing may look edited just because Home Assistant restarted.
        self.reload()
        groups = group_live(await async_read(self.entity, until + timedelta(days=30)))
        for change in result.changes:
            assert change.record.matches(groups.get(change.uid, [])), change.uid
        return result
