"""Diagnostic sharing must not disclose identifiers or unlock installation."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from keyboard_diagnostics import collect, issue_url
import s75_recovery_report as recovery_report


class DiagnosticsTest(unittest.TestCase):
    def test_report_uses_only_allowed_descriptor_fields(self):
        report = collect([dict(vendor_id=0x0c45, product_id=0x800a,
            product_string='AULA-S75Pro', serial_number='private-serial',
            path=b'/private/device', manufacturer_string='private-name',
            interface_number=1, usage_page=0xff00, release_number=272,
            unexpected='private-extra')])
        encoded = json.dumps(report)
        self.assertNotIn('private-', encoded)
        self.assertNotIn('unexpected', encoded)
        self.assertTrue(report['s75_detected'])
        self.assertFalse(report['installer_enabled'])
        self.assertIn('pending', report['qualification'])
        self.assertEqual(report['usb_interfaces'][0]['usage_page'], 0xff00)

    def test_unknown_strings_and_unrelated_devices_never_leave_report(self):
        report = collect([dict(vendor_id=0x0c45, product_id=0x800a,
            product_string='Owner Name <script>bad</script>', usage='not-a-number'),
            dict(vendor_id=123, product_id=456, product_string='private-mouse')])
        self.assertFalse(report['s75_detected'])
        self.assertEqual(len(report['usb_interfaces']), 1)
        encoded = json.dumps(report)
        self.assertNotIn('Owner', encoded)
        self.assertNotIn('private-mouse', encoded)
        self.assertNotIn('not-a-number', encoded)

    def test_report_is_bounded_and_empty_detection_is_truthful(self):
        self.assertFalse(collect([])['s75_detected'])
        device = dict(vendor_id=0x0c45, product_id=0x800a, product_string='AULA-S75Pro')
        self.assertEqual(len(collect([device]*100)['usb_interfaces']), 32)

    def test_issue_is_a_fixed_destination_draft_with_reviewable_report(self):
        report = collect([])
        url = urlsplit(issue_url(report))
        self.assertEqual((url.scheme, url.netloc, url.path),
            ('https', 'github.com', '/elibosley/aula-f75-max/issues/new'))
        body = parse_qs(url.query)['body'][0]
        self.assertIn(json.dumps(report, indent=2), body)
        self.assertIn('does not qualify', body)

    def test_desktop_bridge_cannot_open_an_uncollected_or_injected_report(self):
        from desktop import DesktopState
        state = DesktopState()
        with self.assertRaisesRegex(ValueError, 'Collect and review'):
            state.open_s75_diagnostic_issue()
        with patch('desktop.hid_backend') as backend:
            backend.return_value.enumerate.return_value = []
            report = state.collect_s75_diagnostics()
        with patch('webbrowser.open', return_value=True) as browser:
            state.open_s75_diagnostic_issue()
        self.assertEqual(browser.call_args.args, (issue_url(report),))
        state.installer.update(busy=True)
        with self.assertRaisesRegex(ValueError, 'current keyboard operation'):
            state.collect_s75_diagnostics()


class S75RecoveryReportTest(unittest.TestCase):
    stock = [{'product_string': 'AULA-S75Pro', 'release_number': 0x0110,
              'interface_number': 3, 'usage_page': 0xFF13, 'usage': 1,
              'serial_number': 'private-serial', 'path': b'private-stock-path'}]
    rom = [{'path': b'private-rom-path', 'product_string': 'private-product-name'}]

    def test_stock_recovery_request_uses_only_the_s75_vendor_collection(self):
        hid = Mock()
        hid.enumerate.side_effect = [self.stock, []]
        device = hid.device.return_value
        device.send_feature_report.side_effect = OSError('private-path disconnected')
        result = recovery_report.request_stock_recovery(hid)
        self.assertEqual(result, {'status': 'write_unconfirmed'})
        device.open_path.assert_called_once_with(b'private-stock-path')
        device.send_feature_report.assert_called_once_with(
            b'\0' + bytes.fromhex('aa42895aff7162cc') + bytes(56))
        device.close.assert_called_once()

    def test_stock_request_does_not_open_a_device_if_rom_already_present(self):
        hid = Mock()
        hid.enumerate.side_effect = [self.stock, self.rom]
        self.assertEqual(recovery_report.request_stock_recovery(hid), {'status': 'stock_target_changed'})
        hid.device.assert_not_called()

    def test_three_snapshots_preserve_partial_and_stock_return_evidence(self):
        hid = Mock()
        hid.enumerate.side_effect = [self.stock, [], [], self.rom, self.stock, []]
        operation = Mock(side_effect=[{'status': 'sent'}, {'status': 'invalid_rom_ack'}])
        prompt = Mock()
        report = recovery_report.collect(hid, prompt, operation, recovery_report.snapshot)
        self.assertEqual(prompt.call_count, 2)
        self.assertEqual(operation.call_args_list, [call('--enter-recovery'), call('--query-recovery')])
        self.assertTrue(report['matching_stock_usb_returned'])
        self.assertEqual(report['recovery_rom']['status'], 'invalid_rom_ack')
        self.assertFalse(report['firmware_writes_requested'])
        self.assertNotIn('private-', json.dumps(report))
        hid.device.assert_not_called()

    def test_missing_or_ambiguous_recovery_never_sends_queries(self):
        for recovery_devices in ([], self.rom * 2):
            hid = Mock()
            hid.enumerate.side_effect = [self.stock, [], [], recovery_devices, self.stock, []]
            operation = Mock(return_value={'status': 'sent'})
            report = recovery_report.collect(hid, Mock(), operation, recovery_report.snapshot)
            self.assertEqual(report['recovery_rom']['status'], 'recovery_absent_or_ambiguous')
            self.assertIsNone(report['matching_stock_usb_returned'])
            operation.assert_called_once_with('--enter-recovery')

        hid = Mock()
        hid.enumerate.side_effect = [self.stock * 2, []]
        prompt = Mock()
        report = recovery_report.collect(hid, prompt, Mock())
        self.assertEqual(report['status'], 'stock_baseline_missing_or_ambiguous')
        prompt.assert_not_called()

    def test_rom_queries_send_only_identity_and_checksum_and_close(self):
        hid = Mock()
        hid.enumerate.side_effect = [self.rom, []]
        device = hid.device.return_value
        device.send_feature_report.return_value = 65
        identity = struct.pack('<IIBBBBHH', 0x55AA01, 0xFAFAFAFA, 32, 5, 0, 1, 5, 0xFFFF)
        checksum = struct.pack('<IIH', 0x55AA06, 0xFAFAFAFA, 0xD100)
        device.get_feature_report.side_effect = [b'\0' + identity.ljust(64, b'\0'),
                                                 checksum.ljust(64, b'\0')]
        report = recovery_report.query_recovery(hid)
        self.assertEqual(report['identity'], dict(family=32, chip=5, revision=1,
                                                  code_option='0005', security='ffff'))
        self.assertEqual(report['checksum'], 'd100')
        self.assertTrue(report['matches_expected_factory_checksum'])
        self.assertEqual(device.send_feature_report.call_args_list, [
            call(b'\0' + struct.pack('<I', opcode).ljust(64, b'\0'))
            for opcode in (0x55AA01, 0x55AA06)
        ])
        device.close.assert_called_once()

    def test_echoed_command_stops_before_checksum(self):
        hid = Mock()
        hid.enumerate.side_effect = [self.rom, []]
        device = hid.device.return_value
        device.send_feature_report.return_value = 65
        device.get_feature_report.return_value = struct.pack('<I', 0x55AA01).ljust(64, b'\0')
        self.assertEqual(recovery_report.query_recovery(hid)['status'], 'invalid_rom_ack')
        device.send_feature_report.assert_called_once()
        device.close.assert_called_once()

    def test_probe_timeout_is_reportable(self):
        with patch.object(recovery_report.subprocess, 'run',
                          side_effect=subprocess.TimeoutExpired('probe', 15)):
            self.assertEqual(recovery_report.hid_operation('--query-recovery'), {'status': 'hid_timeout'})
