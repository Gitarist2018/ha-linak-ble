"""LINAK BLE TV lift and diagnostics."""
from types import SimpleNamespace

DOMAIN = "linak_test"
PLATFORMS = ["button", "cover", "sensor"]


def selected_route(entry):
    """Keep the original address; allow an explicitly selected proxy in options."""
    return {**entry.data, "source": entry.options.get("source", entry.data["source"])}


async def async_setup_entry(hass, entry):
    entry.runtime_data = SimpleNamespace(busy=False, lift=None, position_listeners=set())
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    lift = entry.runtime_data.lift
    if lift:
        await lift.shutdown()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
