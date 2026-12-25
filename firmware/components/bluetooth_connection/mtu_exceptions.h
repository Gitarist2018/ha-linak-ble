// Local compatibility policy, 2026-12-25 (GPLv3; see firmware/LICENSE).
#pragma once

#include <cstdint>

namespace esphome::bluetooth_connection {

#ifdef LINAK_BLE_SKIP_MTU_ADDRESSES
static constexpr uint64_t SKIP_MTU_MACS[] = LINAK_BLE_SKIP_MTU_ADDRESSES;

// ESP-IDF remote_bda is the six-octet peer address in network/MAC order;
// the YAML validator's MACAddress.as_hex uses that same order.
inline constexpr bool skip_mtu_exchange_for_peer(const uint8_t (&address)[6]) {
  uint64_t key = 0;
  for (uint8_t octet : address)
    key = (key << 8) | octet;
  for (uint64_t candidate : SKIP_MTU_MACS)
    if (candidate == key)
      return true;
  return false;
}
#endif

}  // namespace esphome::bluetooth_connection
