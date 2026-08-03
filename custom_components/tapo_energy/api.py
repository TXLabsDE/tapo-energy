"""Schlanke API-Schicht für Tapo P110/P115 (KLAP, Port 80).

Verbindet über python-kasa, fragt aber nur gezielt einzelne Methoden ab
(statt device.update(), das einen kompletten Abfrage-Zyklus anstößt):
  - get_device_info  -> is_on, Name, Modell, Geräte-ID
  - get_energy_usage -> aktuelle Leistung (W) + Verbrauch heute/Monat (kWh)
  - set_device_info  -> Ein/Aus

Dadurch wird weder multipleRequest noch ein voller update()-Zyklus
gesendet. Der Verbindungstyp wird explizit als KLAP auf Port 80 gesetzt;
ohne diese Angabe wählt python-kasa den Legacy-XOR-Transport auf Port
9999, den die P110/P115-Firmware nicht mehr bedient.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import asdict, dataclass
from typing import Any, Dict

# Debug-Logger auskommentiert (HACS/Release) – zum Reaktivieren entfernen.
# import logging
# _LOGGER = logging.getLogger(__name__)


def _import_kasa():
    from kasa import Device  # type: ignore
    from kasa.deviceconfig import (
        Credentials,
        DeviceConfig,
        DeviceConnectionParameters,
        DeviceEncryptionType,
        DeviceFamily,
    )

    return (
        Device,
        DeviceConfig,
        Credentials,
        DeviceConnectionParameters,
        DeviceEncryptionType,
        DeviceFamily,
    )


@dataclass
class PlugState:
    device_id: str
    name: str
    is_on: bool
    current_power_w: float | None
    today_energy_kwh: float | None
    month_energy_kwh: float | None
    model: str | None = None
    online: bool = True


class TapoEnergyClient:
    def __init__(
        self,
        host: str,
        username: str | None = None,
        password: str | None = None,
        batch_size: int = 1,
        port: int = 80,
    ) -> None:
        self._host = host
        self._username = username
        self._password = password
        self._batch_size = batch_size
        self._port = port
        self._lock = asyncio.Lock()
        self._device: Any = None
        self._connected = False

    async def async_connect(self) -> None:
        async with self._lock:
            if self._connected and self._device is not None:
                return
            loop = asyncio.get_running_loop()
            (
                Device,
                DeviceConfig,
                Credentials,
                DeviceConnectionParameters,
                DeviceEncryptionType,
                DeviceFamily,
            ) = await loop.run_in_executor(None, _import_kasa)
            creds = (
                Credentials(self._username, self._password)
                if self._username
                else None
            )
            # Explizit KLAP-Transport auf Port 80 erzwingen.
            config = DeviceConfig(
                host=self._host,
                credentials=creds,
                batch_size=self._batch_size,
                port_override=self._port,
                connection_type=DeviceConnectionParameters(
                    device_family=DeviceFamily.SmartTapoPlug,
                    encryption_type=DeviceEncryptionType.Klap,
                    https=False,
                    http_port=self._port,
                ),
            )
            self._device = await Device.connect(config=config)
            if self._device is None:
                raise RuntimeError(f"Cannot connect to plug at {self._host}")
            self._connected = True

    async def async_close(self) -> None:
        async with self._lock:
            self._connected = False
            self._device = None

    @staticmethod
    def _derive_device_id(dev: Any) -> str:
        for attr in ("device_id", "id", "mac", "alias", "host"):
            val = getattr(dev, attr, None)
            if val:
                return str(val)
        return hex(id(dev))

    @staticmethod
    def _decode_nickname(nickname: Any) -> str | None:
        if not nickname:
            return None
        try:
            return base64.b64decode(str(nickname)).decode("utf-8", "replace")
        except Exception:
            return str(nickname)

    async def _query_single(self, method: str, params: dict | None = None) -> dict:
        """Eine einzelne Methode abfragen (kein multipleRequest)."""
        request = {method: params or {}}
        resp = await self._device.protocol.query(request, retry_count=0)
        result = (resp or {}).get(method) or {}
        return result if isinstance(result, dict) else {}

    async def async_refresh(self) -> Dict[str, Dict[str, Any]]:
        await self.async_connect()
        async with self._lock:
            info = await self._query_single("get_device_info")
            # _LOGGER.debug("get_device_info %s -> %s", self._host, info)

            dev_id = info.get("device_id") or self._derive_device_id(self._device)
            name = (
                self._decode_nickname(info.get("nickname"))
                or info.get("alias")
                or f"Plug {dev_id}"
            )
            model = info.get("device_model") or "Tapo Plug"
            is_on = bool(info.get("device_on"))

            raw = await self._query_single("get_energy_usage")
            # _LOGGER.debug("get_energy_usage %s -> %s", self._host, raw)
            if isinstance(raw.get("energy"), dict):
                raw = raw["energy"]

            def _div1000(val: Any) -> float | None:
                return val / 1000 if isinstance(val, (int, float)) else None

            current_w = _div1000(raw.get("current_power"))
            today_kwh = _div1000(raw.get("today_energy"))
            month_kwh = _div1000(raw.get("month_energy"))

            state = PlugState(
                device_id=dev_id,
                name=name,
                is_on=is_on,
                current_power_w=current_w,
                today_energy_kwh=today_kwh,
                month_energy_kwh=month_kwh,
                model=model,
                online=True,
            )
            return {"devices": {dev_id: asdict(state)}}

    async def async_set_state(self, device_id: str, on: bool) -> None:
        async with self._lock:
            if self._device is None:
                raise RuntimeError("Not connected")
            # _LOGGER.debug("set_device_info %s -> device_on=%s", self._host, on)
            await self._device.protocol.query(
                {"set_device_info": {"device_on": bool(on)}}, retry_count=0
            )
