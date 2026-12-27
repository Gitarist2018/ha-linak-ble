"""LINAK BLE TV lift and diagnostics."""
from types import SimpleNamespace

DOMAIN = "linak_ble_remote"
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
    from .mtu import manage_policy

    entry.runtime_data = SimpleNamespace(
        busy=False, lift=None, position_listeners=set(), mtu_listeners=set(),
        mtu_status={"state": "pending"}, mtu_task=None,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.runtime_data.mtu_task = entry.async_create_background_task(
        hass, manage_policy(hass, entry), "linak_mtu_policy"
    )
    return True


async def async_unload_entry(hass, entry):
    import asyncio

    task = entry.runtime_data.mtu_task
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    lift = entry.runtime_data.lift
    if lift:
        await lift.shutdown()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    """Best-effort removal of this lift's dynamic exception on reachable proxies."""
    from .mtu import reconcile

    route = selected_route(entry)
    await reconcile(hass, route["address"], route["source"], "standard")
