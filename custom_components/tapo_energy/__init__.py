"""Tapo Energy Integration für TP-Link P110/P115.

Liest Leistung und Verbrauch (heute/Monat) über python-kasa aus
(batch_size=1, kein multipleRequest) und stellt zusätzlich einen
Schalter für Ein/Aus bereit.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import UpdateFailed

from .api import TapoEnergyClient
from .const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME, DOMAIN
from .coordinator import TapoEnergyCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Integration einrichten."""
    host = entry.data[CONF_HOST]
    username = entry.data.get(CONF_USERNAME)
    password = entry.data.get(CONF_PASSWORD)
    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, 30)

    client = TapoEnergyClient(
        host,
        username=username,
        password=password,
        batch_size=1,
    )
    coordinator = TapoEnergyCoordinator(
        hass, client, scan_interval_seconds=scan_interval
    )

    try:
        await coordinator.async_config_entry_first_refresh()
    except UpdateFailed as err:
        await client.async_close()
        raise ConfigEntryNotReady(
            f"Verbindung zu {host} fehlgeschlagen: {err}"
        ) from err

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "client": client,
        "coordinator": coordinator,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Scan-Interval aus den Optionen übernehmen
    entry.async_on_unload(entry.add_update_listener(async_update_listener))

    return True


async def async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Wird aufgerufen, wenn die Optionen geändert wurden."""
    coordinator: TapoEnergyCoordinator = hass.data[DOMAIN][entry.entry_id][
        "coordinator"
    ]
    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, 30)
    coordinator.update_interval = timedelta(seconds=scan_interval)
    # Sofort mit neuem Intervall aktualisieren
    await coordinator.async_request_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Integration deinstallieren."""
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS
    )
    if unload_ok:
        client: TapoEnergyClient = hass.data[DOMAIN][entry.entry_id]["client"]
        await client.async_close()
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
