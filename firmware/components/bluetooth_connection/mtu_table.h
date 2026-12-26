// Dynamic MAC policy, independent of ESPHome for host testing (GPLv3).
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>

namespace esphome::bluetooth_connection {
constexpr size_t MTU_TABLE_CAPACITY = 16;
constexpr uint64_t MTU_MAX_MAC = 0xFFFFFFFFFFFFULL;
using MtuTable = std::array<uint64_t, MTU_TABLE_CAPACITY>;

inline int mtu_hex(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  return -1;
}

inline uint64_t parse_mtu_mac(std::string_view input) {
  if (input.size() != 17) return 0;
  uint64_t key = 0;
  for (size_t i = 0; i < 6; i++) {
    int a = mtu_hex(input[i * 3]), b = mtu_hex(input[i * 3 + 1]);
    if (a < 0 || b < 0 || (i < 5 && input[i * 3 + 2] != ':')) return 0;
    key = (key << 8) | static_cast<uint64_t>((a << 4) | b);
  }
  return key;
}

inline bool mtu_contains(const MtuTable &table, uint64_t key) {
  if (key == 0 || key > MTU_MAX_MAC) return false;
  for (auto v : table) if (v == key) return true;
  return false;
}

inline bool mtu_valid(const MtuTable &table) {
  for (size_t i = 0; i < table.size(); i++) {
    if (table[i] > MTU_MAX_MAC) return false;
    if (table[i] != 0)
      for (size_t j = 0; j < i; j++) if (table[i] == table[j]) return false;
  }
  return true;
}

inline size_t mtu_count(const MtuTable &table) {
  size_t count = 0;
  for (auto v : table) if (v != 0) ++count;
  return count;
}

// Returns false only for invalid MAC or a full table. Idempotent operations are valid.
inline bool mtu_set(MtuTable &table, uint64_t key, bool enabled) {
  if (key == 0 || key > MTU_MAX_MAC) return false;
  for (auto &v : table) {
    if (v == key) {
      if (!enabled) v = 0;
      return true;
    }
  }
  if (!enabled) return true;
  for (auto &v : table) if (v == 0) { v = key; return true; }
  return false;
}
}  // namespace esphome::bluetooth_connection
