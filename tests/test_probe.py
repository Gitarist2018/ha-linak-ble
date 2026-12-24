"""Offline checks with synthetic BLE objects. Run python -m unittest discover -s tests."""
import asyncio
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

bt = NS()
notify = Mock()
modules = {"bleak": NS(BleakClient=Mock()),
           "homeassistant.components": NS(bluetooth=bt, persistent_notification=notify),
           "homeassistant.components.button": NS(ButtonEntity=object)}
with patch.dict(sys.modules, modules):
    from custom_components.linak_test import probe as p, button


def sighting(has_uuid=False, source="chosen", name="BLE2LIN demo", address="receiver"):
    return NS(scanner=NS(source=source), ble_device=NS(address=address),
              advertisement=NS(rssi=-75, local_name=name,
                               service_uuids=[p.SERVICE.upper()] if has_uuid else []))


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = NS(connect=AsyncMock(), disconnect=AsyncMock(),
                         services=[NS(uuid="service", characteristics=[
                             NS(uuid="position", properties=["read"])])])
        p.BleakClient = Mock(return_value=self.client)
        self.scan = bt.async_scanner_devices_by_address = Mock()
        self.msg = Mock()

    async def simulate(self, states):
        self.scan.side_effect = states
        with patch.object(p.asyncio, "sleep", AsyncMock()):
            return await p.probe(None, "receiver", "chosen", automatic=True, notify=self.msg)

    async def test_rising_edge(self):
        wanted = sighting(True)
        out = await self.simulate([[sighting()], [sighting(True, "other")],
                                   [sighting(True, address="other")], [wanted]])
        self.assertIn("position", out)
        self.assertIs(p.BleakClient.call_args.args[0], wanted.ble_device)
        self.client.connect.assert_awaited_once()
        self.client.disconnect.assert_awaited_once()

    async def test_retained_uuid_and_scanner_gap(self):
        await self.simulate([[sighting(True)], [], [sighting(True)], [sighting()], [sighting(True)]])
        self.assertEqual(self.scan.call_count, 5)
        self.client.connect.assert_awaited_once()

    async def test_timeout(self):
        with patch.object(p, "WAIT_SECONDS", 0):
            out = await self.simulate([[sighting(True)]])
        self.assertIn("Zeit abgelaufen", out)
        p.BleakClient.assert_not_called()

    async def test_wrong_name(self):
        await self.simulate([[], [sighting(True, name="different")]])
        p.BleakClient.assert_not_called()

    async def test_manual(self):
        self.scan.return_value = [sighting()]
        out = await p.probe(None, "receiver", "chosen")
        self.assertIn("Verbunden", out)

    async def test_failure(self):
        self.client.connect.side_effect = RuntimeError("GATT_ERROR")
        out = await self.simulate([[], [sighting(True)]])
        self.assertIn("GATT_ERROR", out)
        self.client.disconnect.assert_awaited_once()

    async def test_cancel_and_duplicate(self):
        entry = NS(entry_id="fake", data={"address":"receiver", "source":"chosen"},
                   async_create_background_task=lambda hass, coro, name: asyncio.create_task(coro))
        session = button.Session(None, entry)
        self.scan.return_value = [sighting()]
        await session.press("wait")
        task = session.task
        await asyncio.sleep(0)
        await session.press("test")
        self.assertIs(task, session.task)
        await session.press("cancel")
        self.assertTrue(task.cancelled())
        p.BleakClient.assert_not_called()
        await session.press("test")
        await session.task
        self.client.connect.assert_awaited_once()

    async def test_cancel_during_connect(self):
        gate = asyncio.Event()
        async def hold():
            gate.set()
            await asyncio.Event().wait()
        self.scan.return_value = [sighting()]
        self.client.connect.side_effect = hold
        task = asyncio.create_task(p.probe(None, "receiver", "chosen"))
        await asyncio.wait_for(gate.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.client.disconnect.assert_awaited_once()

    async def live(self, payloads, seconds=0.1):
        self.scan.return_value = [sighting(True)]
        cleanup = Mock()
        def register(hass, callback, address):
            for raw, source, services in payloads:
                adv = sighting(True)
                info = NS(address=address, device=adv.ble_device, connectable=True,
                          advertisement=adv.advertisement, source=source,
                          service_uuids=services, raw=raw)
                asyncio.get_running_loop().call_soon(callback, info)
            return cleanup
        with patch.object(bt, "async_register_advertisement_callback", register, create=True), \
             patch.object(p, "WAIT_SECONDS", seconds):
            result = await p.probe(None, "receiver", "chosen", automatic=True, notify=self.msg)
        cleanup.assert_called_once()
        return result

    async def test_live_with_cached_uuid(self):
        packet = bytes.fromhex("02010611078af715029c00498a24108a330100fa99")
        result = await self.live([(packet, "chosen", [p.SERVICE])] * 2)
        self.assertIn("Funkpaket", result)
        self.client.connect.assert_awaited_once()

    async def test_merged_uuid_is_ignored(self):
        raw = bytes.fromhex("11068af715029c00498a24108a330100fa99")
        result = await self.live([(raw, "other", [p.SERVICE]),
                                  (b"\x02\x01\x06", "chosen", [p.SERVICE]),
                                  (b"\x11\xff"+raw[2:], "chosen", [p.SERVICE]),
                                  (raw[:-1], "chosen", [p.SERVICE])], 0.02)
        self.assertIn("3 neue Meldungen", result)
        p.BleakClient.assert_not_called()

    async def test_live_without_raw_requires_edge(self):
        result = await self.live([(None, "chosen", uuids)
                                  for uuids in ([p.SERVICE], [], [p.SERVICE])])
        self.assertIn("ohne Rohdaten", result)

    async def test_cancel_removes_live_subscription(self):
        cleanup = Mock()
        with patch.object(bt, "async_register_advertisement_callback", lambda *a: cleanup, create=True):
            self.scan.return_value = [sighting(True)]
            task = asyncio.create_task(p.probe(None, "receiver", "chosen", automatic=True, notify=self.msg))
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        cleanup.assert_called_once()
        p.BleakClient.assert_not_called()
