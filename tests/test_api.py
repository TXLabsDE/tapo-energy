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


class TpapAdapterTests(unittest.IsolatedAsyncioTestCase):
    def _handler(self, model: str, device_id: str = "plug-under-test"):
        from unittest.mock import Mock

        handler = Mock()
        handler.get_device_info_json = AsyncMock(return_value={
            "model": model, "device_id": device_id, "device_on": True,
            "nickname": "VGVzdCBwbHVn",
        })
        readings = Mock()
        readings.to_dict.return_value = {
            "current_power": 128000, "today_energy": 420, "month_energy": 8710,
        }
        handler.get_energy_usage = AsyncMock(return_value=readings)
        handler.on = AsyncMock()
        handler.off = AsyncMock()
        return handler

    async def test_p110_and_p115_read_without_switching(self):
        from unittest.mock import patch

        for model in ("P110", "P115(EU)"):
            with self.subTest(model=model):
                handler = self._handler(model)
                client = TapoEnergyClient("192.168.10.31", "test@example.invalid", "synthetic")
                with (
                    patch.object(_API_MODULE, "_async_reports_tpap", AsyncMock(return_value=True)),
                    patch.object(_API_MODULE._TpapAdapter, "connect",
                                 AsyncMock(return_value=_API_MODULE._TpapAdapter(handler))) as connect,
                    patch.object(_API_MODULE, "_import_kasa") as klap,
                ):
                    data = (await client.async_refresh())["devices"]["plug-under-test"]
                    self.assertEqual(data["model"], model)
                    self.assertEqual(data["name"], "Test plug")
                    self.assertEqual(data["current_power_w"], 128)
                    self.assertEqual(data["today_energy_kwh"], 0.42)
                    self.assertEqual(data["month_energy_kwh"], 8.71)
                    connect.assert_awaited_once()
                    klap.assert_not_called()
                    handler.on.assert_not_awaited()
                    handler.off.assert_not_awaited()

    async def test_missing_power_is_not_zero(self):
        handler = self._handler("P115")
        handler.get_energy_usage.return_value.to_dict.return_value["current_power"] = None
        client = TapoEnergyClient("192.168.10.31")
        client._tpap = _API_MODULE._TpapAdapter(handler)
        client._connected = True
        data = (await client.async_refresh())["devices"]["plug-under-test"]
        self.assertIsNone(data["current_power_w"])

    async def test_relay_requires_current_device_identity(self):
        handler = self._handler("P115", "different-plug")
        client = TapoEnergyClient("192.168.10.31")
        client._tpap = _API_MODULE._TpapAdapter(handler)
        client._connected = True
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            await client.async_set_state("plug-under-test", False)
        handler.off.assert_not_awaited()
        await client.async_set_state("different-plug", False)
        handler.off.assert_awaited_once()

    async def test_no_retry_after_unknown_switch_outcome(self):
        handler = self._handler("P115")
        handler.on.side_effect = TimeoutError()
        client = TapoEnergyClient("192.168.10.31")
        client._tpap = _API_MODULE._TpapAdapter(handler)
        client._connected = True
        with self.assertRaisesRegex(RuntimeError, "set_device_info"):
            await client.async_set_state("plug-under-test", True)
        handler.on.assert_awaited_once()
        self.assertIsNone(client._tpap)
        self.assertFalse(client._connected)

    async def test_auth_failure_does_not_fall_back_or_retry(self):
        from unittest.mock import patch

        client = TapoEnergyClient("192.168.10.31", "test@example.invalid", "synthetic")
        with (
            patch.object(_API_MODULE, "_async_reports_tpap", AsyncMock(return_value=True)),
            patch.object(_API_MODULE._TpapAdapter, "connect",
                         AsyncMock(side_effect=RuntimeError("TPAP_CREDENTIALS"))) as connect,
            patch.object(_API_MODULE, "_import_kasa") as klap,
        ):
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "(credentials|login rejected)"):
                    await client.async_connect()
            connect.assert_awaited_once()
            klap.assert_not_called()

    async def test_passes_supported_args_to_pinned_library(self):
        from unittest.mock import Mock, patch
        from tapo import ApiClient, PlugEnergyMonitoringHandler

        client = ApiClient("test@example.invalid", "synthetic", timeout_s=4)
        self.assertTrue(callable(client.p115))
        self.assertTrue(callable(PlugEnergyMonitoringHandler.get_device_info_json))
        substitute = Mock()
        substitute.p115 = AsyncMock(return_value=self._handler("P110"))
        cls = Mock(return_value=substitute)
        with patch.object(_API_MODULE, "_import_tapo_client", return_value=cls):
            adapter = await _API_MODULE._TpapAdapter.connect(
                "192.168.10.31", "test@example.invalid", "synthetic"
            )
        cls.assert_called_once_with("test@example.invalid", "synthetic", timeout_s=4)
        self.assertEqual((await adapter.query("get_device_info"))["model"], "P110")

    async def test_probe_reads_only_public_protocol_metadata(self):
        import json
        from unittest.mock import Mock, patch

        async def chunks(value):
            yield json.dumps(value).encode()

        for offer, valid in (
            ({"port": 80, "tls": 0, "pake": [2]}, True),
            ({"port": 80, "tls": 0, "pake": [0]}, False),
            ({"port": 443, "tls": 1, "pake": [2]}, False),
        ):
            with self.subTest(offer=offer):
                response = Mock(status=200)
                response.content.iter_chunked.return_value = chunks({
                    "error_code": 0, "result": {"tpap_preferred": True, "tpap": offer},
                })
                ctx = AsyncMock()
                ctx.__aenter__.return_value = response
                session = Mock()
                session.post.return_value = ctx
                session_ctx = AsyncMock()
                session_ctx.__aenter__.return_value = session
                with patch("aiohttp.ClientSession", return_value=session_ctx) as factory:
                    if valid:
                        self.assertTrue(await _API_MODULE._async_reports_tpap("192.168.10.31", 80))
                    else:
                        with self.assertRaisesRegex(RuntimeError, "Unsupported TPAP mode"):
                            await _API_MODULE._async_reports_tpap("192.168.10.31", 80)
                    factory.assert_called_once()
                    self.assertFalse(factory.call_args.kwargs["trust_env"])
                    session.post.assert_called_once_with(
                        "http://192.168.10.31:80/",
                        json={"method": "login", "params": {"sub_method": "discover"}},
                        allow_redirects=False,
                    )

    async def test_legacy_transport_still_connects_when_tpap_not_announced(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        device = SimpleNamespace(connect=AsyncMock(return_value=_FakeDevice(_FakeProtocol([]))))
        types = (
            device, Mock(), Mock(), Mock(), SimpleNamespace(Klap="KLAP"),
            SimpleNamespace(SmartTapoPlug="TAPOPLUG"),
        )
        client = TapoEnergyClient("192.168.10.31", "test@example.invalid", "synthetic")
        with (
            patch.object(_API_MODULE, "_async_reports_tpap", AsyncMock(return_value=False)),
            patch.object(_API_MODULE, "_import_kasa", return_value=types),
            patch.object(_API_MODULE._TpapAdapter, "connect", AsyncMock()) as tpap,
        ):
            await client.async_connect()
        tpap.assert_not_awaited()
        device.connect.assert_awaited_once()
        self.assertEqual(types[3].call_args.kwargs["encryption_type"], "KLAP")

    async def test_probe_restricts_new_path_to_private_ipv4(self):
        for host in ("127.0.0.1", "8.8.8.8", "tapo.local", "::1"):
            with self.subTest(host=host):
                self.assertFalse(await _API_MODULE._async_reports_tpap(host, 80))
        self.assertFalse(await _API_MODULE._async_reports_tpap("192.168.10.31", 443))

if __name__ == "__main__":
    unittest.main()
