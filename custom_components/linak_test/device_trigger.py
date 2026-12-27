"""Device automations for verified full LINAK travel."""
import voluptuous as vol

from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import event
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE
from homeassistant.helpers import device_registry as dr

from . import DOMAIN
from .travel import EVENT_TRAVEL, TRAVEL_TYPES

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {vol.Required(CONF_TYPE): vol.In(tuple(TRAVEL_TYPES.values()))}
)


async def async_get_triggers(hass, device_id):
    """Offer the two triggers only for a registered LINAK lift."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None or not any(domain == DOMAIN for domain, _ in device.identifiers):
        return []
    return [
        {
            CONF_PLATFORM: "device",
            CONF_DOMAIN: DOMAIN,
            CONF_DEVICE_ID: device_id,
            CONF_TYPE: trigger_type,
        }
        for trigger_type in TRAVEL_TYPES.values()
    ]


async def async_attach_trigger(hass, config, action, trigger_info):
    """Attach to a completion event for this device and direction only."""
    event_config = event.TRIGGER_SCHEMA({
        CONF_PLATFORM: "event",
        event.CONF_EVENT_TYPE: EVENT_TRAVEL,
        event.CONF_EVENT_DATA: {
            CONF_DEVICE_ID: config[CONF_DEVICE_ID],
            CONF_TYPE: config[CONF_TYPE],
        },
    })
    return await event.async_attach_trigger(
        hass, event_config, action, trigger_info, platform_type="device"
    )
