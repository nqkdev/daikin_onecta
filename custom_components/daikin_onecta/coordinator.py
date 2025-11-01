"""Coordinator for Daikin Onecta integration."""
from __future__ import annotations

import logging
import random
from datetime import datetime
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DAIKIN_API
from .const import DAIKIN_DEVICES
from .const import DOMAIN
from .device import DaikinOnectaDevice

_LOGGER = logging.getLogger(__name__)


class OnectaDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from the API."""

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Initialize."""
        self.options = config_entry.options

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=self.determine_update_interval(hass),
        )

        _LOGGER.info(
            "Daikin coordinator initialized with %s interval.",
            self.update_interval,
        )

    def scan_ignore(self):
        return self.options.get("scan_ignore", 30)

    async def _async_update_data(self):
        _LOGGER.debug("Daikin coordinator start _async_update_data.")

        daikin_api = self.hass.data[DOMAIN][DAIKIN_API]
        devices = self.hass.data[DOMAIN][DAIKIN_DEVICES]
        scan_ignore_value = self.scan_ignore()

        if (datetime.now() - daikin_api._last_patch_call).total_seconds() < scan_ignore_value:
            self.update_interval = timedelta(seconds=scan_ignore_value)
            _LOGGER.debug(
                "API UPDATE skipped (just updated from UI)",
            )
        else:
            daikin_api.json_data = await daikin_api.getCloudDeviceDetails()
            for dev_data in daikin_api.json_data or []:
                if dev_data["id"] in devices:
                    devices[dev_data["id"]].setJsonData(dev_data)
                else:
                    device = DaikinOnectaDevice(dev_data, daikin_api)
                    devices[dev_data["id"]] = device

            self.update_interval = self.determine_update_interval(self.hass)

        _LOGGER.debug(
            "Daikin coordinator finished _async_update_data, next interval %s.",
            self.update_interval,
        )

    def update_settings(self, config_entry: ConfigEntry):
        _LOGGER.debug("Daikin coordinator updating settings.")
        self.options = config_entry.options
        self.update_interval = self.determine_update_interval(self.hass)
        _LOGGER.info("Daikin coordinator changed interval to '%s'", self.update_interval)

    def determine_update_interval(self, hass: HomeAssistant):
        scan_interval = None
        now = datetime.now().time()
        default_options = self._resolve_scan_options()
        device_overrides: dict[str, dict] = self.options.get("device_overrides", {})

        domain_data = hass.data.get(DOMAIN, {})
        devices = domain_data.get(DAIKIN_DEVICES, {})

        scan_options: list[dict] = []
        if devices:
            for device_id in devices:
                scan_options.append(self._resolve_scan_options(device_overrides.get(device_id)))
        else:
            scan_options.append(default_options)

        for device_id, override in device_overrides.items():
            if device_id not in devices:
                scan_options.append(self._resolve_scan_options(override))

        for options in scan_options:
            current_interval = options["low_scan_interval"] * 60
            high_scan_interval = options["high_scan_interval"] * 60
            hs = datetime.strptime(options["high_scan_start"], "%H:%M:%S").time()
            ls_datetime = datetime.strptime(options["low_scan_start"], "%H:%M:%S")
            ls = ls_datetime.time()

            if self.in_between(now, hs, ls):
                current_interval = high_scan_interval
            else:
                if self.in_between(now, ls, (ls_datetime + timedelta(seconds=high_scan_interval)).time()):
                    current_interval = random.randint(60, int(current_interval))

            if scan_interval is None or current_interval < scan_interval:
                scan_interval = current_interval

        if scan_interval is None:
            scan_interval = default_options["low_scan_interval"] * 60

        # When we hit our daily rate limit we check the retry_after which is the amount of seconds
        # we have to wait before we can make a call again
        daikin_api = hass.data[DOMAIN][DAIKIN_API]
        if daikin_api.rate_limits["remaining_day"] == 0:
            scan_interval = max(daikin_api.rate_limits["retry_after"] + 60, scan_interval)

        return timedelta(seconds=scan_interval)

    def _resolve_scan_options(self, overrides: dict | None = None) -> dict:
        """Build a scan configuration from defaults and overrides."""
        options = {
            "high_scan_interval": self.options.get("high_scan_interval", 10),
            "low_scan_interval": self.options.get("low_scan_interval", 30),
            "high_scan_start": self.options.get("high_scan_start", "07:00:00"),
            "low_scan_start": self.options.get("low_scan_start", "22:00:00"),
        }

        if overrides:
            options = options | overrides

        return options

    def in_between(self, now, start, end):
        if start <= end:
            return start <= now < end
        else:
            return start <= now or now < end
