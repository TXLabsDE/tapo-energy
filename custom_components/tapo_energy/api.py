"""Local KLAP and account-authenticated TPAP clients for Tapo P110/P115."""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import logging
import math
import re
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


# Restrict the newly added TPAP path to private IPv4 addresses. The existing
# KLAP path retains its original hostname and port configuration.
_TPAP_NETWORKS = tuple(
    ipaddress.IPv4Network(cidr)
    for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_TPAP_MODELS = re.compile(r"P(?:110|115)(?:\([^()]{1,12}\))?", re.IGNORECASE)
_TPAP_AUTH_ERRORS = (
    "TPAP_CREDENTIALS", "TPAP_AUTH_ATTEMPTS_LIMIT", "TPAP_HASH_MISMATCH"
)


def _tpap_ipv4(host: str) -> str | None:
    try:
        addr = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        return None
    if not any(addr in network for network in _TPAP_NETWORKS):
        return None
    return str(addr)


async def _async_reports_tpap(host: str, port: int) -> bool:
    """Check only the configured local host, without passwords or redirects."""
    address = _tpap_ipv4(host)
    if address is None or port != 80:
        return False

    from aiohttp import ClientError, ClientSession, ClientTimeout

    payload = {"method": "login", "params": {"sub_method": "discover"}}
    try:
        async with ClientSession(timeout=ClientTimeout(total=2), trust_env=False) as session:
            async with session.post(
                f"http://{address}:80/", json=payload, allow_redirects=False
            ) as response:
                if response.status != 200:
                    return False
                raw = bytearray()
                async for chunk in response.content.iter_chunked(4096):
                    if len(raw) + len(chunk) > 16384:
                        return False
                    raw.extend(chunk)
                reply = json.loads(raw)
    except (ClientError, TimeoutError, ValueError):
        return False

    result = reply.get("result") if isinstance(reply, dict) else None
    if not isinstance(result, dict) or reply.get("error_code") != 0:
        return False
    info = result.get("tpap")
    if info is None and not result.get("tpap_preferred"):
        return False
    if (
        not isinstance(info, dict)
        or info.get("port") != 80
        or info.get("tls", 0) != 0
        or not isinstance(info.get("pake"), list)
        or 2 not in info["pake"]
        or 0 in info["pake"]
    ):
        raise RuntimeError("Unsupported TPAP mode: expected local HTTP port 80 and Tapo account login")
    return True


def _import_tapo_client():
    from tapo import ApiClient

    return ApiClient


class _TpapAdapter:
    """Adapt the maintained tapo binding to our single-request data contract."""

    def __init__(self, handler: Any) -> None:
        self._handler = handler

    @classmethod
    async def connect(cls, host: str, username: str, password: str) -> _TpapAdapter:
        loop = asyncio.get_running_loop()
        api_client = await loop.run_in_executor(None, _import_tapo_client)
        client = api_client(username, password, timeout_s=4)
        async with asyncio.timeout(12):
            # The library uses the same energy-plug handler for both models.
            handler = await client.p115(host)
        return cls(handler)

    async def query(self, method: str, params: dict | None = None) -> dict:
        if method == "get_device_info":
            info = await self._handler.get_device_info_json()
            model = info.get("model") or info.get("device_model")
            if (
                not isinstance(model, str)
                or _TPAP_MODELS.fullmatch(model.strip()) is None
                or not isinstance(info.get("device_id"), str)
                or not info["device_id"]
                or not isinstance(info.get("device_on"), bool)
            ):
                raise ValueError("The authenticated device is not a supported P110/P115 plug")
            return info
        if method == "get_energy_usage":
            data = await self._handler.get_energy_usage()
            return data.to_dict()
        if method == "set_device_info" and isinstance((params or {}).get("device_on"), bool):
            await (self._handler.on() if params["device_on"] else self._handler.off())
            return {}
        raise ValueError("Unsupported TPAP operation")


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
        self._transport: str | None = None
        self._tpap: _TpapAdapter | None = None
        self._tpap_auth_failed = False

    async def async_connect(self) -> None:
        async with self._lock:
            await self._async_connect_locked()

    async def _async_connect_locked(self) -> None:
        """Connect while the caller holds ``_lock``."""
        if self._connected and (self._device is not None or self._tpap is not None):
            return
        if self._transport is None and await _async_reports_tpap(self._host, self._port):
            self._transport = "tpap"
        if self._transport == "tpap":
            if self._tpap_auth_failed or not self._username or not self._password:
                raise RuntimeError("Check the Tapo account credentials and reload this plug")
            try:
                self._tpap = await _TpapAdapter.connect(
                    self._host, self._username, self._password
                )
            except Exception as err:
                if any(code in str(err) for code in _TPAP_AUTH_ERRORS):
                    self._tpap_auth_failed = True
                    raise RuntimeError("TPAP account login rejected; check credentials before reloading") from None
                raise RuntimeError("TPAP connection failed") from None
            self._connected = True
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
        self._transport = "klap"

    async def async_close(self) -> None:
        async with self._lock:
            await self._async_disconnect_locked()

    async def _async_disconnect_locked(self) -> None:
        """Close the protocol and clear state while the caller holds ``_lock``."""
        device = self._device
        self._connected = False
        self._device = None
        self._tpap = None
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
        """Query once on TPAP, or preserve the existing one-time KLAP recovery."""
        if self._tpap is not None:
            try:
                return await self._tpap.query(method, params)
            except Exception as err:
                if any(code in str(err) for code in _TPAP_AUTH_ERRORS):
                    self._tpap_auth_failed = True
                await self._async_disconnect_locked()
                # Never retry a write with an unknown outcome.
                raise RuntimeError(f"TPAP request failed: {method}") from None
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
        async with self._lock:
            await self._async_connect_locked()
            info = await self._query_single("get_device_info")

            dev_id = info.get("device_id") or self._derive_device_id(self._device)
            name = (
                self._decode_nickname(info.get("nickname"))
                or info.get("alias")
                or f"Plug {dev_id}"
            )
            model = info.get("device_model") or info.get("model") or "Tapo Plug"
            is_on = bool(info.get("device_on"))

            raw = await self._query_single("get_energy_usage")
            if isinstance(raw.get("energy"), dict):
                raw = raw["energy"]

            def _div1000(val: Any) -> float | None:
                return val / 1000 if type(val) in (int, float) and math.isfinite(val) and val >= 0 else None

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
        async with self._lock:
            await self._async_connect_locked()
            if self._tpap is not None:
                # Addresses can change: do not switch a different authenticated plug.
                info = await self._query_single("get_device_info")
                if info.get("device_id") != device_id:
                    raise RuntimeError("TPAP plug identity changed; switch was not sent")
            await self._query_single("set_device_info", {"device_on": bool(on)})
