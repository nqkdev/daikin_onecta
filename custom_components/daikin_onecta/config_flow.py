"""Config flow for the Daikin platform."""
import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers.selector import NumberSelector
from homeassistant.helpers.selector import NumberSelectorConfig
from homeassistant.helpers.selector import SelectSelector
from homeassistant.helpers.selector import SelectSelectorConfig
from homeassistant.helpers.selector import TimeSelector

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Config flow options handler for daikin_onecta ."""

    def __init__(self, config_entry):
        """Initialize HACS options flow."""
        self.config_entry = config_entry
        self.options = dict(config_entry.options)
        self._selected_device: str | None = None

    def _get_device_map(self) -> dict[str, str]:
        """Return mapping of device id to human readable name."""
        device_map: dict[str, str] = {}
        domain_data = self.hass.data.get(DOMAIN, {})
        devices = domain_data.get("daikin_devices", {})
        for device_id, device in devices.items():
            name = getattr(device, "name", device_id)
            device_map[device_id] = name

        overrides: dict[str, dict] = self.options.get("device_overrides", {})
        for device_id in overrides:
            device_map.setdefault(device_id, device_id)

        return device_map

    def _default_options(self) -> dict[str, Any]:
        return {
            "high_scan_interval": self.options.get("high_scan_interval", 10),
            "low_scan_interval": self.options.get("low_scan_interval", 30),
            "high_scan_start": self.options.get("high_scan_start", "07:00:00"),
            "low_scan_start": self.options.get("low_scan_start", "22:00:00"),
            "scan_ignore": self.options.get("scan_ignore", 30),
        }

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Entry point for the options flow."""
        return self.async_show_menu(
            step_id="init",
            menu_options={
                "general": "general",
                "device_select": "device_select",
                "finish": "finish",
            },
        )

    async def async_step_general(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Configure global polling settings."""
        defaults = self._default_options()
        errors: dict[str, str] = {}

        if user_input is not None:
            self.options.update(
                {
                    "high_scan_interval": user_input["high_scan_interval"],
                    "low_scan_interval": user_input["low_scan_interval"],
                    "high_scan_start": user_input["high_scan_start"].strftime("%H:%M:%S"),
                    "low_scan_start": user_input["low_scan_start"].strftime("%H:%M:%S"),
                    "scan_ignore": user_input["scan_ignore"],
                }
            )
            return await self.async_step_init()

        data_schema = vol.Schema(
            {
                vol.Required("high_scan_interval", default=defaults["high_scan_interval"]): NumberSelector(
                    NumberSelectorConfig(min=5, max=240, step=1),
                ),
                vol.Required("low_scan_interval", default=defaults["low_scan_interval"]): NumberSelector(
                    NumberSelectorConfig(min=10, max=240, step=1),
                ),
                vol.Required(
                    "high_scan_start",
                    default=datetime.strptime(defaults["high_scan_start"], "%H:%M:%S").time(),
                ): TimeSelector(),
                vol.Required(
                    "low_scan_start",
                    default=datetime.strptime(defaults["low_scan_start"], "%H:%M:%S").time(),
                ): TimeSelector(),
                vol.Required("scan_ignore", default=defaults["scan_ignore"]): NumberSelector(
                    NumberSelectorConfig(min=20, max=300, step=1),
                ),
            }
        )

        return self.async_show_form(step_id="general", data_schema=data_schema, errors=errors)

    async def async_step_device_select(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Select a device for configuring overrides."""
        device_map = self._get_device_map()
        if not device_map:
            return self.async_show_form(
                step_id="device_select",
                data_schema=vol.Schema({}),
                errors={"base": "no_devices"},
            )

        if user_input is not None:
            self._selected_device = user_input["device"]
            return await self.async_step_device()

        options = [
            {"value": device_id, "label": name}
            for device_id, name in sorted(device_map.items(), key=lambda item: item[1])
        ]

        data_schema = vol.Schema(
            {
                vol.Required("device"): SelectSelector(
                    SelectSelectorConfig(options=options, translation_key="device"),
                )
            }
        )

        return self.async_show_form(step_id="device_select", data_schema=data_schema)

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Configure overrides for the selected device."""
        device_id = self._selected_device
        if device_id is None:
            return await self.async_step_init()

        overrides: dict[str, dict[str, Any]] = self.options.setdefault("device_overrides", {})
        current_override = overrides.get(device_id, {})
        defaults = self._default_options()

        default_high_start = datetime.strptime(
            current_override.get("high_scan_start", defaults["high_scan_start"]), "%H:%M:%S"
        ).time()
        default_low_start = datetime.strptime(
            current_override.get("low_scan_start", defaults["low_scan_start"]), "%H:%M:%S"
        ).time()

        if user_input is not None:
            if user_input["override_enabled"]:
                overrides[device_id] = {
                    "high_scan_interval": user_input["high_scan_interval"],
                    "low_scan_interval": user_input["low_scan_interval"],
                    "high_scan_start": user_input["high_scan_start"].strftime("%H:%M:%S"),
                    "low_scan_start": user_input["low_scan_start"].strftime("%H:%M:%S"),
                }
            else:
                overrides.pop(device_id, None)

            return await self.async_step_init()

        data_schema = vol.Schema(
            {
                vol.Required("override_enabled", default=bool(current_override)): bool,
                vol.Required(
                    "high_scan_interval",
                    default=current_override.get("high_scan_interval", defaults["high_scan_interval"]),
                ): NumberSelector(NumberSelectorConfig(min=5, max=240, step=1)),
                vol.Required(
                    "low_scan_interval",
                    default=current_override.get("low_scan_interval", defaults["low_scan_interval"]),
                ): NumberSelector(NumberSelectorConfig(min=10, max=240, step=1)),
                vol.Required("high_scan_start", default=default_high_start): TimeSelector(),
                vol.Required("low_scan_start", default=default_low_start): TimeSelector(),
            }
        )

        device_map = self._get_device_map()
        description_placeholders = {"name": device_map.get(device_id, device_id)}

        return self.async_show_form(
            step_id="device",
            data_schema=data_schema,
            description_placeholders=description_placeholders,
        )

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Persist the updated options."""
        return self.async_create_entry(title="", data=self.options)

    async def _update_options(self):
        """Update config entry options."""
        return self.async_create_entry(title="", data=self.options)


class FlowHandler(
    config_entry_oauth2_flow.AbstractOAuth2FlowHandler,
    domain=DOMAIN,
):
    """Handle a config flow."""

    """See https://developers.home-assistant.io/docs/core/platform/application_credentials/ """
    """ https://developer.cloud.daikineurope.com/docs/b0dffcaa-7b51-428a-bdff-a7c8a64195c0/getting_started """
    VERSION = 1
    DOMAIN = DOMAIN
    CONNECTION_CLASS = config_entries.CONN_CLASS_CLOUD_POLL

    @property
    def extra_authorize_data(self) -> dict[str, str]:
        """Extra data that needs to be appended to the authorize url."""
        return {"scope": "openid onecta:basic.integration"}

    async def async_oauth_create_entry(self, data: dict) -> FlowResult:
        """Create an oauth config entry or update existing entry for reauth."""
        existing_entry = await self.async_set_unique_id(DOMAIN)
        if existing_entry:
            self.hass.config_entries.async_update_entry(existing_entry, data=data)
            await self.hass.config_entries.async_reload(existing_entry.entry_id)
            return self.async_abort(reason="reauth_successful")

        return await super().async_oauth_create_entry(data)

    async def async_step_user(self, user_input: dict | None = None) -> FlowResult:
        """Handle a flow start."""
        await self.async_set_unique_id(DOMAIN)

        if self.source != config_entries.SOURCE_REAUTH and self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        return await super().async_step_user(user_input)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> FlowResult:
        """Perform reauth upon an API authentication error."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Dialog that informs the user that reauth is required."""
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_user()

    @property
    def logger(self) -> logging.Logger:
        """Return logger."""
        return logging.getLogger(__name__)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowHandler:
        """Options callback for AccuWeather."""
        return OptionsFlowHandler(config_entry)
