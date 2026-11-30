#!/usr/bin/env python3
"""Record an owner-operated S75 Pro USB recovery check without flashing."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import struct
import subprocess
import sys
import time


VENDOR_ID = 0x0C45
STOCK_PID = 0x800A
RECOVERY_PID = 0x7140
STOCK_NAME = 'AULA-S75Pro'
EXPECTED_FACTORY_CHECKSUM = 'd100'
DESCRIPTOR_FIELDS = ('release_number', 'interface_number', 'usage_page', 'usage')
STOCK_ENTRY = b'\0' + bytes.fromhex('aa42895aff7162cc') + bytes(56)


def descriptors(devices):
    rows = [tuple(value if type(value) is int and 0 <= value <= 65535 else -1
                  for value in (device.get(field) for field in DESCRIPTOR_FIELDS))
            for device in devices[:32]]
    return [dict(zip(DESCRIPTOR_FIELDS, row)) for row in sorted(rows)]


def stock_command_interfaces(stock):
    # Windows exposes separate collections for the application. Adam's report
    # has one vendor command collection on interface 3 per S75 Pro.
    return [device for device in stock if
            (device.get('product_string'), device.get('interface_number'),
             device.get('usage_page'), device.get('usage')) == (STOCK_NAME, 3, 0xFF13, 1)]


def snapshot(hid):
    stock = hid.enumerate(VENDOR_ID, STOCK_PID)
    s75 = [device for device in stock if device.get('product_string') == STOCK_NAME]
    recovery = hid.enumerate(VENDOR_ID, RECOVERY_PID)
    return {
        'observed_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'stock_usb_id': '0c45:800a',
        'stock_interface_count': len(stock),
        's75_interfaces': descriptors(s75),
        'single_s75_detected': len(stock_command_interfaces(s75)) == 1 and len(stock) == len(s75) <= 32,
        'recovery_usb_id': '0c45:7140',
        'recovery_interface_count': len(recovery),
        'recovery_interfaces': descriptors(recovery),
    }


def read_rom_reply(device, opcode):
    if opcode not in (1, 6):
        raise ValueError('unsupported_query')
    command = 0x55AA00 | opcode
    request = b'\0' + struct.pack('<I', command).ljust(64, b'\0')
    if device.send_feature_report(request) not in (64, 65):
        raise ValueError('short_feature_report_write')
    time.sleep(0.05)
    data = bytes(device.get_feature_report(0, 65))
    if len(data) == 65 and data[0] == 0:
        data = data[1:]
    if len(data) != 64 or struct.unpack_from('<II', data) != (command, 0xFAFAFAFA):
        raise ValueError('invalid_rom_ack')
    return data


def query_recovery(hid):
    recovery = hid.enumerate(VENDOR_ID, RECOVERY_PID)
    if len(recovery) != 1 or hid.enumerate(VENDOR_ID, STOCK_PID):
        return {'status': 'recovery_target_changed'}

    result = {'status': 'hid_error', 'stage': 'open'}
    device = hid.device()
    try:
        device.open_path(recovery[0]['path'])
        result['stage'] = 'identify'
        identity = read_rom_reply(device, 1)
        code_option, security = struct.unpack_from('<HH', identity, 12)
        result['identity'] = {
            'family': identity[8], 'chip': identity[9], 'revision': identity[11],
            'code_option': f'{code_option:04x}', 'security': f'{security:04x}',
        }
        if (identity[8], identity[9]) != (32, 5):
            result['status'] = 'unexpected_rom_family'
            return result
        result['stage'] = 'checksum'
        data = read_rom_reply(device, 6)
        checksum = f'{struct.unpack_from("<H", data, 8)[0]:04x}'
        result.update(status='read', checksum=checksum,
                      matches_expected_factory_checksum=checksum == EXPECTED_FACTORY_CHECKSUM)
    except ValueError as error:
        # Keep only known protocol failure codes, never backend text or raw reports.
        if error.args in (('short_feature_report_write',), ('invalid_rom_ack',)):
            result['status'] = error.args[0]
    except OSError:
        pass
    finally:
        device.close()
    return result


def request_stock_recovery(hid):
    stock = hid.enumerate(VENDOR_ID, STOCK_PID)
    commands = stock_command_interfaces(stock)
    if (len(commands) != 1 or not 1 <= len(stock) <= 32
            or any(device.get('product_string') != STOCK_NAME for device in stock)
            or hid.enumerate(VENDOR_ID, RECOVERY_PID)):
        return {'status': 'stock_target_changed'}

    device = hid.device()
    try:
        device.open_path(commands[0]['path'])
        try:
            count = device.send_feature_report(STOCK_ENTRY)
            return {'status': 'sent' if count in (64, 65) else 'write_unconfirmed'}
        except (OSError, ValueError):
            # A successful handoff can disconnect before Windows reports completion.
            return {'status': 'write_unconfirmed'}
    except (OSError, ValueError):
        return {'status': 'stock_interface_unavailable'}
    finally:
        device.close()


def hid_operation(operation):
    # The Windows feature-report API is synchronous. Bound the whole HID call
    # in a child so an unresponsive device cannot stop collection of stock return.
    try:
        child = subprocess.run([sys.executable, str(Path(__file__).resolve()), operation],
                               capture_output=True, text=True, timeout=15, check=True)
        return json.loads(child.stdout)
    except subprocess.TimeoutExpired:
        return {'status': 'hid_timeout'}
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {'status': 'hid_probe_failed'}


def wait_for_recovery(hid):
    deadline = time.monotonic() + 8
    while True:
        current = snapshot(hid)
        if (current['recovery_interface_count'] == 1 and not current['stock_interface_count']
                or time.monotonic() >= deadline):
            return current
        time.sleep(0.2)


def collect(hid, prompt, operation, observe_recovery=wait_for_recovery):
    os_name = platform.system()
    report = {
        'schema': 1,
        'kind': 's75-pro-recovery-diagnostics',
        'operating_system': os_name if os_name in ('Windows', 'Darwin', 'Linux') else 'Other',
        'expected_factory_checksum': EXPECTED_FACTORY_CHECKSUM,
        'stock_before': snapshot(hid),
        'entry_request': {'status': 'not_sent'},
        'recovery_usb': None,
        'recovery_rom': {'status': 'not_sampled'},
        'stock_after': None,
        'matching_stock_usb_returned': None,
        'firmware_writes_requested': False,
    }
    before = report['stock_before']
    if not before['single_s75_detected'] or before['recovery_interface_count']:
        report['status'] = 'stock_baseline_missing_or_ambiguous'
        return report
    try:
        prompt('Press Enter to request recovery. The keyboard will briefly stop typing. ')
        report['entry_request'] = operation('--enter-recovery')
        recovery = report['recovery_usb'] = observe_recovery(hid)
        only_recovery_present = recovery['recovery_interface_count'] == 1 and not recovery['stock_interface_count']
        if only_recovery_present:
            report['recovery_rom'] = operation('--query-recovery')
        else:
            report['recovery_rom'] = {'status': 'recovery_absent_or_ambiguous'}
        prompt('Unplug the USB cable and reconnect in wired mode with the wheel released. '
               'Press Enter after the S75 Pro settles. ')
        after = report['stock_after'] = snapshot(hid)
        if only_recovery_present:
            report['matching_stock_usb_returned'] = (
                after['single_s75_detected'] and not after['recovery_interface_count']
                and after['s75_interfaces'] == before['s75_interfaces']
            )
        report['status'] = 'sequence_observed'
    except (EOFError, KeyboardInterrupt):
        report['status'] = 'sequence_interrupted'
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('s75-recovery-report.json'))
    internal = parser.add_mutually_exclusive_group()
    internal.add_argument('--enter-recovery', action='store_true', help=argparse.SUPPRESS)
    internal.add_argument('--query-recovery', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        import hid
    except ImportError:
        parser.exit(1, 'Install the HID dependency with python -m pip install hidapi==0.15.0.\n')
    if args.query_recovery:
        print(json.dumps(query_recovery(hid)))
        return
    if args.enter_recovery:
        print(json.dumps(request_stock_recovery(hid)))
        return
    if args.output.exists():
        parser.error('The output file already exists. Choose a new --output path.')

    print('Connect only your S75 Pro by USB in wired mode and close Studio and the vendor utility.')
    print('Keep the keyboard case closed. Connect it before starting the check.')
    report = collect(hid, input, hid_operation)
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
        output.write('\n')
    print(f'Saved {args.output}. Review the JSON and paste it into your existing diagnostics issue.')


if __name__ == '__main__':
    main()
