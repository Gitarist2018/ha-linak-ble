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
async def connection(hass, data, *, retries, abort):
    """Retry only the handshake. Never replay a command after a write."""
    for attempt in range(retries + 1):
        if abort.is_set():
            raise LiftError("Auftrag abgebrochen.")
        device = selected_device(hass, data["address"], data["source"])
        client = None
        try:
            try:
                if device is None:
                    raise LiftError("Am gewählten Proxy nicht sichtbar.")
                name = device.advertisement.local_name or ""
                if name and not name.upper().startswith("BLE2LIN"):
                    raise LiftError("Gerätename stimmt nicht überein.")
                client = None
                async with asyncio.timeout(18):
                    target_device = device.ble_device
                    client = await establish_connection(
                        BleakClient, target_device, target_device.address,
                        max_attempts=1, use_services_cache=False,
                    )
                    if not any(s.uuid.lower() == SERVICE for s in client.services):
                        raise LiftError("LINAK-Dienst fehlt.")
                    if await client.pair() is False:
                        raise LiftError("Authentifizierung abgelehnt.")
            except Exception:
                if attempt == retries:
                    raise
            else:
                yield client
                return
        finally:
            if client is not None:
                async with asyncio.timeout(5):
                    await client.disconnect()
        try:
            await asyncio.wait_for(abort.wait(), 1.0)
        except TimeoutError:
            pass


async def pause(abort, seconds):
    try:
        await asyncio.wait_for(abort.wait(), seconds)
    except TimeoutError:
        pass


async def move(client, options, opening, abort, update, expires):
    """Run only once. Stop on interruption, wrong direction or uncertain feedback."""
    mode = options.get("mode", "read")
    if mode not in ("test", "drive"):
        raise LiftError("Fahrbefehle sind deaktiviert.")
    start, speed = await sample(client, options)
    await pause(abort, 0.25)
    if abort.is_set():
        return
    value, speed2 = await sample(client, options)
    if speed or speed2 or value != start:
        raise LiftError("Kein stabiler Stillstand. Auftrag verworfen.")
    update(value, None)
    destination = "open" if opening else "closed"
    if endpoint(value, options) == destination:
        return
    sign = 1 if options.get("opened", 40) > options.get("closed", 2670) else -1
    if not opening:
        sign = -sign
    if abort.is_set():
        return
    if monotonic() >= expires:
        raise LiftError("Verbindungsaufbau zu lang. Kein Fahrbefehl gesendet.")
    last = value
    settled = False
    changed = monotonic()
    try:
        async with asyncio.timeout(35):
            await send(client, INCREASE if sign > 0 else DECREASE)
            if mode == "test":
                await pause(abort, 0.4)
            else:
                while not abort.is_set():
                    await pause(abort, 0.3)
                    if abort.is_set():
                        break
                    value, speed = await sample(client, options)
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
                    if monotonic() - changed > 2.5:
                        raise LiftError("Keine weitere Bewegung gemessen. Keine Befehlswiederholung.")
    finally:
        if not settled:
            try:
                await send(client, STOP)
            except Exception as exc:
                raise LiftError("Stopp nicht bestätigt! Lift vor Ort prüfen.") from exc
    final = await confirm_stillness(client)
    endpoint(final, options)
    update(final, None)
    if (final - start) * sign < 0:
        raise LiftError("Falsche Richtung gemessen. Keine weitere Fahrt starten.")
    if not abort.is_set() and final == start:
        raise LiftError("Keine Positionsänderung erkannt.")
    if mode == "drive" and not abort.is_set() and endpoint(final, options) != destination:
        raise LiftError("Endlage nicht erreicht. Keine automatische Fortsetzung.")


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
