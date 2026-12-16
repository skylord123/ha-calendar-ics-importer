"""Tests for setup, options and the "Import .ics file" flow."""

from pathlib import Path
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ics_importer.const import (
    CONF_ADMIN_ONLY,
    CONF_BACKUPS_TO_KEEP,
    CONF_MAX_FILE_SIZE_MB,
    DOMAIN,
    SUBENTRY_IMPORT,
)

from .conftest import CALENDAR, FIXTURES

UPLOAD_ID = "4f1c9a2b7d3e4c5f8a9b0c1d2e3f4a5b"


@pytest.mark.usefixtures("local_calendar")
async def test_user_flow(hass: HomeAssistant) -> None:
    """Adding the integration is a single confirm step, and only once."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Calendar ICS Importer"
    await hass.async_block_till_done()

    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert again["type"] is FlowResultType.ABORT
    assert again["reason"] == "single_instance_allowed"


async def test_options_flow(
    hass: HomeAssistant, importer_entry: MockConfigEntry
) -> None:
    """Options can be changed."""
    result = await hass.config_entries.options.async_init(importer_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_ADMIN_ONLY: True, CONF_BACKUPS_TO_KEEP: 5, CONF_MAX_FILE_SIZE_MB: 2},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert importer_entry.options == {
        CONF_ADMIN_ONLY: True,
        CONF_BACKUPS_TO_KEEP: 5,
        CONF_MAX_FILE_SIZE_MB: 2,
    }


def _fake_upload(name: str):
    """Patch reading an upload to return a fixture's bytes."""
    data = (FIXTURES / name).read_bytes()
    return patch(
        "custom_components.ics_importer.services._read_upload", return_value=data
    )


async def test_import_from_integration_page(
    hass: HomeAssistant, importer_entry: MockConfigEntry
) -> None:
    """The subentry flow imports the file and ends with a summary, creating nothing."""
    result = await hass.config_entries.subentries.async_init(
        (importer_entry.entry_id, SUBENTRY_IMPORT), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    with _fake_upload("google_recurring.ics"):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {"calendar": CALENDAR, "file": UPLOAD_ID, "on_existing": "update_if_newer"},
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "imported"
    assert result["description_placeholders"] == {
        "summary": "3 added",
        "calendar": "Dev Calendar",
    }
    assert not importer_entry.subentries
    assert (
        Path(hass.config.path(".storage/local_calendar.dev_calendar.ics"))
        .read_text()
        .count("BEGIN:VEVENT")
        == 5
    )


async def test_import_flow_shows_errors(
    hass: HomeAssistant, importer_entry: MockConfigEntry
) -> None:
    """A bad file shows an error on the form instead of failing silently."""
    result = await hass.config_entries.subentries.async_init(
        (importer_entry.entry_id, SUBENTRY_IMPORT), context={"source": SOURCE_USER}
    )
    with _fake_upload("truncated.ics"):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {"calendar": CALENDAR, "file": UPLOAD_ID, "on_existing": "update_if_newer"},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "import_failed"}


async def test_reimport_from_integration_page(
    hass: HomeAssistant, importer_entry: MockConfigEntry
) -> None:
    """Importing the same file again says nothing changed."""
    for expected in ("imported", "nothing_imported"):
        result = await hass.config_entries.subentries.async_init(
            (importer_entry.entry_id, SUBENTRY_IMPORT), context={"source": SOURCE_USER}
        )
        with _fake_upload("mychart_request.ics"):
            result = await hass.config_entries.subentries.async_configure(
                result["flow_id"],
                {
                    "calendar": CALENDAR,
                    "file": UPLOAD_ID,
                    "on_existing": "update_if_newer",
                },
            )
        assert result["reason"] == expected
