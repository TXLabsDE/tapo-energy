"""Schalter für Tapo P110/P115 (Ein/Aus)."""

from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import TapoEnergyCoordinator

_LOGGER = logging.getLogger(__name__)


class PlugSwitch(CoordinatorEntity, SwitchEntity):
    _attr_has_entity_name = True
    _attr_name = "Schalter"

    def __init__(
        self,
        coordinator: TapoEnergyCoordinator,
        device_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        raw = self._raw
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device_id)},
            "manufacturer": MANUFACTURER,
            "model": raw.get("model") or "Tapo Plug",
            "name": raw.get("name") or "Tapo Plug",
        }

    @property
    def unique_id(self) -> str:
        return f"{self._device_id}_switch"

    @property
    def _raw(self) -> dict:
        return self.coordinator.data.get("devices", {}).get(self._device_id, {})

    @property
    def available(self) -> bool:
        return self._raw.get("online", True)

    @property
    def is_on(self) -> bool | None:
        return self._raw.get("is_on")

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_state(self._device_id, True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_state(self._device_id, False)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: TapoEnergyCoordinator = hass.data[DOMAIN][entry.entry_id][
        "coordinator"
    ]
    devices = coordinator.data.get("devices", {})

    entities = [PlugSwitch(coordinator, device_id) for device_id in devices]
    if entities:
        async_add_entities(entities)
