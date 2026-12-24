"""Offline checks with synthetic BLE objects. Run python -m unittest discover -s tests."""
import asyncio
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

bt = Mock()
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
