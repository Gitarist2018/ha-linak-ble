"""Simulated LINAK client and HA entity tests."""
import asyncio
from enum import IntFlag
import struct
import sys
import unittest
from time import monotonic
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch


real_sleep = asyncio.sleep


class Feature(IntFlag):
    OPEN = 1
    CLOSE = 2
    STOP = 8


class HAError(Exception):
    pass


class FakeCoverEntity:
    async def async_added_to_hass(self):
        pass


class FakeSensorEntity(FakeCoverEntity):
    def async_write_ha_state(self):
        pass

    def async_on_remove(self, callback):
        self.remove_callback = callback


async def fake_establish(factory, device, name, *, max_attempts, use_services_cache):
    assert name == device.address and max_attempts == 1 and not use_services_cache
    client = factory(device)
    try:
        await client.connect()
    except BaseException:
        await client.disconnect()
        raise
    return client


modules = {
    "bleak_retry_connector": NS(establish_connection=fake_establish),
    "bleak": NS(BleakClient=Mock()),
    "homeassistant.components": NS(bluetooth=Mock()),
    "homeassistant.components.sensor": NS(SensorEntity=FakeSensorEntity, SensorDeviceClass=NS(ENUM="enum")),
    "homeassistant.components.cover": NS(CoverEntity=FakeCoverEntity, CoverEntityFeature=Feature),
    "homeassistant.exceptions": NS(HomeAssistantError=HAError),
    "homeassistant.helpers.entity": NS(EntityCategory=NS(DIAGNOSTIC="diagnostic")),
    "homeassistant.helpers.event": NS(async_track_time_interval=Mock()),
    "homeassistant.helpers.storage": NS(Store=Mock(side_effect=lambda *a, **k: NS(
        async_load=AsyncMock(return_value=None), async_delay_save=Mock(), async_save=AsyncMock()))),
}
with patch.dict(sys.modules, modules):
    from custom_components.linak_ble_remote import motor, cover, sensor


class LiftTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.runtime = NS(busy=False, lift=None)
        self.entry = NS(entry_id="fake", data={"address":"lift","source":"proxy"},
                        options={"mode":"drive"}, runtime_data=self.runtime)
        self.lift = cover.Lift(self.entry)
        self.lift.hass = None
        self.client = NS(read_gatt_char=AsyncMock(), write_gatt_char=AsyncMock(),
                         connect=AsyncMock(), pair=AsyncMock(return_value=None),
                         services=[NS(uuid=motor.SERVICE)], disconnect=AsyncMock())
        adv = NS(local_name="BLE2LIN demo")
        target = NS(ble_device=NS(address="lift"),advertisement=adv)
        for obj, attr, mock in [
            (motor, "selected_device", Mock(return_value=target)),
            (motor, "BleakClient", Mock(return_value=self.client)),
            (motor, "establish_connection", AsyncMock(side_effect=fake_establish)),
            (motor, "monotonic", Mock(side_effect=[monotonic() + 0.6*i for i in range(80)])),
            (motor, "pause", AsyncMock()), (motor.asyncio, "sleep", AsyncMock())
        ]:
            ctx = patch.object(obj, attr, mock)
            ctx.start()
            self.addCleanup(ctx.stop)

    def inputs(self, *values):
        self.client.read_gatt_char.side_effect = [
            struct.pack("<Hh", v, 0) if isinstance(v, int) else v for v in values
        ]

    def writes(self):
        return [c.args[1].hex() for c in self.client.write_gatt_char.await_args_list]

    async def test_mtu_sensor_does_not_change_position_entity(self):
        self.runtime.mtu_status = {"state": "active", "confirmed": True, "persisted": True}
        self.runtime.mtu_listeners = set()
        entity = sensor.MtuStatus(self.entry)
        self.assertEqual(entity.entity_id, "sensor.maennertraum_mtu_status")
        self.assertEqual(entity.native_value, "active")
        self.assertEqual(entity.extra_state_attributes, {"confirmed": True, "persisted": True})
        await entity.async_added_to_hass()
        self.assertEqual(len(self.runtime.mtu_listeners), 1)
        entity.remove_callback()
        self.assertFalse(self.runtime.mtu_listeners)
        self.assertEqual(sensor.LiftPosition(self.entry).entity_id, "sensor.maennertraum_position")

    async def test_display_name_and_entity_identity(self):
        old_position = sensor.LiftPosition(self.entry)
        self.assertEqual(self.lift._attr_name, "Männertraum")
        self.assertEqual(self.lift.entity_id, "cover.maennertraum")
        self.assertEqual(old_position.entity_id, "sensor.maennertraum_position")
        self.assertEqual(old_position._attr_translation_placeholders, {"lift_name": "Männertraum"})
        self.entry.options["lift_name"] = "Fernseher"
        renamed = cover.Lift(self.entry)
        position = sensor.LiftPosition(self.entry)
        self.assertEqual(renamed._attr_name, "Fernseher")
        self.assertEqual(renamed.entity_id, self.lift.entity_id)
        self.assertEqual(renamed._attr_unique_id, self.lift._attr_unique_id)
        self.assertEqual(position.entity_id, old_position.entity_id)
        self.assertEqual(position._attr_unique_id, old_position._attr_unique_id)
        self.assertEqual(position._attr_translation_placeholders, {"lift_name": "Fernseher"})

    async def test_new_entity_identity(self):
        self.entry.data.update(lift_name="TV-Lift", object_id="tv_lift")
        self.entry.options["lift_name"] = "Fernseher"
        entity = cover.Lift(self.entry)
        position = sensor.LiftPosition(self.entry)
        self.assertEqual(entity._attr_name, "Fernseher")
        self.assertEqual(entity.entity_id, "cover.tv_lift")
        self.assertEqual(position.entity_id, "sensor.tv_lift_position")
        self.assertEqual(position._attr_translation_placeholders, {"lift_name": "Fernseher"})

    async def test_proxy_option_routes_connection_and_keeps_identity(self):
        self.entry.options["source"] = "apollo"
        entity = cover.Lift(self.entry)
        entity.hass = None
        self.assertEqual(entity._attr_unique_id, self.lift._attr_unique_id)
        self.assertEqual(entity._attr_extra_state_attributes["proxy"], "apollo")
        self.assertEqual(self.lift.route["source"], "proxy")
        self.inputs(2670,2670,800,41,40,40,40,40)
        await entity.async_open_cover()
        motor.selected_device.assert_called_with(None, "lift", "apollo")

    async def test_open(self):
        self.inputs(2670,2670,800,41,40,40,40,40)
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.assertFalse(self.lift._attr_is_closed)
        self.client.disconnect.assert_awaited_once()

    async def test_close(self):
        self.inputs(40,40,700,2670,2670,2670,2670)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700"])
        self.assertTrue(self.lift._attr_is_closed)

    async def test_short(self):
        self.lift.options["mode"]="test"
        self.inputs(40,40,60,60)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700","ff00"])
        self.assertFalse(self.lift._attr_is_closed)
        self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "between")

    async def test_already_there(self):
        self.inputs(43,43)
        await self.lift.async_open_cover()
        self.assertFalse(self.writes())

    async def test_wrong_direction(self):
        self.inputs(500,500,520)
        with self.assertRaisesRegex(HAError,"entgegen"):
            await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600","ff00"])
        self.assertIsNone(self.lift._attr_is_closed)

    async def test_read_only(self):
        self.entry.options={}
        entity=cover.Lift(self.entry)
        with self.assertRaises(HAError):
            await entity.async_open_cover()
        self.assertFalse(self.writes())

    async def test_bad_samples(self):
        for v in [b"bad", 65535, 0]:
            self.inputs(v)
            with self.assertRaises(HAError):
                await self.lift.async_close_cover()
        self.assertFalse(self.writes())

    async def test_unstable(self):
        self.inputs(40,60)
        with self.assertRaises(HAError):
            await self.lift.async_close_cover()
        self.assertFalse(self.writes())

    async def test_no_replay_after_failure(self):
        self.inputs(40,40)
        self.client.write_gatt_char.side_effect=[TimeoutError(),None]
        with self.assertRaises(HAError):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700","ff00"])
        self.client.connect.assert_awaited_once()

    async def test_read_timeout_during_motion(self):
        self.inputs(40,40,TimeoutError())
        with self.assertRaises(HAError):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700","ff00"])

    async def test_cancel_during_motion(self):
        self.inputs(40,40,asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700","ff00"])
        self.assertFalse(self.runtime.busy)

    async def test_queued_stop(self):
        self.inputs(40,40,180,180)
        async def hook(uuid, data, **kw):
            if data == motor.INCREASE:
                await self.lift.async_stop_cover()
        self.client.write_gatt_char.side_effect=hook
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700","ff00"])

    async def test_connection_retry(self):
        self.inputs(40)
        self.client.connect.side_effect=[TimeoutError(),None]
        await self.lift.async_update()
        self.assertFalse(self.lift._attr_is_closed)
        self.assertEqual(self.client.connect.await_count,2)
        self.assertFalse(self.writes())

    async def test_expired(self):
        self.inputs(40,40)
        with self.assertRaisesRegex(motor.LiftError,"zu lang"):
            await motor.move(self.client,self.entry.options,False,asyncio.Event(),Mock(),monotonic()-1)
        self.assertFalse(self.writes())

    async def test_busy(self):
        self.runtime.busy=True
        with self.assertRaises(HAError):
            await self.lift.async_open_cover()
        self.client.connect.assert_not_awaited()

    async def test_stop_failure(self):
        self.lift.options["mode"]="test"
        self.inputs(40,40)
        self.client.write_gatt_char.side_effect=[None,TimeoutError()]
        with self.assertRaisesRegex(HAError,"Stopp nicht bestätigt"):
            await self.lift.async_close_cover()
        self.assertIsNone(self.lift._attr_is_closed)

    async def test_diagnostic(self):
        self.inputs(2670)
        self.assertIn("2670", await self.lift.diagnostic_read())
        self.assertTrue(self.lift._attr_is_closed)
        self.assertFalse(self.writes())

    def test_endpoints(self):
        self.assertEqual(motor.endpoint(2675,{}),"closed")
        self.assertEqual(motor.endpoint(46,{}),"between")
        self.assertEqual(motor.endpoint(46,{"tolerance":6}),"open")
        with self.assertRaises(motor.LiftError):
            motor.endpoint(40,{"closed":42})

    async def test_stalled_between_endpoints(self):
        self.inputs(40,40,150,*([150]*10))
        with self.assertRaisesRegex(HAError,"Keine weitere"):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700","ff00"])

    async def test_stop_before_start(self):
        self.inputs(40,40)
        self.client.connect.side_effect = self.lift.async_stop_cover
        await self.lift.async_close_cover()
        self.assertFalse(self.writes())

    async def test_moving_inside_tolerance(self):
        self.inputs(2670,2670,struct.pack("<Hh",44,-4),struct.pack("<Hh",44,-2),40,40,40,40)
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.assertEqual(self.lift._attr_extra_state_attributes["raw_position"],40)

    async def test_old_calibration_reports_raw_but_blocks_drive(self):
        self.lift.options["closed"] = 1212
        self.inputs(2670, 2670)
        msg = await self.lift.diagnostic_read()
        self.assertIn("2670", msg)
        self.assertIn("out_of_range", msg)
        self.assertIsNone(self.lift._attr_is_closed)
        self.assertEqual(self.lift._attr_extra_state_attributes["raw_position"], 2670)
        with self.assertRaisesRegex(HAError, "außerhalb"):
            await self.lift.async_open_cover()
        self.assertFalse(self.writes())

    async def test_refresh_outside(self):
        self.inputs(3000)
        await self.lift.async_update()
        self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "out_of_range")
        self.assertIsNone(self.lift._attr_is_closed)
        self.assertFalse(self.writes())

    async def test_refresh_moving_at_limit(self):
        self.inputs(struct.pack("<Hh", 2669, 2))
        await self.lift.async_update()
        self.assertEqual(self.lift._attr_extra_state_attributes["raw_speed"], 2)
        self.assertIsNone(self.lift._attr_is_closed)

    async def test_stop_with_coasting(self):
        self.inputs(220, 280)
        with self.assertRaisesRegex(HAError, "220 → 280"):
            await self.lift.async_stop_cover()
        self.assertEqual(self.writes(), ["ff00"])

    async def test_impulse_did_not_stop(self):
        self.lift.options["mode"] = "test"
        self.inputs(40, 40, struct.pack("<Hh", 200, 19), struct.pack("<Hh", 240, 20))
        with self.assertRaisesRegex(HAError, "200 → 240, Bewegungswerte 19 → 20"):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "ff00"])
        self.assertIsNone(self.lift._attr_is_closed)

    async def test_stop_missing_feedback(self):
        self.inputs(245, TimeoutError())
        with self.assertRaisesRegex(HAError, "Stillstand ungeprüft"):
            await self.lift.async_stop_cover()
        self.assertEqual(self.writes(), ["ff00"])

    async def test_previous_limit_is_between(self):
        self.inputs(1212)
        await self.lift.async_update()
        self.assertFalse(self.lift._attr_is_closed)
        self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "between")

    def enable_pulse(self, mode="test"):
        self.lift.options.update(mode=mode, pulse_stop=True)
        async def timing(seconds):
            if 0 < seconds <= 0.10:
                await real_sleep(seconds)
        motor.asyncio.sleep.side_effect = timing

    @staticmethod
    def moving(position, speed=12):
        return struct.pack("<Hh", position, speed)

    async def test_pulse_close(self):
        self.enable_pulse()
        self.inputs(40, 40, self.moving(205), self.moving(231), 260, 260)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "4700"])
        self.assertEqual(self.lift._attr_extra_state_attributes["last_stop_check"],
                         "stationary_between")

    async def test_manual_stop_during_open_once(self):
        self.enable_pulse("drive")
        self.inputs(2670, 2670, self.moving(2400, -20), self.moving(2370, -20), 2350, 2350)
        async def hook(*args, **kwargs):
            await self.lift.async_stop_cover()
            await self.lift.async_stop_cover()
        self.client.write_gatt_char.side_effect = hook
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600", "4600"])
        self.assertEqual(self.client.connect.await_count, 1)

    async def test_no_pulse_when_idle(self):
        self.enable_pulse("drive")
        self.inputs(550, 550)
        await self.lift.async_stop_cover()
        self.assertEqual(self.writes(), ["ff00"])

    async def test_reject_unsafe_pulses(self):
        self.enable_pulse()
        m = self.moving
        for checks in [(40,) * 11, (250,), (m(260), m(250)), (m(250), m(260, -5)),
                       (m(250), m(250)), (m(2600), m(2630)), (m(800), m(1100)),
                       (m(250), 260), (m(250), TimeoutError()), (m(250), 3000)]:
            with self.subTest(checks=checks):
                motor.monotonic.side_effect = monotonic
                self.client.write_gatt_char.reset_mock()
                self.inputs(40, 40, *checks, 600, 600)
                await self.lift.async_close_cover()
                self.assertEqual(self.writes(), ["4700", "ff00"])
                self.assertEqual(self.lift.stop_result, "pulse_skipped")

    async def test_stale_stop(self):
        self.enable_pulse("drive")
        self.inputs(40, 40, 200, 200)
        async def hook(*args, **kwargs):
            await self.lift.async_stop_cover()
            self.lift.stop_requested -= 1
        self.client.write_gatt_char.side_effect = hook
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "ff00"])

    async def test_slow_read(self):
        self.enable_pulse()
        async def slow(*args):
            await real_sleep(0.335)
            return self.moving(300)
        self.client.read_gatt_char.side_effect = slow
        self.assertIn("zu langsam", await motor.pulse_block_reason(
            self.client, self.lift.options, 40, 1, asyncio.get_running_loop().time(), lambda: True))

    async def test_shutdown_does_not_repeat(self):
        self.enable_pulse("drive")
        self.inputs(40, 40, 500, 500)
        async def hook(*args, **kwargs):
            self.lift.removing = True
            self.lift.abort.set()
        self.client.write_gatt_char.side_effect = hook
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "ff00"])

    async def test_unconfirmed_pulse_never_replayed(self):
        self.enable_pulse()
        self.inputs(40, 40, self.moving(200), self.moving(225))
        self.client.write_gatt_char.side_effect = [None, TimeoutError()]
        with self.assertRaisesRegex(HAError, "Stoppimpuls"):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "4700"])
        self.assertEqual(self.lift.stop_result, "pulse_unconfirmed")

    async def test_no_false_success_at_endpoint(self):
        self.enable_pulse()
        self.inputs(40, 40, self.moving(200), self.moving(225), 2670, 2670)
        with self.assertRaisesRegex(HAError, "Zwischenstopp"):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "4700"])

    async def test_late_start_at_open_limit(self):
        self.enable_pulse()
        self.inputs(40, 40, *([40] * 7), self.moving(148, 1632), self.moving(170, 1632), 198, 198)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "4700"])
        self.assertEqual(self.lift.stop_result, "stationary_between")
        self.assertNotIn("last_stop_reason", self.lift._attr_extra_state_attributes)

    async def test_late_start_at_closed_limit(self):
        self.enable_pulse()
        self.inputs(2670, 2670, 2670, self.moving(2590, -16), self.moving(2570, -16), 2550, 2550)
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600", "4600"])

    async def test_reason_after_failed_stop_and_reset(self):
        self.enable_pulse()
        self.inputs(40, 40, 130, self.moving(148, 1632), self.moving(198, 1632))
        with self.assertLogs(cover._LOGGER, "WARNING") as logs:
            with self.assertRaisesRegex(HAError, "Stillstand nicht bestätigt"):
                await self.lift.async_close_cover()
        attrs = self.lift._attr_extra_state_attributes
        self.assertEqual(attrs["last_stop_check"], "pulse_skipped")
        self.assertIn("130", attrs["last_stop_reason"])
        self.assertIn(attrs["last_stop_reason"], logs.output[0])
        self.assertEqual(self.writes(), ["4700", "ff00"])
        self.inputs(2670, 2670, 2670)
        await self.lift.async_update()
        self.assertEqual(self.lift._attr_extra_state_attributes["last_stop_reason"],
                         attrs["last_stop_reason"])
        await self.lift.async_close_cover()
        self.assertNotIn("last_stop_reason", self.lift._attr_extra_state_attributes)

    async def test_manual_stop_no_startup_wait(self):
        self.enable_pulse("drive")
        self.inputs(40, 40, 40, 40, 40)
        async def hook(*args, **kwargs):
            await self.lift.async_stop_cover()
        self.client.write_gatt_char.side_effect = hook
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "ff00"])
        self.assertIn("erster Messung", self.lift.stop_reason)

    async def test_timeout_during_second_sample(self):
        self.enable_pulse()
        async def read(*args):
            if self.client.read_gatt_char.await_count == 1:
                return self.moving(170)
            await real_sleep(1)
            return self.moving(190)
        self.client.read_gatt_char.side_effect = read
        reason = await motor.pulse_block_reason(
            self.client, self.lift.options, 40, 1, asyncio.get_running_loop().time(), lambda: True)
        self.assertIn("Zeitüberschreitung bei zweiter Messung", reason)
        self.assertFalse(self.writes())

    async def test_slow_initial_test_response(self):
        self.enable_pulse()
        async def read(*args):
            if self.client.read_gatt_char.await_count == 1:
                await real_sleep(0.24)
                return self.moving(160)
            return self.moving(180)
        self.client.read_gatt_char.side_effect = read
        reason = await motor.pulse_block_reason(
            self.client, self.lift.options, 40, 1, asyncio.get_running_loop().time(),
            lambda: True, startup=True)
        self.assertIsNone(reason)

    async def test_abort_during_startup_check(self):
        self.enable_pulse()
        self.inputs(40, 40, 40, 40, 40)
        async def stop(seconds):
            if seconds == 0.1:
                await self.lift.async_stop_cover()
        motor.asyncio.sleep.side_effect = stop
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700", "ff00"])
        self.assertIn("abgebrochen", self.lift.stop_reason)

    async def test_real_partial_position_resume_both_directions(self):
        for opening, target, command in [(True, 40, "4600"), (False, 2670, "4700")]:
            self.client.write_gatt_char.reset_mock()
            self.inputs(2577, 2577, 2577, target, target, target, target)
            await self.lift.async_update()
            self.assertEqual(self.lift._attr_current_cover_position, 4)
            self.assertFalse(self.lift._attr_is_closed)
            self.assertTrue(self.lift._attr_extra_state_attributes["ready"])
            if opening:
                await self.lift.async_open_cover()
            else:
                await self.lift.async_close_cover()
            self.assertEqual(self.writes(), [command])
            self.assertEqual(self.lift._attr_current_cover_position, 100 if opening else 0)

    async def test_stop_disconnect_then_resume(self):
        self.enable_pulse("drive")
        self.inputs(2670, 2670, self.moving(2610, -30), self.moving(2590, -30), 2577, 2577)
        async def hook(*args, **kwargs):
            if self.client.write_gatt_char.await_count == 1:
                await self.lift.async_stop_cover()
        async def during_disconnect():
            attrs = self.lift._attr_extra_state_attributes
            self.assertFalse(attrs["ready"])
            self.assertEqual(attrs["phase"], "disconnecting")
            with self.assertRaisesRegex(HAError, "belegt"):
                await self.lift.async_close_cover()
        self.client.write_gatt_char.side_effect = hook
        self.client.disconnect.side_effect = during_disconnect
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600", "4600"])
        attrs = self.lift._attr_extra_state_attributes
        self.assertTrue(attrs["ready"])
        self.assertEqual(attrs["limit"], "between")
        self.assertTrue(any("stop received" in e for e in attrs["command_log"]))
        self.assertTrue(any("rejected: busy" in e for e in attrs["command_log"]))
        self.client.disconnect.side_effect = None
        self.inputs(2577, 2577, 2670, 2670, 2670, 2670)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4600", "4600", "4700"])
        self.assertTrue(self.lift._attr_is_closed)

    async def test_unknown_position_does_not_get_percentage(self):
        self.inputs(3000)
        await self.lift.async_update()
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertIsNone(self.lift._attr_is_closed)

    async def test_failed_connection_releases_busy(self):
        self.client.connect.side_effect = RuntimeError("no response")
        with self.assertRaises(HAError):
            await self.lift.async_open_cover()
        attrs = self.lift._attr_extra_state_attributes
        self.assertTrue(attrs["ready"])
        self.assertTrue(any("connecting failed" in e for e in attrs["command_log"]))
        self.assertFalse(self.writes())

    async def test_diagnostic_ready(self):
        self.runtime.busy = True
        self.lift.set_phase("diagnostic")
        self.assertFalse(self.lift._attr_extra_state_attributes["ready"])
        self.runtime.busy = False
        self.lift.set_phase("idle")
        self.assertTrue(self.lift._attr_extra_state_attributes["ready"])

    async def test_manual_stop_269ms_first_response(self):
        await self.check_manual_stop_timing(0.269, 0.14)

    async def test_manual_stop_269ms_second_response(self):
        await self.check_manual_stop_timing(0.14, 0.269)

    async def check_manual_stop_timing(self, first_delay, second_delay):
        self.enable_pulse("drive")
        frames = iter([2670, 2670, 2200, 2140, 2100, 2100])

        async def read(*args):
            position = next(frames)
            if position == 2200:
                await real_sleep(first_delay)
            if position == 2140:
                await real_sleep(second_delay)
            return self.moving(position, -1632 if position in (2200, 2140) else 0)

        async def request(*args, **kwargs):
            if self.client.write_gatt_char.await_count == 1:
                await self.lift.async_stop_cover()

        self.client.read_gatt_char.side_effect = read
        self.client.write_gatt_char.side_effect = request
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600", "4600"])
        self.assertEqual(self.lift.stop_result, "stationary_between")

    async def test_second_response_limits(self):
        self.enable_pulse("drive")
        for startup, delay, requested_age, reason in [
            (False, 0.335, 0, "Zweite Antwort zu langsam"),
            (True, 0.269, 0, "Zweite Antwort zu langsam"),
            (False, 0.269, 0.36, "Zeitüberschreitung"),
        ]:
            async def read(*args):
                if self.client.read_gatt_char.await_count == 1:
                    return self.moving(2200, -1632)
                await real_sleep(delay)
                return self.moving(2140, -1632)
            self.client.read_gatt_char.reset_mock()
            self.client.read_gatt_char.side_effect = read
            result = await motor.pulse_block_reason(
                self.client, self.lift.options, 2670, -1,
                asyncio.get_running_loop().time() - requested_age, lambda: True, startup=startup)
            self.assertIn(reason, result)
        self.assertFalse(self.writes())

    async def test_standalone_stop_expiry_frees_adapter(self):
        self.enable_pulse("drive")
        async def delayed():
            await real_sleep(0.25)
        self.client.connect.side_effect = delayed
        with patch.object(cover, "STANDALONE_CONNECT_SECONDS", 0.05):
            with self.assertRaisesRegex(HAError, "Kein Stopp gesendet"):
                await self.lift.async_stop_cover()
        self.assertFalse(self.writes())
        self.assertTrue(self.lift._attr_extra_state_attributes["ready"])
        self.assertFalse(self.runtime.busy)
        self.client.connect.side_effect = None
        self.inputs(40, 40, 2670, 2670, 2670, 2670)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700"])

    async def test_late_standalone_pair_must_not_send(self):
        async def late_pair():
            try:
                await real_sleep(0.2)
            except asyncio.CancelledError:
                return True
        self.client.pair.side_effect = late_pair
        with patch.object(cover, "STANDALONE_CONNECT_SECONDS", 0.05):
            with self.assertRaisesRegex(HAError, "Kein Stopp gesendet"):
                await self.lift.async_stop_cover()
        self.assertFalse(self.writes())
        self.client.disconnect.assert_awaited_once()

    async def test_reason_visible_after_full_next_trip(self):
        self.enable_pulse()
        self.inputs(40, 40, 130, 148, 198)
        with self.assertRaisesRegex(HAError, "Stillstand"):
            await self.lift.async_close_cover()
        reason = self.lift.stop_reason
        self.assertTrue(reason)
        self.lift.options["mode"] = "drive"
        self.inputs(2670, 2670, 1200, 40, 40, 40, 40)
        await self.lift.async_open_cover()
        attrs = self.lift._attr_extra_state_attributes
        self.assertNotIn("last_stop_reason", attrs)
        self.assertTrue(any("pulse_skipped" in e and reason in e for e in attrs["command_log"]))

    async def test_manual_stop_combined_budget(self):
        self.enable_pulse("drive")
        async def read(*args):
            await real_sleep(0.28)
            return self.moving(2200 if self.client.read_gatt_char.await_count == 1 else 2140, -1632)
        self.client.read_gatt_char.side_effect = read
        reason = await motor.pulse_block_reason(
            self.client, self.lift.options, 2670, -1, asyncio.get_running_loop().time(), lambda: True)
        self.assertIn("Zeit", reason)
        self.assertFalse(self.writes())

    async def test_drive_timeout_blocks_retry_and_releases(self):
        async def hold():
            await real_sleep(0.5)
        self.client.connect.side_effect = hold
        with patch.object(cover, "DRIVE_START_SECONDS", 0.05):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_close_cover()
        self.client.connect.assert_awaited_once()
        self.assertFalse(self.writes())
        self.assertFalse(self.runtime.busy)
        self.assertEqual(self.lift.phase, "idle")
        self.assertTrue(self.lift._attr_extra_state_attributes["ready"])

    async def test_late_drive_pair_never_writes(self):
        async def late_pair():
            try:
                await real_sleep(0.5)
            except asyncio.CancelledError:
                return True
        self.client.pair.side_effect = late_pair
        with patch.object(cover, "DRIVE_START_SECONDS", 0.05):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_open_cover()
        self.client.disconnect.assert_awaited_once()
        self.client.read_gatt_char.assert_not_awaited()
        self.assertFalse(self.writes())

    async def test_preflight_reads_share_deadline(self):
        async def read(*args):
            await real_sleep(0.08)
            return self.moving(40, 0)
        self.client.read_gatt_char.side_effect = read
        with patch.object(cover, "DRIVE_START_SECONDS", 0.12):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_close_cover()
        self.assertEqual(self.client.read_gatt_char.await_count, 2)
        self.assertFalse(self.writes())
        self.client.disconnect.assert_awaited_once()

    async def test_start_deadline_does_not_cut_off_monitoring(self):
        async def write(*args, **kwargs):
            await real_sleep(0.15)
        self.client.write_gatt_char.side_effect = write
        self.inputs(2670, 2670, 2000, 40, 40, 40, 40)
        with patch.object(cover, "DRIVE_START_SECONDS", 0.1):
            await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.assertEqual(self.lift._attr_current_cover_position, 100)

    def enable_hold(self, seconds=15):
        self.lift.options["keep_alive"] = seconds
        self.client.is_connected = True
        self.entry.async_create_background_task = lambda hass, coro, name: asyncio.create_task(coro)
        self.addAsyncCleanup(self.lift.shutdown)

    async def hold_after_open(self):
        self.inputs(2670, 2670, 40, 40, 40, 40)
        await self.lift.async_open_cover()
        self.assertEqual(self.lift.phase, "standby")
        self.assertTrue(self.lift._attr_extra_state_attributes["session_held"])
        self.assertTrue(self.lift._attr_extra_state_attributes["ready"])

    async def test_hold_reuses_and_releases_on_shutdown(self):
        self.enable_hold()
        await self.hold_after_open()
        old = self.lift._held
        self.inputs(40, 40, 2670, 2670, 2670, 2670)
        await self.lift.async_close_cover()
        await self.lift._expire(old)
        self.client.connect.assert_awaited_once()
        self.client.pair.assert_awaited_once()
        self.client.disconnect.assert_not_awaited()
        self.assertEqual(self.writes(), ["4600", "4700"])
        await self.lift.shutdown()
        self.client.disconnect.assert_awaited_once()
        self.assertIsNone(self.lift._held)

    async def test_hold_timeout(self):
        self.enable_hold(0.05)
        await self.hold_after_open()
        await real_sleep(0.12)
        self.client.disconnect.assert_awaited_once()
        self.assertEqual(self.lift.phase, "idle")
        self.assertFalse(self.lift._attr_extra_state_attributes["session_held"])
        self.assertEqual(self.writes(), ["4600"])

    async def test_hold_skips_poll_and_manual_read_releases(self):
        self.enable_hold()
        await self.hold_after_open()
        n = self.client.read_gatt_char.await_count
        await self.lift._refresh(None)
        self.assertEqual(self.client.read_gatt_char.await_count, n)
        self.inputs(40)
        await self.lift.async_update()
        self.client.connect.assert_awaited_once()
        self.client.disconnect.assert_awaited_once()
        self.assertIsNone(self.lift._held)

    async def test_hold_read_failure_no_replay(self):
        self.enable_hold()
        await self.hold_after_open()
        self.inputs(TimeoutError())
        with self.assertRaises(HAError):
            await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.client.disconnect.assert_awaited_once()
        self.assertIsNone(self.lift._held)

    async def test_hold_dropped_before_followup(self):
        self.enable_hold()
        await self.hold_after_open()
        self.client.is_connected = False
        self.inputs(40, 40, 2670, 2670, 2670, 2670)
        await self.lift.async_close_cover()
        self.assertEqual(self.client.connect.await_count, 2)
        self.assertEqual(self.client.pair.await_count, 2)
        self.assertEqual(self.writes(), ["4600", "4700"])
        self.assertIsNone(self.lift._held)

    async def test_confirmed_stop_resume_in_session(self):
        self.enable_hold()
        self.enable_pulse("drive")
        self.inputs(2670, 2670, self.moving(2610, -30), self.moving(2590, -30), 2577, 2577)
        async def hook(*args, **kwargs):
            if self.client.write_gatt_char.await_count == 1:
                await self.lift.async_stop_cover()
        self.client.write_gatt_char.side_effect = hook
        await self.lift.async_open_cover()
        self.assertEqual(self.lift.stop_result, "stationary_between")
        self.assertEqual(self.lift.phase, "standby")
        self.inputs(2577, 2577, 40, 40, 40, 40)
        await self.lift.async_open_cover()
        self.client.connect.assert_awaited_once()
        self.client.pair.assert_awaited_once()
        self.assertEqual(self.writes(), ["4600", "4600", "4600"])

    async def test_hold_never_after_unconfirmed_stop(self):
        self.enable_hold()
        self.enable_pulse("drive")
        self.inputs(40, 40, self.moving(250), self.moving(290), 350, 400)
        async def hook(*args, **kwargs):
            if self.client.write_gatt_char.await_count == 1:
                await self.lift.async_stop_cover()
        self.client.write_gatt_char.side_effect = hook
        with self.assertRaises(HAError):
            await self.lift.async_close_cover()
        self.client.disconnect.assert_awaited_once()
        self.assertIsNone(self.lift._held)

    async def test_late_handshake_read_only_then_fresh_command(self):
        self.enable_hold()
        async def late():
            await real_sleep(0.08)
        self.client.connect.side_effect = late
        self.inputs(40, 40, 40, 2670, 2670, 2670, 2670)
        with patch.object(cover, "DRIVE_START_SECONDS", 0.04):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_close_cover()
        self.assertFalse(self.writes())
        self.assertEqual(self.lift.phase, "standby")
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        self.assertTrue(self.lift._attr_extra_state_attributes["ready"])
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700"])
        self.client.pair.assert_awaited_once()
        self.client.connect.assert_awaited_once()

    async def test_late_handshake_moving_releases(self):
        self.enable_hold()
        async def late():
            await real_sleep(0.07)
        self.client.connect.side_effect = late
        self.inputs(self.moving(350, -25))
        with patch.object(cover, "DRIVE_START_SECONDS", 0.03):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_open_cover()
        self.assertFalse(self.writes())
        self.client.disconnect.assert_awaited_once()
        self.assertIsNone(self.lift._held)
        self.assertEqual(self.lift.last_known, {})

    async def test_late_handshake_read_failure_never_replays(self):
        self.enable_hold()
        async def late():
            await real_sleep(0.07)
        self.client.connect.side_effect = late
        self.inputs(TimeoutError())
        with patch.object(cover, "DRIVE_START_SECONDS", 0.03):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_close_cover()
        self.assertFalse(self.writes())
        self.client.connect.assert_awaited_once()
        self.client.disconnect.assert_awaited_once()

    async def test_preparation_budget(self):
        self.enable_hold()
        async def late():
            await real_sleep(0.5)
        self.client.connect.side_effect = late
        with patch.object(cover, "DRIVE_START_SECONDS", 0.02), patch.object(
                cover, "PREPARE_SECONDS", 0.08):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_open_cover()
        self.assertFalse(self.writes())
        self.assertIsNone(self.lift._held)
        self.assertFalse(self.runtime.busy)

    async def test_last_known_separate_from_actual(self):
        self.inputs(40, TimeoutError(), self.moving(650, 200), 2670)
        await self.lift.diagnostic_read()
        stamp = self.lift.last_known["last_known_at"]
        await self.lift.async_update()
        attrs = self.lift._attr_extra_state_attributes
        self.assertIsNone(attrs["raw_position"])
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertEqual(attrs["last_known_position"], 100)
        self.assertEqual(attrs["last_known_raw"], 40)
        self.assertEqual(attrs["last_known_limit"], "open")
        self.assertEqual(attrs["last_known_at"], stamp)
        await self.lift.async_update()
        self.assertEqual(self.lift.last_known["last_known_raw"], 40)
        await self.lift.async_update()
        self.assertEqual(self.lift.last_known["last_known_raw"], 2670)
        self.assertFalse(self.writes())

    async def test_three_handshakes_one_command(self):
        self.enable_hold()
        self.client.connect.side_effect = [TimeoutError(), RuntimeError("link"), None]
        self.inputs(40, 40, 2670, 2670, 2670, 2670)
        await self.lift.async_close_cover()
        self.assertEqual(self.client.connect.await_count, 3)
        self.assertEqual(self.writes(), ["4700"])

    async def test_rejected_pairing_never_retried(self):
        self.enable_hold()
        self.client.pair.return_value = False
        with self.assertRaisesRegex(HAError, "abgelehnt"):
            await self.lift.async_close_cover()
        self.client.connect.assert_awaited_once()
        self.assertFalse(self.writes())

    async def test_preflight_crossing_expiry_holds_without_motion(self):
        self.enable_hold()
        async def read(*args):
            await real_sleep(0.06)
            return self.moving(40, 0)
        self.client.read_gatt_char.side_effect = read
        with patch.object(cover, "DRIVE_START_SECONDS", 0.1):
            with self.assertRaisesRegex(HAError, "Kein Fahrbefehl"):
                await self.lift.async_close_cover()
        self.assertEqual(self.lift.phase, "standby")
        self.assertEqual(self.lift.last_known["last_known_position"], 100)
        self.assertEqual(self.client.read_gatt_char.await_count, 2)
        self.assertFalse(self.writes())

    async def test_initial_read_even_with_interval_zero(self):
        self.enable_hold()
        self.lift.options["interval"] = 0
        self.inputs(40)
        await self.lift.async_added_to_hass()
        await self.lift._initial_task
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "open")
        self.assertEqual(self.lift.phase, "idle")
        self.assertFalse(self.writes())
        self.client.disconnect.assert_awaited_once()
        self.assertIsNone(self.lift._held)

    async def test_initial_read_respects_busy(self):
        self.runtime.busy = True
        await self.lift._initial_read()
        self.client.connect.assert_not_awaited()
        self.assertFalse(self.writes())

    async def test_initial_read_failure_does_not_drive_or_keep_busy(self):
        self.inputs(TimeoutError())
        await self.lift._initial_read()
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.client.disconnect.assert_awaited_once()
        self.assertFalse(self.runtime.busy)
        self.assertFalse(self.writes())

    async def test_initial_read_cancelled_at_shutdown(self):
        self.enable_hold()
        entered = asyncio.Event()
        async def hold():
            entered.set()
            await asyncio.Event().wait()
        self.client.connect.side_effect = hold
        self.lift._initial_task = asyncio.create_task(self.lift._initial_read())
        await asyncio.wait_for(entered.wait(), 1)
        await self.lift.shutdown()
        self.assertTrue(self.lift._initial_task.cancelled())
        self.client.disconnect.assert_awaited_once()
        self.assertFalse(self.runtime.busy)
        self.assertFalse(self.writes())

    async def test_diagnostic_holds_for_explicit_drive(self):
        self.enable_hold()
        self.inputs(40, 40, 40, 2670, 2670, 2670, 2670)
        result = await self.lift.diagnostic_read()
        self.assertIn("15 Sekunden", result)
        self.assertTrue(self.lift.session_held)
        self.assertEqual(self.lift.phase, "standby")
        self.assertFalse(self.writes())
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700"])
        self.client.connect.assert_awaited_once()
        self.client.pair.assert_awaited_once()

    async def test_diagnostic_hold_expires_without_motion(self):
        self.enable_hold(0.05)
        self.inputs(40)
        await self.lift.diagnostic_read()
        self.assertTrue(self.lift.session_held)
        await real_sleep(0.12)
        self.client.disconnect.assert_awaited_once()
        self.assertFalse(self.lift.session_held)
        self.assertFalse(self.writes())

    async def test_diagnostic_moving_releases(self):
        self.enable_hold()
        self.inputs(self.moving(350, -25))
        await self.lift.diagnostic_read()
        self.assertFalse(self.lift.session_held)
        self.client.disconnect.assert_awaited_once()
        self.assertFalse(self.writes())

    async def test_diagnostic_read_mode_never_holds(self):
        self.enable_hold()
        self.lift.mode = "read"
        self.inputs(40)
        await self.lift.diagnostic_read()
        self.assertFalse(self.lift.session_held)
        self.client.disconnect.assert_awaited_once()
        self.assertFalse(self.writes())

    async def test_diagnostic_reuses_session_even_after_failed_previous_stop(self):
        self.enable_hold()
        await self.hold_after_open()
        self.lift.stop_result = "pulse_skipped"
        self.inputs(40)
        await self.lift.diagnostic_read()
        self.assertTrue(self.lift.session_held)
        self.client.connect.assert_awaited_once()
        self.client.pair.assert_awaited_once()
        self.assertEqual(self.writes(), ["4600"])

    async def test_recent_monitoring_sample_stop_with_344ms_response(self):
        self.enable_pulse("drive")
        frames = iter([2670, 2670, 2200, 2150, 2100, 2100])

        async def read(*args):
            position = next(frames)
            if position == 2200:
                await self.lift.async_stop_cover()
            if position == 2150:
                await real_sleep(0.344)
            return self.moving(position, -1632 if position in (2200, 2150) else 0)

        self.client.read_gatt_char.side_effect = read
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600", "4600"])
        self.assertEqual(self.lift.stop_result, "stationary_between")
        self.assertEqual(self.client.read_gatt_char.await_count, 6)
        self.assertTrue(any("checking_stop_recent" in e for e in self.lift.events))

    async def test_recent_monitoring_sample_407ms_response(self):
        self.enable_pulse("drive")
        clock = asyncio.get_running_loop().time
        now = clock()
        async def read(*args):
            await real_sleep(0.407)
            return self.moving(2050, -1632)
        self.client.read_gatt_char.side_effect = read
        used = Mock()
        reason = await motor.pulse_block_reason(
            self.client, self.lift.options, 2100, -1, now, lambda: True,
            recent=(2100, -1632, now - 0.2, now - 0.15), used_recent=used)
        self.assertIsNone(reason)
        used.assert_called_once()
        self.client.read_gatt_char.assert_awaited_once()

    async def test_recent_sample_stale_falls_back_to_two_queries(self):
        self.enable_pulse("drive")
        clock = asyncio.get_running_loop().time
        now = clock()
        self.inputs(self.moving(2100, -1632), self.moving(2070, -1632))
        used = Mock()
        reason = await motor.pulse_block_reason(
            self.client, self.lift.options, 2200, -1, now, lambda: True,
            recent=(2200, -1632, now - 0.6, now - 0.4), used_recent=used)
        self.assertIsNone(reason)
        used.assert_not_called()
        self.assertEqual(self.client.read_gatt_char.await_count, 2)

    async def test_recent_sample_does_not_authorize_stop_at_end_or_standstill(self):
        self.enable_pulse("drive")
        clock = asyncio.get_running_loop().time
        for position, speed, expected in [(2200, 0, "Bewegungswert"), (40, -1632, "Endlage"),
                                          (2230, -1632, "Fortschritt"), (1900, 1632, "Bewegungswert")]:
            now = clock()
            self.inputs(self.moving(position, speed))
            reason = await motor.pulse_block_reason(
                self.client, self.lift.options, 2200, -1, now, lambda: True,
                recent=(2200, -1632, now - 0.2, now - 0.12))
            self.assertIn(expected, reason)
        self.assertFalse(self.writes())

    async def test_recent_sample_preserves_total_deadline(self):
        self.enable_pulse("drive")
        clock = asyncio.get_running_loop().time
        now = clock()
        async def read(*args):
            await real_sleep(0.4)
            return self.moving(2100, -1632)
        self.client.read_gatt_char.side_effect = read
        reason = await motor.pulse_block_reason(
            self.client, self.lift.options, 2200, -1, now - 0.3, lambda: True,
            recent=(2200, -1632, now - 0.2, now - 0.12))
        self.assertIn("Zeitüberschreitung", reason)
        self.assertFalse(self.writes())

    async def test_recent_sample_rejects_small_remaining_distance(self):
        self.enable_pulse("drive")
        now = asyncio.get_running_loop().time()
        self.inputs(self.moving(380, -1632))
        reason = await motor.pulse_block_reason(
            self.client, self.lift.options, 430, -1, now, lambda: True,
            recent=(430, -1632, now - 0.2, now - 0.12))
        self.assertIn("Zu nah an der Endlage", reason)
        self.assertFalse(self.writes())

    async def check_same_direction_stop(self, opening):
        self.enable_hold()
        self.enable_pulse("drive")
        press = self.lift.async_open_cover if opening else self.lift.async_close_cover
        start, first, second, stopped, target, speed, command = (
            (2670, 2200, 2150, 2100, 40, -1632, "4600")
            if opening else (40, 510, 560, 610, 2670, 1632, "4700"))
        frames = iter([start, start, first, second, stopped, stopped])
        async def read(*args):
            position = next(frames)
            if position == first:
                await press()
                await press()  # No extra impulse while the stop is pending.
            return self.moving(position, speed if position in (first, second) else 0)
        self.client.read_gatt_char.side_effect = read
        await press()
        self.assertEqual(self.writes(), [command, command])
        self.assertEqual(self.lift.stop_result, "stationary_between")
        self.assertTrue(self.lift.session_held)
        self.assertTrue(any("repeated as stop" in e for e in self.lift.events))

        self.inputs(stopped, stopped, target, target, target, target)
        await press()  # After confirmed stop, the same button can resume.
        self.assertEqual(self.writes(), [command, command, command])
        self.client.connect.assert_awaited_once()
        self.client.pair.assert_awaited_once()

    async def test_open_button_stop_and_resume(self):
        await self.check_same_direction_stop(True)

    async def test_close_button_stop_and_resume(self):
        await self.check_same_direction_stop(False)

    async def test_repeated_direction_cancels_pending_start(self):
        self.enable_pulse("drive")
        self.client.connect.side_effect = self.lift.async_close_cover
        await self.lift.async_close_cover()
        self.assertFalse(self.writes())
        self.client.read_gatt_char.assert_not_awaited()
        self.assertTrue(self.lift.abort.is_set())
        self.assertTrue(self.lift._attr_extra_state_attributes["ready"])

    async def test_opposite_direction_during_motion_rejected(self):
        self.enable_pulse("drive")
        self.inputs(2670, 2670, 40, 40, 40, 40)
        async def write(*args, **kwargs):
            with self.assertRaisesRegex(HAError, "belegt"):
                await self.lift.async_close_cover()
        self.client.write_gatt_char.side_effect = write
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.assertFalse(self.lift.abort.is_set())

    async def test_repeat_while_disconnecting_ignored(self):
        self.enable_pulse("drive")
        self.inputs(2670, 2670, 40, 40, 40, 40)
        async def disconnect():
            await self.lift.async_open_cover()
        self.client.disconnect.side_effect = disconnect
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.assertFalse(self.lift.abort.is_set())

    async def test_repeat_at_end_does_not_send_impulse(self):
        self.enable_pulse("drive")
        self.inputs(40, 40)
        await self.lift.async_open_cover()
        self.assertFalse(self.writes())

    def enable_direct(self):
        self.entry.options["mode"] = "direct"
        self.lift = cover.Lift(self.entry)
        self.lift.hass = None
        self.enable_hold()
        self.client.read_gatt_char.return_value = struct.pack("<Hh", 2670, 0)

    async def observe_direct(self, *samples):
        """Feed samples through the real direct-mode background reader."""
        self.inputs(*samples)
        for _ in samples:
            await self.lift._direct_read(self.lift._held)

    async def test_direct_publishes_measured_percent_during_both_directions(self):
        self.enable_direct()
        await self.lift._restore_position()
        self.lift._record(2670, speed=0)
        self.lift._emit_travel = Mock()
        publications = []
        self.lift.hass = Mock()
        self.lift.async_write_ha_state = Mock(side_effect=lambda: publications.append((
            self.lift._attr_extra_state_attributes.get("raw_position"),
            self.lift._attr_current_cover_position,
            self.lift._attr_is_opening, self.lift._attr_is_closing)))
        for action, start, end, samples, percentages, direction in (
            (self.lift.async_open_cover, 2670, 40, (1900, 1355, 810), (29, 50, 71), "open"),
            (self.lift.async_close_cover, 40, 2670, (810, 1355, 1900), (71, 50, 29), "closed"),
        ):
            previous = dict(self.lift.last_known)
            saves = self.lift._position_store.async_delay_save.call_count
            self.lift._emit_travel.reset_mock()
            await action()
            reads = self.client.read_gatt_char.await_count
            for raw, percent in zip(samples, percentages):
                await self.observe_direct(self.moving(raw, -20 if direction == "open" else 20))
                self.assertEqual(self.lift._attr_current_cover_position, percent)
                self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "moving")
                self.assertIn((raw, percent, direction == "open", direction == "closed"), publications)
                self.assertEqual(self.lift.last_known, previous)
                self.assertEqual(self.lift.last_known["last_known_raw"], start)
                self.assertEqual(self.lift._position_store.async_delay_save.call_count, saves)
                self.lift._emit_travel.assert_not_called()
            self.assertEqual(self.client.read_gatt_char.await_count - reads, len(samples))
            await self.observe_direct(end, end)
            self.lift._emit_travel.assert_called_once_with(direction)
            self.assertEqual(self.lift._attr_current_cover_position, 100 if direction == "open" else 0)
        self.assertEqual(self.writes(), ["4600", "4700"])

    async def test_moving_percent_reserves_endpoints_and_validates_calibration(self):
        for opened, closed in [(40, 2670), (2670, 40)]:
            self.lift.options.update(opened=opened, closed=closed)
            for raw, expected in [(opened, 99), (1355, 50), (closed, 1)]:
                self.lift._record(raw, "open", speed=20)
                self.assertEqual(self.lift._attr_current_cover_position, expected)
                self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "moving")
                self.assertIsNone(self.lift._attr_is_closed)
            self.lift._record(3000, speed=20)
            self.assertIsNone(self.lift._attr_current_cover_position)
            self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "out_of_range")
            self.lift._record(None)
            self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertEqual(self.lift.last_known, {})
        self.assertFalse(self.writes())

    async def test_full_travel_direct_both_directions_only_once(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1900, -20), self.moving(100, -20), 40)
        self.lift._emit_travel.assert_not_called()
        await self.observe_direct(40, 40)
        self.lift._emit_travel.assert_called_once_with("open")
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        self.lift._emit_travel.reset_mock()
        await self.lift.async_close_cover()
        await self.observe_direct(self.moving(600, 20), self.moving(2500, 20), 2670, 2670)
        self.lift._emit_travel.assert_called_once_with("closed")
        self.assertEqual(self.writes(), ["4600", "4700"])
        self.assertEqual(self.client.read_gatt_char.await_count, 9)

    async def test_direct_settled_stops_reads_keeps_link_and_position(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        held = self.lift._held
        await self.observe_direct(self.moving(800, -20), 40)
        self.assertFalse(self.lift._direct_settled)
        await self.observe_direct(40)
        self.assertTrue(self.lift._direct_settled)
        self.assertIsNone(self.lift._direct_timer)
        self.assertIs(self.lift._held, held)
        self.lift._emit_travel.assert_called_once_with("open")
        count = self.client.read_gatt_char.await_count
        await self.observe_direct(TimeoutError())
        self.assertEqual(self.client.read_gatt_char.await_count, count)
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        await self.lift._expire(held)
        self.assertFalse(self.lift.session_held)
        self.assertEqual(self.lift._attr_current_cover_position, 100)

    async def test_direct_refreshes_stale_settled_endpoint_for_next_trip(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(800, -20), 40, 40)
        value, speed, stamp = self.lift._travel_sample
        self.lift._travel_sample = (value, speed, stamp - 10)
        self.inputs(40)
        await self.lift.async_close_cover()
        self.assertFalse(self.lift._direct_settled)
        self.assertIsNotNone(self.lift._direct_timer)
        await self.observe_direct(self.moving(800, 20), 2670, 2670)
        self.assertEqual([c.args[0] for c in self.lift._emit_travel.call_args_list],
                         ["open", "closed"])
        self.assertEqual(self.writes(), ["4600", "4700"])
        self.client.connect.assert_awaited_once()

    async def test_direct_failed_endpoint_refresh_does_not_repeat_or_block_pulse(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(800, -20), 40, 40)
        self.lift._emit_travel.reset_mock()
        value, speed, stamp = self.lift._travel_sample
        self.lift._travel_sample = (value, speed, stamp - 10)
        self.inputs(TimeoutError())
        await self.lift.async_close_cover()
        await self.observe_direct(self.moving(800, 20), 2670, 2670)
        self.lift._emit_travel.assert_not_called()
        self.assertEqual(self.writes(), ["4600", "4700"])
        self.assertEqual(self.lift._attr_current_cover_position, 0)
 
    async def test_direct_waits_at_start_then_stops_polling_at_intermediate_rest(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        await self.observe_direct(2670, 2671, 2670)
        self.assertFalse(self.lift._direct_settled)
        await self.observe_direct(self.moving(1600, -20))
        await self.lift.async_open_cover()
        await self.observe_direct(1500)
        self.assertFalse(self.lift._direct_settled)
        await self.observe_direct(1500)
        self.assertTrue(self.lift._direct_settled)
        self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "between")
        self.assertTrue(self.lift.session_held)
        await self.lift.async_open_cover()
        self.assertFalse(self.lift._direct_settled)
        await self.observe_direct(self.moving(800, -20), 40, 40)
        self.assertTrue(self.lift._direct_settled)
        self.assertEqual(self.writes(), ["4600", "4600", "4600"])

    async def test_direct_late_external_position_change_does_not_fake_trip(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(800, -20), 40, 40)
        self.lift._emit_travel.reset_mock()
        value, speed, stamp = self.lift._travel_sample
        self.lift._travel_sample = (value, speed, stamp - 10)
        self.inputs(1000)
        await self.lift.async_close_cover()
        await self.observe_direct(self.moving(1800, 20), 2670, 2670)
        self.lift._emit_travel.assert_not_called()
        self.assertEqual(self.writes(), ["4600", "4700"])

    async def test_full_travel_direct_stop_then_resume(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1600, -20))
        await self.lift.async_open_cover()  # stop pulse
        await self.observe_direct(1600)
        await self.lift.async_open_cover()  # restart from intermediate position
        await self.observe_direct(self.moving(800, -20), 40, 40, 40)
        self.lift._emit_travel.assert_not_called()
        self.assertEqual(self.writes(), ["4600", "4600", "4600"])
        await self.lift.async_close_cover()
        await self.observe_direct(self.moving(1800, 20), 2670, 2670)
        self.lift._emit_travel.assert_called_once_with("closed")

    async def test_direct_stop_retains_fresh_display_until_measured_stillness(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1355, -20))
        measured_at = self.lift._attr_extra_state_attributes["measured_at"]
        self.assertEqual(self.lift._attr_current_cover_position, 50)
        reads = self.client.read_gatt_char.await_count
        await self.lift.async_open_cover()
        self.assertEqual(self.lift._attr_current_cover_position, 50)
        self.assertTrue(self.lift._attr_is_opening)
        self.assertTrue(self.lift._attr_extra_state_attributes["position_pending"])
        self.assertEqual(self.lift._attr_extra_state_attributes["measured_at"], measured_at)
        self.assertIsNone(self.lift._attr_is_closed)
        self.assertIsNone(self.lift._travel_sample)
        self.assertIsNone(self.lift._travel)
        self.assertEqual(self.client.read_gatt_char.await_count, reads)
        await self.observe_direct(1300, 1300)
        self.assertFalse(self.lift._attr_extra_state_attributes["position_pending"])
        self.assertEqual(self.lift._attr_current_cover_position, 52)
        self.assertFalse(self.lift._attr_is_opening)
        self.lift._emit_travel.assert_not_called()
        self.assertEqual(self.writes(), ["4600", "4600"])

    async def test_direct_stop_pending_display_clears_on_failure(self):
        self.enable_direct()
        await self.lift.async_close_cover()
        await self.observe_direct(self.moving(1355, 20))
        await self.lift.async_close_cover()
        self.assertTrue(self.lift._attr_extra_state_attributes["position_pending"])
        await self.observe_direct(TimeoutError())
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertFalse(self.lift._attr_extra_state_attributes["position_pending"])
        self.assertEqual(self.writes(), ["4700", "4700"])

    async def test_direct_stop_pending_display_clears_on_failed_write(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1355, -20))
        self.client.write_gatt_char.side_effect = TimeoutError()
        with self.assertRaises(HAError):
            await self.lift.async_open_cover()
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertFalse(self.lift._attr_extra_state_attributes["position_pending"])
        self.assertEqual(self.writes(), ["4600", "4600"])

    async def test_direct_stop_pending_display_clears_on_session_expiry(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1355, -20))
        await self.lift.async_open_cover()
        self.assertTrue(self.lift._attr_extra_state_attributes["position_pending"])
        await self.lift._expire(self.lift._held)
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertFalse(self.lift._attr_extra_state_attributes["position_pending"])

    async def test_direct_reversal_or_stale_sample_does_not_hold_display(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1355, -20))
        await self.lift.async_close_cover()
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertFalse(self.lift._attr_extra_state_attributes["position_pending"])
        await self.observe_direct(self.moving(1500, 20))
        raw, speed, stamp = self.lift._travel_sample
        self.lift._travel_sample = (raw, speed, stamp - cover.DIRECT_TRAVEL_MAX_GAP - 1)
        await self.lift.async_close_cover()
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertFalse(self.lift._attr_extra_state_attributes["position_pending"])
        self.assertEqual(self.writes(), ["4600", "4700", "4700"])

    async def test_full_travel_direct_observed_external_stop(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1800, -20), 1700,
                                  self.moving(800, -20), 40, 40)
        self.lift._emit_travel.assert_not_called()

    async def test_full_travel_direct_reversal_no_event(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1900, -20), self.moving(2000, 20),
                                  self.moving(800, -20), 40, 40)
        self.lift._emit_travel.assert_not_called()

    async def test_full_travel_direct_second_command_without_sample_no_event(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.lift.async_open_cover()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(800, -20), 40, 40)
        self.lift._emit_travel.assert_not_called()

    async def test_full_travel_direct_read_failure_or_gap_no_event(self):
        for fault in (True, False):
            self.enable_direct()
            self.lift._emit_travel = Mock()
            self.inputs(2670)
            await self.lift.async_open_cover()
            await self.observe_direct(self.moving(1900, -20))
            if fault:
                await self.observe_direct(motor.LiftError("invalid position"))
            else:
                self.lift._travel_at -= cover.DIRECT_TRAVEL_MAX_GAP + 1
            await self.observe_direct(self.moving(500, -20), 40, 40)
            self.lift._emit_travel.assert_not_called()
            await self.lift.release_session()

    async def test_direct_timeout_recovers_full_travel_within_gap(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        held = self.lift._held
        await self.observe_direct(self.moving(1900, -20), TimeoutError())
        self.assertEqual(self.lift._direct_read_failures, 1)
        self.assertLess(self.lift._direct_timer.when() - asyncio.get_running_loop().time(), 0.2)
        self.assertFalse(self.runtime.busy)
        await self.observe_direct(self.moving(500, -20), 40, 40)
        self.lift._emit_travel.assert_called_once_with("open")
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        self.assertTrue(self.lift._direct_settled)
        self.assertIsNone(self.lift._direct_timer)
        self.assertIs(self.lift._held, held)
        self.assertEqual(self.writes(), ["4600"])

    async def test_direct_timeout_gap_still_disqualifies_full_travel(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(1900, -20), TimeoutError())
        self.lift._travel_at -= cover.DIRECT_TRAVEL_MAX_GAP + 1
        await self.observe_direct(self.moving(500, -20), 40, 40)
        self.lift._emit_travel.assert_not_called()
        self.assertTrue(self.lift._direct_settled)
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        self.assertEqual(self.writes(), ["4600"])

    async def test_direct_timeout_at_end_requires_two_valid_endpoint_samples(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(800, -20), 40, TimeoutError())
        self.lift._emit_travel.assert_not_called()
        self.assertFalse(self.lift._direct_settled)
        await self.observe_direct(40)
        self.lift._emit_travel.assert_called_once_with("open")
        self.assertTrue(self.lift._direct_settled)
        self.assertEqual(self.writes(), ["4600"])

    async def test_direct_timeout_retry_limit_and_new_command(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        held = self.lift._held
        await self.observe_direct(TimeoutError(), TimeoutError(), TimeoutError())
        self.assertIsNone(self.lift._direct_timer)
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertIs(self.lift._held, held)
        self.assertEqual(self.client.read_gatt_char.await_count, 4)
        self.assertEqual(self.writes(), ["4600"])
        await self.lift.async_open_cover()
        await self.observe_direct(TimeoutError())
        self.assertEqual(self.lift._direct_read_failures, 1)
        self.assertIsNotNone(self.lift._direct_timer)
        self.assertEqual(self.writes(), ["4600", "4600"])

    async def test_direct_retry_timer_recovery_without_command(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        self.inputs(2670, self.moving(900, -20), TimeoutError(), 40, 40)
        with patch.object(cover, "DIRECT_READ_INTERVAL", 0.03), patch.object(
                cover, "DIRECT_READ_RETRY_INTERVAL", 0.01):
            await self.lift.async_open_cover()
            await real_sleep(0.2)
        self.assertEqual(self.client.read_gatt_char.await_count, 5)
        self.lift._emit_travel.assert_called_once_with("open")
        self.assertTrue(self.lift.session_held)
        self.assertTrue(self.lift._direct_settled)
        self.assertEqual(self.writes(), ["4600"])

    async def test_direct_disconnected_timeout_does_not_retry(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        async def lost(*args):
            self.client.is_connected = False
            raise TimeoutError
        self.client.read_gatt_char.side_effect = lost
        await self.lift._direct_read(self.lift._held)
        self.assertFalse(self.lift.session_held)
        self.assertIsNone(self.lift._direct_timer)
        self.assertEqual(self.writes(), ["4600"])

    async def test_direct_retry_respects_hold_deadline(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        client, stack, _ = self.lift._held
        self.lift._held = (client, stack, asyncio.get_running_loop().time() + 0.05)
        await self.observe_direct(TimeoutError())
        self.assertIsNone(self.lift._direct_timer)
        self.assertEqual(self.writes(), ["4600"])

    async def test_full_travel_direct_no_start_or_motion_proof(self):
        for start in (1200, 2670):
            self.enable_direct()
            self.lift._emit_travel = Mock()
            self.inputs(start)
            await self.lift.async_open_cover()
            await self.observe_direct(40, 40)
            self.lift._emit_travel.assert_not_called()
            await self.lift.release_session()

    async def test_full_travel_no_late_external_start_after_stationary_samples(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_open_cover()
        await self.observe_direct(2670, 2670, self.moving(800, -20), 40, 40)
        self.lift._emit_travel.assert_not_called()

    async def test_full_travel_device_event_and_trigger_filter(self):
        import importlib
        registry = Mock()
        registry.async_get_device.return_value = NS(id="lift-id")
        registry.async_get.side_effect = lambda device_id: NS(
            identifiers={("linak_ble_remote", "fake")} if device_id == "lift-id" else {("else", "id")})
        dr = NS(async_get=Mock(return_value=registry))
        event = NS(TRIGGER_SCHEMA=Mock(side_effect=lambda config: config),
                   CONF_EVENT_TYPE="event_type", CONF_EVENT_DATA="event_data",
                   async_attach_trigger=AsyncMock(return_value="detach"))
        mods = {
            "voluptuous": NS(Required=lambda val: val, In=lambda val: val),
            "homeassistant.helpers": NS(device_registry=dr),
            "homeassistant.components.device_automation": NS(
                DEVICE_TRIGGER_BASE_SCHEMA=NS(extend=lambda val: val)),
            "homeassistant.components.homeassistant.triggers": NS(event=event),
            "homeassistant.const": NS(CONF_DEVICE_ID="device_id", CONF_DOMAIN="domain",
                                      CONF_PLATFORM="platform", CONF_TYPE="type"),
        }
        with patch.dict(sys.modules, mods):
            self.lift.hass = NS(bus=NS(async_fire=Mock()))
            self.lift._emit_travel("open")
            self.lift.hass.bus.async_fire.assert_called_once_with(
                "linak_ble_remote_full_travel", {"device_id": "lift-id",
                "type": "full_open_completed", "entity_id": "cover.maennertraum", "position": 100})
            # Reuse the module objects loaded under the simulated HA imports.
            with patch.dict(sys.modules, {"custom_components.linak_ble_remote.travel":
                                          NS(EVENT_TRAVEL="linak_ble_remote_full_travel",
                                             TRAVEL_TYPES={"open": "full_open_completed",
                                                           "closed": "full_close_completed"})}):
                trigger = importlib.import_module("custom_components.linak_ble_remote.device_trigger")
                choices = await trigger.async_get_triggers(self.lift.hass, "lift-id")
                self.assertEqual(len(choices), 2)
                self.assertEqual(await trigger.async_get_triggers(self.lift.hass, "other"), [])
                self.assertEqual(await trigger.async_attach_trigger(
                    self.lift.hass, choices[0], "action", "info"), "detach")
                self.assertEqual(event.async_attach_trigger.await_args.args[1]["event_data"],
                                 {"device_id": "lift-id", "type": "full_open_completed"})
                self.assertEqual(event.async_attach_trigger.await_args.kwargs,
                                 {"platform_type": "device"})
        self.lift.hass = None

    async def test_full_travel_direct_stale_stationary_sample_no_event(self):
        self.enable_direct()
        self.lift._emit_travel = Mock()
        await self.lift.async_close_cover()
        await self.observe_direct(2670)
        value, speed, stamp = self.lift._travel_sample
        self.lift._travel_sample = (value, speed, stamp - 10)
        await self.lift.async_open_cover()
        await self.observe_direct(self.moving(800, -20), 40, 40)
        self.lift._emit_travel.assert_not_called()

    async def test_full_travel_monitored_drive(self):
        self.lift._emit_travel = Mock()
        self.inputs(2670, 2670, self.moving(1600, -20),
                    self.moving(100, -20), 40, 40, 40, 40)
        await self.lift.async_open_cover()
        self.lift._emit_travel.assert_called_once_with("open")
        self.assertEqual(self.writes(), ["4600"])

    async def test_full_travel_device_identity(self):
        self.assertEqual(self.lift._attr_device_info["identifiers"], {("linak_ble_remote", "fake")})
        self.assertEqual(self.lift.entity_id, "cover.maennertraum")

    async def test_direct_requests_uncached_services(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4600", "4700"])
        motor.establish_connection.assert_awaited_once()
        self.assertFalse(motor.establish_connection.await_args.kwargs["use_services_cache"])
        self.assertTrue(any("GATT connected" in e for e in self.lift.events))
        self.assertTrue(any("authenticated" in e for e in self.lift.events))
        self.client.read_gatt_char.assert_awaited_once()

    async def test_direct_connect_failure_retries_without_cache(self):
        self.enable_direct()
        self.client.connect.side_effect = [TimeoutError(), None]
        await self.lift.async_open_cover()
        self.assertEqual([call.kwargs["use_services_cache"] for call in
                          motor.establish_connection.await_args_list], [False, False])
        self.assertTrue(any("GATT connect failed · TimeoutError" in e for e in self.lift.events))
        self.assertEqual(self.writes(), ["4600"])
        self.client.read_gatt_char.assert_awaited_once()

    async def test_direct_checks_required_service(self):
        self.enable_direct()
        self.client.services = []
        with self.assertRaisesRegex(HAError, "LINAK-Dienst fehlt"):
            await self.lift.async_open_cover()
        self.assertFalse(self.writes())
        self.client.pair.assert_not_awaited()
        self.client.read_gatt_char.assert_not_awaited()
        self.client.disconnect.assert_awaited_once()

    async def test_direct_logs_authentication_failure_without_write(self):
        self.enable_direct()
        self.client.pair.return_value = False
        with self.assertRaisesRegex(HAError, "abgelehnt"):
            await self.lift.async_open_cover()
        self.assertTrue(any("authentication failed · LiftError" in e for e in self.lift.events))
        self.assertFalse(self.writes())
        self.client.connect.assert_awaited_once()

    async def test_direct_diagnostic_connect_remains_uncached(self):
        self.enable_direct()
        await self.lift.diagnostic_read()
        self.assertFalse(motor.establish_connection.await_args.kwargs["use_services_cache"])
        self.assertFalse(self.writes())

    async def test_direct_primes_once_and_sends_one_pulse_per_button(self):
        self.enable_direct()
        self.assertEqual(self.lift._attr_supported_features, Feature.OPEN | Feature.CLOSE)
        self.assertTrue(self.lift._attr_assumed_state)
        self.lift._record(2670)
        await self.lift.async_open_cover()
        await self.lift.async_open_cover()
        await self.lift.async_open_cover()
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4600", "4600", "4600", "4700"])
        self.client.connect.assert_awaited_once()
        self.client.pair.assert_awaited_once()
        self.client.read_gatt_char.assert_awaited_once()
        self.assertTrue(self.lift.session_held)
        self.assertTrue(self.lift._attr_extra_state_attributes["ready"])

    async def test_direct_priming_is_serial_and_ignores_position_value(self):
        self.enable_direct()
        entered, gate = asyncio.Event(), asyncio.Event()
        async def handshake_read(*args):
            self.client.pair.assert_awaited_once()
            self.assertFalse(self.writes())
            entered.set()
            await gate.wait()
            return struct.pack("<Hh", 65535, -12)
        self.client.read_gatt_char.side_effect = handshake_read
        command = asyncio.create_task(self.lift.async_open_cover())
        await entered.wait()
        self.assertEqual(self.lift.phase, "direct_priming")
        with self.assertRaisesRegex(HAError, "belegt"):
            await self.lift.async_open_cover()
        self.assertFalse(self.writes())
        gate.set()
        await command
        self.assertEqual(self.writes(), ["4600"])
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4600", "4700"])
        self.client.read_gatt_char.assert_awaited_once()

    async def test_direct_priming_failure_never_sends_pulse(self):
        self.enable_direct()
        self.inputs(TimeoutError())
        with self.assertRaisesRegex(HAError, "Kein Impuls"):
            await self.lift.async_open_cover()
        self.assertFalse(self.writes())
        self.assertFalse(self.lift.session_held)
        self.client.disconnect.assert_awaited_once()
        self.inputs(2670)
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.assertEqual(self.client.connect.await_count, 2)

    async def test_direct_slow_priming_prepares_without_late_pulse(self):
        self.enable_direct()
        async def slow_read(*args):
            await real_sleep(0.10)
            return struct.pack("<Hh", 2670, 0)
        self.client.read_gatt_char.side_effect = slow_read
        with patch.object(cover, "DIRECT_START_SECONDS", 0.05):
            with self.assertRaisesRegex(HAError, "Kein Impuls"):
                await self.lift.async_close_cover()
        self.assertFalse(self.writes())
        self.assertTrue(self.lift.session_held)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700"])
        self.client.read_gatt_char.assert_awaited_once()

    async def test_direct_fresh_connection_after_release_primes_again(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        await self.lift.release_session()
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4600", "4700"])
        self.assertEqual(self.client.read_gatt_char.await_count, 2)
        self.assertEqual(self.client.connect.await_count, 2)

    async def test_direct_post_read_reports_actual_position(self):
        self.enable_direct()
        await self.lift.async_close_cover()
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.inputs(2670)
        await self.lift._direct_read(self.lift._held)
        self.assertEqual(self.lift._attr_current_cover_position, 0)
        self.assertEqual(self.writes(), ["4700"])
        self.client.connect.assert_awaited_once()

    async def test_direct_priority_over_inflight_read(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        gate = asyncio.Event()
        entered = asyncio.Event()
        async def hold(*args):
            entered.set()
            await gate.wait()
            return self.moving(2100, -1632)
        self.client.read_gatt_char.side_effect = hold
        reader = asyncio.create_task(self.lift._direct_read(self.lift._held))
        await entered.wait()
        press = asyncio.create_task(self.lift.async_open_cover())
        await real_sleep(0)
        with self.assertRaisesRegex(HAError, "belegt"):
            await self.lift.async_open_cover()
        gate.set()
        await reader
        await press
        self.assertEqual(self.writes(), ["4600", "4600"])
        self.client.connect.assert_awaited_once()
        self.assertEqual(self.client.read_gatt_char.await_count, 2)

    async def test_direct_read_expiry_never_queues_pulse(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        gate = asyncio.Event()
        entered = asyncio.Event()
        async def hold(*args):
            entered.set()
            await gate.wait()
            return self.moving(2100, -1632)
        self.client.read_gatt_char.side_effect = hold
        reader = asyncio.create_task(self.lift._direct_read(self.lift._held))
        await entered.wait()
        with patch.object(cover, "DIRECT_START_SECONDS", 0.05):
            with self.assertRaisesRegex(HAError, "Kein Impuls"):
                await self.lift.async_open_cover()
        gate.set()
        await reader
        self.assertEqual(self.writes(), ["4600"])

    async def test_direct_cold_connection_can_use_extended_start_window(self):
        self.enable_direct()
        self.assertEqual(cover.DIRECT_START_SECONDS, 8.0)
        self.assertEqual(cover.DRIVE_START_SECONDS, 4.0)
        async def slower_handshake():
            await real_sleep(0.10)
        self.client.connect.side_effect = slower_handshake
        # Scaled deadlines: the former window expires, the new one still permits one write.
        with patch.object(cover, "DRIVE_START_SECONDS", 0.06), patch.object(
                cover, "DIRECT_START_SECONDS", 0.24):
            await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.client.read_gatt_char.assert_awaited_once()
        self.client.connect.assert_awaited_once()
        self.assertTrue(self.lift.session_held)
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600", "4600"])
        self.client.connect.assert_awaited_once()

    async def test_direct_late_connect_only_prepares(self):
        self.enable_direct()
        async def late():
            await real_sleep(0.08)
        self.client.connect.side_effect = late
        with patch.object(cover, "DIRECT_START_SECONDS", 0.04):
            with self.assertRaisesRegex(HAError, "Kein Impuls"):
                await self.lift.async_close_cover()
        self.assertFalse(self.writes())
        self.assertTrue(self.lift.session_held)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700"])
        self.client.connect.assert_awaited_once()

    async def test_direct_failed_write_never_replayed_or_fallback_stop(self):
        self.enable_direct()
        self.client.write_gatt_char.side_effect = TimeoutError()
        with self.assertRaises(HAError):
            await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600"])
        self.assertFalse(self.lift.session_held)
        self.client.disconnect.assert_awaited_once()

    async def test_direct_hold_default_is_independent_of_test_hold(self):
        self.enable_direct()
        self.lift.options["keep_alive"] = 0
        await self.lift.async_open_cover()
        self.assertTrue(self.lift.session_held)
        self.assertAlmostEqual(self.lift._held[2] - asyncio.get_running_loop().time(), 45, delta=1)
        self.assertTrue(any("session held 45s" in e for e in self.lift.events))

    async def test_direct_hold_configured_duration_restarts_on_next_command(self):
        self.enable_direct()
        self.lift.options["direct_keep_alive"] = 90
        await self.lift.async_open_cover()
        first_deadline = self.lift._held[2]
        await self.lift.async_close_cover()
        self.assertGreater(self.lift._held[2], first_deadline)
        self.assertAlmostEqual(self.lift._held[2] - asyncio.get_running_loop().time(), 90, delta=1)
        self.assertEqual(self.writes(), ["4600", "4700"])
        self.client.connect.assert_awaited_once()

    async def test_direct_hold_zero_disables_post_command_polling(self):
        self.enable_direct()
        self.lift.options["direct_keep_alive"] = 0
        await self.lift.async_open_cover()
        self.assertFalse(self.lift.session_held)
        self.assertIsNone(self.lift._direct_timer)
        self.client.read_gatt_char.assert_awaited_once()
        self.client.disconnect.assert_awaited_once()
        self.assertEqual(self.writes(), ["4600"])

    async def test_direct_diagnostic_reports_configured_hold(self):
        self.enable_direct()
        self.lift.options["direct_keep_alive"] = 90
        result = await self.lift.diagnostic_read()
        self.assertIn("90 Sekunden", result)
        self.assertTrue(self.lift.session_held)
        self.assertFalse(self.writes())

    async def test_direct_hold_does_not_change_monitored_mode(self):
        self.enable_hold(15)
        self.lift.options["direct_keep_alive"] = 90
        await self.hold_after_open()
        self.assertAlmostEqual(self.lift._held[2] - asyncio.get_running_loop().time(), 15, delta=1)

    async def test_direct_hold_timer_disconnects_without_write(self):
        self.enable_direct()
        with patch.object(cover, "DIRECT_HOLD_SECONDS", 0.05):
            await self.lift.async_open_cover()
            await real_sleep(0.12)
        self.assertEqual(self.writes(), ["4600"])
        self.client.disconnect.assert_awaited_once()
        self.assertFalse(self.lift.session_held)
        self.assertIsNone(self.lift._direct_timer)

    async def test_direct_background_read_timer(self):
        self.enable_direct()
        self.inputs(40, 40, 40, 40, 40)
        with patch.object(cover, "DIRECT_READ_INTERVAL", 0.03), patch.object(
                cover, "DIRECT_HOLD_SECONDS", 0.12):
            await self.lift.async_open_cover()
            await real_sleep(0.2)
        self.assertGreater(self.client.read_gatt_char.await_count, 0)
        self.assertEqual(self.writes(), ["4600"])
        self.client.disconnect.assert_awaited_once()
        self.assertFalse(self.lift.session_held)

    async def test_direct_startup_is_read_only(self):
        self.enable_direct()
        self.inputs(40)
        await self.lift.async_added_to_hass()
        await self.lift._initial_task
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        self.assertFalse(self.writes())
        self.client.disconnect.assert_awaited_once()

    async def test_direct_stop_service_does_not_guess_direction(self):
        self.enable_direct()
        with self.assertRaisesRegex(HAError, "dieselbe Richtung"):
            await self.lift.async_stop_cover()
        self.assertFalse(self.writes())
        self.client.connect.assert_not_awaited()

    async def test_direct_read_failure_does_not_move(self):
        self.enable_direct()
        await self.lift.async_open_cover()
        held = self.lift._held
        self.inputs(TimeoutError())
        await self.lift._direct_read(held)
        self.assertEqual(self.writes(), ["4600"])
        self.assertTrue(self.lift.session_held)
        self.assertIsNone(self.lift._attr_current_cover_position)
        self.assertFalse(self.runtime.busy)
        await self.lift.async_open_cover()
        self.assertEqual(self.writes(), ["4600", "4600"])

    async def test_persist_rest_positions_only_and_debounce_equal_raw(self):
        await self.lift._restore_position()
        store = self.lift._position_store
        self.lift._record(2670, speed=0)
        self.assertEqual(store.async_delay_save.call_count, 1)
        first = store.async_delay_save.call_args.args[0]()
        self.assertEqual(first["raw"], 2670)
        self.lift._record(2670, speed=0)
        self.lift._record(1200, "open", speed=-20)
        self.lift._record(None)
        self.lift._record(3500, speed=0)
        self.assertEqual(store.async_delay_save.call_count, 1)
        self.lift._record(40, speed=0)
        self.assertEqual(store.async_delay_save.call_count, 2)
        self.assertEqual(store.async_delay_save.call_args.args[0]()["raw"], 40)
        await self.lift.shutdown()
        self.assertEqual(store.async_save.await_args.args[0]["raw"], 40)
        self.assertFalse(self.writes())

    async def test_restart_restores_display_not_live_sample(self):
        previous = {"raw": 1750, "measured_at": "2026-12-24T20:00:00+00:00"}
        store = NS(async_load=AsyncMock(return_value=previous),
                   async_delay_save=Mock(), async_save=AsyncMock())
        with patch.object(cover, "Store", return_value=store) as factory:
            await self.lift._restore_position()
        factory.assert_called_once_with(None, 1, "linak_ble_remote.fake.position", atomic_writes=True)
        attrs = self.lift._attr_extra_state_attributes
        self.assertEqual(attrs["last_known_position"], 35)
        self.assertEqual(attrs["last_known_limit"], "between")
        self.assertEqual(attrs["last_known_at"], previous["measured_at"])
        self.assertTrue(attrs["last_known_restored"])
        self.assertEqual(self.lift._attr_current_cover_position, 35)
        self.assertFalse(self.lift._attr_is_closed)
        self.assertTrue(attrs["position_restored"])
        self.assertNotIn("raw_position", attrs)
        self.assertIsNone(self.lift._travel_sample)
        self.inputs(TimeoutError())
        await self.lift._initial_read()
        attrs = self.lift._attr_extra_state_attributes
        self.assertEqual(attrs["last_known_position"], 35)
        self.assertTrue(attrs["last_known_restored"])
        self.assertTrue(attrs["position_restored"])
        self.assertEqual(self.lift._attr_current_cover_position, 35)
        self.assertIsNone(self.lift._travel)
        self.assertFalse(self.writes())
        store.async_delay_save.assert_not_called()
        self.inputs(40)
        await self.lift.diagnostic_read()
        attrs = self.lift._attr_extra_state_attributes
        self.assertEqual(attrs["last_known_position"], 100)
        self.assertFalse(attrs["last_known_restored"])
        self.assertFalse(attrs["position_restored"])
        self.assertEqual(self.lift._attr_current_cover_position, 100)
        self.assertEqual(store.async_delay_save.call_args.args[0]()["raw"], 40)

    async def test_restored_endpoints_and_command_invalidation(self):
        for raw, percent, closed in [(40, 100, False), (2670, 0, True)]:
            store = NS(async_load=AsyncMock(return_value={
                "raw": raw, "measured_at": "2026-12-24T20:00:00+00:00"}),
                async_delay_save=Mock(), async_save=AsyncMock())
            with patch.object(cover, "Store", return_value=store):
                await self.lift._restore_position()
            self.assertEqual(self.lift._attr_current_cover_position, percent)
            self.assertEqual(self.lift._attr_is_closed, closed)
            self.assertTrue(self.lift._attr_extra_state_attributes["position_restored"])
            self.assertIsNone(self.lift._travel_sample)
            self.lift._record(None)
            self.assertFalse(self.lift._attr_extra_state_attributes["position_restored"])
            self.assertIsNone(self.lift._attr_current_cover_position)
            # Later read errors must not resurrect the startup position.
            self.lift._record(None, preserve_restored=True)
            self.assertIsNone(self.lift._attr_current_cover_position)
            store.async_delay_save.assert_not_called()
        self.assertFalse(self.writes())

    async def test_restored_position_replaced_by_live_motion(self):
        store = NS(async_load=AsyncMock(return_value={
            "raw": 2670, "measured_at": "2026-12-24T20:00:00+00:00"}),
            async_delay_save=Mock(), async_save=AsyncMock())
        with patch.object(cover, "Store", return_value=store):
            await self.lift._restore_position()
        self.lift._record(1500, "open", speed=-20)
        self.assertTrue(self.lift._attr_is_opening)
        self.assertFalse(self.lift._attr_extra_state_attributes["position_restored"])
        self.assertTrue(self.lift.last_known_restored)
        self.assertEqual(self.lift._attr_current_cover_position, 44)
        self.lift._record(None, preserve_restored=True)
        self.assertIsNone(self.lift._attr_current_cover_position)
        store.async_delay_save.assert_not_called()

    async def test_invalid_stored_position_ignored(self):
        for data in ({"raw": 3000, "measured_at": "2026-12-24T20:00:00+00:00"},
                     {"raw": 40, "measured_at": "bad"},
                     {"raw": True, "measured_at": "2026-12-24T20:00:00+00:00"}):
            store = NS(async_load=AsyncMock(return_value=data),
                       async_delay_save=Mock(), async_save=AsyncMock())
            with patch.object(cover, "Store", return_value=store):
                await self.lift._restore_position()
            self.assertEqual(self.lift.last_known, {})
            self.assertIsNone(self.lift._attr_current_cover_position)

    async def test_restore_does_not_save_unmeasured_position_on_shutdown(self):
        store = NS(async_load=AsyncMock(return_value={
            "raw": 40, "measured_at": "2026-12-24T20:00:00+00:00"}),
            async_delay_save=Mock(), async_save=AsyncMock())
        with patch.object(cover, "Store", return_value=store):
            await self.lift._restore_position()
        await self.lift.shutdown()
        store.async_save.assert_not_awaited()
        store.async_delay_save.assert_not_called()
        self.assertFalse(self.writes())

    async def test_storage_failure_does_not_interrupt_control(self):
        await self.lift._restore_position()
        self.lift._position_store.async_delay_save.side_effect = OSError("disk")
        self.inputs(40, 40, 2670, 2670, 2670, 2670)
        await self.lift.async_close_cover()
        self.assertEqual(self.writes(), ["4700"])
        self.assertTrue(self.lift._attr_is_closed)

    async def test_enum_sensor_tracks_three_rest_positions_and_preserves_history(self):
        self.runtime.lift = self.lift
        self.runtime.position_listeners = set()
        entity = sensor.LiftPosition(self.entry)
        entity.async_write_ha_state = Mock()
        await entity.async_added_to_hass()
        self.assertIsNone(entity.native_value)
        self.assertEqual(entity._attr_options, ["open", "closed", "between"])
        for raw, expected in [(40, "open"), (1300, "between"), (2670, "closed")]:
            self.lift._record(raw, speed=0)
            self.assertEqual(entity.native_value, expected)
            self.assertTrue(entity.extra_state_attributes["current_confirmed"])
        self.lift._record(2200, "open", speed=-1632)
        self.assertEqual(entity.native_value, "closed")
        self.assertFalse(entity.extra_state_attributes["current_confirmed"])
        self.lift._record(None)
        self.assertEqual(entity.native_value, "closed")
        self.assertFalse(entity.extra_state_attributes["current_confirmed"])
        self.assertGreater(entity.async_write_ha_state.call_count, 0)
        entity.remove_callback()
        self.assertFalse(self.runtime.position_listeners)

    async def test_enum_sensor_restored_before_first_live_measurement(self):
        self.runtime.lift = self.lift
        self.runtime.position_listeners = set()
        entity = sensor.LiftPosition(self.entry)
        entity.async_write_ha_state = Mock()
        await entity.async_added_to_hass()
        store = NS(async_load=AsyncMock(return_value={
            "raw": 1300, "measured_at": "2026-12-24T20:00:00+00:00"}),
            async_delay_save=Mock(), async_save=AsyncMock())
        with patch.object(cover, "Store", return_value=store):
            await self.lift._restore_position()
        self.assertEqual(entity.native_value, "between")
        self.assertTrue(entity.extra_state_attributes["restored"])
        self.assertFalse(entity.extra_state_attributes["current_confirmed"])
        self.assertEqual(self.lift._attr_current_cover_position, 52)
        entity.async_write_ha_state.assert_called_once()
        self.lift._record(1300, speed=0)
        self.assertFalse(entity.extra_state_attributes["restored"])
        self.assertTrue(entity.extra_state_attributes["current_confirmed"])
        self.assertFalse(self.writes())

