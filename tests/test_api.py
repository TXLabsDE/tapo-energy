"""Tests for the Tapo Energy API client."""

from __future__ import annotations

import importlib.util
import logging
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

_API_PATH = (
    Path(__file__).parents[1] / "custom_components" / "tapo_energy" / "api.py"
)
_SPEC = importlib.util.spec_from_file_location("tapo_energy_api", _API_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_API_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _API_MODULE
_SPEC.loader.exec_module(_API_MODULE)
TapoEnergyClient = _API_MODULE.TapoEnergyClient


class _RecordHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class _RetryableError(Exception):
    """Stand-in for python-kasa's private retryable exception."""


class _FakeProtocol:
    def __init__(self, responses: list[object]) -> None:
        self.query = AsyncMock(side_effect=responses)
        self.close = AsyncMock()


class _FakeDevice:
    def __init__(self, protocol: _FakeProtocol) -> None:
        self.protocol = protocol


class TapoEnergyClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_handled_klap_403_record_is_suppressed(self) -> None:
        logger = logging.getLogger("kasa.transports.klaptransport")
        handler = _RecordHandler()
        old_level = logger.level
        logger.setLevel(logging.ERROR)
        logger.addHandler(handler)
        try:
            async def query(*args, **kwargs):
                logger.error(
                    "Query failed after successful authentication: "
                    "Host is 192.0.2.1, Response status is 403"
                )
                return {"get_device_info": {"device_id": "plug-1"}}

            client = TapoEnergyClient("192.0.2.1")
            protocol = _FakeProtocol([])
            protocol.query = AsyncMock(side_effect=query)
            client._device = _FakeDevice(protocol)

            await client._query_single_once("get_device_info")

            self.assertEqual(handler.records, [])
        finally:
            logger.removeHandler(handler)
            logger.setLevel(old_level)

    async def test_unrelated_kasa_error_is_not_suppressed(self) -> None:
        logger = logging.getLogger("kasa.transports.klaptransport")
        handler = _RecordHandler()
        old_level = logger.level
        logger.setLevel(logging.ERROR)
        logger.addHandler(handler)
        try:
            async def query(*args, **kwargs):
                logger.error("Unexpected KLAP transport failure")
                return {"get_device_info": {"device_id": "plug-1"}}

            client = TapoEnergyClient("192.0.2.1")
            protocol = _FakeProtocol([])
            protocol.query = AsyncMock(side_effect=query)
            client._device = _FakeDevice(protocol)

            await client._query_single_once("get_device_info")

            self.assertEqual(len(handler.records), 1)
            self.assertEqual(
                handler.records[0].getMessage(),
                "Unexpected KLAP transport failure",
            )
        finally:
            logger.removeHandler(handler)
            logger.setLevel(old_level)

    async def test_security_error_reconnects_and_retries_once(self) -> None:
        client = TapoEnergyClient("192.0.2.1")
        old_protocol = _FakeProtocol(
            [_RetryableError("Got a security error after handshake completed")]
        )
        new_protocol = _FakeProtocol(
            [{"get_device_info": {"device_id": "plug-1"}}]
        )
        client._device = _FakeDevice(old_protocol)
        client._connected = True

        async def reconnect() -> None:
            client._device = _FakeDevice(new_protocol)
            client._connected = True

        client._async_connect_locked = AsyncMock(side_effect=reconnect)

        result = await client._query_single("get_device_info")

        self.assertEqual(result, {"device_id": "plug-1"})
        old_protocol.close.assert_awaited_once()
        client._async_connect_locked.assert_awaited_once()
        new_protocol.query.assert_awaited_once_with(
            {"get_device_info": {}}, retry_count=0
        )

    async def test_non_security_error_is_not_retried(self) -> None:
        client = TapoEnergyClient("192.0.2.1")
        protocol = _FakeProtocol([TimeoutError("timed out")])
        client._device = _FakeDevice(protocol)
        client._connected = True
        client._async_connect_locked = AsyncMock()

        with self.assertRaises(TimeoutError):
            await client._query_single("get_device_info")

        client._async_connect_locked.assert_not_awaited()
        protocol.close.assert_not_awaited()

    async def test_second_security_error_is_not_retried_again(self) -> None:
        client = TapoEnergyClient("192.0.2.1")
        old_protocol = _FakeProtocol(
            [_RetryableError("Got a security error after handshake completed")]
        )
        new_protocol = _FakeProtocol(
            [_RetryableError("Got a security error after handshake completed")]
        )
        client._device = _FakeDevice(old_protocol)
        client._connected = True

        async def reconnect() -> None:
            client._device = _FakeDevice(new_protocol)
            client._connected = True

        client._async_connect_locked = AsyncMock(side_effect=reconnect)

        with self.assertRaises(_RetryableError):
            await client._query_single("get_device_info")

        client._async_connect_locked.assert_awaited_once()
        self.assertEqual(new_protocol.query.await_count, 1)

    async def test_close_releases_protocol(self) -> None:
        client = TapoEnergyClient("192.0.2.1")
        protocol = _FakeProtocol([])
        client._device = _FakeDevice(protocol)
        client._connected = True

        await client.async_close()

        protocol.close.assert_awaited_once()
        self.assertIsNone(client._device)
        self.assertFalse(client._connected)


if __name__ == "__main__":
    unittest.main()
