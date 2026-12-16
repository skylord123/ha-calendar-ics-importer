"""Fixtures for Calendar ICS Importer tests."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant, ServiceResponse
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ics_importer.const import DOMAIN

CALENDAR = "calendar.dev_calendar"
FIXTURES = Path(__file__).parent / "fixtures" / "ics"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom integrations from this repository."""


@pytest.fixture(autouse=True)
def isolated_config_dir(hass: HomeAssistant, tmp_path: Path) -> None:
    """Give each test its own config folder, so calendar files don't leak."""
    config_dir = tmp_path / "config"
    (config_dir / ".storage").mkdir(parents=True)
    hass.config.config_dir = str(config_dir)


@pytest.fixture
async def local_calendar(hass: HomeAssistant) -> MockConfigEntry:
    """Set up a Local Calendar named Dev Calendar."""
    await hass.config.async_set_time_zone("America/Denver")
    entry = MockConfigEntry(
        domain="local_calendar",
        data={"calendar_name": "Dev Calendar", "storage_key": "dev_calendar"},
        title="Dev Calendar",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def importer_entry(
    hass: HomeAssistant, local_calendar: MockConfigEntry, tmp_path: Path
) -> MockConfigEntry:
    """Set up Calendar ICS Importer, with tmp_path readable by the path field."""
    hass.config.allowlist_external_dirs = {str(tmp_path), str(FIXTURES)}
    entry = MockConfigEntry(domain=DOMAIN, title="Calendar ICS Importer", data={})
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, "http", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


type ImportCall = Callable[..., Awaitable[ServiceResponse]]


@pytest.fixture
def import_ics(hass: HomeAssistant) -> ImportCall:
    """Call ics_importer.import_ics with a fixture file and return the response."""

    async def _call(
        name: str, calendar: str = CALENDAR, **data: Any
    ) -> ServiceResponse:
        return await hass.services.async_call(
            DOMAIN,
            "import_ics",
            {"entity_id": calendar, "path": str(FIXTURES / name), **data},
            blocking=True,
            return_response=True,
        )

    return _call
