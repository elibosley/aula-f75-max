"""Exercise the action catalog and execution over Studio's loopback server."""
from contextlib import closing, ExitStack
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import desktop


class HostActionsTest(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        stack.enter_context(patch.object(desktop, 'hid_backend', return_value=None))
        stack.enter_context(patch.object(desktop, 'bluetooth_status_probe', return_value=None))
        self.device_inventory = stack.enter_context(patch.object(
            desktop.l99_diagnostics, 'collect',
            return_value={'observations': {
                'detection': 'l99_product_name_observed',
                'usb_interfaces': [{'l99_product_name_match': True, 'usb_bus_reported': True}],
            }},
        ))
        self.launch = stack.enter_context(patch.object(desktop.subprocess, 'run'))
        self.origin = stack.enter_context(desktop.editor_server())
        self.url = self.origin + '/api/studio/actions'
        with urlopen(self.origin + '/api/hardware', timeout=2) as response:
            self.csrf = json.load(response)['csrf']

    def request(self, body, status=200, **headers):
        data = json.dumps(body).encode('utf-8')
        request_headers = {
            'Origin': self.origin, 'Content-Type': 'application/json',
            'X-F75-CSRF': self.csrf, **headers,
        }
        port = int(self.origin.rsplit(':', 1)[1])
        with closing(HTTPConnection('127.0.0.1', port, timeout=2)) as connection:
            connection.request('POST', '/api/studio/actions', body=data, headers=request_headers)
            with connection.getresponse() as response:
                self.assertEqual(response.status, status)
                return json.load(response)

    def test_catalog_and_correlated_result_use_fixed_app_ids(self):
        actions = {
            'open-calendar': 'com.apple.iCal', 'open-calculator': 'com.apple.calculator',
            'open-notes': 'com.apple.Notes',
        }
        with patch.object(sys, 'platform', 'darwin'):
            with urlopen(self.url, timeout=2) as response:
                catalog = json.load(response)
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertTrue(catalog['available'])
            self.assertEqual({item['id'] for item in catalog['actions']}, actions.keys())
            self.assertEqual(catalog['device'], {
                'model': 'AULA L99', 'detection': 'l99_product_name_observed',
                'usb_detected': True, 'hardware_qualification': 'unverified',
            })
            self.launch.assert_not_called()
            for action_id, bundle_id in actions.items():
                body = {'action_id': action_id, 'request_id': f'test-{action_id}'}
                result = self.request(body)
                self.assertEqual({key: result[key] for key in body}, body)
                self.assertEqual(result['state'], 'succeeded')
                self.launch.assert_called_once_with(
                    ['/usr/bin/open', '-b', bundle_id], stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, check=True, timeout=5,
                )
                self.launch.reset_mock()

    def test_device_enumeration_failure_keeps_host_catalog_available(self):
        self.device_inventory.side_effect = OSError('private device access details')
        with patch.object(sys, 'platform', 'darwin'):
            with urlopen(self.url, timeout=2) as response:
                catalog = json.load(response)
        self.assertTrue(catalog['available'])
        self.assertNotIn('private device access details', str(catalog))
        self.assertEqual(catalog['device']['detection'], 'enumeration_unavailable')
        self.assertFalse(catalog['device']['usb_detected'])
        self.launch.assert_not_called()

    def test_exact_name_with_unknown_bus_does_not_enable_usb_detection(self):
        self.device_inventory.return_value['observations']['usb_interfaces'][0]['usb_bus_reported'] = False
        with urlopen(self.url, timeout=2) as response:
            self.assertFalse(json.load(response)['device']['usb_detected'])

    def test_host_origin_session_and_input_checks_precede_launch(self):
        body = {'action_id': 'open-notes', 'request_id': 'test-01'}
        with patch.object(sys, 'platform', 'darwin'):
            self.request(body, 403, **{'X-F75-CSRF': ''})
            self.request(body, 403, **{'X-F75-CSRF': 'stale-token'})
            self.request(body, 403, Origin='https://foreign.invalid')
            self.request(body, 403, Origin='')
            self.request(body, 403, Host='foreign.invalid')
            self.request(body, 415, **{'Content-Type': 'text/plain'})
            self.request(dict(body, app='other'), 400)
            self.request(dict(body, action_id='open-other'), 400)
            self.request(dict(body, request_id='*'), 400)
            self.request(dict(body, action_id={}), 400)
            self.request([], 400)
        self.launch.assert_not_called()

    def test_unsupported_host_is_unavailable(self):
        body = {'action_id': 'open-notes', 'request_id': 'test-02'}
        with patch.object(sys, 'platform', 'linux'):
            with urlopen(self.url, timeout=2) as response:
                catalog = json.load(response)
            self.assertFalse(catalog['available'])
            self.assertIn('macOS', catalog['reason'])
            result = self.request(body, 409)
        self.assertEqual({key: result[key] for key in body}, body)
        self.assertEqual(result['state'], 'unavailable')
        self.launch.assert_not_called()

    def test_launch_failure_and_timeout_have_distinct_recovery_messages(self):
        body = {'action_id': 'open-notes', 'request_id': 'test-03'}
        with patch.object(sys, 'platform', 'darwin'):
            self.launch.side_effect = subprocess.CalledProcessError(1, 'open', stderr=b'private host output')
            result = self.request(body, 502)
            self.assertEqual({key: result[key] for key in body}, body)
            self.assertEqual(result['state'], 'failed')
            self.assertIn('installed', result['message'])
            self.assertNotIn('private host output', str(result))
            self.launch.side_effect = subprocess.TimeoutExpired('open', 5)
            result = self.request(dict(body, request_id='test-04'), 502)
            self.assertEqual(result['request_id'], 'test-04')
            self.assertEqual(result['state'], 'failed')
            self.assertIn('Check whether Notes opened', result['message'])


if __name__ == '__main__':
    unittest.main()
