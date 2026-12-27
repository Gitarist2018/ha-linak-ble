"""Offline checks with synthetic BLE objects. Run python -m unittest discover -s tests."""
import asyncio
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

bt = NS()
notify = Mock()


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
           "homeassistant.helpers.entity": NS(EntityCategory=NS(DIAGNOSTIC="diagnostic")),
           "homeassistant.components": NS(bluetooth=bt, persistent_notification=notify),
           "homeassistant.components.button": NS(ButtonEntity=object)}
with patch.dict(sys.modules, modules):
    from custom_components.linak_ble_remote import probe as p, button, pairing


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
        entry = NS(runtime_data=NS(busy=False), entry_id="fake", data={"address":"receiver", "source":"chosen"}, options={},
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

    async def test_position_button_preserves_held_session(self):
        lift = NS(session_held=True, set_phase=Mock(), release_session=AsyncMock(),
                  diagnostic_read=AsyncMock(return_value="Position bereit"))
        entry = NS(runtime_data=NS(busy=False, lift=lift), entry_id="fake",
                   data={"address":"receiver", "source":"chosen"}, options={},
                   async_create_background_task=lambda hass, coro, name: asyncio.create_task(coro))
        session = button.Session(None, entry)
        await session.press("position")
        await session.task
        lift.diagnostic_read.assert_awaited_once()
        lift.release_session.assert_not_awaited()
        self.assertFalse(entry.runtime_data.busy)
        lift.set_phase.assert_called_with("standby")

    async def test_diagnostics_use_new_proxy(self):
        entry = NS(runtime_data=NS(busy=False, lift=None), entry_id="fake",
                   data={"address":"receiver", "source":"chosen"}, options={"source":"apollo"},
                   async_create_background_task=lambda hass, coro, name: asyncio.create_task(coro))
        session = button.Session(None, entry)
        with patch.object(button, "probe", AsyncMock(return_value="OK")) as probe:
            await session.press("test")
            await session.task
            probe.assert_awaited_once_with(None, "receiver", "apollo", automatic=False,
                                          notify=session.notify)
        with patch.object(button, "pair_and_check", AsyncMock(return_value="OK")) as pair:
            await session.press("pair")
            await session.task
            pair.assert_awaited_once_with(None, "receiver", "apollo", session.notify)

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


class PairingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.events = []
        self.clients = []
        self.results = []
        self.packet = bytes.fromhex("11078af715029c00498a24108a330100fa99")
        self.broadcast = b"\x02\x01\x06"
        self.model = "BLE2LIN demo"
        self.fail = None
        self.service = p.SERVICE
        self.cleaned = 0

    def factory(self, device, **kwargs):
        self.assertEqual(device.address, "target")
        idx = len(self.clients)
        async def event(key, value=None):
            self.events.append((idx, key))
            if (idx, key) == self.fail:
                raise RuntimeError("simulated failure")
            return value
        def read(uuid):
            self.assertEqual(uuid, "99fa0021-338a-1024-8a49-009c0215f78a")
            return event("read", bytes.fromhex("34010000"))
        client = NS(services=[NS(uuid=self.service)], connect=lambda: event("connect"),
                    pair=lambda: event("pair"), read_gatt_char=read,
                    disconnect=lambda: event("disconnect"))
        self.clients.append(client)
        return client

    def register(self, hass, fn, address):
        def send(raw, source):
            fn(NS(device=NS(address=address), address=address, source=source,
                  connectable=True, raw=raw, rssi=-81, name=self.model,
                  advertisement=NS(local_name=self.model), service_uuids=[p.SERVICE]))
        loop = asyncio.get_running_loop()
        loop.call_soon(send, self.packet, "different")
        loop.call_soon(send, None, "chosen")
        loop.call_soon(send, self.broadcast, "chosen")
        loop.call_soon(send, self.packet, "chosen")
        def cleanup():
            self.cleaned += 1
        return cleanup

    async def execute(self, position_only=False):
        with patch.object(bt, "async_register_advertisement_callback", self.register, create=True), \
             patch.object(pairing, "BleakClient", self.factory), \
             patch.object(pairing, "RECHECK_SECONDS", 0):
            return await asyncio.wait_for(pairing.pair_and_check(
                None, "target", "chosen", self.results.append, position_only=position_only), 1)

    async def test_complete(self):
        result = await self.execute()
        self.assertEqual(self.events, [(0,"connect"), (0,"pair"), (0,"read"),
                                       (0,"disconnect"), (1,"connect"), (1,"read"), (1,"disconnect")])
        self.assertIn("Paket ohne Service-UUID", result)
        self.assertEqual(result.count("308"), 2)
        self.assertEqual(self.cleaned, 2)

    async def test_denied(self):
        self.fail = (0, "pair")
        self.assertIn("Kopplung fehlgeschlagen", await self.execute())
        self.assertEqual(self.events, [(0,"connect"), (0,"pair"), (0,"disconnect")])

    async def test_no_service(self):
        self.service = "missing"
        self.assertIn("Dienst fehlt", await self.execute())
        self.assertEqual(self.events, [(0,"connect"), (0,"disconnect")])

    async def test_read_error_still_rechecks(self):
        self.fail = (0, "read")
        result = await self.execute()
        self.assertIn("Lesefehler", result)
        self.assertIn("Wiederverbindung gelungen", result)

    async def test_reconnect_error_keeps_pair_result(self):
        self.fail = (1, "connect")
        result = await self.execute()
        self.assertIn("Verbindungsaufbau fehlgeschlagen", result)
        self.assertIn("Pairing vom Bluetooth-Client bestätigt", result)
        self.assertEqual(self.events[-1], (1, "disconnect"))

    async def test_disconnect_error_stops(self):
        self.fail = (0, "disconnect")
        self.assertIn("Trennung nicht bestätigt", await self.execute())
        self.assertEqual(len(self.clients), 1)

    async def test_wrong_name(self):
        self.model = "unrelated"
        self.assertIn("Gerätename weicht ab", await self.execute())
        self.assertFalse(self.events)

    async def test_authenticated_position_no_service_advertisement(self):
        self.packet = self.broadcast
        result = await self.execute(position_only=True)
        self.assertIn("Paket ohne Service-UUID", result)
        self.assertIn("308", result)
        self.assertEqual(self.events, [(0, "connect"), (0, "pair"), (0, "read"), (0, "disconnect")])
        self.assertEqual(self.cleaned, 1)

    async def test_position_pair_error(self):
        self.fail = (0, "pair")
        result = await self.execute(position_only=True)
        self.assertIn("Kopplung fehlgeschlagen", result)
        self.assertEqual(self.events, [(0, "connect"), (0, "pair"), (0, "disconnect")])

    async def test_position_read_error(self):
        self.fail = (0, "read")
        result = await self.execute(position_only=True)
        self.assertIn("Lesefehler", result)
        self.assertEqual(self.events[-1], (0, "disconnect"))

    async def test_observed_value(self):
        client = NS(read_gatt_char=AsyncMock(return_value=bytes.fromhex("bc 04 00 00")))
        self.assertIn("1212", await pairing.read_position(client))
