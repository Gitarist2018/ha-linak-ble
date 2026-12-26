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
    MODES = ("read", "test", "drive", "direct")

    async def async_step_init(self, user_input=None):
        """Choose the profile first; HA forms cannot reactively hide fields."""
        errors = {}
        if user_input is not None:
            if user_input.get("mode") in self.MODES:
                self._selected_mode = user_input["mode"]
                return await self.async_step_profile()
            errors["mode"] = "invalid_mode"
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required("mode", default=self.config_entry.options.get("mode", "read")):
                    selector.SelectSelector({"options": list(self.MODES), "translation_key": "mode"}),
            }),
            errors=errors,
        )

    async def async_step_profile(self, user_input=None):
        errors = {}
        mode = self._selected_mode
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
        numeric = [
            ("opened", 40, 0, 65534), ("closed", 2670, 0, 65534),
            ("tolerance", 5, 0, 100), ("interval", 0, 0, 3600),
        ]
        if mode == "direct":
            numeric.append(("direct_keep_alive", 45, 0, 120))
        elif mode == "drive":
            numeric.append(("keep_alive", 0, 0, 30))
        visible = {"lift_name", "source", "mtu_mode", *(key for key, *_ in numeric)}
        if mode in ("test", "drive"):
            visible.add("pulse_stop")
        # Hidden fields remain stored for later profile switches, but cannot be edited here.
        opts = dict(self.config_entry.options)
        if user_input is not None:
            submitted = {key: value for key, value in user_input.items() if key in visible}
            # NumberSelector may return a float, even for an integral step.
            for key, _, low, high in numeric:
                if key not in ("direct_keep_alive", "keep_alive") or key not in submitted:
                    continue
                value = submitted[key]
                if (isinstance(value, (int, float)) and not isinstance(value, bool)
                        and low <= value <= high and int(value) == value):
                    submitted[key] = int(value)
                else:
                    errors[key] = "invalid_hold_seconds"
                    submitted.pop(key)
            opts.update(submitted)
            requested = opts.get("source", current)
            requested_name = opts.get("lift_name", current_name).strip()
            runtime = getattr(self.config_entry, "runtime_data", None)
            lift = getattr(runtime, "lift", None)
            if not requested_name:
                errors["lift_name"] = "invalid_lift_name"
            elif requested not in choices:
                errors["source"] = "proxy_not_seen"
            elif getattr(runtime, "busy", False) or getattr(lift, "session_held", False):
                # Reloading settings must not interrupt a command or a retained link.
                errors["base"] = "proxy_busy"
            elif 0 < opts.get("interval", 0) < 60:
                errors["interval"] = "too_short"
            elif abs(opts.get("opened", 40) - opts.get("closed", 2670)) <= 2 * opts.get("tolerance", 5):
                errors["base"] = "overlap"
            elif not errors:
                return self.async_create_entry(title="", data={
                    **opts, "source": requested, "lift_name": requested_name, "mode": mode
                })
        selected = opts.get("source", current)
        schema = {
            vol.Required("lift_name", default=opts.get("lift_name", current_name)): str,
            vol.Required("source", default=selected if selected in choices else current):
                selector.SelectSelector({
                    "options": [{"value": key, "label": val} for key, val in choices.items()]
                }),
            vol.Required("mtu_mode", default=opts.get("mtu_mode", DEFAULT_MODE)):
                selector.SelectSelector({"options": ["auto", "skip", "standard"], "translation_key": "mtu_mode"}),
        }
        if "pulse_stop" in visible:
            schema[vol.Required("pulse_stop", default=opts.get("pulse_stop", False))] = bool
        for key, default, low, high in numeric:
            field = vol.Required(key, default=opts.get(key, default))
            if key in ("direct_keep_alive", "keep_alive"):
                schema[field] = selector.NumberSelector({
                    "min": low, "max": high, "step": 1,
                    "mode": "box", "unit_of_measurement": "s",
                })
            else:
                schema[field] = vol.All(vol.Coerce(int), vol.Range(min=low, max=high))
        runtime = getattr(self.config_entry, "runtime_data", None)
        status = getattr(runtime, "mtu_status", {})
        return self.async_show_form(
            step_id="profile", data_schema=vol.Schema(schema), errors=errors,
            description_placeholders={"mtu_status": status.get("state", "pending"),
                                      "mtu_yaml": PACKAGE_YAML},
        )
