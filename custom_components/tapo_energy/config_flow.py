"""ConfigFlow + OptionsFlow für die Tapo-Energy-Integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


async def _test_connection(
    hass: HomeAssistant, host: str, username: str, password: str
) -> str:
    """Verbindung testen und die Geräte-ID des Plugs zurückgeben."""
    from .api import TapoEnergyClient

    client = TapoEnergyClient(host, username, password, batch_size=1)
    try:
        data = await client.async_refresh()
        devices = data.get("devices", {})
        if not devices:
            raise RuntimeError("Keine Gerätedaten zurückgegeben")
        # Erster (und einziger) Eintrag: der Plug selbst
        return next(iter(devices))
    finally:
        await client.async_close()


class TapoEnergyConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST]
            username = user_input.get(CONF_USERNAME) or ""
            password = user_input.get(CONF_PASSWORD) or ""

            try:
                device_id = await _test_connection(
                    self.hass, host, username, password
                )
            except Exception as err:
                _LOGGER.warning("Verbindung zu %s fehlgeschlagen: %s", host, err)
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=host,
                    data=user_input,
                )

        data_schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Optional(CONF_USERNAME, default=""): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: ConfigFlow,
    ) -> OptionsFlow:
        return TapoEnergyOptionsFlow(config_entry)


class TapoEnergyOptionsFlow(OptionsFlow):
    def __init__(self, config_entry: ConfigFlow) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options_schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=self._config_entry.options.get(
                        CONF_SCAN_INTERVAL, 30
                    ),
                ): cv.positive_int,
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=options_schema,
        )
