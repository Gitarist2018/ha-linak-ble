"""Simulated LINAK client and HA entity tests."""
import asyncio
from enum import IntFlag
import struct
import sys
import unittest
from time import monotonic
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch


class Feature(IntFlag):
    OPEN = 1
    CLOSE = 2
    STOP = 8


class HAError(Exception):
    pass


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
    "homeassistant.components.cover": NS(CoverEntity=object, CoverEntityFeature=Feature),
    "homeassistant.exceptions": NS(HomeAssistantError=HAError),
    "homeassistant.helpers.event": NS(async_track_time_interval=Mock()),
}
with patch.dict(sys.modules, modules):
    from custom_components.linak_test import motor, cover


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
        self.assertIsNone(self.lift._attr_is_closed)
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
        self.assertIsNone(self.lift._attr_is_closed)
        self.assertEqual(self.lift._attr_extra_state_attributes["limit"], "between")
