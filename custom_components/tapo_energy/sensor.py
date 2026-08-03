"""Energie-Sensoren für Tapo P110/P115.

Pro Plug: aktuelle Leistung (W), Verbrauch heute (kWh),
Verbrauch diesen Monat (kWh).
"""

from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import TapoEnergyCoordinator

_LOGGER = logging.getLogger(__name__)


class _BasePlugSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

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
    def _raw(self) -> dict:
        return self.coordinator.data.get("devices", {}).get(self._device_id, {})

    @property
    def available(self) -> bool:
        return self._raw.get("online", True)


class PlugCurrentPowerSensor(_BasePlugSensor):
    """Aktuelle Leistung in W."""

    _attr_name = "Leistung"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def unique_id(self) -> str:
        return f"{self._device_id}_current_power"

    @property
    def native_value(self) -> float | None:
        return self._raw.get("current_power_w")


class PlugTodayEnergySensor(_BasePlugSensor):
    """Verbrauch heute in kWh."""

    _attr_name = "Verbrauch heute"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 3

    @property
    def unique_id(self) -> str:
        return f"{self._device_id}_today_energy"

    @property
    def native_value(self) -> float | None:
        return self._raw.get("today_energy_kwh")


class PlugMonthEnergySensor(_BasePlugSensor):
    """Verbrauch diesen Monat in kWh."""

    _attr_name = "Verbrauch Monat"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 3

    @property
    def unique_id(self) -> str:
        return f"{self._device_id}_month_energy"

    @property
    def native_value(self) -> float | None:
        return self._raw.get("month_energy_kwh")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: TapoEnergyCoordinator = hass.data[DOMAIN][entry.entry_id][
        "coordinator"
    ]
    devices = coordinator.data.get("devices", {})

    entities = []
    for device_id in devices:
        entities.extend(
            [
                PlugCurrentPowerSensor(coordinator, device_id),
                PlugTodayEnergySensor(coordinator, device_id),
                PlugMonthEnergySensor(coordinator, device_id),
            ]
        )

    if entities:
        async_add_entities(entities)
    else:
        _LOGGER.warning("Keine Plug-Daten für Sensor-Setup gefunden")
