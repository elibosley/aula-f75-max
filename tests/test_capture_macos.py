import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import capture_macos as capture


class MacCaptureTest(unittest.TestCase):
    def test_records_exact_unnumbered_report_and_native_failure(self):
        hid = Mock()
        stock = dict(product_string='AULA-S75Pro', interface_number=3,
                     usage_page=0xFF13, usage=1, path=b'DevSrvsID:123')
        hid.enumerate.side_effect = [[stock], []]
        mac = Mock()
        mac.hid_open.return_value = 0
        mac.set_report.return_value = -536870186
        started = []
        with patch.object(capture, 'MacUsb', return_value=mac):
            result = capture.enter_recovery(hid, lambda request: started.append(request.copy()))

        request = result['host_request']
        self.assertEqual(result['status'], 'write_unconfirmed')
        self.assertEqual(request['io_return'], '0xe00002d6')
        self.assertEqual(started[0]['payload_hex'], 'aa42895aff7162cc' + '00' * 56)
        mac.set_report.assert_called_once_with(mac.hid_create.return_value, 2, 0,
                                               bytes.fromhex(request['payload_hex']), 64)
        mac.hid_close.assert_called_once()
        mac.release.assert_called_once()

    def test_ambiguous_stock_never_opens_iokit(self):
        hid = Mock()
        stock = dict(product_string='AULA-S75Pro', interface_number=3,
                     usage_page=0xFF13, usage=1, path=b'DevSrvsID:123')
        hid.enumerate.return_value = [stock, stock]
        with patch.object(capture, 'MacUsb') as mac:
            self.assertEqual(capture.enter_recovery(hid, Mock()), {'status': 'stock_target_changed'})
            mac.assert_not_called()

    def test_timeout_preserves_started_request(self):
        expected = {'api': 'IOHIDDeviceSetReport'}
        started = json.dumps({'host_request': expected}).encode()
        error = subprocess.TimeoutExpired('helper', 15, output=started + b'\n')
        with patch.object(capture.subprocess, 'run', side_effect=error):
            self.assertEqual(capture.operation('--enter-recovery'),
                             {'status': 'hid_timeout', 'host_request': expected})


if __name__ == '__main__':
    unittest.main()
