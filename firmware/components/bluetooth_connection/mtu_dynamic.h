// Runtime MTU policy v1, ESPHome 2026.12.2 ESP32/Bluedroid only (GPLv3).
#pragma once
#include "esphome/core/defines.h"

#ifdef LINAK_BLE_DYNAMIC_MTU
#include "mtu_exceptions.h"
#include "mtu_table.h"
#include "esphome/core/preferences.h"
#include "esphome/core/log.h"
#include <esp_bt_device.h>
#include <cstdio>
#include <mutex>
#include <string>

namespace esphome::bluetooth_connection {

class DynamicMtuPolicy {
 public:
  static constexpr uint32_t PREF_KEY = 0x4C4D5401;  // "LMT", schema 1
  void setup() {
    pref_ = global_preferences->make_preference<MtuTable>(PREF_KEY);
    MtuTable restored{};
    if (!pref_.load(&restored) || !mtu_valid(restored)) restored = {};
    {
      std::lock_guard<std::mutex> lock(mutex_);
      table_ = restored;
    }
    ready_ = true;
    ESP_LOGI("linak_mtu", "Dynamic MTU policy 1.0.0: %u restored entries",
             static_cast<unsigned>(mtu_count(restored)));
  }

  bool contains(uint64_t key) {
    std::lock_guard<std::mutex> lock(mutex_);
    return mtu_contains(table_, key);
  }

  // Invoked only by the API/main loop. Never hold the table lock during flash writes.
  template<class Json> void respond(Json &root, const std::string &operation,
                                    const std::string &address, const std::string &adapter) {
    root["version"] = "1.0.0";
    root["ok"] = false;
    const uint8_t *local = esp_bt_dev_get_address();  // same source as ESPHome's BLE adapter MAC
    if (local == nullptr || !ready_) {
      root["error"] = "not_ready";
      return;
    }
    char own[18];
    std::snprintf(own, sizeof(own), "%02X:%02X:%02X:%02X:%02X:%02X",
                  static_cast<unsigned>(local[0]), static_cast<unsigned>(local[1]),
                  static_cast<unsigned>(local[2]), static_cast<unsigned>(local[3]),
                  static_cast<unsigned>(local[4]), static_cast<unsigned>(local[5]));
    root["adapter"] = own;
    const auto key = parse_mtu_mac(address);
    if (!key || (operation != "query" && operation != "enable" && operation != "disable")) {
      root["error"] = "invalid_request";
      return;
    }
    uint8_t peer[6];
    for (size_t i = 0; i < 6; i++) peer[i] = static_cast<uint8_t>(key >> (8 * (5 - i)));
    const bool static_skip = skip_mtu_exchange_for_peer(peer);
    MtuTable current;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      current = table_;
    }
    const char *error = "";
    if (operation != "query") {
      // Refuse to mutate a different proxy, even if HA called the wrong action.
      if (parse_mtu_mac(adapter) != parse_mtu_mac(own) || !parse_mtu_mac(own)) {
        error = "adapter_mismatch";
      } else {
        MtuTable next = current;
        if (!mtu_set(next, key, operation == "enable")) {
          error = "table_full";
        } else if (next != current || !persisted_) {
          // Publish the requested state only after enqueueing it. On a sync failure
          // report it honestly and reattempt on the next explicit identical request.
          if (!pref_.save(&next)) {
            error = "save_failed";
            persisted_ = false;
          } else {
            {
              std::lock_guard<std::mutex> lock(mutex_);
              table_ = next;
            }
            current = next;
            persisted_ = pref_.sync();
            if (!persisted_) error = "sync_failed";
          }
        }
      }
    }
    root["address"] = address;
    root["static"] = static_skip;
    root["dynamic"] = mtu_contains(current, key);
    root["enabled"] = static_skip || mtu_contains(current, key);
    root["persisted"] = persisted_;
    root["count"] = static_cast<unsigned>(mtu_count(current));
    root["capacity"] = static_cast<unsigned>(MTU_TABLE_CAPACITY);
    root["ok"] = *error == '\0';
    if (*error) root["error"] = error;
  }

 private:
  std::mutex mutex_;
  MtuTable table_{};
  ESPPreferenceObject pref_;
  bool ready_{false};
  bool persisted_{true};
};

inline DynamicMtuPolicy dynamic_mtu_policy;

}  // namespace esphome::bluetooth_connection
#endif
