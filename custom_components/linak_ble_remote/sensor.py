"""Persistent last measured stationary position for simple automations."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.entity import EntityCategory
from . import lift_name, lift_object_id


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([LiftPosition(entry), MtuStatus(entry)])


class LiftPosition(SensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "position"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["open", "closed", "between"]
    _attr_should_poll = False

    def __init__(self, entry):
        self.entry = entry
        self._attr_translation_placeholders = {"lift_name": lift_name(entry)}
        self.entity_id = f"sensor.{lift_object_id(entry)}_position"
        self._attr_unique_id = entry.entry_id + "_position"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        listeners = self.entry.runtime_data.position_listeners
        notify = self.async_write_ha_state
        listeners.add(notify)
        self.async_on_remove(lambda: listeners.discard(notify))

    @property
    def native_value(self):
        lift = self.entry.runtime_data.lift
        if lift is None:
            return None
        return lift.last_known.get("last_known_limit")

    @property
    def extra_state_attributes(self):
        lift = self.entry.runtime_data.lift
        if lift is None:
            return {"restored": False, "current_confirmed": False, "measured_at": None}
        attrs = lift._attr_extra_state_attributes
        value = self.native_value
        return {
            "restored": lift.last_known_restored,
            "current_confirmed": (
                value is not None
                and not lift.last_known_restored
                and attrs.get("limit") == value
                and attrs.get("raw_position") == lift.last_known.get("last_known_raw")
                and not lift._attr_is_opening
                and not lift._attr_is_closing
            ),
            "measured_at": lift.last_known.get("last_known_at"),
        }


class MtuStatus(SensorEntity):
    """Diagnostic state, independent of the persistent position sensor."""
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "mtu_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        "pending", "active", "static_active", "standard", "static_override",
        "not_detected", "required_unavailable", "standard_unverified",
        "not_applicable", "ambiguous", "error",
    ]
    _attr_should_poll = False

    def __init__(self, entry):
        self.entry = entry
        self._attr_translation_placeholders = {"lift_name": lift_name(entry)}
        self.entity_id = f"sensor.{lift_object_id(entry)}_mtu_status"
        self._attr_unique_id = entry.entry_id + "_mtu_status"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        listeners = self.entry.runtime_data.mtu_listeners
        notify = self.async_write_ha_state
        listeners.add(notify)
        self.async_on_remove(lambda: listeners.discard(notify))

    @property
    def native_value(self):
        return self.entry.runtime_data.mtu_status.get("state", "pending")

    @property
    def extra_state_attributes(self):
        return {k: v for k, v in self.entry.runtime_data.mtu_status.items() if k != "state"}
