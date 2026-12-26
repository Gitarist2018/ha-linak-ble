"""Compile the real policy against small host stubs; no claim of an ESP32 firmware build."""
from pathlib import Path
import tempfile
import subprocess
import unittest

COMPONENT = Path(__file__).resolve().parents[1] / "components/bluetooth_connection"
STUB_PREFS = r'''
#pragma once
#include <array>
#include <cstdint>
#include <cstring>
namespace esphome {
inline std::array<uint8_t, 128> flash{}, pending{};
inline bool has_flash=false, fail_save=false, fail_sync=false;
inline unsigned saves=0, syncs=0;
struct ESPPreferenceObject {
  template<class T> bool load(T *out) {
    if (!has_flash) return false;
    static_assert(sizeof(T)==128);
    std::memcpy(out, flash.data(), sizeof(T)); return true;
  }
  template<class T> bool save(const T *data) {
    ++saves;
    if (fail_save) return false;
    std::memcpy(pending.data(), data, sizeof(T)); return true;
  }
  bool sync() {
    ++syncs;
    if (fail_sync) return false;
    flash=pending; has_flash=true; return true;
  }
};
struct Preferences {
  template<class T> ESPPreferenceObject make_preference(uint32_t key) {
    (void) key; return {};
  }
};
inline Preferences preferences;
inline Preferences *global_preferences=&preferences;
}
'''
CPP = r'''
#include <cassert>
#include <map>
#include <string>
#include "mtu_dynamic.h"
using namespace esphome::bluetooth_connection;
struct Cell {
  std::string s;
  Cell& operator=(bool x) { s=x?"true":"false"; return *this; }
  Cell& operator=(unsigned x) { s=std::to_string(x); return *this; }
  Cell& operator=(const char *x) { s=x; return *this; }
  Cell& operator=(const std::string &x) { s=x; return *this; }
};
using Json = std::map<std::string, Cell>;
const std::string lift="CD:A5:11:22:DD:5B", other="11:22:33:44:55:66",
  adapter="F0:9E:9E:7A:66:3A", wrong="F0:9E:9E:7A:66:38";
Json invoke(DynamicMtuPolicy &p, const std::string &op, const std::string &mac, const std::string &target="") {
  Json r; p.respond(r,op,mac,target); return r;
}
int main() {
  assert(parse_mtu_mac("cd:a5:11:22:dd:5b")==0xCDA51122DD5BULL);
  assert(!parse_mtu_mac("CD:A5:11:22:DD:5B "));
  assert(!parse_mtu_mac("CD-A5-11-22-DD-5B"));
  assert(!parse_mtu_mac("00:00:00:00:00:00"));
  assert(!parse_mtu_mac("CG:A5:11:22:DD:5B"));
  MtuTable table{};
  for (uint64_t i=1;i<=16;i++) assert(mtu_set(table,i,true));
  assert(mtu_count(table)==16 && !mtu_set(table,17,true) && mtu_valid(table));
  assert(mtu_set(table,1,true) && mtu_set(table,1,false) && mtu_set(table,17,true));
  assert(!mtu_contains(table,1) && mtu_contains(table,17));
  DynamicMtuPolicy p; p.setup();
  auto a=invoke(p,"query",lift);
  assert(a["adapter"].s==adapter && a["dynamic"].s=="false");
  assert(invoke(p,"enable",lift,wrong)["error"].s=="adapter_mismatch");
  assert(esphome::saves==0);
  assert(invoke(p,"enable",lift,adapter)["persisted"].s=="true");
  assert(p.contains(parse_mtu_mac(lift)) && !p.contains(parse_mtu_mac(other)));
  assert(esphome::saves==1);
  assert(invoke(p,"enable",lift,adapter)["ok"].s=="true" && esphome::saves==1);
  assert(invoke(p,"enable",other,adapter)["ok"].s=="true");
  DynamicMtuPolicy restarted; restarted.setup();
  assert(restarted.contains(parse_mtu_mac(lift)) && restarted.contains(parse_mtu_mac(other)));
  assert(invoke(restarted,"disable",lift,adapter)["dynamic"].s=="false");
  assert(restarted.contains(parse_mtu_mac(other)));
  esphome::fail_sync=true;
  assert(invoke(restarted,"enable",lift,adapter)["persisted"].s=="false");
  esphome::fail_sync=false;
  assert(invoke(restarted,"enable",lift,adapter)["persisted"].s=="true");
  esphome::fail_save=true;
  assert(invoke(restarted,"disable",other,adapter)["ok"].s=="false");
  assert(restarted.contains(parse_mtu_mac(other)));
  esphome::fail_save=false;
  assert(invoke(restarted,"disable",other,adapter)["ok"].s=="true");
  DynamicMtuPolicy later; later.setup();
  assert(later.contains(parse_mtu_mac(lift)) && !later.contains(parse_mtu_mac(other)));
  assert(invoke(later,"query",lift)["static"].s=="false");
  assert(invoke(later,"query","AA:BB:CC:DD:EE:FF")["static"].s=="true");
}
'''


class DynamicFirmwareTests(unittest.TestCase):
    def test_persistent_policy(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            core = base / "esphome/core"
            core.mkdir(parents=True)
            (core / "defines.h").write_text("#pragma once\n")
            (core / "preferences.h").write_text(STUB_PREFS)
            (core / "log.h").write_text("#pragma once\n#define ESP_LOGI(...) ((void)0)\n")
            (base / "esp_bt_device.h").write_text(
                "#pragma once\n#include <cstdint>\n"
                "inline const uint8_t* esp_bt_dev_get_address() {"
                "static const uint8_t a[]={0xF0,0x9E,0x9E,0x7A,0x66,0x3A};return a;}\n"
            )
            source = base / "test.cpp"
            source.write_text(CPP)
            executable = base / "test"
            subprocess.run(
                ["g++","-std=c++17","-Wall","-Wextra","-Werror","-pthread",
                 "-DLINAK_BLE_DYNAMIC_MTU","-DLINAK_BLE_SKIP_MTU_ADDRESSES={0xAABBCCDDEEFFULL}",
                 "-I",str(base),"-I",str(COMPONENT),str(source),"-o",str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)
