"""Explicit pairing and one delayed reconnect on the same BLE route."""
import asyncio

from bleak import BleakClient
from bleak_retry_connector import establish_connection
from homeassistant.components import bluetooth

from .watch import SERVICE, wait_packet

RECHECK_SECONDS = 210
POSITION = "99fa0021" + SERVICE[8:]


async def read_position(client):
    """Report bytes without assuming desk calibration or end stops."""
    try:
        async with asyncio.timeout(8):
            data = bytes(await client.read_gatt_char(POSITION))
    except Exception as exc:
        return f"Lesefehler 99fa0021: {type(exc).__name__} {str(exc)[:240]}"
    if not data:
        return "99fa0021 ohne Daten."
    result = f"99fa0021: {data.hex(' ')}"
    if len(data) == 4:
        result += f" · Rohwert der ersten zwei Bytes (LE): {int.from_bytes(data[:2], 'little')}"
    return result


async def attempt(info, pairing, rows, report):
    client = None
    stage = "Verbindungsaufbau"
    success = False
    try:
        async with asyncio.timeout(25):
            target_device = info.device
            client = await establish_connection(
                BleakClient, target_device, target_device.address,
                max_attempts=1, use_services_cache=False,
            )
        rows.append("Verbunden.")
        if pairing:
            stage = "Prüfung des LINAK-Dienstes"
            if not any(s.uuid.lower() == SERVICE for s in client.services):
                rows.append("Dienst fehlt. Keine Kopplung angefordert.")
                return False
            stage = "Kopplung"
            report("Kopplung läuft …")
            async with asyncio.timeout(30):
                paired = await client.pair()
            if paired is False:
                rows.append("Kopplung abgelehnt.")
                return False
            rows.append("Pairing vom Bluetooth-Client bestätigt.")
        rows.append(await read_position(client))
        success = True
    except Exception as exc:
        rows.append(f"{stage} fehlgeschlagen: {type(exc).__name__} {str(exc)[:350]}")
    finally:
        try:
            async with asyncio.timeout(8):
                if client is not None:
                    await client.disconnect()
        except Exception as exc:
            rows.append(f"Trennung nicht bestätigt: {type(exc).__name__} {str(exc)[:150]}")
            success = False
    return success


async def pair_and_check(hass, address, source, notify, *, position_only=False):
    rows = [f"Ziel {address} · Proxy {source}"]

    def report(line):
        notify("\n\n".join(rows + [line]))

    if not callable(getattr(bluetooth, "async_register_advertisement_callback", None)):
        return "Diese Home-Assistant-Version liefert keine Einzelpakete. Keine Kopplung."
    for pairing in ((True,) if position_only else (True, False)):
        if not pairing:
            report("Verbindung getrennt. Zweiter Versuch in 3 Minuten 30 Sekunden. "
                   "Bitte Lift und Fernbedienung in Ruhe lassen.")
            await asyncio.sleep(RECHECK_SECONDS)
        need_uuid = pairing and not position_only
        info, reason = await wait_packet(
            hass, address, source, False, 300 if need_uuid else 45, report,
            mode="pair" if need_uuid else "reconnect",
        )
        if info is None:
            rows.append(reason)
            break
        label = "Kopplung" if pairing else "Wiederverbindung ohne Pairing-Anforderung"
        if position_only:
            label = "Position mit Authentifizierung"
        rows.append(f"**{label}** · {info.rssi} dBm · {reason}")
        name = info.advertisement.local_name or info.name or ""
        if name and not name.upper().startswith("BLE2LIN"):
            rows.append("Gerätename weicht ab. Kein Verbindungsversuch.")
            break
        report("Verbindungsaufbau läuft …")
        if not await attempt(info, pairing, rows, report):
            break
        if not pairing:
            rows.append("Wiederverbindung gelungen. Dauerhafte Speicherung noch ungeprüft.")
    return "\n\n".join(rows)
