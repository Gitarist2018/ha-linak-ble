"""LINAK BLE TV lift and diagnostics."""
from types import SimpleNamespace

DOMAIN = "linak_test"
PLATFORMS = ["button", "cover", "sensor"]
DEFAULT_LIFT_NAME = "TV-Lift"
LEGACY_LIFT_NAME = "Männertraum"


def lift_name(entry):
    """Preserve the name of existing entries; options override the display name."""
    return entry.options.get("lift_name", entry.data.get("lift_name", LEGACY_LIFT_NAME))


def lift_object_id(entry):
    """Keep the original entity ID prefix independent of later name changes."""
    return entry.data.get("object_id", "maennertraum")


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
