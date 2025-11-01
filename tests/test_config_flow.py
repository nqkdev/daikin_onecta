"""Test the daikin_onecta config flow."""
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.components.application_credentials import (
    async_import_client_credential,
)
from homeassistant.components.application_credentials import ClientCredential
try:
    from homeassistant.data_entry_flow import FlowResultType

    RESULT_TYPE_FORM = FlowResultType.FORM
    RESULT_TYPE_MENU = FlowResultType.MENU
except ImportError:  # pragma: no cover - legacy Home Assistant support
    from homeassistant.data_entry_flow import RESULT_TYPE_FORM  # type: ignore[attr-defined]
    from homeassistant.data_entry_flow import RESULT_TYPE_MENU  # type: ignore[attr-defined]
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.daikin_onecta.config_flow import OptionsFlowHandler
from custom_components.daikin_onecta.const import DOMAIN
from custom_components.daikin_onecta.const import DAIKIN_DEVICES
from custom_components.daikin_onecta.const import OAUTH2_AUTHORIZE
from custom_components.daikin_onecta.const import OAUTH2_TOKEN


CLIENT_ID = "emU20GdJDiiUxI_HnFGz69dD"
CLIENT_SECRET = "TNL1ePwnOkf6o2gKiI8InS8nVwTz2G__VYkv6WznzJGUnwLHLTmKYp-7RZc6FA3yS6D0Wgj_snvqsU5H_LPHQA"


@pytest.fixture(autouse=True)
async def setup_credentials(hass: HomeAssistant) -> None:
    """Fixture to setup credentials."""
    assert await async_setup_component(hass, "application_credentials", {})
    await async_import_client_credential(
        hass,
        DOMAIN,
        ClientCredential(CLIENT_ID, CLIENT_SECRET),
        DOMAIN,
    )


async def test_full_flow(
    hass: HomeAssistant,
    hass_client_no_auth,
    aioclient_mock,
    current_request_with_host,
    setup_credentials,
) -> None:
    """Check full flow."""
    assert await async_setup_component(hass, "daikin_onecta", {})

    await async_import_client_credential(hass, DOMAIN, ClientCredential(CLIENT_ID, CLIENT_SECRET))

    result = await hass.config_entries.flow.async_init("daikin_onecta", context={"source": config_entries.SOURCE_USER})
    state = config_entry_oauth2_flow._encode_jwt(
        hass,
        {
            "flow_id": result["flow_id"],
            "redirect_uri": "https://example.com/auth/external/callback",
        },
    )

    assert result["url"] == (
        f"{OAUTH2_AUTHORIZE}?response_type=code&client_id={CLIENT_ID}"
        "&redirect_uri=https://example.com/auth/external/callback"
        f"&state={state}"
        f"&scope=openid+onecta:basic.integration"
    )

    decoded_state = config_entry_oauth2_flow._decode_jwt(hass, state)
    await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"code": "abcd", "state": decoded_state},
    )

    aioclient_mock.post(
        OAUTH2_TOKEN,
        json={
            "refresh_token": "mock-refresh-token",
            "access_token": "mock-access-token",
            "type": "Bearer",
            "expires_in": 60,
        },
    )

    with patch("custom_components.daikin_onecta.async_setup_entry", return_value=True) as mock_setup:
        await hass.config_entries.flow.async_configure(result["flow_id"])

    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert len(mock_setup.mock_calls) == 1

    await hass.async_stop()


async def test_options_flow_general_step(hass: HomeAssistant) -> None:
    """Validate updating general polling settings through the options flow."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    handler = OptionsFlowHandler(entry)
    handler.hass = hass

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][DAIKIN_DEVICES] = {}

    menu = await handler.async_step_init()
    assert menu["type"] == RESULT_TYPE_MENU

    result = await handler.async_step_general(
        {
            "high_scan_interval": 12,
            "low_scan_interval": 45,
            "high_scan_start": datetime.strptime("06:00:00", "%H:%M:%S").time(),
            "low_scan_start": datetime.strptime("23:00:00", "%H:%M:%S").time(),
            "scan_ignore": 40,
        }
    )

    assert result["type"] == RESULT_TYPE_MENU
    assert handler.options["high_scan_interval"] == 12
    assert handler.options["low_scan_interval"] == 45
    assert handler.options["high_scan_start"] == "06:00:00"
    assert handler.options["low_scan_start"] == "23:00:00"
    assert handler.options["scan_ignore"] == 40


async def test_options_flow_device_override(hass: HomeAssistant) -> None:
    """Validate configuring per-device overrides."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    handler = OptionsFlowHandler(entry)
    handler.hass = hass

    hass.data.setdefault(DOMAIN, {})
    device = MagicMock()
    device.name = "Bedroom"
    hass.data[DOMAIN][DAIKIN_DEVICES] = {"device-1": device}

    select_form = await handler.async_step_device_select()
    assert select_form["type"] == RESULT_TYPE_FORM

    device_form = await handler.async_step_device_select({"device": "device-1"})
    assert device_form["type"] == RESULT_TYPE_FORM

    result = await handler.async_step_device(
        {
            "override_enabled": True,
            "high_scan_interval": 25,
            "low_scan_interval": 90,
            "high_scan_start": datetime.strptime("08:30:00", "%H:%M:%S").time(),
            "low_scan_start": datetime.strptime("21:15:00", "%H:%M:%S").time(),
        }
    )

    assert result["type"] == RESULT_TYPE_MENU
    overrides = handler.options["device_overrides"]
    assert overrides["device-1"]["high_scan_interval"] == 25
    assert overrides["device-1"]["low_scan_interval"] == 90
    assert overrides["device-1"]["high_scan_start"] == "08:30:00"
    assert overrides["device-1"]["low_scan_start"] == "21:15:00"
