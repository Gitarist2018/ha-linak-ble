"""Single-impulse LINAK motion with raw feedback. No blind drive retries."""
import asyncio
from contextlib import asynccontextmanager
import struct
from time import monotonic

from bleak import BleakClient
from bleak_retry_connector import establish_connection

from .pairing import POSITION
from .probe import selected_device
from .watch import SERVICE
from .travel import FullTravel

COMMAND = "99fa0002" + SERVICE[8:]
INCREASE = bytes.fromhex("4700")
DECREASE = bytes.fromhex("4600")
STOP = bytes.fromhex("ff00")


class LiftError(Exception):
    """Invalid position or failed move."""


def endpoint(value, options, *, strict=True):
    low = options.get("opened", 40)
    high = options.get("closed", 2670)
    tol = options.get("tolerance", 5)
    if abs(high - low) <= 2 * tol:
        raise LiftError("Endlagen überlappen.")
    if not min(low, high) - tol <= value <= max(low, high) + tol:
        if not strict:
            return "out_of_range"
        raise LiftError(f"Rohwert {value} außerhalb der Endlagen. Kalibrierung prüfen.")
    if abs(value - low) <= tol:
        return "open"
    if abs(value - high) <= tol:
        return "closed"
    return "between"


async def sample(client, options=None):
    async with asyncio.timeout(1.5):
        data = await client.read_gatt_char(POSITION)
    if len(data) != 4:
        raise LiftError("Unerwartete Länge der Positionsdaten.")
    value, speed = struct.unpack("<Hh", data)
    if options is not None:
        endpoint(value, options)
    return value, speed


async def send(client, command):
    async with asyncio.timeout(1.5):
        await client.write_gatt_char(COMMAND, command, response=True)


@asynccontextmanager
async def connection(hass, data, *, retries, abort, connect_deadline=None,
                     report=None):
    """Retry only the handshake. Never replay a command after a write."""
    clock = asyncio.get_running_loop().time
    report = report or (lambda message: None)
    for attempt in range(retries + 1):
        if connect_deadline is not None and clock() >= connect_deadline:
            raise TimeoutError
        if abort.is_set():
            raise LiftError("Auftrag abgebrochen.")
        device = selected_device(hass, data["address"], data["source"])
        client = None
        attempt_started = clock()
        stage = "device selection"
        report(f"connect attempt {attempt + 1}/{retries + 1} · RSSI "
               f"{getattr(device.advertisement, 'rssi', 'unknown') if device else 'unavailable'}")
        try:
            try:
                if device is None:
                    raise LiftError("Am gewählten Proxy nicht sichtbar.")
                name = device.advertisement.local_name or ""
                if name and not name.upper().startswith("BLE2LIN"):
                    raise LiftError("Gerätename stimmt nicht überein.")
                client = None
                until = asyncio.get_running_loop().time() + 18
                if connect_deadline is not None:
                    until = min(until, connect_deadline)
                async with asyncio.timeout_at(until):
                    target_device = device.ble_device
                    stage = "GATT connect"
                    started = clock()
                    client = await establish_connection(
                        BleakClient, target_device, target_device.address,
                        max_attempts=1, use_services_cache=False,
                    )
                    report(f"GATT connected · {round((clock() - started) * 1000)} ms")
                    if clock() >= until:
                        raise TimeoutError
                    stage = "service validation"
                    if not any(s.uuid.lower() == SERVICE for s in client.services):
                        raise LiftError("LINAK-Dienst fehlt.")
                    stage = "authentication"
                    started = clock()
                    if await client.pair() is False:
                        raise LiftError("Authentifizierung abgelehnt.")
                    report(f"authenticated · {round((clock() - started) * 1000)} ms")
                    if clock() >= until:
                        raise TimeoutError
            except LiftError as exc:
                report(f"{stage} failed · {type(exc).__name__} · {round((clock() - attempt_started) * 1000)} ms")
                # A rejected identity, service or authentication is not a transport retry.
                if device is not None or attempt == retries:
                    raise
            except Exception as exc:
                report(f"{stage} failed · {type(exc).__name__} · {round((clock() - attempt_started) * 1000)} ms")
                if connect_deadline is not None and clock() >= connect_deadline:
                    raise TimeoutError
                if attempt == retries:
                    raise
            else:
                yield client
                return
        finally:
            if client is not None:
                async with asyncio.timeout(5):
                    await client.disconnect()
        if connect_deadline is not None and clock() + 1.0 >= connect_deadline:
            raise TimeoutError
        try:
            await asyncio.wait_for(abort.wait(), 1.0)
        except TimeoutError:
            pass


async def pause(abort, seconds):
    try:
        await asyncio.wait_for(abort.wait(), seconds)
    except TimeoutError:
        pass


async def pulse_block_reason(client, options, last, sign, requested, enabled, *,
                             startup=False, recent=None, used_recent=lambda: None):
    """Return None only after two fresh matching samples on the same connection."""
    clock = asyncio.get_running_loop().time
    window = 1.3 if startup else 0.65
    first_limit, second_limit = (0.35, 0.20) if startup else (0.30, 0.30)
    deadline = requested + window
    stage = "erster Messung"
    if clock() >= deadline:
        return "Stoppanforderung bereits abgelaufen"
    try:
        async with asyncio.timeout_at(deadline):
            # Reuse only a recent, direction-confirmed sample from this very
            # movement. The final read must still happen after the stop request.
            reused = False
            if recent is not None and not startup:
                first, v1, before, middle = recent
                now = clock()
                reused = (
                    0 <= middle - before <= 0.30
                    and 0 <= now - middle <= 0.35
                    and now - before <= 0.65
                    and first == last and v1 * sign > 0
                    and endpoint(first, options) == "between"
                )
            if reused:
                if not enabled():
                    return "Prüfung abgebrochen"
                used_recent()
                stage = "aktueller Bestätigungsmessung"
                await asyncio.sleep(max(0.0, 0.10 - (clock() - middle)))
                before_second = clock()
                if before_second - before > 0.65:
                    return "Vorheriger Messwert zu alt"
                second_limit = 0.45
            else:
                # Only the automatic direction test can wait for initial motion.
                while True:
                    if not enabled():
                        return "Prüfung abgebrochen"
                    before = clock()
                    first, v1 = await sample(client, options)
                    middle = clock()
                    duration = middle - before
                    if duration > first_limit:
                        return f"Erste Antwort zu langsam ({duration * 1000:.0f} ms)"
                    if (first - last) * sign < 0 or v1 * sign < 0:
                        return f"Gegenrichtung bei erster Messung ({first}, Bewegung {v1})"
                    state = endpoint(first, options)
                    if state == "between" and v1 * sign > 0:
                        break
                    origin = min if sign > 0 else max
                    start_limit = origin(options.get("opened", 40), options.get("closed", 2670))
                    if (startup and not v1 and first == last and state == endpoint(start_limit, options)
                            and middle + 0.3 < deadline):
                        stage = "Stillstand an der Startposition"
                        await asyncio.sleep(0.10)
                        continue
                    return f"Keine eindeutige Fahrt bei erster Messung ({first}, Bewegung {v1}, {state})"
                stage = "zweiter Messung"
                await asyncio.sleep(0.10)
                before_second = clock()
            second, v2 = await sample(client, options)
            now = clock()
            if now >= deadline:
                return "Zeitfenster bei zweiter Messung abgelaufen"
            # Manual stop keeps its 650 ms overall budget. Account for the
            # extra age of a slower second sample in the distance check.
            latency = now - before_second
            if latency > second_limit:
                return f"Zweite Antwort zu langsam ({(now - before_second) * 1000:.0f} ms)"
            if v2 * sign <= 0:
                return f"Bewegungswert passt nicht zur Richtung ({v1} → {v2})"
            delta = (second - first) * sign
            if delta <= 0:
                return f"Kein Fortschritt in Fahrtrichtung ({first} → {second})"
            if endpoint(second, options) != "between":
                return f"Endlage erreicht ({second})"
            low, high = sorted((options.get("opened", 40), options.get("closed", 2670)))
            remaining = (high - second if sign > 0 else second - low) - options.get("tolerance", 5)
            gap = before_second - middle
            if not 0.09 <= gap <= (0.4 if reused else 0.2):
                return f"Ungeeigneter Messabstand ({gap * 1000:.0f} ms)"
            if remaining <= 0.15 * (high - low):
                return f"Zu nah an der Endlage (Restweg {remaining} Rohwerteinheiten)"
            if remaining * gap <= (1.5 + max(0.0, latency - 0.2)) * delta:
                return f"Zu wenig geschätzte Restzeit ({remaining * gap / delta:.2f} s)"
            if not enabled():
                return "Prüfung abgebrochen"
            return None
    except TimeoutError:
        return f"Zeitüberschreitung bei {stage} ({(clock() - requested) * 1000:.0f} ms)"
    except LiftError as exc:
        return f"Ungültige Positionsdaten ({exc})"
    except Exception as exc:
        return f"Lesefehler bei {stage} ({type(exc).__name__})"


async def move(client, options, opening, abort, update, expires, *,
               stop_time=lambda: None, enabled=lambda: True, report=lambda result, reason=None: None,
               phase=lambda name: None, prepare_until=None):
    """Run only once. Stop on interruption, wrong direction or uncertain feedback."""
    mode = options.get("mode", "read")
    if mode not in ("test", "drive"):
        raise LiftError("Fahrbefehle sind deaktiviert.")
    clock = asyncio.get_running_loop().time
    if abort.is_set():
        return
    if clock() >= expires:
        raise LiftError("Verbindungsaufbau zu lang. Kein Fahrbefehl gesendet.")
    async with asyncio.timeout_at(prepare_until if prepare_until is not None else expires):
        start, speed = await sample(client, options)
        await pause(abort, 0.25)
        if abort.is_set():
            return
        value, speed2 = await sample(client, options)
    if speed or speed2 or value != start:
        raise LiftError("Kein stabiler Stillstand. Auftrag verworfen.")
    update(value, None)
    if prepare_until is not None and clock() >= expires:
        phase("prepared")
        return
    destination = "open" if opening else "closed"
    if endpoint(value, options) == destination:
        return
    trip = FullTravel(value, speed2, destination, options, endpoint)
    sign = 1 if options.get("opened", 40) > options.get("closed", 2670) else -1
    if not opening:
        sign = -sign
    if abort.is_set():
        return
    if clock() >= expires:
        raise LiftError("Verbindungsaufbau zu lang. Kein Fahrbefehl gesendet.")
    last = value
    recent = None
    settled = False
    pulse_sent = False
    stop_attempted = False
    command = INCREASE if sign > 0 else DECREASE
    changed = monotonic()
    phase("sending")
    if abort.is_set() or not enabled():
        return
    if clock() >= expires:
        raise LiftError("Startfrist abgelaufen. Kein Fahrbefehl gesendet.")
    try:
        async with asyncio.timeout(35):
            await send(client, command)
            phase("monitoring")
            if mode == "test":
                await pause(abort, 0.4)
            else:
                while not abort.is_set():
                    await pause(abort, 0.3)
                    if abort.is_set():
                        break
                    started = clock()
                    value, speed = await sample(client, options)
                    finished = clock()
                    trip.observe(value, speed)
                    recent = ((value, speed, started, finished)
                              if (value - last) * sign > 0 and speed * sign > 0 else None)
                    if (value - last) * sign < 0:
                        raise LiftError("Bewegung entgegen der erwarteten Richtung.")
                    if value != last:
                        changed = monotonic()
                        update(value, destination)
                        last = value
                    elif (not speed and endpoint(value, options) == destination
                          and monotonic() - changed >= 0.5 and not abort.is_set()):
                        # The controller owns its end stops.
                        settled = True
                        break
                    if abort.is_set():
                        break
                    if monotonic() - changed > 2.5:
                        raise LiftError("Keine weitere Bewegung gemessen. Keine Befehlswiederholung.")
            # Only a successful start and a deliberate stop may authorize a pulse.
            requested = stop_time()
            startup = mode == "test" and not abort.is_set()
            if startup:
                requested = asyncio.get_running_loop().time()
            if (not settled and options.get("pulse_stop", False)
                    and requested is not None and enabled()):
                phase("checking_stop")
                reason = await pulse_block_reason(
                    client, options, last, sign, requested,
                    lambda: enabled() and not (startup and abort.is_set()), startup=startup,
                    recent=recent, used_recent=lambda: phase("checking_stop_recent"),
                )
                if reason is None:
                    stop_attempted = True
                    report("pulse_unconfirmed")
                    try:
                        await send(client, command)
                    except Exception as exc:
                        raise LiftError("Stoppimpuls unbestätigt. Lift vor Ort prüfen.") from exc
                    pulse_sent = True
                else:
                    report("pulse_skipped", reason)
    finally:
        if not settled and not stop_attempted:
            try:
                await send(client, STOP)
            except Exception as exc:
                raise LiftError("Stopp nicht bestätigt! Lift vor Ort prüfen.") from exc
    phase("confirming")
    final = await confirm_stillness(client)
    endpoint(final, options)
    if pulse_sent:
        if endpoint(final, options) != "between" or (final - start) * sign <= 0:
            raise LiftError("Kein Zwischenstopp nachgewiesen. Lift vor Ort prüfen.")
        report("stationary_between")
    update(final, None)
    if (final - start) * sign < 0:
        raise LiftError("Falsche Richtung gemessen. Keine weitere Fahrt starten.")
    if not abort.is_set() and final == start:
        raise LiftError("Keine Positionsänderung erkannt.")
    if mode == "drive" and not abort.is_set() and endpoint(final, options) != destination:
        raise LiftError("Endlage nicht erreicht. Keine automatische Fortsetzung.")
    if mode == "drive" and settled and not abort.is_set() and endpoint(final, options) == destination:
        trip.observe(final, 0)
        if trip.valid and trip.complete:
            return destination


async def confirm_stillness(client):
    """Report observed motion independently of the configured limits."""
    try:
        await asyncio.sleep(0.5)
        first, speed = await sample(client)
        await asyncio.sleep(0.3)
        second, speed2 = await sample(client)
    except Exception as exc:
        raise LiftError("Stillstand ungeprüft. Lift vor Ort prüfen. "
                        f"Messfehler {exc or type(exc).__name__}") from exc
    if speed or speed2 or first != second:
        raise LiftError(
            f"Stillstand nicht bestätigt! Lift vor Ort prüfen. "
            f"Rohwerte {first} → {second}, Bewegungswerte {speed} → {speed2}."
        )
    return second

