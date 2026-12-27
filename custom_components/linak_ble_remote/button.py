"""Manual, armed and cancel buttons sharing one task per config entry."""
import asyncio
import logging

from homeassistant.components import persistent_notification
from homeassistant.helpers.entity import EntityCategory
from homeassistant.components.button import ButtonEntity

from . import selected_route
from .pairing import pair_and_check
from .probe import probe

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    session = Session(hass, entry)
    async_add_entities([
        LinakButton(session, "test", "LINAK Verbindung testen", "mdi:bluetooth-connect"),
        LinakButton(session, "wait", "LINAK auf Service warten", "mdi:bluetooth-searching"),
        LinakButton(session, "pair", "LINAK koppeln und prüfen", "mdi:bluetooth"),
        LinakButton(session, "position", "LINAK Position authentifiziert lesen", "mdi:lock-check"),
        LinakButton(session, "cancel", "LINAK Test abbrechen", "mdi:stop-circle-outline"),
    ])


class Session:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.route = selected_route(entry)
        self.task = None

    def notify(self, message):
        persistent_notification.async_create(
            self.hass, message, title="LINAK · BLE2LIN",
            notification_id=self.entry.entry_id + "_test"
        )

    async def press(self, action):
        running = self.task is not None and not self.task.done()
        if action == "cancel":
            if running:
                self.task.cancel()
                await asyncio.gather(self.task, return_exceptions=True)
                self.notify("Test abgebrochen.")
            return
        runtime = self.entry.runtime_data
        if running or runtime.busy:
            return
        runtime.busy = True
        self.task = self.entry.async_create_background_task(
            self.hass, self.run(action), "linak_ble_remote_probe"
        )

        self.task.add_done_callback(self._release)
        if lift := getattr(runtime, "lift", None):
            lift.set_phase("diagnostic")

    def _release(self, task):
        if self.task is task:
            self.entry.runtime_data.busy = False
            if lift := getattr(self.entry.runtime_data, "lift", None):
                lift.set_phase("standby" if lift.session_held else "idle")

    async def run(self, action):
        self.notify("Diagnose startet …")
        try:
            if action != "position":
                if lift := getattr(self.entry.runtime_data, "lift", None):
                    await lift.release_session()
            data = self.route
            if action == "position" and self.entry.runtime_data.lift is not None:
                lift = self.entry.runtime_data.lift
                result = await lift.diagnostic_read()
            elif action == "pair":
                result = await pair_and_check(
                    self.hass, data["address"], data["source"], self.notify,

                )
            else:
                result = await probe(self.hass, data["address"], data["source"],
                                     automatic=action == "wait", notify=self.notify)
        except Exception as exc:
            _LOGGER.exception("LINAK Diagnosefehler")
            result = f"Diagnosefehler {type(exc).__name__}: {exc}"
        self.notify(result)
        _LOGGER.info("%s", result)


class LinakButton(ButtonEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, session, action, name, icon):
        self._session = session
        self._action = action
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = session.entry.entry_id + "_" + action

    async def async_press(self):
        await self._session.press(self._action)
