"""One live BLE advertisement subscription per armed test."""
import asyncio
from uuid import UUID

from homeassistant.components import bluetooth

SERVICE = "99fa0001-338a-1024-8a49-009c0215f78a"
WIRE_UUID = UUID(SERVICE).bytes[::-1]


def contains_service(raw):
    """Match only aligned entries in BLE incomplete/complete 128-bit UUID lists."""
    offset = 0
    while offset < len(raw):
        size = raw[offset]
        end = offset + size + 1
        if not size or end > len(raw):
            return False
        if raw[offset + 1] in (0x06, 0x07) and (size - 1) % 16 == 0:
            for pos in range(offset + 2, end, 16):
                if raw[pos:pos + 16] == WIRE_UUID:
                    return True
        offset = end
    return False


async def wait_packet(hass, address, source, cached, seconds, notify, *, mode="observe"):
    """Ignore stored services whenever packet-level data is available."""
    hit = asyncio.get_running_loop().create_future()
    packets = raw_count = 0
    previous = cached

    def receive(info):
        nonlocal packets, raw_count, previous
        if hit.done() or info.source != source or info.address.upper() != address.upper():
            return
        if not info.connectable or info.device.address.upper() != address.upper():
            return
        packets += 1
        raw = getattr(info, "raw", None)
        if raw is not None:
            raw_count += 1
            if mode == "reconnect":
                state = "Service-UUID noch angekündigt" if contains_service(raw) else "Paket ohne Service-UUID"
                hit.set_result((info, state))
            elif contains_service(raw):
                hit.set_result((info, "Service-UUID im neuen Funkpaket"))
            return
        if mode != "observe":
            return
        # Some backends only deliver merged data. Require a new transition.
        present = any(u.lower() == SERVICE for u in info.service_uuids)
        if not raw_count and present and not previous:
            hit.set_result((info, "Neue Serviceanzeige ohne Rohdaten"))
        previous = present

    unsubscribe = bluetooth.async_register_advertisement_callback(hass, receive, address)
    try:
        if mode == "reconnect":
            notify("Warte bis zu 45 Sekunden auf ein neues Paket zur Wiederverbindung.")
        else:
            notify("Empfang bereit. Warte bis zu 5 Minuten auf neue LINAK-Pakete.")
        try:
            async with asyncio.timeout(seconds):
                return await hit
        except TimeoutError:
            return None, (f"Zeit abgelaufen. {packets} neue Meldungen, davon {raw_count} "
                          "mit Rohdaten. Kein passender Treffer. Kein Verbindungsversuch.")
    finally:
        unsubscribe()
