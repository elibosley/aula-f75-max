#!/usr/bin/env python3
"""Record an S75 Pro no-flash HID request and macOS USB attachment events."""
import argparse
import ctypes as c
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import threading
import time

import s75_recovery_report as reporter

PTR = c.c_void_p
U32 = c.c_uint32
I32 = c.c_int32
INT64 = c.c_int64
INDEX = c.c_long
CALLBACK = c.CFUNCTYPE(None, PTR, U32)
MAX_EVENTS = 200


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


class MacUsb:
    def __init__(self):
        iokit = c.CDLL('/System/Library/Frameworks/IOKit.framework/IOKit')
        cf = c.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        self.release = bind(cf, 'CFRelease', None, PTR)
        self.key = bind(cf, 'CFStringCreateWithCString', PTR, PTR, c.c_char_p, U32)
        self.number = bind(cf, 'CFNumberGetValue', c.c_bool, PTR, I32, PTR)
        self.add_source = bind(cf, 'CFRunLoopAddSource', None, PTR, PTR, PTR)
        self.run_loop = bind(cf, 'CFRunLoopGetCurrent', PTR)
        self.pump = bind(cf, 'CFRunLoopRunInMode', I32, PTR, c.c_double, c.c_bool)
        self.run_loop_mode = PTR.in_dll(cf, 'kCFRunLoopDefaultMode')
        self.match = bind(iokit, 'IOServiceMatching', PTR, c.c_char_p)
        self.match_id = bind(iokit, 'IORegistryEntryIDMatching', PTR, c.c_uint64)
        self.match_service = bind(iokit, 'IOServiceGetMatchingService', U32, U32, PTR)
        self.registry_id = bind(iokit, 'IORegistryEntryGetRegistryEntryID', I32, U32, PTR)
        self.property = bind(iokit, 'IORegistryEntryCreateCFProperty', PTR, U32, PTR, PTR, U32)
        self.port = bind(iokit, 'IONotificationPortCreate', PTR, U32)
        self.destroy_port = bind(iokit, 'IONotificationPortDestroy', None, PTR)
        self.source = bind(iokit, 'IONotificationPortGetRunLoopSource', PTR, PTR)
        self.notify = bind(iokit, 'IOServiceAddMatchingNotification', I32,
                           PTR, c.c_char_p, PTR, CALLBACK, PTR, PTR)
        self.next_object = bind(iokit, 'IOIteratorNext', U32, U32)
        self.release_object = bind(iokit, 'IOObjectRelease', I32, U32)
        self.hid_create = bind(iokit, 'IOHIDDeviceCreate', PTR, PTR, U32)
        self.hid_open = bind(iokit, 'IOHIDDeviceOpen', I32, PTR, U32)
        self.hid_close = bind(iokit, 'IOHIDDeviceClose', I32, PTR, U32)
        self.set_report = bind(iokit, 'IOHIDDeviceSetReport', I32, PTR, U32, INDEX, PTR, INDEX)

    def read_number(self, service, key):
        key_string = self.key(None, key, 0x08000100)  # UTF-8
        try:
            value = self.property(service, key_string, None, 0)
        finally:
            self.release(key_string)
        if not value:
            return None
        number = INT64()
        try:
            return number.value if self.number(value, 4, c.byref(number)) else None
        finally:
            self.release(value)


class UsbEvents:
    def __init__(self):
        self.mac = MacUsb()
        self.started_at = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        self.start_time = time.monotonic()
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.status = 'starting'
        self.errors = 0
        self.dropped = 0
        self.events = []
        self.devices = {}

    def drain(self, iterator, event):
        while service := self.mac.next_object(iterator):
            try:
                entry = c.c_uint64()
                if self.mac.registry_id(service, c.byref(entry)) != 0:
                    continue
                if event == 'removed':
                    pid = self.devices.pop(entry.value, None)
                elif self.mac.read_number(service, b'idVendor') == reporter.VENDOR_ID:
                    pid = self.mac.read_number(service, b'idProduct')
                    if pid is not None:
                        self.devices[entry.value] = pid
                else:
                    continue
                if pid is None:
                    continue
                if len(self.events) == MAX_EVENTS:
                    self.dropped += 1
                    continue
                self.events.append(dict(elapsed_ms=round((time.monotonic()-self.start_time)*1000),
                                        event=event, usb_id=f'{reporter.VENDOR_ID:04x}:{pid:04x}'))
            except Exception:
                self.errors += 1
            finally:
                self.mac.release_object(service)

    def run(self):
        port = self.mac.port(0)
        iterators = []
        callbacks = []
        try:
            source = self.mac.source(port) if port else None
            if not source:
                self.status = 'notification_port_unavailable'
                return
            self.mac.add_source(self.mac.run_loop(), source, self.mac.run_loop_mode)
            for notification, event in ((b'IOServiceFirstMatch', 'attached'),
                                        (b'IOServiceTerminate', 'removed')):
                callback = CALLBACK(lambda _, iterator, event=event: self.drain(iterator, event))
                callbacks.append(callback)
                iterator = U32()
                result = self.mac.notify(port, notification, self.mac.match(b'IOUSBHostDevice'),
                                         callback, None, c.byref(iterator))
                if result:
                    self.status = f'registration_failed_0x{result & 0xffffffff:08x}'
                    return
                iterators.append(iterator)
                # Apple arms a notification only after its iterator is drained.
                self.drain(iterator, 'present' if event == 'attached' else event)
            self.status = 'active'
            self.ready.set()
            while not self.stop.is_set():
                self.mac.pump(self.mac.run_loop_mode, 0.05, False)
        except Exception:
            self.status = 'notification_error'
        finally:
            self.ready.set()
            for iterator in iterators:
                self.mac.release_object(iterator)
            if port:
                self.mac.destroy_port(port)

    def __enter__(self):
        self.thread = threading.Thread(target=self.run)
        self.thread.start()
        if not self.ready.wait(5):
            self.__exit__(None, None, None)
            raise RuntimeError('macOS USB notification setup timed out')
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def report(self):
        return dict(status='complete' if self.status == 'active' else self.status,
                    scope='IOUSBHostDevice registry notifications', started_at=self.started_at,
                    callback_errors=self.errors,
                    events_dropped=self.dropped, events=self.events)


def enter_recovery(hid, record_start):
    # Revalidate the exact stock collection immediately before opening it.
    stock = hid.enumerate(reporter.VENDOR_ID, reporter.STOCK_PID)
    commands = reporter.stock_command_interfaces(stock)
    if (len(commands) != 1 or not 1 <= len(stock) <= 32
            or any(device.get('product_string') != reporter.STOCK_NAME for device in stock)
            or hid.enumerate(reporter.VENDOR_ID, reporter.RECOVERY_PID)):
        return {'status': 'stock_target_changed'}
    path = commands[0].get('path', b'')
    entry_id = re.fullmatch(rb'DevSrvsID:([0-9]{1,20})', path) if isinstance(path, bytes) else None
    if not entry_id or int(entry_id[1]) >= 1 << 64:
        return {'status': 'stock_interface_unavailable'}
    mac = MacUsb()
    service = mac.match_service(0, mac.match_id(int(entry_id[1])))
    if not service:
        return {'status': 'stock_interface_unavailable'}
    try:
        device = mac.hid_create(None, service)
    finally:
        mac.release_object(service)
    if not device:
        return {'status': 'stock_interface_unavailable'}

    try:
        opened = mac.hid_open(device, 0)
        if opened:
            return dict(status='stock_interface_unavailable', open_io_return=f'0x{opened & 0xffffffff:08x}')
        try:
            # The first HIDAPI byte is the report ID, passed as a separate
            # argument by IOKit. The payload contains only the stock command.
            payload = reporter.STOCK_ENTRY[1:]
            started = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
            clock = time.monotonic()
            request = dict(api='IOHIDDeviceSetReport', interface_number=3, report_type='feature',
                           report_id=0, payload_hex=payload.hex(), started_at=started)
            record_start(request)
            result = mac.set_report(device, 2, 0, payload, len(payload))  # Feature report
            request.update(duration_ms=round((time.monotonic() - clock) * 1000),
                           io_return=f'0x{result & 0xffffffff:08x}')
            return dict(status='sent' if result == 0 else 'write_unconfirmed', host_request=request)
        finally:
            mac.hid_close(device, 0)
    finally:
        mac.release(device)


def operation(name):
    if name != '--enter-recovery':
        return reporter.hid_operation(name)
    try:
        child = subprocess.run([sys.executable, str(Path(__file__).resolve()), name],
                               capture_output=True, timeout=15, check=True)
        return json.loads(child.stdout.splitlines()[-1])
    except subprocess.TimeoutExpired as error:
        result = {'status': 'hid_timeout'}
        if error.stdout:
            try:
                result['host_request'] = json.loads(error.stdout.splitlines()[0])['host_request']
            except (KeyError, ValueError):
                pass
        return result
    except (IndexError, subprocess.CalledProcessError, ValueError):
        return {'status': 'hid_probe_failed'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('s75-recovery-report-mac.json'))
    parser.add_argument('--enter-recovery', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if platform.system() != 'Darwin':
        parser.error('This capture helper requires macOS.')
    try:
        import hid
    except ImportError:
        parser.error('Install the HID dependency with python -m pip install hidapi==0.15.0.')
    if args.enter_recovery:
        result = enter_recovery(hid, lambda request: print(json.dumps({'host_request': request}), flush=True))
        print(json.dumps(result), flush=True)
        return
    # Reserve the report path before sending any request.
    with args.output.open('x', encoding='utf-8') as output:
        with UsbEvents() as events:
            print(f'Mac USB notifications: {events.status}.')
            print('Connect only the S75 Pro in wired mode. Close Studio and use a second keyboard for prompts.')
            report = reporter.collect(hid, input, operation)
        report['mac_usb_events'] = events.report()
        json.dump(report, output, indent=2)
        output.write('\n')
    print(f'Saved {args.output}. Review it before posting to GitHub issue #12.')


if __name__ == '__main__':
    main()
