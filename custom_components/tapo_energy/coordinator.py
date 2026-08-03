"""DataUpdateCoordinator für die Tapo-Energy-Integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, Optional

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import TapoEnergyClient
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN


class TapoEnergyCoordinator(DataUpdateCoordinator[Dict[str, Any]]):
    def __init__(
        self,
        hass: HomeAssistant,
        client: TapoEnergyClient,
        scan_interval_seconds: Optional[int] = None,
    ) -> None:
        self.client = client
        interval = (
            timedelta(seconds=scan_interval_seconds)
            if scan_interval_seconds
            else DEFAULT_SCAN_INTERVAL
        )
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name=f"{DOMAIN}_coordinator",
            update_interval=interval,
        )

    async def _async_update_data(self) -> Dict[str, Any]:
        try:
            return await self.client.async_refresh()
        except Exception as err:
            raise UpdateFailed(err) from err

    # Wrapper: Plug schalten + sofortiger Refresh
    async def async_set_state(self, device_id: str, on: bool) -> None:
        await self.client.async_set_state(device_id, on)
        await self.async_request_refresh()
