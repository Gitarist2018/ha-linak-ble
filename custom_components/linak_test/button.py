import asyncio
import logging
from homeassistant.components import persistent_notification
from homeassistant.components.button import ButtonEntity
from .probe import probe

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([LinakButton(entry)])

class LinakButton(ButtonEntity):
    _attr_name = "LINAK Verbindung testen"
    _attr_icon = "mdi:bluetooth-connect"

    def __init__(self, entry):
        self._entry = entry
        self._attr_unique_id = entry.entry_id + "_test"
        self._lock = asyncio.Lock()

    def _notify(self, msg):
        persistent_notification.async_create(self.hass, msg, title="LINAK · BLE2LIN",
                                             notification_id=self._attr_unique_id)

    async def async_press(self):
        if self._lock.locked():
            return
        async with self._lock:
            self._notify("Verbindungstest über den ausgewählten Adapter läuft …")
            try:
                result = await probe(self.hass, self._entry.data["address"], self._entry.data["source"])
            except Exception as exc:
                _LOGGER.exception("LINAK Diagnosefehler")
                result = f"Diagnosefehler {type(exc).__name__}: {exc}"
            self._notify(result)
            _LOGGER.info("%s", result)
