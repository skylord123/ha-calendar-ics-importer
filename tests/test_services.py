"""Tests for the import_ics and undo_last_import actions."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.auth.models import User
from homeassistant.components.calendar.const import (
    DATA_COMPONENT,
    CalendarEntityFeature,
)
from homeassistant.components.local_calendar.calendar import LocalCalendarEntity
from homeassistant.core import Context, Event, HomeAssistant, State
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.ics_importer import transaction
from custom_components.ics_importer.const import CONF_ADMIN_ONLY, DOMAIN
from custom_components.ics_importer.history import ImportHistory
from custom_components.ics_importer.services import DATA_IMPORTER
from custom_components.ics_importer.transaction import Importer

from .conftest import CALENDAR, FIXTURES, ImportCall

YEAR = ("2026-01-01T00:00:00-07:00", "2027-01-01T00:00:00-07:00")
DECEMBER = ("2026-12-01T00:00:00-07:00", "2027-01-01T00:00:00-07:00")


async def _events(
    hass: HomeAssistant, start: str = DECEMBER[0], end: str = DECEMBER[1]
) -> list[dict]:
    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": CALENDAR, "start_date_time": start, "end_date_time": end},
        blocking=True,
        return_response=True,
    )
    return response[CALENDAR]["events"]  # type: ignore[index]


@pytest.mark.usefixtures("importer_entry")
async def test_import_shows_event_without_reload(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """The event appears right away and the calendar never becomes unavailable."""
    states: list[State | None] = []

    def track(event: Event) -> None:
        states.append(event.data["new_state"])

    hass.bus.async_listen("state_changed", track)
    response = await import_ics("mychart_request.ics")
    await hass.async_block_till_done()

    assert response["added"] == 1  # type: ignore[index]
    assert response["import_id"]  # type: ignore[index]
    events = await _events(hass)
    assert [(e["summary"], e["start"], e["end"]) for e in events] == [
        (
            "New Patient with Alex Example, DO",
            "2026-12-16T13:35:00-07:00",
            "2026-12-16T14:00:00-07:00",
        )
    ]
    assert all(
        state is not None and state.state != "unavailable"
        for state in states
        if state and state.entity_id == CALENDAR
    )


@pytest.mark.usefixtures("importer_entry")
async def test_dry_run_changes_nothing(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """A dry run reports what would happen and leaves the calendar alone."""
    response = await import_ics("google_recurring.ics", dry_run=True)
    assert response["dry_run"] is True  # type: ignore[index]
    assert response["added"] == 3  # type: ignore[index]
    assert response["import_id"] is None  # type: ignore[index]
    assert (
        await _events(hass, "2026-01-01T00:00:00-07:00", "2027-01-01T00:00:00-07:00")
        == []
    )


@pytest.mark.usefixtures("importer_entry")
async def test_reimport_and_update(hass: HomeAssistant, import_ics: ImportCall) -> None:
    """Re-importing skips; a rescheduled version updates; a cancel removes it."""
    await import_ics("mychart_request.ics")
    again = await import_ics("mychart_request.ics")
    assert again["skipped"] == 1  # type: ignore[index]
    moved = await import_ics("mychart_rescheduled.ics")
    assert moved["updated"] == 1  # type: ignore[index]
    assert [e["start"] for e in await _events(hass)] == ["2026-12-18T10:00:00-07:00"]
    cancelled = await import_ics("mychart_cancel.ics")
    assert cancelled["cancelled"] == 1  # type: ignore[index]
    assert await _events(hass) == []


@pytest.mark.usefixtures("importer_entry")
async def test_survives_reload(
    hass: HomeAssistant, import_ics: ImportCall, local_calendar: MockConfigEntry
) -> None:
    """After an import, Local Calendar loads its file cleanly (as on restart)."""
    await import_ics("google_recurring.ics")
    await import_ics("outlook_windows_tz.ics")
    await import_ics("london_weekly.ics")
    before = await _events(
        hass, "2026-01-01T00:00:00-07:00", "2027-01-01T00:00:00-07:00"
    )
    assert await hass.config_entries.async_reload(local_calendar.entry_id)
    await hass.async_block_till_done()
    after = await _events(
        hass, "2026-01-01T00:00:00-07:00", "2027-01-01T00:00:00-07:00"
    )
    assert after == before
    assert len(after) > 40


@pytest.mark.usefixtures("importer_entry")
async def test_edit_and_delete_imported_occurrences(
    hass: HomeAssistant, import_ics: ImportCall, hass_ws_client: WebSocketGenerator
) -> None:
    """Imported recurring events can be edited and deleted per occurrence in HA."""
    await import_ics("outlook_windows_tz.ics")
    window = ("2026-01-01T00:00:00-07:00", "2027-01-01T00:00:00-07:00")
    entity = hass.data[DATA_COMPONENT].get_entity(CALENDAR)
    assert entity is not None
    events = await entity.async_get_events(
        hass, datetime.fromisoformat(window[0]), datetime.fromisoformat(window[1])
    )
    assert len(events) == 6
    second = events[1]
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "calendar/event/delete",
            "entity_id": CALENDAR,
            "uid": second.uid,
            "recurrence_id": second.recurrence_id,
        }
    )
    assert (await client.receive_json())["success"]
    third = events[2]
    await client.send_json_auto_id(
        {
            "type": "calendar/event/update",
            "entity_id": CALENDAR,
            "uid": third.uid,
            "recurrence_id": third.recurrence_id,
            "event": {
                "summary": "Moved review",
                "dtstart": "2026-04-02T16:00:00-06:00",
                "dtend": "2026-04-02T17:00:00-06:00",
            },
        }
    )
    assert (await client.receive_json())["success"]
    after = await _events(hass, *window)
    assert len(after) == 5
    assert ("Moved review", "2026-04-02T16:00:00-06:00") in [
        (e["summary"], e["start"]) for e in after
    ]


@pytest.mark.usefixtures("importer_entry")
async def test_create_event_during_import_is_kept(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """An event added in HA while an import runs is not lost."""
    create = hass.services.async_call(
        "calendar",
        "create_event",
        {
            "entity_id": CALENDAR,
            "summary": "Added during import",
            "start_date_time": "2026-12-20 09:00:00",
            "end_date_time": "2026-12-20 10:00:00",
        },
        blocking=True,
    )
    await asyncio.gather(import_ics("mychart_request.ics"), create)
    summaries = {e["summary"] for e in await _events(hass)}
    assert summaries == {"New Patient with Alex Example, DO", "Added during import"}


async def _undo(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        DOMAIN, "undo_last_import", {"entity_id": CALENDAR}, blocking=True
    )


async def _create(hass: HomeAssistant, summary: str) -> None:
    await hass.services.async_call(
        "calendar",
        "create_event",
        {
            "entity_id": CALENDAR,
            "summary": summary,
            "start_date_time": "2026-12-21 09:00:00",
            "end_date_time": "2026-12-21 10:00:00",
        },
        blocking=True,
    )


@pytest.mark.usefixtures("importer_entry")
async def test_undo_keeps_other_events(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """Undo removes what the import added and nothing else, once."""
    await import_ics("google_recurring.ics")
    await _create(hass, "Later event")
    await _undo(hass)
    assert [e["summary"] for e in await _events(hass, *YEAR)] == ["Later event"]
    with pytest.raises(ServiceValidationError) as err:
        await _undo(hass)
    assert err.value.translation_key == "nothing_to_undo"


@pytest.mark.usefixtures("importer_entry")
@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("mychart_request.ics", "mychart_rescheduled.ics", id="update"),
        pytest.param("mychart_request.ics", "mychart_cancel.ics", id="cancel"),
        pytest.param("google_recurring.ics", "cancel_instance.ics", id="occurrence"),
    ],
)
async def test_undo_restores_previous_version(
    hass: HomeAssistant, import_ics: ImportCall, first: str, second: str
) -> None:
    """Undo brings back an event the import updated or cancelled."""
    await import_ics(first)
    before = await _events(hass, *YEAR)
    await import_ics(second)
    assert await _events(hass, *YEAR) != before
    await _undo(hass)
    assert await _events(hass, *YEAR) == before
    # The version we know about went back too, so the update imports again.
    again = await import_ics(second)
    assert again["import_id"]  # type: ignore[index]
    await _undo(hass)
    await _undo(hass)
    assert await _events(hass, *YEAR) == []


@pytest.mark.usefixtures("importer_entry")
async def test_undo_refuses_after_an_edit(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """Undo doesn't throw away edits to an imported event. A deleted one is fine."""
    await import_ics("mychart_request.ics")
    entity = hass.data[DATA_COMPONENT].get_entity(CALENDAR)
    assert entity is not None
    start, end = (datetime.fromisoformat(value) for value in DECEMBER)
    [event] = await entity.async_get_events(hass, start, end)
    assert event.uid is not None
    await entity.async_update_event(
        event.uid,
        {
            "summary": event.summary,
            "dtstart": event.start,
            "dtend": event.end,
            "description": "My notes",
        },
    )
    with pytest.raises(ServiceValidationError) as err:
        await _undo(hass)
    assert err.value.translation_key == "changed_since_import"
    assert len(await _events(hass)) == 1
    await entity.async_delete_event(event.uid)
    await _undo(hass)
    assert await _events(hass) == []


@pytest.mark.usefixtures("importer_entry")
async def test_undo_after_restart(
    hass: HomeAssistant, import_ics: ImportCall, local_calendar: MockConfigEntry
) -> None:
    """Undo and version checks still work from what was saved to storage."""
    await import_ics("google_recurring.ics")
    await import_ics("mychart_request.ics")
    assert await hass.config_entries.async_reload(local_calendar.entry_id)
    await hass.async_block_till_done()
    hass.data[DATA_IMPORTER] = Importer(hass)
    again = await import_ics("google_recurring.ics")
    assert again["skipped"] == 3  # type: ignore[index]
    await _undo(hass)
    await _undo(hass)
    assert await _events(hass, *YEAR) == []


@pytest.mark.usefixtures("importer_entry")
@pytest.mark.parametrize("fail_at", [1, 2, 3])
async def test_failure_partway_is_reversed(
    hass: HomeAssistant, import_ics: ImportCall, fail_at: int
) -> None:
    """If the calendar refuses one event, the ones before it are taken back."""
    await _create(hass, "Mine")
    before = await _events(hass, *YEAR)
    real = LocalCalendarEntity.async_create_event
    calls = 0

    async def flaky(self: LocalCalendarEntity, **kwargs: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == fail_at:
            raise HomeAssistantError("disk full")
        await real(self, **kwargs)

    with (
        patch.object(LocalCalendarEntity, "async_create_event", flaky),
        pytest.raises(HomeAssistantError) as err,
    ):
        await import_ics("google_recurring.ics")
    assert err.value.translation_key == "write_failed"
    assert await _events(hass, *YEAR) == before
    with pytest.raises(ServiceValidationError):
        await _undo(hass)
    assert (await import_ics("google_recurring.ics"))["added"] == 3  # type: ignore[index]


@pytest.mark.usefixtures("importer_entry")
async def test_undo_can_finish_a_failed_reversal(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """If reversing fails too, the import stays available to undo."""
    real = LocalCalendarEntity.async_create_event

    async def flaky(self: LocalCalendarEntity, **kwargs: Any) -> None:
        if "Independence" in kwargs["summary"]:
            raise HomeAssistantError("disk full")
        await real(self, **kwargs)

    with (
        patch.object(LocalCalendarEntity, "async_create_event", flaky),
        patch.object(
            Importer, "_async_restore", side_effect=HomeAssistantError("still full")
        ),
        pytest.raises(HomeAssistantError) as err,
    ):
        await import_ics("google_recurring.ics")
    assert err.value.translation_key == "reverse_failed"
    assert await _events(hass, *YEAR) != []
    await _undo(hass)
    assert await _events(hass, *YEAR) == []


@pytest.mark.usefixtures("importer_entry")
async def test_wrong_result_is_reversed(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """If the calendar shows something else than planned, the import is reversed."""
    real = LocalCalendarEntity.async_create_event

    async def shifted(self: LocalCalendarEntity, **kwargs: Any) -> None:
        kwargs["dtstart"] -= timedelta(hours=1)
        await real(self, **kwargs)

    with (
        patch.object(LocalCalendarEntity, "async_create_event", shifted),
        pytest.raises(HomeAssistantError),
    ):
        await import_ics("mychart_request.ics")
    assert await _events(hass) == []


@pytest.mark.usefixtures("importer_entry")
async def test_only_the_calendar_writes_its_file(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """Our own storage holds the history. Local Calendar's files are its own."""
    await import_ics("mychart_request.ics")
    await hass.async_block_till_done()
    storage = Path(hass.config.path(".storage"))
    assert not (storage / "ics_importer").exists()
    source = Path(transaction.__file__).parent
    for path in source.rglob("*.py"):
        text = path.read_text()
        assert "local_calendar." not in text, path
        assert "_calendar_lock" not in text, path


async def test_old_history_is_dropped(
    hass: HomeAssistant, hass_storage: dict[str, Any], local_calendar: MockConfigEntry
) -> None:
    """History from version 0.1.0 pointed at file backups and can't be used."""
    hass_storage["ics_importer.history"] = {
        "version": 1,
        "minor_version": 1,
        "key": "ics_importer.history",
        "data": {"dev_calendar": [{"import_id": "abc", "backup": "/x.ics"}]},
    }
    history = ImportHistory(hass)
    assert await history.async_last("dev_calendar") is None
    assert await history.async_records(local_calendar.entry_id, UTC) == {}


@pytest.mark.usefixtures("importer_entry")
async def test_unknown_time_zone(hass: HomeAssistant, import_ics: ImportCall) -> None:
    """A time zone that can't be loaded gives a clear error."""
    with (
        patch(
            "homeassistant.util.dt.async_get_time_zone", AsyncMock(return_value=None)
        ),
        pytest.raises(HomeAssistantError) as err,
    ):
        await import_ics("mychart_request.ics")
    assert err.value.translation_key == "unknown_time_zone"


@pytest.mark.usefixtures("importer_entry")
async def test_calendar_without_editing(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """A calendar that can't change events is refused before anything happens."""
    entity = hass.data[DATA_COMPONENT].get_entity(CALENDAR)
    assert entity is not None
    entity._attr_supported_features = CalendarEntityFeature.CREATE_EVENT
    with pytest.raises(ServiceValidationError) as err:
        await import_ics("mychart_request.ics")
    assert err.value.translation_key == "calendar_not_supported"


@pytest.mark.usefixtures("importer_entry")
async def test_errors(
    hass: HomeAssistant, import_ics: ImportCall, tmp_path: Path
) -> None:
    """Bad input gives clear, translated errors."""
    with pytest.raises(ServiceValidationError) as err:
        await import_ics("truncated.ics")
    assert err.value.translation_key == "truncated_file"
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "import_ics",
            {"entity_id": CALENDAR, "path": "/etc/passwd"},
            blocking=True,
        )
    assert err.value.translation_key == "path_not_allowed"
    hass.states.async_set("calendar.other", "off")
    with pytest.raises(ServiceValidationError) as err:
        await import_ics("mychart_request.ics", calendar="calendar.other")
    assert err.value.translation_key == "one_calendar"


async def test_admin_only(
    hass: HomeAssistant,
    import_ics: ImportCall,
    importer_entry: MockConfigEntry,
    hass_read_only_user: User,
    hass_admin_user: User,
) -> None:
    """With admin_only on, non-admins are refused and admins are not."""
    hass.config_entries.async_update_entry(
        importer_entry, options={CONF_ADMIN_ONLY: True}
    )
    data = {"entity_id": CALENDAR, "path": str(FIXTURES / "mychart_request.ics")}
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "import_ics",
            data,
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )
    await hass.services.async_call(
        DOMAIN,
        "import_ics",
        data,
        blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    assert len(await _events(hass)) == 1


async def test_non_admin_can_import_by_default(
    hass: HomeAssistant, importer_entry: MockConfigEntry, hass_read_only_user: User
) -> None:
    """By default any logged-in user can import."""
    await hass.services.async_call(
        DOMAIN,
        "import_ics",
        {"entity_id": CALENDAR, "path": str(FIXTURES / "mychart_request.ics")},
        blocking=True,
        context=Context(user_id=hass_read_only_user.id),
    )
    assert len(await _events(hass)) == 1


@pytest.mark.usefixtures("importer_entry")
async def test_uploaded_file(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """A file uploaded through /api/file_upload imports once, by its file_id."""
    client = await hass_client()
    with (FIXTURES / "mychart_request.ics").open("rb") as file:
        response = await client.post("/api/file_upload", data={"file": file})
    assert response.status == 200
    file_id = (await response.json())["file_id"]
    result = await hass.services.async_call(
        DOMAIN,
        "import_ics",
        {"entity_id": CALENDAR, "file_id": file_id},
        blocking=True,
        return_response=True,
    )
    assert result["added"] == 1  # type: ignore[index]
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "import_ics",
            {"entity_id": CALENDAR, "file_id": file_id},
            blocking=True,
        )
    assert err.value.translation_key == "upload_not_found"


def test_now_is_recent() -> None:
    """Guard against a frozen clock making the expansion window wrong."""
    assert datetime.now().year >= 2026
