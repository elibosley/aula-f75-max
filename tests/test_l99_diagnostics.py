"""L99 inventory identifies descriptor evidence without exposing private data."""

from enum import Enum
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import l99_diagnostics


def shared_device(**descriptors):
    return {'vendor_id': 0x0c45, 'product_id': 0x800a, **descriptors}


class L99DiagnosticsTest(unittest.TestCase):
    def test_exact_match_preserves_only_allowlisted_descriptors(self):
        class Bus(Enum):
            USB = 1

        device = shared_device(product_string='AULA L99', bus_type=Bus.USB,
                               interface_number=0, release_number=0x0103,
                               usage_page=0xff13, usage=1, serial_number='private-serial',
                               path=b'/private/path', manufacturer_string='private-name')
        report = l99_diagnostics.collect([device])
        self.assertEqual(report['observations']['detection'], 'l99_product_name_observed')
        self.assertEqual(report['observations']['usb_interfaces'], [{
            'vendor_id': 0x0c45, 'product_id': 0x800a, 'usb_bus_reported': True,
            'l99_product_name_match': True, 'interface_number': 0,
            'release_number': 0x0103, 'usage_page': 0xff13, 'usage': 1,
        }])
        self.assertNotIn('private', json.dumps(report))
        self.assertEqual(report['catalog']['display_pixels'], {'width': 320, 'height': 480})
        self.assertEqual(report['hardware_qualification'], 'unverified')
        self.assertFalse(report['installer_enabled'])

    def test_shared_ids_and_unrelated_targets_do_not_identify_l99(self):
        devices = [
            shared_device(product_string='private-keyboard', interface_number=-1,
                          release_number=65536, usage='private-usage', usage_page=True),
            shared_device(product_string='AULA L99 '),
            shared_device(product_string='AULA-S75Pro'),
            shared_device(product_string='AULA L99', bus_type=2),
            {'vendor_id': 0x05ac, 'product_id': 0x024f, 'product_string': 'AULA L99'},
        ]
        report = l99_diagnostics.collect(devices)
        self.assertEqual(report['observations']['detection'], 'shared_id_without_l99_product_name')
        rows = report['observations']['usb_interfaces']
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(not row['l99_product_name_match'] for row in rows))
        self.assertEqual(rows[0]['interface_number'], -1)
        self.assertFalse(rows[0]['usb_bus_reported'])
        self.assertNotIn('release_number', rows[0])
        self.assertNotIn('usage', rows[0])
        self.assertNotIn('usage_page', rows[0])
        self.assertNotIn('private-', json.dumps(report))

    def test_bounded_inventory_reports_incomplete_detection(self):
        devices = [shared_device()] * l99_diagnostics.MAX_INTERFACES
        devices.append(shared_device(product_string='AULA L99'))
        report = l99_diagnostics.collect(devices)['observations']
        self.assertTrue(report['interfaces_truncated'])
        self.assertEqual(report['detection'], 'inventory_incomplete')
        self.assertEqual(len(report['usb_interfaces']), l99_diagnostics.MAX_INTERFACES)

    def test_default_source_calls_only_the_filtered_enumerator(self):
        with patch('l99_diagnostics.hid_backend') as backend:
            backend.return_value.enumerate.return_value = []
            report = l99_diagnostics.collect()
        backend.return_value.enumerate.assert_called_once_with(0x0c45, 0x800a)
        self.assertEqual(len(backend.return_value.mock_calls), 1)
        self.assertEqual(report['observations']['detection'], 'no_matching_interfaces')


if __name__ == '__main__':
    unittest.main()
