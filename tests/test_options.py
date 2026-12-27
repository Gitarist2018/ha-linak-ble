"""Simulated options flow tests: no HA installation or BLE hardware needed."""
import sys
import re
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock, AsyncMock


class FakeConfigFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()


class FakeOptionsFlow:
    def async_show_form(self, **kwargs):
        return {"type": "form", **kwargs}

    def async_create_entry(self, **kwargs):
        return {"type": "entry", **kwargs}


bluetooth = NS(async_scanner_devices_by_address=Mock(), async_discovered_service_info=Mock())
modules = {
    "probatio": NS(Schema=lambda value: value, Required=lambda key, **kw: key,
                   Coerce=lambda *args: None, Range=lambda **kw: None, All=lambda *args: None),
    "homeassistant": NS(config_entries=NS(ConfigFlow=FakeConfigFlow,
                                          OptionsFlowWithReload=FakeOptionsFlow)),
    "homeassistant.util": NS(slugify=lambda name: re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")),
    "homeassistant.core": NS(callback=lambda f: f),
    "homeassistant.components": NS(bluetooth=bluetooth),
    "homeassistant.helpers": NS(selector=NS(SelectSelector=lambda data: data, NumberSelector=lambda data: data)),
}
with patch.dict(sys.modules, modules):
    from custom_components.linak_ble_remote.config_flow import LiftOptions, LinakFlow, vol
from custom_components.linak_ble_remote import selected_route, lift_name, lift_object_id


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

    async def asyncSetUp(self):
        await self.flow.async_step_init({"mode": "direct"})
        bluetooth.async_scanner_devices_by_address.reset_mock()

    async def test_profile_selection_and_visible_fields(self):
        form = await self.flow.async_step_init()
        self.assertEqual(form["step_id"], "init")
        self.assertEqual(set(form["data_schema"]), {"mode"})
        self.assertEqual(form["data_schema"]["mode"]["options"], ["read", "test", "drive", "direct"])
        common = {"lift_name", "source", "mtu_mode", "opened", "closed", "tolerance", "interval"}
        for mode, extra in {
            "direct": {"direct_keep_alive"},
            "read": set(),
            "test": {"pulse_stop"},
            "drive": {"pulse_stop", "keep_alive"},
        }.items():
            form = await self.flow.async_step_init({"mode": mode})
            self.assertEqual(form["step_id"], "profile")
            self.assertEqual(set(form["data_schema"]), common | extra)
        invalid = await self.flow.async_step_init({"mode": "invalid"})
        self.assertEqual(invalid["errors"], {"mode": "invalid_mode"})

    async def test_switching_profiles_preserves_hidden_values(self):
        self.entry.options.update(direct_keep_alive=90, keep_alive=17, pulse_stop=True)
        await self.flow.async_step_init({"mode": "drive"})
        result = await self.flow.async_step_profile({"keep_alive": 22, "direct_keep_alive": 0})
        self.assertEqual(result["data"]["mode"], "drive")
        self.assertEqual(result["data"]["direct_keep_alive"], 90)
        self.entry.options = result["data"]
        await self.flow.async_step_init({"mode": "direct"})
        result = await self.flow.async_step_profile({"direct_keep_alive": 60, "pulse_stop": False, "keep_alive": 0})
        self.assertEqual(result["data"]["mode"], "direct")
        self.assertEqual(result["data"]["keep_alive"], 22)
        self.assertTrue(result["data"]["pulse_stop"])
        self.assertEqual(result["data"]["direct_keep_alive"], 60)

    async def test_mode_switch_does_not_save_until_profile_submitted(self):
        await self.flow.async_step_init({"mode": "read"})
        self.assertEqual(self.entry.options["mode"], "direct")
        self.entry.runtime_data.lift.session_held = True
        result = await self.flow.async_step_profile({})
        self.assertEqual(result["errors"], {"base": "proxy_busy"})
        self.assertEqual(self.entry.options["mode"], "direct")

    async def test_direct_hold_defaults_and_independent_setting(self):
        with patch.object(vol, "Required", wraps=vol.Required) as required:
            form = await self.flow.async_step_profile()
            required.assert_any_call("direct_keep_alive", default=45)
            self.assertEqual(form["data_schema"]["direct_keep_alive"],
                             {"min": 0, "max": 120, "step": 1, "mode": "box", "unit_of_measurement": "s"})
            self.assertNotIn("keep_alive", [call.args[0] for call in required.call_args_list])
        for seconds in (0, 90, 120):
            result = await self.flow.async_step_profile({**self.entry.options, "direct_keep_alive": seconds})
            self.assertEqual(result["type"], "entry")
            self.assertEqual(result["data"]["direct_keep_alive"], seconds)
            self.assertEqual(result["data"]["keep_alive"], 0)

    async def test_all_numeric_fields_use_boxes(self):
        for mode in ("read", "direct", "drive", "test"):
            form = await self.flow.async_step_init({"mode": mode})
            for key, upper in (("opened", 65534), ("closed", 65534), ("tolerance", 100), ("interval", 3600)):
                expected = {"min": 0, "max": upper, "step": 1, "mode": "box"}
                if key == "interval":
                    expected["unit_of_measurement"] = "s"
                self.assertEqual(form["data_schema"][key], expected)

    async def test_common_numeric_bounds_and_integer_persistence(self):
        for key, upper in (("opened", 65534), ("closed", 65534), ("tolerance", 100), ("interval", 3600)):
            for value in (-1, upper+1, 1.5, float("nan"), True):
                result = await self.flow.async_step_profile({key: value})
                self.assertEqual(result["errors"], {key: "invalid_number"})
        result = await self.flow.async_step_profile({
            "opened": 50.0, "closed": 3000.0, "tolerance": 12.0, "interval": 120.0
        })
        self.assertEqual(result["type"], "entry")
        for key, value in (("opened", 50), ("closed", 3000), ("tolerance", 12), ("interval", 120)):
            self.assertIs(type(result["data"][key]), int)
            self.assertEqual(result["data"][key], value)
        for seconds in (1, 59):
            result = await self.flow.async_step_profile({"interval": seconds})
            self.assertEqual(result["errors"], {"interval": "too_short"})
        result = await self.flow.async_step_profile({"opened": 2665, "closed": 2670, "tolerance": 5})
        self.assertEqual(result["errors"], {"base": "overlap"})

    async def test_hold_box_shows_saved_values_and_enforces_whole_seconds(self):
        for mode, key, upper in (("direct", "direct_keep_alive", 120), ("drive", "keep_alive", 30)):
            self.entry.options[key] = 15
            with patch.object(vol, "Required", wraps=vol.Required) as required:
                form = await self.flow.async_step_init({"mode": mode})
                required.assert_any_call(key, default=15)
                self.assertEqual(form["data_schema"][key],
                                 {"min": 0, "max": upper, "step": 1, "mode": "box", "unit_of_measurement": "s"})
            result = await self.flow.async_step_profile({key: 20.0})
            self.assertEqual(result["data"][key], 20)
            self.assertIs(type(result["data"][key]), int)
            for value in (-1, upper+1, 1.5, float("nan"), True):
                result = await self.flow.async_step_profile({key: value})
                self.assertEqual(result["errors"], {key: "invalid_number"})

    async def test_direct_hold_changes_rejected_while_busy_or_held(self):
        for busy, held in [(True, False), (False, True)]:
            self.entry.runtime_data.busy = busy
            self.entry.runtime_data.lift.session_held = held
            result = await self.flow.async_step_profile({**self.entry.options, "direct_keep_alive": 90})
            self.assertEqual(result["errors"], {"base": "proxy_busy"})

    async def test_mtu_settings_and_copyable_package(self):
        result = await self.flow.async_step_profile()
        self.assertEqual(result["data_schema"]["mtu_mode"]["options"],
                         ["auto", "skip", "standard"])
        self.assertIn("packages:", result["description_placeholders"]["mtu_yaml"])
        self.assertIn("linak-mtu.yaml@esphome-mtu-dynamic-2026.12.2-v1",
                      result["description_placeholders"]["mtu_yaml"])
        result = await self.flow.async_step_profile({**self.entry.options, "mtu_mode": "standard"})
        self.assertEqual(result["type"], "entry")
        self.assertEqual(result["data"]["mtu_mode"], "standard")

    async def test_mtu_change_during_held_session_is_rejected(self):
        self.entry.runtime_data.lift.session_held = True
        result = await self.flow.async_step_profile({**self.entry.options, "mtu_mode": "standard"})
        self.assertEqual(result["errors"], {"base": "proxy_busy"})

    async def test_old_offline_and_new_visible(self):
        result = await self.flow.async_step_profile()
        self.assertEqual(result["data_schema"]["source"]["options"], [
            {"value": "apollo", "label": "Apollo (apollo) · -90 dBm"},
            {"value": "atom", "label": "atom"},
        ])
        bluetooth.async_scanner_devices_by_address.assert_called_once_with(
            self.flow.hass, "lift", connectable=True)
        self.assertEqual(selected_route(self.entry)["source"], "atom")

    async def test_switch_preserves_config_and_address(self):
        result = await self.flow.async_step_profile({**self.entry.options, "source": "apollo"})
        self.assertEqual(result["type"], "entry")
        self.entry.options = result["data"]
        self.assertEqual(selected_route(self.entry), {"address": "lift", "source": "apollo"})
        self.assertEqual(self.entry.data, {"address": "lift", "source": "atom"})
        self.assertEqual(self.entry.entry_id, "stable")
        self.assertEqual(self.entry.options["mode"], "direct")
        self.assertTrue(self.entry.options["future_option"])

    async def test_unknown_proxy_rejected(self):
        result = await self.flow.async_step_profile({**self.entry.options, "source": "other"})
        self.assertEqual(result["errors"], {"source": "proxy_not_seen"})

    async def test_busy_or_held_rejects_switch(self):
        for busy, held in [(True, False), (False, True)]:
            self.entry.runtime_data.busy = busy
            self.entry.runtime_data.lift.session_held = held
            result = await self.flow.async_step_profile({**self.entry.options, "source": "apollo"})
            self.assertEqual(result["errors"], {"base": "proxy_busy"})

    async def test_current_proxy_can_remain_offline(self):
        result = await self.flow.async_step_profile({**self.entry.options, "source": "atom"})
        self.assertEqual(result["type"], "entry")
        self.assertEqual(result["data"]["source"], "atom")

    async def test_existing_name_default_and_rename(self):
        with patch.object(vol, "Required", wraps=vol.Required) as required:
            await self.flow.async_step_profile()
            required.assert_any_call("lift_name", default="Männertraum")
        result = await self.flow.async_step_profile({**self.entry.options, "lift_name": "  Fernseher  "})
        self.assertEqual(result["type"], "entry")
        self.entry.options = result["data"]
        self.assertEqual(lift_name(self.entry), "Fernseher")
        self.assertEqual(lift_object_id(self.entry), "maennertraum")
        self.assertEqual(self.entry.options["mode"], "direct")
        self.assertTrue(self.entry.options["future_option"])
        self.assertEqual(selected_route(self.entry)["source"], "atom")

    async def test_new_entry_rename_does_not_change_id(self):
        self.entry.data.update(lift_name="TV-Lift", object_id="tv_lift")
        result = await self.flow.async_step_profile({**self.entry.options, "lift_name": "TV Schlafzimmer"})
        self.entry.options = result["data"]
        self.assertEqual(lift_name(self.entry), "TV Schlafzimmer")
        self.assertEqual(lift_object_id(self.entry), "tv_lift")

    async def test_empty_name_rejected(self):
        result = await self.flow.async_step_profile({**self.entry.options, "lift_name": "  "})
        self.assertEqual(result["errors"], {"lift_name": "invalid_lift_name"})

    async def test_busy_or_held_rejects_rename(self):
        for busy, held in [(True, False), (False, True)]:
            self.entry.runtime_data.busy = busy
            self.entry.runtime_data.lift.session_held = held
            result = await self.flow.async_step_profile({**self.entry.options, "lift_name": "TV"})
            self.assertEqual(result["errors"], {"base": "proxy_busy"})


class SetupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.flow = LinakFlow()
        self.flow.hass = object()
        self.flow.async_show_form = lambda **kwargs: {"type": "form", **kwargs}
        self.flow.async_create_entry = lambda **kwargs: {"type": "entry", **kwargs}
        self.flow.async_set_unique_id = AsyncMock()
        self.flow._abort_if_unique_id_configured = Mock()
        bluetooth.async_discovered_service_info.return_value = [NS(name="BLE2LIN", address="lift")]
        bluetooth.async_scanner_devices_by_address.return_value = [
            NS(scanner=NS(source="apollo", name="Apollo"), advertisement=NS(rssi=-90)),
        ]

    async def test_prefilled_name(self):
        with patch.object(vol, "Required", wraps=vol.Required) as required:
            await self.flow.async_step_user()
            required.assert_any_call("lift_name", default="TV-Lift")
        result = await self.flow.async_step_user({"route": "lift|apollo"})
        self.assertEqual(result["data"], {"address": "lift", "source": "apollo",
                                         "lift_name": "TV-Lift", "object_id": "tv_lift"})

    async def test_custom_name(self):
        result = await self.flow.async_step_user({"route": "lift|apollo", "lift_name": "  TV Zimmer  "})
        self.assertEqual(result["data"]["lift_name"], "TV Zimmer")
        self.assertEqual(result["data"]["object_id"], "tv_zimmer")
        self.flow.async_set_unique_id.assert_awaited_once_with("lift")

    async def test_blank_name(self):
        result = await self.flow.async_step_user({"route": "lift|apollo", "lift_name": "  "})
        self.assertEqual(result["errors"], {"lift_name": "invalid_lift_name"})
        self.flow.async_set_unique_id.assert_not_awaited()
