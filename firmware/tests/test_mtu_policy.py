"""Host checks for the narrow ESPHome override. Not a full firmware build."""
import ast
import asyncio
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


COMPONENT = Path(__file__).resolve().parents[1] / 'components/bluetooth_connection'


class MtuPolicyTests(unittest.TestCase):
    def test_exact_address_list_and_normal_default_compile(self):
        cpp = '''
#include "mtu_exceptions.h"
using namespace esphome::bluetooth_connection;
#ifdef LINAK_BLE_SKIP_MTU_ADDRESSES
constexpr uint8_t lift[6] = {0xCD, 0xA5, 0x11, 0x22, 0xDD, 0x5B};
constexpr uint8_t other[6] = {0x11, 0x22, 0x33, 0x44, 0x55, 0x66};
constexpr uint8_t similar[6] = {0xCD, 0xA5, 0x11, 0x22, 0xDD, 0x5C};
constexpr uint8_t reversed[6] = {0x5B, 0xDD, 0x22, 0x11, 0xA5, 0xCD};
static_assert(skip_mtu_exchange_for_peer(lift));
static_assert(skip_mtu_exchange_for_peer(other));
static_assert(!skip_mtu_exchange_for_peer(similar));
static_assert(!skip_mtu_exchange_for_peer(reversed));
#endif
int main() { return 0; }
'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.cpp'
            path.write_text(cpp)
            for opts in ([], ['-DLINAK_BLE_SKIP_MTU_ADDRESSES={0xCDA51122DD5BULL,0x112233445566ULL}']):
                subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                                '-I', str(COMPONENT), *opts, str(path),
                                '-o', str(Path(directory) / 'test')], check=True)

    def test_codegen_multiple_addresses_and_empty_list(self):
        # Execute only the added policy functions with small codegen stand-ins.
        # The actual ESPHome schema/import integration is checked by the device builder.
        tree = ast.parse((COMPONENT / '__init__.py').read_text())
        selected = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name in ('_validate_mtu_exceptions', 'to_code')]
        cg = SimpleNamespace(add_define=Mock(), RawExpression=lambda s: s)
        context = {'ConfigType': dict, 'CONF_SKIP_MTU_EXCHANGE': 'skip_mtu_exchange',
                   'CONF_DYNAMIC_MTU': 'dynamic_mtu_exceptions',
                   '__version__': '2026.12.2', 'CORE': SimpleNamespace(is_esp32=True),
                   'cv': SimpleNamespace(Invalid=ValueError), 'cg': cg}
        exec(compile(ast.Module(body=selected, type_ignores=[]), '<policy>', 'exec'), context)
        args = {'skip_mtu_exchange': [SimpleNamespace(as_hex='0xCDA51122DD5BULL'),
                                      SimpleNamespace(as_hex='0x112233445566ULL')]}
        self.assertIs(context['_validate_mtu_exceptions'](args), args)
        asyncio.run(context['to_code'](args))
        cg.add_define.assert_called_once_with('LINAK_BLE_SKIP_MTU_ADDRESSES',
                                             '{0xCDA51122DD5BULL, 0x112233445566ULL}')
        cg.add_define.reset_mock()
        asyncio.run(context['to_code']({'skip_mtu_exchange': []}))
        cg.add_define.assert_not_called()
        asyncio.run(context['to_code']({'skip_mtu_exchange': [], 'dynamic_mtu_exceptions': True}))
        cg.add_define.assert_called_once_with('LINAK_BLE_DYNAMIC_MTU')
        context['CORE'].is_esp32 = False
        with self.assertRaises(ValueError):
            context['_validate_mtu_exceptions'](args)
        context['CORE'].is_esp32 = True
        context['__version__'] = '2027.1.0'
        with self.assertRaises(ValueError):
            context['_validate_mtu_exceptions'](args)

    def test_skip_reuses_existing_open_event_fallback(self):
        cpp = (COMPONENT / 'bluetooth_connection_bluedroid.cpp').read_text()
        connect = cpp.split('case ESP_GATTC_CONNECT_EVT:', 1)[1].split('case ESP_GATTC_OPEN_EVT:', 1)[0]
        policy = connect.split('#if defined(LINAK_BLE_SKIP_MTU_ADDRESSES)', 1)[1].split('// MTU request here', 1)[0]
        self.assertIn('skip_mtu_exchange_for_peer(param->connect.remote_bda)', policy)
        self.assertIn('dynamic_mtu_policy.contains(mtu_mac_key(param->connect.remote_bda))', policy)
        self.assertIn('if (skip_mtu)', policy)
        self.assertIn('this->mtu_failed_ = true;', policy)
        self.assertIn('break;', policy)
        self.assertNotIn('esp_ble_gattc_send_mtu_req(', policy)
        self.assertIn('esp_ble_gattc_send_mtu_req(', connect)
        self.assertIn('if (this->mtu_failed_ && !this->seen_mtu_)', cpp)
        self.assertIn('this->listener_->on_connection_state(true, ble_device_base::DEFAULT_ATT_MTU, 0)', cpp)


if __name__ == '__main__':
    unittest.main()
