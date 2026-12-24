"""HA cover backed by a measured position and one selected ESPHome proxy."""
import asyncio
from datetime import datetime, timedelta, timezone
import logging

from homeassistant.components.cover import CoverEntity, CoverEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval

from .motor import LiftError, STOP, confirm_stillness, connection, endpoint, move, sample, send

PARALLEL_UPDATES = 0
STANDALONE_CONNECT_SECONDS = 2.0
DRIVE_START_SECONDS = 4.0
_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    lift = Lift(entry)
    entry.runtime_data.lift = lift
    async_add_entities([lift])


class Lift(CoverEntity):
    _attr_name = "Männertraum"
    _attr_should_poll = False
    _attr_is_closed = None
    _attr_is_opening = False
    _attr_is_closing = False
    _attr_icon = "mdi:television"

    def __init__(self, entry):
        self.entry = entry
        self.entity_id = "cover.maennertraum"
        self._attr_unique_id = entry.entry_id + "_lift"
        self.options = entry.options
        self.mode = self.options.get("mode", "read")
        self._attr_supported_features = CoverEntityFeature(0)
        if self.mode in ("test", "drive"):
            self._attr_supported_features = (
                CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
            )
        self.abort = asyncio.Event()
        self.idle = asyncio.Event()
        self.idle.set()
        self.operation = None
        self.removing = False
        self.stop_requested = None
        self.stop_result = None
        self.stop_reason = None
        self.events = []
        self.phase = "idle"
        self._attr_extra_state_attributes = {"mode": self.mode, "phase": "idle",
                                             "ready": self.mode != "read"}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        period = self.options.get("interval", 0)
        if period:
            self.async_on_remove(async_track_time_interval(
                self.hass, self._refresh, timedelta(seconds=period)
            ))

    async def shutdown(self):
        self.removing = True
        self.abort.set()
        await self.idle.wait()

    def _publish(self):
        self._attr_extra_state_attributes = {
            **self._attr_extra_state_attributes,
            "phase": self.phase,
            "ready": (not self.removing and not self.entry.runtime_data.busy
                      and self.mode in ("test", "drive")),
            "command_log": list(self.events),
        }
        if self.hass and not self.removing:
            self.async_write_ha_state()

    def _event(self, message):
        stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        self.events = [*self.events[-23:], f"{stamp} {message}"]
        _LOGGER.debug("LINAK %s", message)

    def set_phase(self, phase):
        self.phase = phase
        if self.operation in ("open", "closed", "stop"):
            self._event(phase)
        self._publish()

    def _record(self, value, direction=None, *, speed=None):
        state = endpoint(value, self.options, strict=False) if value is not None else "unknown"
        if speed and state != "out_of_range":
            state = "moving"
        self._attr_is_closed = {"open": False, "closed": True, "between": False}.get(state)
        self._attr_current_cover_position = {"open": 100, "closed": 0}.get(state)
        if state == "between":
            opened = self.options.get("opened", 40)
            closed = self.options.get("closed", 2670)
            percent = round(100 * (value - closed) / (opened - closed))
            self._attr_current_cover_position = max(1, min(99, percent))
        self._attr_is_opening = direction == "open"
        self._attr_is_closing = direction == "closed"
        self._attr_extra_state_attributes = {
            "raw_position": value, "raw_speed": speed if value is not None else None, "limit": state, "mode": self.mode,
            "measured_at": datetime.now(timezone.utc).isoformat() if value is not None else None,
        }
        if self.stop_result:
            self._attr_extra_state_attributes["last_stop_check"] = self.stop_result
        if self.stop_reason:
            self._attr_extra_state_attributes["last_stop_reason"] = self.stop_reason
        self._publish()

    async def diagnostic_read(self):
        # The diagnostic session already owns the adapter lock.
        if self.removing:
            raise LiftError("Integration wird entladen.")
        try:
            async with connection(self.hass, self.entry.data, retries=2,
                                  abort=asyncio.Event()) as client:
                value, speed = await sample(client)
                self._record(value, speed=speed)
                return (f"Position authentifiziert gelesen. Rohwert {value}, "
                        f"Bewegungswert {speed}, Endlage {self._attr_extra_state_attributes['limit']}.")
        except Exception:
            self._record(None)
            raise

    async def _refresh(self, now):
        await self.async_update()
        if not self.removing:
            self.async_write_ha_state()

    async def async_update(self):
        if self.removing or self.entry.runtime_data.busy:
            return
        try:
            await self._run("read")
        except HomeAssistantError as exc:
            _LOGGER.debug("LINAK: %s", exc)

    async def async_open_cover(self, **kwargs):
        await self._run("open")

    async def async_close_cover(self, **kwargs):
        await self._run("closed")

    async def async_stop_cover(self, **kwargs):
        self._event(f"stop received ({self.phase})")
        if self.operation in ("open", "closed"):
            if self.phase in ("disconnecting", "confirming"):
                self._event("stop already finishing")
                self._publish()
                return
            if not self.abort.is_set():
                self.stop_requested = asyncio.get_running_loop().time()
            self.abort.set()
            self._publish()
            return
        if self.mode != "read":
            await self._run("stop")

    def _report_stop(self, result, reason=None):
        if result:
            self._event(f"{result} · {reason}" if reason else result)
        self.stop_result = result
        self.stop_reason = reason
        if reason:
            _LOGGER.warning("LINAK Stoppimpuls ausgelassen. %s", reason)

    async def _run(self, action):
        runtime = self.entry.runtime_data
        driving = action in ("open", "closed")
        if driving:
            self._event(f"{action} received ({self.phase})")
        if self.removing or runtime.busy:
            self._event(f"{action} rejected: busy")
            self._publish()
            raise HomeAssistantError("LINAK belegt. Auftrag nicht vorgemerkt.")
        if driving and self.mode == "read":
            raise HomeAssistantError("Nur Lesen ist aktiv.")
        runtime.busy = True
        self.operation = action
        self.idle.clear()
        self.abort.clear()
        self.stop_requested = None
        if driving:
            self._report_stop(None)
        deadline = asyncio.get_running_loop().time() + DRIVE_START_SECONDS
        stop_deadline = (asyncio.get_running_loop().time() + STANDALONE_CONNECT_SECONDS
                         if action == "stop" else None)
        try:
            self.set_phase("connecting")
            async with connection(self.hass, self.entry.data,
                                  retries=2 if action == "read" else int(driving),
                                  abort=self.abort,
                                  connect_deadline=deadline if driving else stop_deadline) as client:
                if driving:
                    self.set_phase("checking_position")
                    await move(client, self.options, action == "open",
                               self.abort, self._record, deadline,
                               stop_time=lambda: self.stop_requested,
                               enabled=lambda: not self.removing,
                               report=self._report_stop, phase=self.set_phase)
                else:
                    if action == "stop":
                        if asyncio.get_running_loop().time() >= stop_deadline:
                            raise TimeoutError
                        self.set_phase("standalone_stop")
                        await send(client, STOP)
                        value, speed = await confirm_stillness(client), 0
                    else:
                        value, speed = await sample(client)
                    self._record(value, speed=speed)
                self.set_phase("disconnecting")
        except asyncio.CancelledError:
            self._record(None)
            raise
        except Exception as exc:
            if (driving and self.phase in ("connecting", "checking_position")
                    and isinstance(exc, TimeoutError)):
                self._event(f"{self.phase} timeout before send")
                self._record(None)
                raise HomeAssistantError(
                    "LINAK: Zeitüberschreitung vor Fahrtbeginn. Kein Fahrbefehl gesendet."
                ) from exc
            if action == "stop" and self.phase == "connecting" and isinstance(exc, TimeoutError):
                self._event("standalone stop expired before send")
                self._record(None)
                raise HomeAssistantError(
                    "LINAK: Verbindungszeit für separaten Stopp abgelaufen. "
                    "Kein Stopp gesendet. Lift vor Ort prüfen."
                ) from exc
            self._event(f"{self.phase} failed: {type(exc).__name__}")
            self._record(None)
            raise HomeAssistantError(f"LINAK: {exc or type(exc).__name__}") from exc
        finally:
            runtime.busy = False
            self.operation = None
            self.idle.set()
            self.set_phase("idle")
