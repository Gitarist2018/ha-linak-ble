"""LINAK BLE TV lift and diagnostics."""
from types import SimpleNamespace

DOMAIN = "linak_test"
PLATFORMS = ["button", "cover"]


async def async_setup_entry(hass, entry):
    entry.runtime_data = SimpleNamespace(busy=False, lift=None)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    lift = entry.runtime_data.lift
    if lift:
        await lift.shutdown()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
