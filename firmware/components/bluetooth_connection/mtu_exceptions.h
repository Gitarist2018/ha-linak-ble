// Local compatibility policy (GPLv3; see firmware/LICENSE).
#pragma once
#include <cstdint>

namespace esphome::bluetooth_connection {

inline constexpr uint64_t mtu_mac_key(const uint8_t (&address)[6]) {
  uint64_t key = 0;
  for (uint8_t octet : address)
    key = (key << 8) | octet;
  return key;
}

#ifdef LINAK_BLE_SKIP_MTU_ADDRESSES
static constexpr uint64_t SKIP_MTU_MACS[] = LINAK_BLE_SKIP_MTU_ADDRESSES;
#endif

inline constexpr bool skip_mtu_exchange_for_peer(const uint8_t (&address)[6]) {
#ifdef LINAK_BLE_SKIP_MTU_ADDRESSES
  for (uint64_t candidate : SKIP_MTU_MACS)
    if (candidate == mtu_mac_key(address))
      return true;
#else
  (void) address;
#endif
  return false;
}

}  // namespace esphome::bluetooth_connection
