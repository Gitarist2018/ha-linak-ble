"""Choose an observed BLE2LIN and its scanner without opening a connection."""
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.helpers import selector
from . import DOMAIN

class LinakFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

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
