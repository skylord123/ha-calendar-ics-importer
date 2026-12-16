"""The import_ics and undo_last_import actions."""

from pathlib import Path
from typing import Any

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.service import async_extract_entity_ids
from homeassistant.util.hass_dict import HassKey
import probatio as vol

from .const import (
    ATTR_DRY_RUN,
    ATTR_FILE_ID,
    ATTR_ON_EXISTING,
    ATTR_PATH,
    CONF_ADMIN_ONLY,
    CONF_BACKUPS_TO_KEEP,
    CONF_MAX_FILE_SIZE_MB,
    DEFAULT_ADMIN_ONLY,
    DEFAULT_BACKUPS_TO_KEEP,
    DEFAULT_MAX_FILE_SIZE_MB,
    DOMAIN,
    LOCAL_CALENDAR,
    SERVICE_IMPORT_ICS,
    SERVICE_UNDO_LAST_IMPORT,
)
from .ics import ImportResult, OnExisting
from .ics.errors import IcsImportError, TargetCalendarError, VerificationError
from .transaction import CalendarTarget, Importer, resolve_target

DATA_IMPORTER: HassKey[Importer] = HassKey(DOMAIN)

IMPORT_SCHEMA = vol.All(
    cv.make_entity_service_schema(
        {
            vol.Exclusive(ATTR_FILE_ID, "source"): cv.string,
            vol.Exclusive(ATTR_PATH, "source"): cv.string,
            vol.Optional(
                ATTR_ON_EXISTING, default=OnExisting.UPDATE_IF_NEWER.value
            ): vol.In([mode.value for mode in OnExisting]),
            vol.Optional(ATTR_DRY_RUN, default=False): cv.boolean,
        }
    ),
    cv.has_at_least_one_key(ATTR_FILE_ID, ATTR_PATH),
)
UNDO_SCHEMA = cv.make_entity_service_schema({})


def get_options(hass: HomeAssistant) -> dict[str, Any]:
    """Return the integration's options, with defaults."""
    options: dict[str, Any] = {
        CONF_ADMIN_ONLY: DEFAULT_ADMIN_ONLY,
        CONF_BACKUPS_TO_KEEP: DEFAULT_BACKUPS_TO_KEEP,
        CONF_MAX_FILE_SIZE_MB: DEFAULT_MAX_FILE_SIZE_MB,
    }
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            options.update(entry.options)
            break
    return options


async def async_check_permission(hass: HomeAssistant, call: ServiceCall) -> None:
    """Refuse non-admin users when imports are limited to admins."""
    if not get_options(hass)[CONF_ADMIN_ONLY] or call.context.user_id is None:
        return
    user = await hass.auth.async_get_user(call.context.user_id)
    if user is None or not user.is_admin:
        raise Unauthorized(context=call.context, permission=POLICY_CONTROL)


async def _async_single_target(
    hass: HomeAssistant, call: ServiceCall
) -> CalendarTarget:
    registry = er.async_get(hass)
    entity_ids = sorted(
        entity_id
        for entity_id in await async_extract_entity_ids(call)
        if entity_id.startswith("calendar.")
        and (entry := registry.async_get(entity_id)) is not None
        and entry.platform == LOCAL_CALENDAR
    )
    if len(entity_ids) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="one_calendar"
        )
    return resolve_target(hass, entity_ids[0])


def _read_upload(hass: HomeAssistant, file_id: str) -> bytes:
    with process_uploaded_file(hass, file_id) as path:
        return path.read_bytes()


async def async_read_upload(hass: HomeAssistant, file_id: str) -> bytes:
    """Read (and consume) an uploaded file."""
    try:
        return await hass.async_add_executor_job(_read_upload, hass, file_id)
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="upload_not_found"
        ) from err


async def _async_read_source(hass: HomeAssistant, call: ServiceCall) -> bytes:
    if file_id := call.data.get(ATTR_FILE_ID):
        return await async_read_upload(hass, file_id)
    path = call.data[ATTR_PATH]
    if not hass.config.is_allowed_path(path):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="path_not_allowed",
            translation_placeholders={"path": path},
        )
    try:
        return await hass.async_add_executor_job(Path(path).read_bytes)
    except OSError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="path_not_found",
            translation_placeholders={"path": path},
        ) from err


async def async_run_import(
    hass: HomeAssistant,
    target: CalendarTarget,
    data: bytes,
    *,
    on_existing: OnExisting,
    dry_run: bool,
    user_id: str | None,
) -> tuple[ImportResult, str | None]:
    """Run an import, turning import errors into Home Assistant errors."""
    options = get_options(hass)
    try:
        return await hass.data[DATA_IMPORTER].async_import(
            target,
            data,
            on_existing=on_existing,
            dry_run=dry_run,
            max_bytes=int(options[CONF_MAX_FILE_SIZE_MB]) * 1024 * 1024,
            backups_to_keep=int(options[CONF_BACKUPS_TO_KEEP]),
            user_id=user_id,
        )
    except (VerificationError, TargetCalendarError) as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key=err.key
        ) from err
    except IcsImportError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key=err.key,
            translation_placeholders=err.placeholders or None,
        ) from err


def summarize(result: ImportResult) -> str:
    """Return a short summary such as "2 added, 1 updated"."""
    data = result.as_dict()
    parts = [
        f"{data[key]} {label}"
        for key, label in (
            ("added", "added"),
            ("updated", "updated"),
            ("cancelled", "cancelled"),
            ("skipped", "skipped"),
        )
        if data[key]
    ]
    text = ", ".join(parts) or "nothing to import"
    if warnings := len(result.warnings):
        text += f" · {warnings} warning{'s' if warnings != 1 else ''}"
    return text


async def _async_handle_import(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    await async_check_permission(hass, call)
    target = await _async_single_target(hass, call)
    data = await _async_read_source(hass, call)
    dry_run = call.data[ATTR_DRY_RUN]
    result, import_id = await async_run_import(
        hass,
        target,
        data,
        on_existing=OnExisting(call.data[ATTR_ON_EXISTING]),
        dry_run=dry_run,
        user_id=call.context.user_id,
    )
    if not call.return_response:
        return None
    return {
        "calendar": target.entity_id,
        "dry_run": dry_run,
        **result.as_dict(),
        "import_id": import_id,
    }


async def _async_handle_undo(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    await async_check_permission(hass, call)
    target = await _async_single_target(hass, call)
    options = get_options(hass)
    record = await hass.data[DATA_IMPORTER].async_undo(
        target, int(options[CONF_BACKUPS_TO_KEEP])
    )
    if not call.return_response:
        return None
    return {
        "calendar": target.entity_id,
        "import_id": record.import_id,
        "restored": True,
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.data[DATA_IMPORTER] = Importer(hass)
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_ICS,
        _async_handle_import,
        schema=IMPORT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UNDO_LAST_IMPORT,
        _async_handle_undo,
        schema=UNDO_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
