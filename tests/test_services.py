"""Tests for the import_ics and undo_last_import actions."""

import asyncio
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from homeassistant.auth.models import User
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.core import Context, Event, HomeAssistant, State
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.ics_importer import transaction
from custom_components.ics_importer.const import CONF_ADMIN_ONLY, DOMAIN

from .conftest import CALENDAR, FIXTURES, ImportCall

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


def _calendar_file(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(".storage/local_calendar.dev_calendar.ics"))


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
    """Re-importing skips; a rescheduled version updates; a cancel hides it."""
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


@pytest.mark.usefixtures("importer_entry")
async def test_undo(hass: HomeAssistant, import_ics: ImportCall) -> None:
    """Undo restores the calendar, and refuses once it has changed since."""
    await import_ics("mychart_request.ics")
    await hass.services.async_call(
        DOMAIN, "undo_last_import", {"entity_id": CALENDAR}, blocking=True
    )
    assert await _events(hass) == []
    assert (
        not _calendar_file(hass).exists()
        or "Alex Example" not in _calendar_file(hass).read_text()
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "undo_last_import", {"entity_id": CALENDAR}, blocking=True
        )

    await import_ics("mychart_request.ics")
    await hass.services.async_call(
        "calendar",
        "create_event",
        {
            "entity_id": CALENDAR,
            "summary": "Later edit",
            "start_date_time": "2026-12-21 09:00:00",
            "end_date_time": "2026-12-21 10:00:00",
        },
        blocking=True,
    )
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "undo_last_import", {"entity_id": CALENDAR}, blocking=True
        )
    assert err.value.translation_key == "changed_since_import"


@pytest.mark.usefixtures("importer_entry")
async def test_backup_written(hass: HomeAssistant, import_ics: ImportCall) -> None:
    """Every import saves a copy of the calendar first."""
    await import_ics("mychart_request.ics")
    backups = list(
        Path(hass.config.path(".storage/ics_importer/backups/dev_calendar")).glob(
            "*.ics"
        )
    )
    assert len(backups) == 1


@pytest.mark.usefixtures("importer_entry")
async def test_reload_fallback(hass: HomeAssistant, import_ics: ImportCall) -> None:
    """If Local Calendar's internals change, imports reload the calendar instead."""
    with patch.object(transaction, "_live_ready", return_value=False):
        response = await import_ics("mychart_request.ics")
    await hass.async_block_till_done()
    assert response["added"] == 1  # type: ignore[index]
    assert [e["summary"] for e in await _events(hass)] == [
        "New Patient with Alex Example, DO"
    ]
    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, transaction.ISSUE_INTERNALS_CHANGED)
        is not None
    )


@pytest.mark.usefixtures("importer_entry")
async def test_reload_fallback_restores_on_failure(
    hass: HomeAssistant, import_ics: ImportCall, local_calendar: MockConfigEntry
) -> None:
    """If the calendar won't load after writing, the old file comes back."""
    await import_ics("mychart_request.ics")
    before = _calendar_file(hass).read_text()
    real_setup = hass.config_entries.async_setup
    calls = 0

    async def flaky_setup(entry_id: str, **kwargs: object) -> bool:
        nonlocal calls
        calls += 1
        if calls == 1:
            return False
        return await real_setup(entry_id)

    with (
        patch.object(transaction, "_live_ready", return_value=False),
        patch.object(hass.config_entries, "async_setup", flaky_setup),
        pytest.raises(HomeAssistantError),
    ):
        await import_ics("google_recurring.ics")
    await hass.async_block_till_done()
    assert _calendar_file(hass).read_text() == before
    assert local_calendar.state.value == "loaded"


@pytest.mark.usefixtures("importer_entry")
async def test_write_failure_keeps_calendar(
    hass: HomeAssistant, import_ics: ImportCall
) -> None:
    """A failed write leaves the file and the shown events unchanged."""
    await import_ics("mychart_request.ics")
    before = _calendar_file(hass).read_text()
    with (
        patch.object(transaction, "_write", side_effect=OSError("disk full")),
        pytest.raises(HomeAssistantError),
    ):
        await import_ics("google_recurring.ics")
    assert _calendar_file(hass).read_text() == before
    assert len(await _events(hass)) == 1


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
