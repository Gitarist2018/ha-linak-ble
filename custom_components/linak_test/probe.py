"""One manual attempt. No pairing, attribute writes, subscriptions or motion."""
import asyncio
from bleak import BleakClient
from homeassistant.components import bluetooth


async def probe(hass, address, source):
    rows = [f"Ziel {address} · Proxy {source}"]
    match = None
    for _ in range(11):
        sources = bluetooth.async_scanner_devices_by_address(hass, address, connectable=True)
        match = next((dev for dev in sources if dev.scanner.source == source), None)
        if match is not None:
            break
        if _ < 10:
            await asyncio.sleep(1)
    if match is None:
        return rows[0] + "\n\nKein Eintrag für diesen Empfänger über den ausgewählten Adapter in Home Assistant. Kein Verbindungsversuch."
    adv = match.advertisement
    rows.append(f"Letzter Empfang laut Home Assistant: {adv.rssi} dBm")
    if adv.local_name and not adv.local_name.upper().startswith("BLE2LIN"):
        return "\n\n".join(rows + ["Abweichender Gerätename. Test abgebrochen."])
    client = BleakClient(match.ble_device, timeout=18.0)
    try:
        async with asyncio.timeout(25):
            await client.connect()
            rows.append("Verbindung hergestellt. GATT-Dienste laut Bluetooth-Client:")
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
        try:
            async with asyncio.timeout(6):
                await client.disconnect()
        except Exception as exc:
            rows.append(f"Trennung nicht bestätigt: {type(exc).__name__} {exc}")
    return "\n\n".join(rows)
