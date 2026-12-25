"""Choose an observed BLE2LIN and its scanner without opening a connection."""
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.components import bluetooth
from homeassistant.helpers import selector
from . import DOMAIN

class LinakFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return LiftOptions()

    async def async_step_user(self, user_input=None):
        choices = {}
        for info in bluetooth.async_discovered_service_info(self.hass, connectable=True):
            name = info.name or ""
            if not name.upper().startswith("BLE2LIN"):
                continue
            for dev in bluetooth.async_scanner_devices_by_address(
                self.hass, info.address, connectable=True
            ):
                source = dev.scanner.source
                key = f"{info.address}|{source}"
                label = (f"{name} ({info.address}) · {dev.scanner.name} "
                         f"({source}) · {dev.advertisement.rssi} dBm")
                choices[key] = label
        if not choices:
            return self.async_abort(reason="not_seen")
        if user_input is not None and user_input.get("route") in choices:
            address, source = user_input["route"].split("|", 1)
            await self.async_set_unique_id(address)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"LINAK {address}", data={"address": address, "source": source}
            )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("route"): selector.SelectSelector({
                    "options": [{"value": key, "label": val} for key, val in choices.items()]
                })
            }),
        )


class LiftOptions(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            if 0 < user_input["interval"] < 60:
                errors["interval"] = "too_short"
            elif abs(user_input["opened"] - user_input["closed"]) <= 2 * user_input["tolerance"]:
                errors["base"] = "overlap"
            else:
                return self.async_create_entry(title="", data=user_input)
        opts = user_input or self.config_entry.options
        schema = {
            vol.Required("mode", default=opts.get("mode", "read")):
                selector.SelectSelector({"options": ["read", "test", "drive", "direct"], "translation_key": "mode"}),
            vol.Required("pulse_stop", default=opts.get("pulse_stop", False)): bool,
        }
        for key, default, low, high in (
            ("opened", 40, 0, 65534), ("closed", 2670, 0, 65534),
            ("tolerance", 5, 0, 100), ("interval", 0, 0, 3600),
            ("keep_alive", 0, 0, 30),
        ):
            schema[vol.Required(key, default=opts.get(key, default))] = vol.All(
                vol.Coerce(int), vol.Range(min=low, max=high)
            )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema), errors=errors)
