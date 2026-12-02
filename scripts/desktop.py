#!/usr/bin/env python3
"""F75 Studio desktop editor for macOS, Windows, and Linux."""
import argparse
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
from threading import Thread
from urllib.request import urlopen

import webview
from webview.menu import Menu, MenuAction, MenuSeparator

import hardware_api
import l99_diagnostics
from keyboard_customize import hid_backend


HOST_ACTION_PATH = '/api/studio/actions'
HOST_ACTIONS = {
    'open-calendar': ('Calendar', 'com.apple.iCal'),
    'open-calculator': ('Calculator', 'com.apple.calculator'),
    'open-notes': ('Notes', 'com.apple.Notes'),
}
HOST_ACTION_UNAVAILABLE = 'Opening apps from the action deck requires Studio on macOS.'


class DesktopState:
    """Keep the native close confirmation in step with unsaved editor work."""
    _window = None
    _pending_settings = False

    def __init__(self):
        from firmware_installer import FirmwareInstaller
        self.installer = FirmwareInstaller()
        self.previews = {}
        self._diagnostic_report = None

    def collect_s75_diagnostics(self):
        from keyboard_diagnostics import collect
        from keyboard_transport_lock import TransportLock
        if self._pending_settings or self.installer.snapshot()['busy']:
            raise ValueError('Wait for the current keyboard operation to finish before collecting diagnostics.')
        # Enumeration never opens the keyboard or enters its bootloader.
        self._diagnostic_report = None
        with TransportLock():
            report = collect(hid_backend().enumerate(0x0c45, 0x800a))
        self._diagnostic_report = report
        return report

    def open_s75_diagnostic_issue(self):
        import webbrowser
        from keyboard_diagnostics import issue_url
        if self._diagnostic_report is None:
            raise ValueError('Collect and review the diagnostic report first.')
        if not webbrowser.open(issue_url(self._diagnostic_report)):
            raise RuntimeError('The browser could not open GitHub. Copy the report into a new repository issue.')
        return {'opened': True}

    def firmware_availability(self):
        return self.installer.availability()

    def firmware_install_status(self):
        state = self.installer.snapshot()
        if self._window is not None:
            self._window.confirm_close = self._pending_settings or state['busy']
        return state

    def start_firmware_install(self):
        if self._pending_settings:
            raise ValueError('Wait for your settings to finish saving before installing firmware.')
        state = self.installer.start()
        if self._window is not None:
            self._window.confirm_close = True
        return state

    def preview_keyboard(self, identifier, command=None, args=None):
        from keyboard_models import model
        if sys.platform != 'darwin':
            raise RuntimeError('The desktop C display simulator is currently available in the macOS build.')
        from serve_native import Session
        model(identifier)
        if identifier not in self.previews:
            self.previews[identifier] = Session('model-preview-' + identifier)
            self.previews[identifier].command('setModel', [identifier])
            self.previews[identifier].command('wheelFeel', [1])
        session = self.previews[identifier]
        with session.lock:
            if command is not None:
                if command not in ('openPage', 'turn', 'press', 'back', 'petTaps', 'visualSettings'):
                    raise ValueError('Unknown simulator control')
                session.command(command, args or [])
            return session.snapshot({'home': True})

    def set_pending(self, pending):
        if type(pending) is not bool:
            raise ValueError('Expected a boolean pending state')
        self._pending_settings = pending
        if self._window is not None:
            self._window.confirm_close = pending or self.installer.snapshot()['busy']


def keyboard_menu(window, origin=None):
    def command(name):
        return lambda: window.evaluate_js(f'window.F75Studio?.{name}()')

    def pane(section):
        return lambda: window.evaluate_js(f'window.F75Studio?.navigate("{section}")')

    def open_page(page):
        return lambda: window.load_url((origin or window.get_current_url().rsplit('/', 1)[0]) + page)

    return [Menu('Keyboard', [
        MenuAction('Reload Settings', command('reload')),
        MenuAction('Sync Clock', command('clock')),
        MenuAction('Actions', open_page('/actions.html')),
        MenuAction('Install Custom Firmware', open_page('/firmware.html')),
        MenuSeparator(),
        *[MenuAction(title, pane(section)) for title, section in (
            ('Keys', 'keys'), ('Lighting', 'lighting'), ('Devices', 'devices'),
            ('Screen', 'screen'), ('Battery', 'battery'), ('Macros', 'macros'), ('Notifications', 'status'))],
    ])]


def bluetooth_status_probe():
    if sys.platform != 'darwin':
        return None
    directory = (Path(sys.executable).resolve().parent.parent / 'Helpers'
                 if getattr(sys, 'frozen', False) else hardware_api.ROOT / '.runtime')
    executable = directory / 'F75 Wireless Probe.app/Contents/MacOS/F75WirelessProbe'
    return executable if executable.is_file() else None


class EditorRequest(SimpleHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "frame-ancestors 'none'; connect-src 'self'")
        super().end_headers()

    def do_GET(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
            self.send_error(403)
        elif self.path == HOST_ACTION_PATH:
            self.send_host_action_catalog()
        elif not hardware_api.handle(self):
            super().do_GET()

    def do_POST(self):
        if self.path == HOST_ACTION_PATH:
            self.run_host_action()
        elif not hardware_api.handle(self):
            self.send_error(404)

    def action_response(self, body, status=200):
        data = json.dumps(body).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_host_action_catalog(self):
        available = sys.platform == 'darwin'
        usb_detected = False
        try:
            inventory = l99_diagnostics.collect()
        except (ImportError, OSError, RuntimeError):
            detection = 'enumeration_unavailable'
        else:
            observations = inventory['observations']
            detection = observations['detection']
            usb_detected = any(row['l99_product_name_match'] and row['usb_bus_reported']
                               for row in observations['usb_interfaces'])
        self.action_response({
            'available': available,
            'reason': None if available else HOST_ACTION_UNAVAILABLE,
            'actions': [{'id': action_id, 'label': f'Open {name}'}
                        for action_id, (name, _) in HOST_ACTIONS.items()],
            'device': {'model': l99_diagnostics.PRODUCT_NAME, 'detection': detection,
                       'usb_detected': usb_detected, 'hardware_qualification': 'unverified'},
        })

    def run_host_action(self):
        host = f'127.0.0.1:{self.server.server_port}'
        csrf = self.headers.get('X-F75-CSRF', '').encode('utf-8')
        if (self.headers.get('Host') != host or self.headers.get('Origin') != f'http://{host}'
                or not secrets.compare_digest(csrf, hardware_api.TOKEN.encode('ascii'))):
            self.action_response({'error': 'Reload Studio before running a host action.'}, 403)
            return
        if self.headers.get_content_type() != 'application/json':
            self.action_response({'error': 'Send the action request as JSON.'}, 415)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 512:
                raise ValueError
            payload = self.rfile.read(length)
            if len(payload) != length:
                raise ValueError
            body = json.loads(payload)
        except (ValueError, TimeoutError):
            self.action_response({'error': 'Invalid action request.'}, 400)
            return
        if not isinstance(body, dict) or body.keys() != {'action_id', 'request_id'}:
            self.action_response({'error': 'Send an action ID and a request ID.'}, 400)
            return
        action_id, request_id = body['action_id'], body['request_id']
        if not isinstance(request_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', request_id):
            self.action_response({'error': 'Invalid action request ID.'}, 400)
            return
        action = HOST_ACTIONS.get(action_id) if isinstance(action_id, str) else None
        if action is None:
            self.action_response({'error': 'Choose an action from the Studio action catalog.'}, 400)
            return

        receipt = {'action_id': action_id, 'request_id': request_id}
        if sys.platform != 'darwin':
            self.action_response(dict(receipt, state='unavailable', message=HOST_ACTION_UNAVAILABLE), 409)
            return
        name, bundle_id = action
        try:
            subprocess.run(['/usr/bin/open', '-b', bundle_id],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=5)
        except subprocess.TimeoutExpired:
            self.action_response(dict(receipt, state='failed',
                                      message=f'Check whether {name} opened before trying again.'), 502)
        except (OSError, subprocess.CalledProcessError):
            self.action_response(dict(receipt, state='failed',
                                      message=f'Could not open {name}. Check whether the app is installed.'), 502)
        else:
            self.action_response(dict(receipt, state='succeeded', message=f'Asked macOS to open {name}.'))

    def list_directory(self, path):
        self.send_error(404)
        return None


@contextmanager
def editor_server():
    # macOS HIDAPI schedules its manager on the importing thread's run loop.
    # Initialize it here so it outlives the individual HTTP request threads.
    hid_backend()
    handler = partial(EditorRequest, directory=hardware_api.ROOT / 'ui')
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        server.desktop = True
        server.bluetooth_status_probe = bluetooth_status_probe()
        server.daemon_threads = False
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Check bundled assets and API without a keyboard')
    mode.add_argument('--check-keyboard', action='store_true', help='Read the connected keyboard through the desktop API')
    options = parser.parse_args()
    with editor_server() as origin:
        if options.check or options.check_keyboard:
            check(origin, options.check_keyboard)
            return
        webview.settings['ALLOW_DOWNLOADS'] = True
        state = DesktopState()
        window = webview.create_window('F75 Studio', f'{origin}/hardware.html', width=1120, height=800,
                                       min_size=(780, 580), js_api=state)
        state._window = window
        webview.start(gui='edgechromium' if sys.platform == 'win32' else None,
                      private_mode=True, menu=keyboard_menu(window,origin), localization={
                          'global.quitConfirmation': 'A keyboard operation or settings save is still in progress. Quit anyway?'
                      })


def check(origin, use_keyboard):
    from urllib.request import Request

    from keyboard_diagnostics import app_version
    version = app_version()
    if getattr(sys, 'frozen', False) and sys.platform == 'darwin':
        import plistlib
        info = Path(sys.executable).resolve().parent.parent / 'Info.plist'
        metadata = plistlib.loads(info.read_bytes())
        if any(metadata.get(key) != version for key in ('CFBundleShortVersionString', 'CFBundleVersion')):
            raise RuntimeError('Native bundle version disagrees with the application version.')
    hid = hid_backend()
    if sys.platform == 'linux' and hid.__name__ != 'hidraw':
        raise RuntimeError('The Linux desktop package requires the hidraw backend.')
    for asset in ('hardware.html', 'hardware.js', 'hardware.css', 'autosave.js', 'transfer-progress.js', 'studio.js', 'companions.html', 'firmware.html', 'firmware.js', 'firmware.css', 'actions.html', 'actions.js', 'actions.css', 'simulator/index.html', 'simulator/preview.css', 'simulator/preview.js', 'simulator/tokens.css', 'simulator/panel-tokens.css'):
        with urlopen(f'{origin}/{asset}', timeout=5) as response:
            if not response.read():
                raise RuntimeError(f'Missing desktop asset: {asset}')
    with urlopen(f'{origin}/api/hardware', timeout=5) as response:
        metadata = json.load(response)
    if not metadata['desktop'] or not metadata['layout']:
        raise RuntimeError('Desktop editor API unavailable')
    with urlopen(f'{origin}{HOST_ACTION_PATH}', timeout=5) as response:
        catalog = json.load(response)
    if {item['id'] for item in catalog['actions']} != set(HOST_ACTIONS):
        raise RuntimeError('Studio action catalog unavailable')
    simulator = 'macOS build required'
    if sys.platform == 'darwin':
        import base64
        import struct
        preview = DesktopState().preview_keyboard('s75pro', 'openPage', ['Menu'])
        image = base64.b64decode(preview['frame'])
        if struct.unpack_from('>II', image, 16) != (135, 240):
            raise RuntimeError('S75 Pro simulator dimensions did not verify')
        simulator = 'passed'
    if use_keyboard:
        request = Request(f'{origin}/api/hardware', data=b'{"action":"read","transport":"auto"}', headers={
            'Origin': origin, 'Content-Type': 'application/json', 'X-F75-CSRF': metadata['csrf']})
        with urlopen(request, timeout=180) as response:
            result = json.load(response)
        if not result['read'] or result['document']['schema'] != 1:
            raise RuntimeError('Keyboard settings read failed')
    if sys.stdout is not None:
        print(json.dumps({'desktop': 'passed', 'keyboard_read': use_keyboard,
                          'hid_backend': hid.__name__, 'bluetooth_status': metadata['bluetooth_status'], 's75_simulator': simulator, 'version': version}))


if __name__ == '__main__':
    main()
