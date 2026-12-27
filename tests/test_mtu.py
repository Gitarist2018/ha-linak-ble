"""HA MTU service contract tests, with no Bluetooth or home automation required."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from custom_components.linak_ble_remote.mtu import reconcile, normalize_mac, PACKAGE_YAML

LIFT = "CD:A5:11:22:DD:5B"
APOLLO = "F0:9E:9E:7A:66:3A"
ATOM = "F4:65:0B:07:93:D2"
OTHER = "12:34:56:78:9A:BC"


class Proxy:
    def __init__(self, adapter, dynamic=(), static=()):
        self.adapter = adapter
        self.dynamic = set(dynamic)
        self.static = set(static)
        self.calls = []
        self.persisted = True
        self.online = True
        self.wrong_ack = False

    async def dispatch(self, data):
        op, address, adapter = (data[key] for key in ("operation", "address", "adapter"))
        self.calls.append((op, address, adapter))
        if not self.online:
            raise TimeoutError
        ok = True
        if op != "query":
            assert adapter == self.adapter
            if op == "enable":
                self.dynamic.add(address)
            elif op == "disable":
                self.dynamic.discard(address)
        return {"version": "1.0.0", "address": address,
                "adapter": OTHER if op != "query" and self.wrong_ack else self.adapter,
                "ok": ok, "static": address in self.static, "dynamic": address in self.dynamic,
                "enabled": address in self.static or address in self.dynamic,
                "persisted": self.persisted, "count": len(self.dynamic), "capacity": 16}


class MtuTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.apollo = Proxy(APOLLO)
        self.atom = Proxy(ATOM)
        self.proxies = {"apollo_linak_mtu_v1": self.apollo, "atom_linak_mtu_v1": self.atom}
        self.hass = SimpleNamespace(services=SimpleNamespace(
            async_services=Mock(side_effect=lambda: {"esphome": {**self.proxies, "other_action": None}}),
            async_call=AsyncMock(side_effect=self.call),
        ))

    async def call(self, domain, name, data, **kw):
        assert domain == "esphome" and kw == {"blocking": True, "return_response": True}
        return await self.proxies[name].dispatch(data)

    async def test_auto_matches_adapter_not_name_and_is_idempotent(self):
        self.atom.dynamic.add(OTHER)
        first = await reconcile(self.hass, LIFT.lower(), APOLLO.lower(), "auto")
        self.assertEqual(first["state"], "active")
        self.assertTrue(first["confirmed"])
        self.assertEqual(self.apollo.dynamic, {LIFT})
        self.assertEqual(self.atom.dynamic, {OTHER})
        await reconcile(self.hass, LIFT, APOLLO, "auto")
        self.assertEqual([x[0] for x in self.apollo.calls], ["query", "enable", "query"])
        self.assertEqual([x[0] for x in self.atom.calls], ["query", "query"])

    async def test_switch_and_disable_preserve_other_peers(self):
        self.apollo.dynamic.update((LIFT, OTHER))
        result = await reconcile(self.hass, LIFT, ATOM, "auto")
        self.assertEqual(result["state"], "active")
        self.assertEqual(self.apollo.dynamic, {OTHER})
        self.assertEqual(self.atom.dynamic, {LIFT})
        result = await reconcile(self.hass, LIFT, ATOM, "standard")
        self.assertEqual(result["state"], "standard")
        self.assertEqual(self.atom.dynamic, set())
        self.assertEqual(self.apollo.dynamic, {OTHER})

    async def test_legacy_or_offline_leaves_old_exception(self):
        self.apollo.online = False
        self.atom.dynamic.add(LIFT)
        self.assertEqual((await reconcile(self.hass, LIFT, APOLLO, "auto"))["state"], "not_detected")
        self.assertEqual((await reconcile(self.hass, LIFT, APOLLO, "skip"))["state"], "required_unavailable")
        self.assertEqual(self.atom.dynamic, {LIFT})

    async def test_no_service_and_non_mac(self):
        self.proxies.clear()
        self.assertEqual((await reconcile(self.hass, LIFT, APOLLO, "standard"))["state"], "standard_unverified")
        self.assertEqual((await reconcile(self.hass, LIFT, "local", "auto"))["state"], "not_applicable")
        self.hass.services.async_call.assert_not_called()

    async def test_disabling_static_never_claims_standard(self):
        self.apollo.static.add(LIFT)
        self.assertEqual((await reconcile(self.hass, LIFT, APOLLO, "auto"))["state"], "static_active")
        self.assertEqual(self.apollo.dynamic, set())
        self.assertEqual((await reconcile(self.hass, LIFT, APOLLO, "standard"))["state"], "static_override")
        self.assertEqual(self.apollo.static, {LIFT})

    async def test_duplicate_adapter_refuses_mutation(self):
        self.atom.adapter = APOLLO
        result = await reconcile(self.hass, LIFT, APOLLO, "auto")
        self.assertEqual(result["state"], "ambiguous")
        self.assertEqual(self.apollo.dynamic, set())
        self.assertEqual(self.atom.dynamic, set())

    async def test_busy_during_query_does_not_mutate(self):
        result = await reconcile(self.hass, LIFT, APOLLO, "auto", lambda: False)
        self.assertEqual(result["state"], "pending")
        self.assertEqual(self.apollo.dynamic, set())

    async def test_bad_ack_or_flash_failure_not_confirmed(self):
        self.apollo.wrong_ack = True
        result = await reconcile(self.hass, LIFT, APOLLO, "auto")
        self.assertEqual(result["state"], "error")
        self.assertFalse(result["confirmed"])
        self.apollo.wrong_ack = False
        self.apollo.persisted = False
        result = await reconcile(self.hass, LIFT, APOLLO, "auto")
        self.assertEqual(result["state"], "error")
        self.assertFalse(result["confirmed"])

    def test_strict_mac_and_yaml_ref(self):
        self.assertIsNone(normalize_mac("00:00:00:00:00:00"))
        self.assertIsNone(normalize_mac(LIFT + " "))
        self.assertEqual(normalize_mac(LIFT.lower()), LIFT)
        self.assertNotIn(LIFT, PACKAGE_YAML)
        self.assertIn("esphome-mtu-dynamic-2026.12.2-v1", PACKAGE_YAML)
