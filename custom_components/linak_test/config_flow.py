"""Choose an observed BLE2LIN and its scanner without opening a connection."""
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.components import bluetooth
from homeassistant.helpers import selector
from homeassistant.util import slugify
from . import DEFAULT_LIFT_NAME, DOMAIN, lift_name, selected_route
from .mtu import DEFAULT_MODE, PACKAGE_YAML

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
        errors = {}
        name = (user_input or {}).get("lift_name", DEFAULT_LIFT_NAME).strip()
        if user_input is not None:
            if not name:
                errors["lift_name"] = "invalid_lift_name"
            elif user_input.get("route") in choices:
                address, source = user_input["route"].split("|", 1)
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"LINAK {address}",
                    data={"address": address, "source": source, "lift_name": name,
                          "object_id": slugify(name) or "tv_lift"}
                )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("lift_name", default=name): str,
                vol.Required("route"): selector.SelectSelector({
                    "options": [{"value": key, "label": val} for key, val in choices.items()]
                })
            }),
            errors=errors,
        )


class LiftOptions(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        errors = {}
        route = selected_route(self.config_entry)
        current = route["source"]
        current_name = lift_name(self.config_entry)
        choices = {}
        for dev in bluetooth.async_scanner_devices_by_address(
            self.hass, route["address"], connectable=True
        ):
            source = dev.scanner.source
            choices[source] = f"{dev.scanner.name} ({source}) · {dev.advertisement.rssi} dBm"
        # Always permit keeping the configured route, including when it is offline.
        choices.setdefault(current, current)
        if user_input is not None:
            requested = user_input.get("source", current)
            requested_name = user_input.get("lift_name", current_name).strip()
            runtime = getattr(self.config_entry, "runtime_data", None)
            lift = getattr(runtime, "lift", None)
            if not requested_name:
                errors["lift_name"] = "invalid_lift_name"
            elif requested not in choices:
                errors["source"] = "proxy_not_seen"
            elif (requested != current or requested_name != current_name
                  or user_input.get("mtu_mode", self.config_entry.options.get("mtu_mode", DEFAULT_MODE))
                  != self.config_entry.options.get("mtu_mode", DEFAULT_MODE)
                  or user_input.get("direct_keep_alive", self.config_entry.options.get("direct_keep_alive", 45))
                  != self.config_entry.options.get("direct_keep_alive", 45)) and (
                getattr(runtime, "busy", False) or getattr(lift, "session_held", False)
            ):
                errors["base"] = "proxy_busy"
            elif 0 < user_input["interval"] < 60:
                errors["interval"] = "too_short"
            elif abs(user_input["opened"] - user_input["closed"]) <= 2 * user_input["tolerance"]:
                errors["base"] = "overlap"
            else:
                return self.async_create_entry(title="", data={
                    **self.config_entry.options, **user_input, "source": requested,
                    "lift_name": requested_name
                })
        opts = user_input or self.config_entry.options
        selected = opts.get("source", current)
        schema = {
            vol.Required("lift_name", default=opts.get("lift_name", current_name)): str,
            vol.Required("source", default=selected if selected in choices else current):
                selector.SelectSelector({
                    "options": [{"value": key, "label": val} for key, val in choices.items()]
                }),
            vol.Required("mode", default=opts.get("mode", "read")):
                selector.SelectSelector({"options": ["read", "test", "drive", "direct"], "translation_key": "mode"}),
            vol.Required("pulse_stop", default=opts.get("pulse_stop", False)): bool,
            vol.Required("mtu_mode", default=opts.get("mtu_mode", DEFAULT_MODE)):
                selector.SelectSelector({"options": ["auto", "skip", "standard"], "translation_key": "mtu_mode"}),
        }
        for key, default, low, high in (
            ("opened", 40, 0, 65534), ("closed", 2670, 0, 65534),
            ("tolerance", 5, 0, 100), ("interval", 0, 0, 3600),
            ("direct_keep_alive", 45, 0, 120), ("keep_alive", 0, 0, 30),
        ):
            schema[vol.Required(key, default=opts.get(key, default))] = vol.All(
                vol.Coerce(int), vol.Range(min=low, max=high)
            )
        runtime = getattr(self.config_entry, "runtime_data", None)
        status = getattr(runtime, "mtu_status", {})
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(schema), errors=errors,
            description_placeholders={"mtu_status": status.get("state", "pending"),
                                      "mtu_yaml": PACKAGE_YAML},
        )
