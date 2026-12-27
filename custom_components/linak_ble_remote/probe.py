"""One-shot diagnostic. Never pair, subscribe or issue motion commands."""
import asyncio
from time import monotonic

from bleak import BleakClient
from bleak_retry_connector import establish_connection
from homeassistant.components import bluetooth

from .watch import SERVICE, wait_packet

WAIT_SECONDS = 300


def selected_device(hass, address, source):
    devices = bluetooth.async_scanner_devices_by_address(hass, address, connectable=True)
    return next((d for d in devices if d.scanner.source == source
                 and d.ble_device.address.upper() == address.upper()), None)


def advertised(device):
    return any(u.lower() == SERVICE for u in device.advertisement.service_uuids)


async def probe(hass, address, source, *, automatic=False, notify=None):
    """Observe the selected route. Never switch adapters during discovery."""
    started = monotonic()
    target = f"Ziel {address} · Proxy {source}"
    rows = [target]
    device = selected_device(hass, address, source)
    live = None
    if automatic and callable(getattr(bluetooth, "async_register_advertisement_callback", None)):
        live, reason = await wait_packet(
            hass, address, source, device is not None and advertised(device),
            WAIT_SECONDS, lambda msg: notify(f"{target}\n\n{msg}")
        )
        if live is None:
            return f"{target}\n\n{reason}"
        rows.append(f"{reason} nach {monotonic()-started:.1f} s.")
    elif automatic:
        # HA may retain the UUID across packets. A missing scanner is not an edge.
        previous = device is not None and advertised(device)
        status = ("Kennung bereits sichtbar. Warte, bis sie verschwindet und erneut erscheint."
                  if previous else "Warte auf die LINAK-Servicekennung.")
        notify(f"{target}\n\n{status} Maximal 5 Minuten.")
        last_rssi = None
        deadline = started + WAIT_SECONDS
        while monotonic() < deadline:
            if device is not None:
                last_rssi = device.advertisement.rssi
                present = advertised(device)
                if present and not previous:
                    break
                if previous and not present:
                    notify(f"{target}\n\nKennung verschwunden. Warte auf erneutes Erscheinen.")
                previous = present
            await asyncio.sleep(0.25)
            device = selected_device(hass, address, source)
        else:
            hint = ("Kein Geräteeintrag am gewählten Proxy." if last_rssi is None
                    else f"Letzter bekannter Empfang {last_rssi} dBm. "
                         + ("Kennung noch sichtbar." if previous else "Kennung fehlt."))
            return f"{target}\n\nZeit abgelaufen. {hint} Kein Verbindungsversuch."
        rows.append(f"Service {SERVICE} nach {monotonic()-started:.1f} s erkannt.")
    else:
        for _ in range(10):
            if device is not None:
                break
            await asyncio.sleep(1)
            device = selected_device(hass, address, source)
        if device is None:
            return f"{target}\n\nKein Geräteeintrag am gewählten Proxy. Kein Verbindungsversuch."

    adv = live.advertisement if live is not None else device.advertisement
    rows.append(f"Letzter Empfang laut Home Assistant: {adv.rssi} dBm")
    if adv.local_name and not adv.local_name.upper().startswith("BLE2LIN"):
        return "\n\n".join(rows + ["Abweichender Gerätename. Test abgebrochen."])
    if notify:
        notify("\n\n".join(rows + ["Verbindungsversuch läuft …"]))
    client = None
    attempt = monotonic()
    try:
        async with asyncio.timeout(25):
            target_device = live.device if live is not None else device.ble_device
            client = await establish_connection(
                BleakClient, target_device, target_device.address,
                max_attempts=1, use_services_cache=False,
            )
            rows.append("Verbunden. GATT-Dienste und Eigenschaften laut Bluetooth-Client")
            count = 0
            for service in client.services:
                count += 1
                rows.append(f"**{service.uuid}**")
                for char in service.characteristics:
                    rows.append(f"- {char.uuid} ({', '.join(char.properties)})")
            if not count:
                rows.append("Keine Dienste gemeldet.")
    except TimeoutError:
        rows.append("Zeitüberschreitung beim Verbindungsaufbau oder bei der Dienstsuche.")
    except Exception as exc:
        rows.append(f"{type(exc).__name__}: {str(exc)[:600]}")
    finally:
        rows.append(f"Dauer des Verbindungsversuchs: {monotonic()-attempt:.1f} s")
        try:
            async with asyncio.timeout(6):
                if client is not None:
                    await client.disconnect()
        except Exception as exc:
            rows.append(f"Trennung nicht bestätigt: {type(exc).__name__} {exc}")
    return "\n\n".join(rows)
