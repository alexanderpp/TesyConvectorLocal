"""Integration regressions using a loopback TESY server, without a heater."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.tesy_convector_local import TesyCoordinator
from custom_components.tesy_convector_local.climate import TesyConvectorClimate
from custom_components.tesy_convector_local.tesy_convector import Status, TesyConvector, TesyError


def status_response(mode="comfort"):
    values = {
        "onOff": {"status": "on"},
        "setMode": {"name": mode},
        "setTemp": {"temp": 23},
        "setComfortTemp": {"temp": 22},
        "setEcoTemp": {"temp": 18, "time": 480},
        "setSleepTemp": {"temp": 19, "time": 360},
    }
    return {"code": 200, "payload": {key: {"payload": val} for key, val in values.items()}}


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.body = status_response()
        self.calls = []
        self.failure = None
        self.drop_next = None

        async def handler(request):
            command = request.match_info["command"]
            self.calls.append((command, await request.json()))
            if command == self.drop_next:
                self.drop_next = None
                request.transport.close()
                return web.Response()
            if self.failure is not None:
                return self.failure()
            if command == "getStatus":
                return web.json_response(self.body, content_type="text/plain")
            return web.json_response({"code": 200})

        app = web.Application()
        app.router.add_post("/{command}", handler)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        session = ClientSession()
        self.addAsyncCleanup(session.close)
        self.client = TesyConvector(f"{server.host}:{server.port}", session)

    async def test_poll_reads_one_active_target(self):
        status = await self.client.get_status()
        self.assertEqual(status, Status(True, "comfort", 22, None))
        self.assertEqual(self.calls, [("getStatus", {})])

    async def test_target_writes_follow_current_mode_and_keep_timer(self):
        for mode, command, expected in (
            ("heating", "setTemp", {"temp": 20}),
            ("comfort", "setComfortTemp", {"temp": 20}),
            ("eco", "setEcoTemp", {"temp": 20, "time": 480}),
            ("sleep", "setSleepTemp", {"temp": 20, "time": 360}),
        ):
            with self.subTest(mode=mode):
                self.body = status_response(mode)
                self.calls.clear()
                await self.client.set_temperature(20)
                self.assertEqual(self.calls, [("getStatus", {}), (command, expected)])

    async def test_scheduled_target_cannot_overwrite_manual_setting(self):
        self.body = status_response("program")
        self.assertIsNone((await self.client.get_status()).target)
        self.calls.clear()
        with self.assertRaises(TesyError):
            await self.client.set_temperature(20)
        self.assertEqual(self.calls, [("getStatus", {})])

    async def test_connection_reset_retries_reads_only(self):
        self.drop_next = "getStatus"
        self.assertEqual((await self.client.get_status()).target, 22)
        self.assertEqual(self.calls, [("getStatus", {}), ("getStatus", {})])
        self.calls.clear()
        self.drop_next = "onOff"
        with self.assertRaises(TesyError):
            await self.client.set_power(False)
        self.assertEqual(self.calls, [("onOff", {"status": "off"})])

    async def test_preset_write_does_not_change_power_or_target(self):
        await self.client.set_mode("comfort")
        self.assertEqual(self.calls, [("setMode", {"name": "comfort"})])

    async def test_power_commands_and_error_propagation(self):
        await self.client.set_power(True)
        await self.client.set_power(False)
        self.assertEqual(self.calls, [("onOff", {"status": "on"}), ("onOff", {"status": "off"})])
        self.failure = lambda: web.json_response({"code": 400})
        with self.assertRaises(TesyError):
            await self.client.set_power(True)

    async def test_offline_invalid_and_recovery(self):
        coordinator = SimpleNamespace(client=self.client)
        for failure in (
            lambda: web.Response(status=503),
            lambda: web.Response(text="<html>"),
            lambda: web.json_response({"payload": {}}),
            lambda: web.json_response({"code": 500}),
        ):
            self.failure = failure
            with self.assertRaises(UpdateFailed):
                await TesyCoordinator._async_update_data(coordinator)
        self.failure = None
        self.body["payload"]["onOff"]["payload"]["status"] = "off"
        self.assertFalse((await TesyCoordinator._async_update_data(coordinator)).on)

    async def test_legacy_status_without_preset(self):
        del self.body["payload"]["setMode"]
        self.assertEqual((await self.client.get_status()).target, 23)


class ClimateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        coordinator = Mock(data=Status(True, "comfort", 22, None))
        entry = SimpleNamespace(runtime_data=coordinator, entry_id="test-id", title="Tesy Convector",
                                data={"temperature_entity": "sensor.room"})
        self.entity = TesyConvectorClimate(entry)
        self.entity.hass = Mock()

    def test_external_temperature_and_invalid_states(self):
        for state, unit, expected in (
            ("68", "°F", 20), ("21.4", "°C", 21.4), ("unknown", "°C", None),
            ("unavailable", "°C", None), ("nan", "°C", None), ("45", "%", None),
        ):
            with self.subTest(state=state, unit=unit):
                self.entity.hass.states.get.return_value = SimpleNamespace(
                    state=state, attributes={"unit_of_measurement": unit}
                )
                self.assertEqual(self.entity.native_current_temperature, expected)
        self.entity.hass.states.get.return_value = None
        self.assertIsNone(self.entity.native_current_temperature)
        self.assertEqual(self.entity.native_target_temperature, 22)

    async def test_return_to_manual_from_off_preset(self):
        coordinator = self.entity.coordinator
        coordinator.data = Status(True, "off", None, None)
        coordinator.client.set_mode = AsyncMock()
        coordinator.async_request_refresh = AsyncMock()
        self.assertIsNone(self.entity.preset_mode)
        self.assertTrue(self.entity.supported_features & ClimateEntityFeature.PRESET_MODE)
        await self.entity.async_set_preset_mode("none")
        coordinator.client.set_mode.assert_awaited_once_with("heating")
        coordinator.async_request_refresh.assert_awaited_once()

    def test_program_features_and_registry_identity(self):
        self.assertEqual(self.entity.unique_id, "test-id")
        self.assertTrue(self.entity.supported_features & ClimateEntityFeature.TARGET_TEMPERATURE)
        self.entity.coordinator.data = Status(True, "program", None, None)
        self.assertFalse(self.entity.supported_features & ClimateEntityFeature.TARGET_TEMPERATURE)
