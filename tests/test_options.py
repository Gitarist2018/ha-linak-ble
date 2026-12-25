"""Simulated options flow tests: no HA installation or BLE hardware needed."""
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock


class FakeConfigFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()


class FakeOptionsFlow:
    def async_show_form(self, **kwargs):
        return {"type": "form", **kwargs}

    def async_create_entry(self, **kwargs):
        return {"type": "entry", **kwargs}


bluetooth = NS(async_scanner_devices_by_address=Mock())
modules = {
    "probatio": NS(Schema=lambda value: value, Required=lambda key, **kw: key,
                   Coerce=lambda *args: None, Range=lambda **kw: None, All=lambda *args: None),
    "homeassistant": NS(config_entries=NS(ConfigFlow=FakeConfigFlow,
                                          OptionsFlowWithReload=FakeOptionsFlow)),
    "homeassistant.core": NS(callback=lambda f: f),
    "homeassistant.components": NS(bluetooth=bluetooth),
    "homeassistant.helpers": NS(selector=NS(SelectSelector=lambda data: data)),
}
with patch.dict(sys.modules, modules):
    from custom_components.linak_test.config_flow import LiftOptions
from custom_components.linak_test import selected_route


class OptionsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.flow = LiftOptions()
        self.flow.hass = object()
        self.entry = NS(entry_id="stable", data={"address": "lift", "source": "atom"},
                        options={"mode": "direct", "opened": 40, "closed": 2670,
                                 "tolerance": 5, "interval": 0, "keep_alive": 0,
                                 "pulse_stop": False, "future_option": True},
                        runtime_data=NS(busy=False, lift=NS(session_held=False)))
        self.flow.config_entry = self.entry
        bluetooth.async_scanner_devices_by_address.reset_mock()
        bluetooth.async_scanner_devices_by_address.return_value = [
            NS(scanner=NS(source="apollo", name="Apollo"), advertisement=NS(rssi=-90)),
        ]

    async def test_old_offline_and_new_visible(self):
        result = await self.flow.async_step_init()
        self.assertEqual(result["data_schema"]["source"]["options"], [
            {"value": "apollo", "label": "Apollo (apollo) · -90 dBm"},
            {"value": "atom", "label": "atom"},
        ])
        bluetooth.async_scanner_devices_by_address.assert_called_once_with(
            self.flow.hass, "lift", connectable=True)
        self.assertEqual(selected_route(self.entry)["source"], "atom")

    async def test_switch_preserves_config_and_address(self):
        result = await self.flow.async_step_init({**self.entry.options, "source": "apollo"})
        self.assertEqual(result["type"], "entry")
        self.entry.options = result["data"]
        self.assertEqual(selected_route(self.entry), {"address": "lift", "source": "apollo"})
        self.assertEqual(self.entry.data, {"address": "lift", "source": "atom"})
        self.assertEqual(self.entry.entry_id, "stable")
        self.assertEqual(self.entry.options["mode"], "direct")
        self.assertTrue(self.entry.options["future_option"])

    async def test_unknown_proxy_rejected(self):
        result = await self.flow.async_step_init({**self.entry.options, "source": "other"})
        self.assertEqual(result["errors"], {"source": "proxy_not_seen"})

    async def test_busy_or_held_rejects_switch(self):
        for busy, held in [(True, False), (False, True)]:
            self.entry.runtime_data.busy = busy
            self.entry.runtime_data.lift.session_held = held
            result = await self.flow.async_step_init({**self.entry.options, "source": "apollo"})
            self.assertEqual(result["errors"], {"base": "proxy_busy"})

    async def test_current_proxy_can_remain_offline(self):
        result = await self.flow.async_step_init({**self.entry.options, "source": "atom"})
        self.assertEqual(result["type"], "entry")
        self.assertEqual(result["data"]["source"], "atom")
