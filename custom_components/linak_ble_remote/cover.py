"""HA cover backed by a measured position and one selected ESPHome proxy."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime, timedelta, timezone
import logging

from homeassistant.components.cover import CoverEntity, CoverEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from . import DOMAIN, lift_name, lift_object_id, selected_route
from .motor import (DECREASE, INCREASE, LiftError, STOP, confirm_stillness,
                    connection, endpoint, move, sample, send)
from .travel import EVENT_TRAVEL, TRAVEL_TYPES, FullTravel

PARALLEL_UPDATES = 0
STANDALONE_CONNECT_SECONDS = 2.0
DRIVE_START_SECONDS = 4.0
DIRECT_START_SECONDS = 8.0
PREPARE_SECONDS = 12.0
CONNECTION_RETRIES = 2
DIRECT_HOLD_SECONDS = 45.0
DIRECT_READ_INTERVAL = 1.5
DIRECT_READ_RETRY_INTERVAL = 0.15
DIRECT_READ_RETRIES = 2
DIRECT_TRAVEL_MAX_GAP = 3.5
DIRECT_REFRESH_SECONDS = 1.0
_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    lift = Lift(entry)
    entry.runtime_data.lift = lift
    async_add_entities([lift])


class Lift(CoverEntity):
    _attr_should_poll = False
    _attr_is_closed = None
    _attr_current_cover_position = None
    _attr_is_opening = False
    _attr_is_closing = False
    _attr_icon = "mdi:television"

    def __init__(self, entry):
        self.entry = entry
        self._attr_name = lift_name(entry)
        self.entity_id = f"cover.{lift_object_id(entry)}"
        self._attr_unique_id = entry.entry_id + "_lift"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": lift_name(entry), "manufacturer": "LINAK", "model": "BLE2LIN",
        }
        self.options = entry.options
        self.route = selected_route(entry)
        self.mode = self.options.get("mode", "read")
        self._attr_supported_features = CoverEntityFeature(0)
        if self.mode in ("test", "drive"):
            self._attr_supported_features = (
                CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
            )
        elif self.mode == "direct":
            self._attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
            # Keep both buttons usable even when the last measured state is moving.
            self._attr_assumed_state = True
        self.abort = asyncio.Event()
        self.idle = asyncio.Event()
        self.idle.set()
        self.operation = None
        self.removing = False
        self.stop_requested = None
        self.stop_result = None
        self.stop_reason = None
        self._held = None
        self._timer = None
        self._initial_task = None
        self._direct_timer = None
        self._direct_reading = False
        self._direct_read_failures = 0
        self._direct_pending = False
        self._direct_settled = False
        self._direct_target = None
        self._direct_motion = False
        self._direct_last = None
        self._direct_stationary = None
        self._travel = None
        self._travel_sample = None
        self._travel_at = None
        self.last_known = {}
        self.last_known_restored = False
        self._position_restored = False
        self._position_pending = False
        self._position_store = None
        self._stored_raw = None
        self._fresh_position = False
        self.events = []
        self.phase = "idle"
        self._attr_extra_state_attributes = {"mode": self.mode, "phase": "idle",
                                             "ready": self.mode != "read", "proxy": self.route["source"]}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        await self._restore_position()
        self._initial_task = self.entry.async_create_background_task(
            self.hass, self._initial_read(), "linak_initial_read")
        period = self.options.get("interval", 0)
        if period:
            self.async_on_remove(async_track_time_interval(
                self.hass, self._refresh, timedelta(seconds=period)
            ))

    async def _initial_read(self):
        if self.removing or self.entry.runtime_data.busy:
            return
        self._event("initial read")
        try:
            await self._run("read", read_deadline=asyncio.get_running_loop().time() + PREPARE_SECONDS)
            self._event("initial read complete")
        except HomeAssistantError as exc:
            self._event("initial read failed")
            _LOGGER.debug("LINAK initial read: %s", exc)
        self._publish()

    async def shutdown(self):
        self.removing = True
        self._clear_travel()
        self.abort.set()
        if self._initial_task is not None and not self._initial_task.done():
            self._initial_task.cancel()
            await asyncio.gather(self._initial_task, return_exceptions=True)
        await self.idle.wait()
        try:
            await self.release_session()
        finally:
            if self._position_store is not None and self._fresh_position:
                try:
                    await self._position_store.async_save(self._position_snapshot())
                except Exception as exc:
                    _LOGGER.warning("LINAK Positionsspeicherung nicht bestätigt: %s", exc)

    @property
    def session_held(self):
        return self._held is not None

    def _take_session(self):
        if self._direct_timer is not None:
            self._direct_timer.cancel()
            self._direct_timer = None
        held, self._held = self._held, None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        return held

    async def release_session(self):
        self._clear_travel()
        held = self._take_session()
        if held is not None:
            await held[1].aclose()
            self._event("session released")

    def _schedule_release(self, held):
        if self._held is held and not self.removing:
            self.entry.async_create_background_task(
                self.hass, self._expire(held), "linak_release_session"
            )

    async def _expire(self, held):
        if self._held is not held or self.removing:
            return
        runtime = self.entry.runtime_data
        if runtime.busy:
            # A diagnostic task takes over cleanup when it acquires the adapter.
            self._timer = asyncio.get_running_loop().call_later(0.1, self._schedule_release, held)
            return
        runtime.busy = True
        self.idle.clear()
        try:
            self.set_phase("disconnecting")
            if self._travel is not None:
                self._event("full travel discarded · hold expired")
            await self.release_session()
        except Exception as exc:
            self._event("disconnect unconfirmed")
            _LOGGER.warning("LINAK Trennung nicht bestätigt: %s", exc)
        finally:
            runtime.busy = False
            self.idle.set()
            self.set_phase("idle")

    def _connect(self, abort, *, deadline=None, stop=False):
        return connection(
            self.hass, self.route, retries=0 if stop else CONNECTION_RETRIES,
            abort=abort, connect_deadline=deadline,
            report=self._event if self.mode == "direct" else None,
        )

    def _hold_seconds(self):
        if self.mode == "direct":
            return self.options.get("direct_keep_alive", DIRECT_HOLD_SECONDS)
        return self.options.get("keep_alive", 0)

    @asynccontextmanager
    async def _session(self, action, deadline, *, abort=None):
        """Transfer ownership of an authenticated connection between explicit commands."""
        loop = asyncio.get_running_loop()
        driving = action in ("open", "closed")
        diagnostic = action == "diagnostic"
        if abort is None:
            abort = self.abort
        held = self._take_session()
        client = None
        stack = AsyncExitStack()
        if held is not None:
            previous, cleanup, until = held
            if loop.time() < until and previous.is_connected:
                stack = cleanup
                client = previous
                self._event("session reused")
            else:
                await cleanup.aclose()
                self._event("session expired")
        async with stack:
            if client is None:
                self.set_phase("connecting")
                client = await stack.enter_async_context(self._connect(
                    abort, deadline=deadline, stop=action == "stop",
                ))
                if self.mode == "direct" and driving and not abort.is_set() and not self.removing:
                    # Confirm the newly authenticated GATT link with one read.
                    # The returned position must never select or suppress a direction.
                    # A held session was already prepared/read, so skip this on reuse.
                    self.set_phase("direct_priming")
                    started = loop.time()
                    async with asyncio.timeout_at(deadline):
                        value, speed = await sample(client)
                    self._travel_sample = (value, speed, loop.time())
                    self._event(f"direct link verified · {round((loop.time() - started) * 1000)} ms")
            yield client
            seconds = self._hold_seconds()
            retain = (driving and self.phase in ("confirming", "prepared")
                      and self.stop_result not in ("pulse_skipped", "pulse_unconfirmed"))
            retain = retain or (diagnostic and self.phase == "prepared")
            retain = retain or (self.mode == "direct" and driving
                                and self.phase in ("direct_sent", "direct_prepared"))
            if (retain and self.mode in ("drive", "direct") and seconds > 0
                    and not self.removing and client.is_connected):
                until = loop.time() + seconds
                self._held = (client, stack.pop_all(), until)
                self._timer = loop.call_at(until, self._schedule_release, self._held)
                self._event(f"session held {seconds:g}s")
            else:
                self.set_phase("disconnecting")

    def _publish(self):
        self._attr_extra_state_attributes = {
            **self._attr_extra_state_attributes,
            **self.last_known,
            "last_known_restored": self.last_known_restored,
            "position_restored": self._position_restored,
            "position_pending": self._position_pending,
            "phase": self.phase,
            "session_held": self._held is not None,
            "ready": (not self.removing and not self.entry.runtime_data.busy
                      and self.mode in ("test", "drive", "direct")
                      and not self._direct_pending),
            "command_log": list(self.events),
        }
        if self.hass and not self.removing:
            self.async_write_ha_state()
        self._notify_position_listeners()

    def _notify_position_listeners(self):
        if self.removing:
            return
        for listener in tuple(getattr(self.entry.runtime_data, "position_listeners", ())):
            try:
                listener()
            except Exception:
                _LOGGER.exception("LINAK Positionssensor konnte nicht aktualisiert werden")

    def _event(self, message):
        stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        self.events = [*self.events[-23:], f"{stamp} {message}"]
        _LOGGER.debug("LINAK %s", message)

    def set_phase(self, phase):
        self.phase = phase
        if self.operation in ("open", "closed", "stop"):
            self._event(phase)
        self._publish()

    def _position_percent(self, value, state):
        if state in ("between", "moving") and value is not None:
            # Report measured progress, but reserve 0/100 for stationary end positions.
            opened = self.options.get("opened", 40)
            closed = self.options.get("closed", 2670)
            percent = round(100 * (value - closed) / (opened - closed))
            return max(1, min(99, percent))
        return {"open": 100, "closed": 0}.get(state)

    async def _restore_position(self):
        # Restore the display only; never use stored data as a live sample.
        self._position_store = Store(
            self.hass, 1, f"linak_ble_remote.{self.entry.entry_id}.position", atomic_writes=True)
        try:
            data = await self._position_store.async_load()
            if data is None:
                return
            raw, stamp = data["raw"], data["measured_at"]
            if type(raw) is not int or not isinstance(stamp, str):
                raise ValueError("Ungültiges Positionsformat")
            if datetime.fromisoformat(stamp).tzinfo is None:
                raise ValueError("Messzeit ohne Zeitzone")
            state = endpoint(raw, self.options)
            percent = self._position_percent(raw, state)
            self.last_known = {
                "last_known_position": percent,
                "last_known_raw": raw,
                "last_known_limit": state,
                "last_known_at": stamp,
            }
            self.last_known_restored = True
            self._position_restored = True
            self._attr_is_closed = state == "closed"
            self._attr_current_cover_position = percent
            self._attr_extra_state_attributes.update(
                self.last_known, last_known_restored=True, position_restored=True)
            self._notify_position_listeners()
        except Exception as exc:
            _LOGGER.warning("LINAK Gespeicherte Position nicht verwendbar: %s", exc)

    def _position_snapshot(self):
        return {"raw": self.last_known["last_known_raw"],
                "measured_at": self.last_known["last_known_at"]}

    def _persist_position(self):
        self.last_known_restored = False
        self._fresh_position = True
        if self._position_store is None or self.last_known["last_known_raw"] == self._stored_raw:
            return
        try:
            snapshot = self._position_snapshot()
            # HA handles atomic writes and flushes pending saves during shutdown.
            # Only changing positions are saved during frequent polling.
            self._position_store.async_delay_save(lambda: snapshot, 0)
            self._stored_raw = snapshot["raw"]
        except Exception as exc:
            _LOGGER.warning("LINAK Positionsspeicherung fehlgeschlagen: %s", exc)

    def _record(self, value, direction=None, *, speed=None, preserve_restored=False):
        # Only a failed read without a drive may retain the startup display.
        # A fresh sample or any invalidation during a command clears it.
        if value is None and preserve_restored and self._position_restored:
            self._publish()
            return
        self._position_restored = False
        self._position_pending = False
        state = endpoint(value, self.options, strict=False) if value is not None else "unknown"
        if speed and state != "out_of_range":
            state = "moving"
        self._attr_is_closed = {"open": False, "closed": True, "between": False}.get(state)
        self._attr_current_cover_position = self._position_percent(value, state)
        self._attr_is_opening = direction == "open"
        self._attr_is_closing = direction == "closed"
        self._attr_extra_state_attributes = {
            "raw_position": value, "raw_speed": speed if value is not None else None, "limit": state, "mode": self.mode,
            "measured_at": datetime.now(timezone.utc).isoformat() if value is not None else None,
        }
        if direction is None and state in ("open", "closed", "between"):
            self.last_known = {
                "last_known_position": self._attr_current_cover_position,
                "last_known_raw": value,
                "last_known_limit": state,
                "last_known_at": self._attr_extra_state_attributes["measured_at"],
            }
            self._persist_position()
        if self.stop_result:
            self._attr_extra_state_attributes["last_stop_check"] = self.stop_result
        if self.stop_reason:
            self._attr_extra_state_attributes["last_stop_reason"] = self.stop_reason
        self._publish()

    async def diagnostic_read(self):
        self._clear_travel()
        # The diagnostic session already owns the adapter lock.
        if self.removing:
            raise LiftError("Integration wird entladen.")
        try:
            async with self._session("diagnostic", None, abort=asyncio.Event()) as client:
                value, speed = await sample(client)
                self._record(value, speed=speed)
                if not speed and self._attr_current_cover_position is not None:
                    self.set_phase("prepared")
                result = (f"Position authentifiziert gelesen. Rohwert {value}, "
                          f"Bewegungswert {speed}, Endlage {self._attr_extra_state_attributes['limit']}.")
            if self._held is not None:
                seconds = self._hold_seconds()
                result += (f"\n\nVerbindung für {seconds:g} Sekunden "
                           "für einen neuen Befehl bereit.")
            return result
        except Exception:
            self._record(None, preserve_restored=True)
            raise
        finally:
            self.set_phase("standby" if self._held is not None else "idle")

    async def _refresh(self, now):
        if self._held is not None:
            return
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
        await self._direction_command("open")

    async def async_close_cover(self, **kwargs):
        await self._direction_command("closed")

    async def _direction_command(self, action):
        if self.mode == "direct":
            await self._direct_command(action)
            return
        # A second press in the same direction is a stop request for this
        # active operation. Never queue another start or guess movement.
        if not self.removing and self.operation == action and self.mode != "read":
            self._event(f"{action} repeated as stop ({self.phase})")
            await self.async_stop_cover()
            return
        await self._run(action)

    def _clear_travel(self):
        if self._position_pending:
            self._record(None)
        self._direct_read_failures = 0
        self._direct_settled = False
        self._direct_target = None
        self._direct_motion = False
        self._direct_last = None
        self._direct_stationary = None
        self._travel = None
        self._travel_sample = None
        self._travel_at = None

    def _emit_travel(self, destination):
        """Report exactly once, only after the cover state has been published."""
        if self.removing or not self.hass:
            return
        try:
            from homeassistant.helpers import device_registry as dr
            device = dr.async_get(self.hass).async_get_device(
                identifiers={(DOMAIN, self.entry.entry_id)})
            if device is not None:
                self.hass.bus.async_fire(EVENT_TRAVEL, {
                    "device_id": device.id, "type": TRAVEL_TYPES[destination],
                    "entity_id": self.entity_id, "position": 100 if destination == "open" else 0,
                })
        except Exception:
            _LOGGER.exception("LINAK Fahrtabschluss konnte nicht gemeldet werden")

    def _observe_direct_stillness(self, value, speed, *, confirmed=False):
        """End post-command reads, not the Bluetooth hold, after confirmed rest."""
        limit = endpoint(value, self.options, strict=False)
        if speed or (self._direct_last is not None and
                     abs(value - self._direct_last) > self.options.get("tolerance", 5)):
            self._direct_motion = True
        self._direct_last = value
        if speed or limit == "out_of_range":
            self._direct_stationary = None
            return
        stationary = (value, limit)
        # Do not stop at the old starting position while waiting for movement.
        # Endpoints can vary slightly within their configured tolerance, while
        # an intermediate stop requires two equal raw values.
        same = self._direct_stationary is not None and (
            self._direct_stationary == stationary or
            (limit in ("open", "closed") and self._direct_stationary[1] == limit))
        if ((same or confirmed) and (limit == self._direct_target or self._direct_motion)
                and self._travel is None):
            self._direct_settled = True
            if self._direct_timer is not None:
                self._direct_timer.cancel()
                self._direct_timer = None
            self._event(f"direct position settled · {limit} · {value}")
        self._direct_stationary = stationary

    def _schedule_direct_read(self, held, delay=None):
        if delay is None:
            delay = DIRECT_READ_INTERVAL
        if (self._held is held and not self.removing and not self._direct_pending
                and not self._direct_settled):
            if self._direct_timer is not None:
                self._direct_timer.cancel()
                self._direct_timer = None
            loop = asyncio.get_running_loop()
            if loop.time() + delay < held[2]:
                self._direct_timer = loop.call_later(
                    delay, self._start_direct_read, held)

    def _start_direct_read(self, held):
        self._direct_timer = None
        if (self._held is held and not self.removing and not self._direct_pending
                and not self._direct_settled):
            self.entry.async_create_background_task(
                self.hass, self._direct_read(held), "linak_direct_read")

    async def _direct_read(self, held):
        runtime = self.entry.runtime_data
        if (self._held is not held or self.removing or runtime.busy or self._direct_pending
                or self._direct_settled or asyncio.get_running_loop().time() >= held[2]):
            return
        runtime.busy = True
        self._direct_reading = True
        self.idle.clear()
        retry = False
        delay = DIRECT_READ_INTERVAL
        completed = None
        try:
            self.set_phase("direct_reading")
            client = held[0]
            if not client.is_connected:
                raise LiftError("Bluetooth-Verbindung getrennt")
            value, speed = await sample(client)
            if self._direct_read_failures:
                self._event(f"direct read recovered · {self._direct_read_failures} timeout(s)")
                self._direct_read_failures = 0
            direction = None
            if speed:
                increasing_opens = self.options.get("opened", 40) > self.options.get("closed", 2670)
                direction = "open" if (speed > 0) == increasing_opens else "closed"
                if endpoint(value, self.options, strict=False) == "out_of_range":
                    direction = None
            self._record(value, direction, speed=speed)
            now = asyncio.get_running_loop().time()
            self._travel_sample = (value, speed, now)
            if self._travel is not None:
                if now - self._travel_at > DIRECT_TRAVEL_MAX_GAP or self._direct_pending:
                    self._event("full travel discarded · measurement gap or new command")
                    self._travel = None
                elif self._travel.observe(value, speed):
                    completed = self._travel.target
                    self._event(f"full travel confirmed · {completed}")
                    self._travel = None
                elif not self._travel.valid:
                    self._event("full travel discarded · motion or endpoint sequence")
                    self._travel = None
                self._travel_at = now
            if self._direct_target is not None and not self._direct_pending:
                self._observe_direct_stillness(value, speed, confirmed=completed is not None)
            retry = not self._direct_settled
        except asyncio.CancelledError:
            self._clear_travel()
            raise
        except Exception as exc:
            # Retry only a timeout on the still-held link, releasing the
            # adapter lock between reads. Never repeat a motor command.
            if isinstance(exc, TimeoutError):
                self._direct_read_failures += 1
                self._travel_sample = None
                self._direct_stationary = None
                now = asyncio.get_running_loop().time()
                # A missing sample does not extend the allowed measurement gap.
                if self._travel is not None and now - self._travel_at > DIRECT_TRAVEL_MAX_GAP:
                    self._event("full travel discarded · measurement gap")
                    self._travel = None
                retry = (self._direct_read_failures <= DIRECT_READ_RETRIES
                         and self._direct_target is not None and held[0].is_connected
                         and not self._direct_pending and not self.removing
                         and now + DIRECT_READ_RETRY_INTERVAL < held[2])
                if retry:
                    delay = DIRECT_READ_RETRY_INTERVAL
                    self._event(f"direct read timeout · retry {self._direct_read_failures}/{DIRECT_READ_RETRIES}")
                else:
                    self._event("direct read failed: TimeoutError · retries stopped")
            else:
                self._event(f"direct read failed: {type(exc).__name__}")
            if not retry:
                self._clear_travel()
                if self._direct_timer is not None:
                    self._direct_timer.cancel()
                    self._direct_timer = None
            self._record(None)
            if not held[0].is_connected:
                try:
                    await self.release_session()
                except Exception as disconnect_exc:
                    self._event("disconnect unconfirmed")
                    _LOGGER.warning("LINAK Trennung nicht bestätigt: %s", disconnect_exc)
            # Other failures, exhausted retries and a lost link require a
            # new explicit command or a separate configured position read.
        finally:
            runtime.busy = False
            self._direct_reading = False
            self.idle.set()
            self.set_phase("standby" if self._held is not None else "idle")
            if completed is not None:
                self._emit_travel(completed)
            if retry:
                self._schedule_direct_read(held, delay)

    def _can_hold_stop_display(self, action, client, previous_session, now):
        """Keep a fresh moving display only until the next stop-command sample."""
        sample = self._travel_sample
        return (previous_session is not None and previous_session[0] is client
                and now < previous_session[2] and self._hold_seconds() > 0
                and self._direct_target == action and sample is not None and sample[1]
                and now - sample[2] <= DIRECT_TRAVEL_MAX_GAP
                and self._attr_extra_state_attributes.get("raw_position") == sample[0]
                and self._attr_extra_state_attributes.get("limit") == "moving"
                and self._attr_current_cover_position is not None
                and (self._attr_is_opening if action == "open" else self._attr_is_closing))

    async def _direct_command(self, action):
        runtime = self.entry.runtime_data
        clock = asyncio.get_running_loop().time
        received = clock()
        # Every further direction request invalidates an uncompleted trip.
        if self._travel is not None:
            self._event("full travel discarded · new direction request")
        self._travel = None
        deadline = received + DIRECT_START_SECONDS
        self._event(f"direct {action} received ({self.phase})")
        if self.removing or self._direct_pending or (runtime.busy and not self._direct_reading):
            self._event("direct command rejected: busy")
            self._publish()
            raise HomeAssistantError("LINAK belegt. Auftrag nicht vorgemerkt.")
        # At most one command can wait for an already active read. Its original
        # deadline remains in effect; no queue of physical button presses.
        self._direct_pending = True
        try:
            if self._direct_reading:
                self._publish()
                try:
                    async with asyncio.timeout_at(deadline):
                        await self.idle.wait()
                except TimeoutError as exc:
                    raise HomeAssistantError(
                        "LINAK: Positionsabfrage zu langsam. Kein Impuls gesendet.") from exc
            if self.removing or runtime.busy or clock() >= deadline:
                raise HomeAssistantError("LINAK: Fahrbefehl verworfen. Kein Impuls gesendet.")
            runtime.busy = True
            self.operation = action
            self.idle.clear()
            self.abort.clear()
            self._report_stop(None)
            expired = False
            attempted = False
            previous_session = self._held
            try:
                async with self._session(action, received + PREPARE_SECONDS) as client:
                    if self.removing or self.abort.is_set():
                        return
                    # After intentional read suspension, refresh an aged opposite
                    # endpoint once for full-travel recognition. A failed read does
                    # not select, repeat or suppress a direction pulse.
                    start = self._travel_sample
                    if (self._direct_settled and start is not None
                            and clock() - start[2] > DIRECT_TRAVEL_MAX_GAP
                            and not start[1]
                            and endpoint(start[0], self.options, strict=False) ==
                            ("closed" if action == "open" else "open")
                            and clock() + DIRECT_REFRESH_SECONDS < deadline):
                        self._travel_sample = None
                        try:
                            async with asyncio.timeout(DIRECT_REFRESH_SECONDS):
                                value, speed = await sample(client)
                            self._travel_sample = (value, speed, clock())
                            self._event("direct endpoint refreshed")
                        except Exception as exc:
                            self._event(f"direct endpoint refresh failed: {type(exc).__name__}")
                    if clock() < deadline:
                        increasing_opens = self.options.get("opened", 40) > self.options.get("closed", 2670)
                        command = INCREASE if (action == "open") == increasing_opens else DECREASE
                        self.set_phase("direct_sending")
                        # Only a fresh, same-direction moving display may bridge the stop pulse.
                        # This is not a new sample or evidence of stillness; preserve its timestamp.
                        if self._can_hold_stop_display(action, client, previous_session, clock()):
                            self._position_pending = True
                            self._publish()
                        else:
                            self._record(None)
                        if self.removing or self.abort.is_set():
                            if self._position_pending:
                                self._record(None)
                            return
                        if clock() < deadline:
                            attempted = True
                            # Use only a fresh measurement for full-travel proof.
                            start, self._travel_sample = self._travel_sample, None
                            self._direct_read_failures = 0
                            self._direct_settled = False
                            self._direct_target = action
                            self._direct_motion = bool(start is not None and start[1])
                            self._direct_last = start[0] if start is not None else None
                            self._direct_stationary = None
                            trip = None
                            if start is not None and clock() - start[2] <= DIRECT_TRAVEL_MAX_GAP:
                                trip = FullTravel(start[0], start[1], action, self.options, endpoint)
                            await send(client, command)
                            self._travel = trip if trip is not None and trip.valid else None
                            if self._travel is None:
                                self._event("full travel not armed · no fresh opposite endpoint")
                            self._travel_at = clock()
                            self.set_phase("direct_sent")
                        else:
                            expired = True
                    else:
                        expired = True
                    if expired:
                        self.set_phase("direct_prepared")
                if self._held is None:
                    self._clear_travel()
                if expired:
                    self._clear_travel()
                    raise HomeAssistantError(
                        "LINAK: Startfrist abgelaufen. Kein Impuls gesendet. "
                        "Für eine Fahrt erneut bewusst drücken.")
            except asyncio.CancelledError:
                self._clear_travel()
                self._record(None)
                raise
            except Exception as exc:
                self._clear_travel()
                self._event(f"direct command failed: {type(exc).__name__}")
                if not expired:
                    self._record(None)
                if isinstance(exc, HomeAssistantError):
                    raise
                if attempted:
                    raise HomeAssistantError(
                        f"LINAK: Impuls oder Trennung nicht bestätigt ({type(exc).__name__}). "
                        "Keine Wiederholung. Lift vor Ort prüfen.") from exc
                raise HomeAssistantError(
                    f"LINAK: Kein Impuls gesendet ({exc or type(exc).__name__}).") from exc
            finally:
                runtime.busy = False
                self.operation = None
                self.idle.set()
                self.set_phase("standby" if self._held is not None else "idle")
        finally:
            self._direct_pending = False
            self._publish()
            if self._held is not None and not self.removing:
                self._schedule_direct_read(self._held)

    async def async_stop_cover(self, **kwargs):
        if self.mode == "direct":
            self._travel = None
            raise HomeAssistantError("Direkte Tastensteuerung: dieselbe Richtung erneut drücken.")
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

    async def _run(self, action, *, read_deadline=None):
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
        clock = asyncio.get_running_loop().time
        received = clock()
        deadline = received + DRIVE_START_SECONDS
        prepare = driving and self.mode == "drive" and self.options.get("keep_alive", 0) > 0
        connect_until = received + PREPARE_SECONDS if prepare else deadline
        expired = False
        completed = None
        stop_deadline = (asyncio.get_running_loop().time() + STANDALONE_CONNECT_SECONDS
                         if action == "stop" else None)
        try:
            session_deadline = connect_until if driving else (
                stop_deadline if action == "stop" else read_deadline)
            async with self._session(action, session_deadline) as client:
                if driving and (self.removing or self.abort.is_set()):
                    self._event("cancelled before send")
                    return
                if prepare and clock() >= deadline:
                    # This branch can only read. Never queue the expired command.
                    expired = True
                    self.set_phase("expired_read_only")
                    value, speed = await sample(client)
                    self._record(value, speed=speed)
                    if (not self.abort.is_set() and not speed
                            and self._attr_current_cover_position is not None):
                        self.set_phase("prepared")
                elif driving:
                    self.set_phase("checking_position")
                    completed = await move(client, self.options, action == "open",
                               self.abort, self._record, deadline,
                               stop_time=lambda: self.stop_requested,
                               enabled=lambda: not self.removing,
                               report=self._report_stop, phase=self.set_phase,
                               prepare_until=connect_until if prepare else None)
                    expired = self.phase == "prepared"
                else:
                    if action == "stop":
                        if asyncio.get_running_loop().time() >= stop_deadline:
                            raise TimeoutError
                        self.set_phase("standalone_stop")
                        await send(client, STOP)
                        value, speed = await confirm_stillness(client), 0
                    else:
                        async with asyncio.timeout_at(read_deadline):
                            value, speed = await sample(client)
                    self._record(value, speed=speed)
        except asyncio.CancelledError:
            completed = None
            self._record(None, preserve_restored=action == "read")
            raise
        except Exception as exc:
            completed = None
            if expired:
                self._event(f"expired before send: {type(exc).__name__}")
                self._record(None)
                raise HomeAssistantError(
                    "LINAK: Fahrbefehl abgelaufen. Kein Fahrbefehl gesendet. "
                    "Position oder Verbindung nicht bestätigt."
                ) from exc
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
            self._record(None, preserve_restored=action == "read")
            raise HomeAssistantError(f"LINAK: {exc or type(exc).__name__}") from exc
        else:
            if expired:
                raise HomeAssistantError(
                    "LINAK: Startfrist abgelaufen. Kein Fahrbefehl gesendet. "
                    "Position neu gelesen. Eine Fahrt erfordert einen neuen Befehl."
                )
        finally:
            runtime.busy = False
            self.operation = None
            self.idle.set()
            self.set_phase("standby" if self._held is not None else "idle")
            if completed is not None and not self.abort.is_set():
                self._emit_travel(completed)
