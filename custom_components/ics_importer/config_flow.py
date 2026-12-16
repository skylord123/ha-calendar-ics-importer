"""Set up Calendar ICS Importer, change its options, and import from its page."""

import logging
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector
import probatio as vol

from .const import (
    ATTR_ON_EXISTING,
    CONF_ADMIN_ONLY,
    CONF_BACKUPS_TO_KEEP,
    CONF_CALENDAR,
    CONF_FILE,
    CONF_MAX_FILE_SIZE_MB,
    DEFAULT_ADMIN_ONLY,
    DEFAULT_BACKUPS_TO_KEEP,
    DEFAULT_MAX_FILE_SIZE_MB,
    DOMAIN,
    LOCAL_CALENDAR,
    SUBENTRY_IMPORT,
)
from .ics import OnExisting

_LOGGER = logging.getLogger(__name__)

ON_EXISTING_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[mode.value for mode in OnExisting],
        translation_key=ATTR_ON_EXISTING,
        mode=selector.SelectSelectorMode.DROPDOWN,
    )
)


class IcsImporterConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add Calendar ICS Importer."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm adding the integration."""
        if user_input is not None:
            return self.async_create_entry(title="Calendar ICS Importer", data={})
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return IcsImporterOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Offer "Import .ics file" on the integration's page."""
        return {SUBENTRY_IMPORT: ImportFileFlow}


class IcsImporterOptionsFlow(OptionsFlow):
    """Change who can import and how many backups to keep."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_ADMIN_ONLY,
                    default=options.get(CONF_ADMIN_ONLY, DEFAULT_ADMIN_ONLY),
                ): selector.BooleanSelector(),
                vol.Required(
                    CONF_BACKUPS_TO_KEEP,
                    default=options.get(CONF_BACKUPS_TO_KEEP, DEFAULT_BACKUPS_TO_KEEP),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1, max=200, step=1, mode=selector.NumberSelectorMode.BOX
                    )
                ),
                vol.Required(
                    CONF_MAX_FILE_SIZE_MB,
                    default=options.get(
                        CONF_MAX_FILE_SIZE_MB, DEFAULT_MAX_FILE_SIZE_MB
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=100,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="MB",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


class ImportFileFlow(ConfigSubentryFlow):
    """Import an .ics file from the integration's page.

    The flow never creates a subentry: it imports the file and ends with a
    message saying what happened.
    """

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick a calendar and a file, then import."""
        # Imported here to avoid a circular import with the services module.
        from .services import async_read_upload, async_run_import, summarize  # noqa: PLC0415
        from .transaction import resolve_target  # noqa: PLC0415

        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            try:
                target = resolve_target(self.hass, user_input[CONF_CALENDAR])
                data = await async_read_upload(self.hass, user_input[CONF_FILE])
                result, _ = await async_run_import(
                    self.hass,
                    target,
                    data,
                    on_existing=OnExisting(user_input[ATTR_ON_EXISTING]),
                    dry_run=False,
                    user_id=_user_id(self.context.get("user_id")),
                )
            except HomeAssistantError as err:
                _LOGGER.debug("Import from the integration page failed", exc_info=True)
                errors["base"] = "import_failed"
                placeholders["error"] = str(err) or type(err).__name__
            else:
                reason = (
                    "imported" if result.new_text is not None else "nothing_imported"
                )
                return self.async_abort(
                    reason=reason,
                    description_placeholders={
                        "summary": summarize(result),
                        "calendar": target.name,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_CALENDAR): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="calendar", integration=LOCAL_CALENDAR
                    )
                ),
                vol.Required(CONF_FILE): selector.FileSelector(
                    selector.FileSelectorConfig(accept=".ics,text/calendar")
                ),
                vol.Required(
                    ATTR_ON_EXISTING, default=OnExisting.UPDATE_IF_NEWER.value
                ): ON_EXISTING_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="user",
            # The uploaded file is consumed by the attempt, so it is not offered again.
            data_schema=self.add_suggested_values_to_schema(
                schema, {k: v for k, v in (user_input or {}).items() if k != CONF_FILE}
            ),
            errors=errors,
            description_placeholders=placeholders or {"error": ""},
        )


def _user_id(value: object) -> str | None:
    return value if isinstance(value, str) else None
