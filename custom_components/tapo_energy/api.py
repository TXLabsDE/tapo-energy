"""Lean API client for Tapo P110/P115 plugs using KLAP on port 80."""

from __future__ import annotations

import asyncio
import base64
import logging
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from typing import Any, Dict

_LOGGER = logging.getLogger(__name__)
_SUPPRESS_HANDLED_KLAP_403 = ContextVar(
    "tapo_energy_suppress_handled_klap_403", default=False
)


class _HandledKlap403Filter(logging.Filter):
    """Hide only KLAP 403 records produced inside our recovery path."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not _SUPPRESS_HANDLED_KLAP_403.get():
            return True
        message = record.getMessage()
        return not (
            message.startswith("Query failed after successful authentication:")
            and "Response status is 403" in message
        )


logging.getLogger("kasa.transports.klaptransport").addFilter(
    _HandledKlap403Filter()
)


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
            await self._async_connect_locked()

    async def _async_connect_locked(self) -> None:
        """Connect while the caller holds ``_lock``."""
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
            await self._async_disconnect_locked()

    async def _async_disconnect_locked(self) -> None:
        """Close the protocol and clear state while the caller holds ``_lock``."""
        device = self._device
        self._connected = False
        self._device = None
        if device is None:
            return
        protocol = getattr(device, "protocol", None)
        close = getattr(protocol, "close", None)
        if close is not None:
            try:
                await close()
            except Exception as err:
                _LOGGER.debug("Error closing connection to %s: %s", self._host, err)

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

    @staticmethod
    def _is_klap_security_error(err: Exception) -> bool:
        """Return whether python-kasa reported a post-handshake KLAP 403."""
        message = str(err).lower()
        return (
            err.__class__.__name__ == "_RetryableError"
            and "security error" in message
            and "handshake" in message
        )

    async def _query_single_once(
        self, method: str, params: dict | None = None
    ) -> dict:
        request = {method: params or {}}
        token = _SUPPRESS_HANDLED_KLAP_403.set(True)
        try:
            resp = await self._device.protocol.query(request, retry_count=0)
        finally:
            _SUPPRESS_HANDLED_KLAP_403.reset(token)
        result = (resp or {}).get(method) or {}
        return result if isinstance(result, dict) else {}

    async def _query_single(self, method: str, params: dict | None = None) -> dict:
        """Query one method and rebuild the KLAP client once after a 403."""
        try:
            return await self._query_single_once(method, params)
        except Exception as err:
            if not self._is_klap_security_error(err):
                raise
            _LOGGER.debug(
                "KLAP session for %s was rejected while calling %s; "
                "reconnecting and retrying once",
                self._host,
                method,
            )
            await self._async_disconnect_locked()
            await self._async_connect_locked()
            return await self._query_single_once(method, params)

    async def async_refresh(self) -> Dict[str, Dict[str, Any]]:
        await self.async_connect()
        async with self._lock:
            info = await self._query_single("get_device_info")

            dev_id = info.get("device_id") or self._derive_device_id(self._device)
            name = (
                self._decode_nickname(info.get("nickname"))
                or info.get("alias")
                or f"Plug {dev_id}"
            )
            model = info.get("device_model") or "Tapo Plug"
            is_on = bool(info.get("device_on"))

            raw = await self._query_single("get_energy_usage")
            if isinstance(raw.get("energy"), dict):
                raw = raw["energy"]

            def _div1000(val: Any) -> float | None:
                return val / 1000 if isinstance(val, (int, float)) else None

            state = PlugState(
                device_id=dev_id,
                name=name,
                is_on=is_on,
                current_power_w=_div1000(raw.get("current_power")),
                today_energy_kwh=_div1000(raw.get("today_energy")),
                month_energy_kwh=_div1000(raw.get("month_energy")),
                model=model,
                online=True,
            )
            return {"devices": {dev_id: asdict(state)}}

    async def async_set_state(self, device_id: str, on: bool) -> None:
        await self.async_connect()
        async with self._lock:
            await self._query_single(
                "set_device_info", {"device_on": bool(on)}
            )
