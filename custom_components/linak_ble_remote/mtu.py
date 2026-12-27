"""Optional MTU policy management; never participates in the motor command path."""
import asyncio
import logging
import re

_LOGGER = logging.getLogger(__name__)
SUFFIX = "_linak_mtu_v1"
MAC_PATTERN = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", re.ASCII)
CALL_TIMEOUT = 4
RECHECK_SECONDS = 60
DEFAULT_MODE = "auto"
PACKAGE_REF = "esphome-mtu-dynamic-2026.12.2-v1"
PACKAGE_YAML = (
    "packages:\n"
    "  linak_mtu: github://Gitarist2018/ha-linak-ble/firmware/"
    f"linak-mtu.yaml@{PACKAGE_REF}"
)


def normalize_mac(value):
    """Match the actual BLE adapter address, never its Wi-Fi MAC or display name."""
    if not isinstance(value, str):
        return None
    value = value.upper()
    return value if MAC_PATTERN.fullmatch(value) and value != "00:00:00:00:00:00" else None


async def call_policy(hass, service, op, address, adapter=""):
    try:
        async with asyncio.timeout(CALL_TIMEOUT):
            response = await hass.services.async_call(
                "esphome", service,
                {"operation": op, "address": address, "adapter": adapter},
                blocking=True, return_response=True,
            )
    except Exception as exc:
        _LOGGER.debug("MTU action %s unavailable: %s", service, type(exc).__name__)
        return None
    if not isinstance(response, dict) or response.get("version") != "1.0.0":
        return None
    if normalize_mac(response.get("address")) != address:
        return None
    if not normalize_mac(response.get("adapter")):
        return None
    if not all(isinstance(response.get(k), bool)
               for k in ("ok", "static", "dynamic", "enabled", "persisted")):
        return None
    if response["enabled"] != (response["static"] or response["dynamic"]):
        return None
    return response


async def reconcile(hass, address, source, mode, can_write=lambda: True):
    """Discover v1 actions by suffix, confirm adapter identity, and reconcile one peer.

    Only this entry's MAC is touched. Static firmware exceptions are never modified.
    A failure is diagnostic, not a reason to block lift movement.
    """
    address, source = normalize_mac(address), normalize_mac(source)
    result = {"state": "not_detected", "adapter": source, "address": address, "mode": mode,
              "firmware_version": None, "confirmed": False, "error": None,
              "static_exception": None, "dynamic_exception": None, "persisted": None,
              "cleanup_pending": False, "table_count": None, "table_capacity": None}
    if not address or not source:
        result["state"] = "not_applicable"
        return result

    services = hass.services.async_services().get("esphome", {})
    candidates = sorted(name for name in services if name.endswith(SUFFIX))
    # Queries are read-only, even for a proxy with the same hostname prefix.
    responses = await asyncio.gather(
        *(call_policy(hass, name, "query", address) for name in candidates)
    )
    peers = []
    for name, response in zip(candidates, responses):
        if response is not None and response["ok"]:
            peers.append((name, response))
    matches = [(name, r) for name, r in peers if normalize_mac(r["adapter"]) == source]
    if len(matches) > 1:
        result.update(state="ambiguous", error="duplicate_adapter")
        return result

    target = matches[0] if matches else None
    if target:
        name, response = target
        desired = mode != "standard"
        # A legacy/static override already satisfies enable without a redundant flash write.
        change_needed = (
            (desired and not response["enabled"])
            or (not desired and response["dynamic"])
            or not response["persisted"]
        )
        if change_needed and can_write():
            operation = "enable" if desired else "disable"
            # Avoid adding a redundant dynamic entry if an existing static entry
            # satisfies the request, unless an outstanding dynamic save needs retrying.
            if desired and response["static"] and not response["dynamic"]:
                operation = "disable"
            ack = await call_policy(hass, name, operation, address, source)
            if ack is None or normalize_mac(ack.get("adapter")) != source:
                response = None
                result.update(state="error", error="no_confirmation")
            else:
                response = ack
        if response:
            result.update(
                firmware_version=response["version"], confirmed=response["ok"] and response["persisted"],
                static_exception=response["static"], dynamic_exception=response["dynamic"],
                persisted=response["persisted"], table_count=response.get("count"),
                table_capacity=response.get("capacity"), error=response.get("error"),
            )
            if not response["ok"] or not response["persisted"]:
                result["state"] = "error"
            elif desired:
                result["state"] = ("active" if response["dynamic"] else "static_active"
                                   if response["static"] else "pending")
            else:
                result["state"] = ("static_override" if response["static"] else
                                   "pending" if response["dynamic"] else "standard")
    elif mode == "skip":
        result["state"] = "required_unavailable"
    elif mode == "standard":
        result["state"] = "standard_unverified"

    # Clean up only the dynamic exception for this lift on other known proxies.
    # If the new target has not been confirmed yet, retain the previous fallback
    # (otherwise a temporary outage would cause unnecessary preference writes).
    if mode == "standard" or (target and result["state"] in ("active", "static_active")):
        for name, response in peers:
            proxy = normalize_mac(response["adapter"])
            if proxy == source or not response["dynamic"]:
                continue
            if not can_write():
                result["cleanup_pending"] = True
                continue
            ack = await call_policy(hass, name, "disable", address, proxy)
            if (not ack or normalize_mac(ack.get("adapter")) != proxy
                    or not ack["ok"] or ack["dynamic"] or not ack["persisted"]):
                result["cleanup_pending"] = True
    if any(response is None for response in responses):
        result["cleanup_pending"] = True
    return result


async def manage_policy(hass, entry):
    """Independent, cancellable task. Do not write flash while a session is in use."""
    from . import selected_route
    runtime = entry.runtime_data
    route = selected_route(entry)
    mode = entry.options.get("mtu_mode", DEFAULT_MODE)

    def can_write():
        lift = runtime.lift
        return not runtime.busy and not getattr(lift, "session_held", False)

    while True:
        try:
            if can_write():
                status = await reconcile(hass, route["address"], route["source"], mode, can_write)
                if runtime.mtu_status != status:
                    runtime.mtu_status = status
                    for listener in tuple(runtime.mtu_listeners):
                        listener()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _LOGGER.debug("MTU management unavailable: %s", type(exc).__name__)
        await asyncio.sleep(RECHECK_SECONDS)
