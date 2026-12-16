"""Serve the bundled dashboard card and register it as a dashboard resource."""

from contextlib import suppress
import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant
from homeassistant.loader import async_get_integration

from .const import CARD_FILENAME, CARD_URL_BASE, DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_PATH = Path(__file__).parent / "frontend" / CARD_FILENAME
CARD_URL = f"{CARD_URL_BASE}/{CARD_FILENAME}"


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and make sure dashboards load it."""
    if not await hass.async_add_executor_job(CARD_PATH.is_file):
        _LOGGER.warning(
            "The dashboard card is missing from %s; was the integration fully installed?",
            CARD_PATH,
        )
        return
    # RuntimeError: already registered by an earlier setup in this run.
    with suppress(RuntimeError):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(CARD_PATH), cache_headers=True)]
        )

    integration = await async_get_integration(hass, DOMAIN)
    url = f"{CARD_URL}?v={integration.version}"

    async def _register(_: Event | None = None) -> None:
        if "frontend" not in hass.config.components:
            return
        try:
            await _async_add_resource(hass, url)
        except Exception:
            _LOGGER.exception(
                "Could not add the card as a dashboard resource; loading it on every page instead"
            )
            add_extra_js_url(hass, url)

    if hass.state is CoreState.running:
        await _register()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _register)


async def _async_add_resource(hass: HomeAssistant, url: str) -> None:
    """Add or update our entry in the dashboard resources (storage mode)."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA  # noqa: PLC0415
    from homeassistant.components.lovelace.resources import ResourceStorageCollection  # noqa: PLC0415

    lovelace = hass.data.get(LOVELACE_DATA)
    mode = (
        getattr(lovelace, "resource_mode", getattr(lovelace, "mode", None))
        if lovelace
        else None
    )
    if lovelace is None or mode != "storage":
        # YAML-mode dashboards can't be changed from here, so load the card
        # on every page. The README explains how to add it to YAML instead.
        add_extra_js_url(hass, url)
        return
    resources = lovelace.resources
    if not isinstance(resources, ResourceStorageCollection):
        add_extra_js_url(hass, url)
        return
    await resources.async_get_info()
    mine = [
        item
        for item in resources.async_items()
        if str(item.get("url", "")).split("?")[0] == CARD_URL
    ]
    if not mine:
        await resources.async_create_item({"res_type": "module", "url": url})
        return
    first, *duplicates = mine
    if first.get("url") != url:
        await resources.async_update_item(
            first["id"], {"res_type": "module", "url": url}
        )
    for item in duplicates:
        await resources.async_delete_item(item["id"])


async def async_remove_card(hass: HomeAssistant) -> None:
    """Remove our dashboard resource when the integration is removed."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA  # noqa: PLC0415
    from homeassistant.components.lovelace.resources import ResourceStorageCollection  # noqa: PLC0415

    lovelace = hass.data.get(LOVELACE_DATA)
    mode = (
        getattr(lovelace, "resource_mode", getattr(lovelace, "mode", None))
        if lovelace
        else None
    )
    if lovelace is None or mode != "storage":
        return
    resources = lovelace.resources
    if not isinstance(resources, ResourceStorageCollection):
        return
    await resources.async_get_info()
    for item in resources.async_items():
        if str(item.get("url", "")).split("?")[0] == CARD_URL:
            await resources.async_delete_item(item["id"])
