#!/usr/bin/env python3
"""Inventory the stock AULA L99 through HID enumeration alone."""

import argparse
import json
import platform

from keyboard_customize import hid_backend


VENDOR_ID = 0x0C45
PRODUCT_ID = 0x800A
PRODUCT_NAME = 'AULA L99'
MAX_INTERFACES = 32
DESCRIPTOR_FIELDS = ('release_number', 'interface_number', 'usage_page', 'usage')


def collect(devices=None):
    """Return USB evidence suitable for the owner to review and share."""
    if devices is None:
        devices = hid_backend().enumerate(VENDOR_ID, PRODUCT_ID)

    interfaces = []
    truncated = False
    for device in devices:
        if (device.get('vendor_id'), device.get('product_id')) != (VENDOR_ID, PRODUCT_ID):
            continue
        bus = device.get('bus_type')
        bus = getattr(bus, 'value', bus)
        # HIDAPI uses 0 for unknown and 1 for USB. Some backends omit the field.
        if bus not in (None, 0, 1):
            continue
        if len(interfaces) == MAX_INTERFACES:
            truncated = True
            break
        row = {
            'vendor_id': VENDOR_ID,
            'product_id': PRODUCT_ID,
            'usb_bus_reported': type(bus) is int and bus == 1,
            'l99_product_name_match': device.get('product_string') == PRODUCT_NAME,
        }
        for field in DESCRIPTOR_FIELDS:
            value = device.get(field)
            if type(value) is int and -1 <= value <= 65535:
                row[field] = value
        interfaces.append(row)

    if any(row['l99_product_name_match'] for row in interfaces):
        detection = 'l99_product_name_observed'
    elif truncated:
        detection = 'inventory_incomplete'
    elif interfaces:
        detection = 'shared_id_without_l99_product_name'
    else:
        detection = 'no_matching_interfaces'

    os_name = platform.system()
    return {
        'schema': 1,
        'kind': 'l99-usb-diagnostics',
        'operating_system': os_name if os_name in ('Darwin', 'Windows', 'Linux') else 'Other',
        'catalog': {
            'source': 'Newkra AULA L99 Driver v1.0.1.1',
            'model': PRODUCT_NAME,
            'display_pixels': {'width': 320, 'height': 480},
            'windows_driver_interface_number': 0,
        },
        'observations': {
            'detection': detection,
            'usb_interfaces': interfaces,
            'interfaces_truncated': truncated,
        },
        'scope': 'HID enumeration only',
        'hardware_qualification': 'unverified',
        'installer_enabled': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        report = collect()
    except (ImportError, OSError, RuntimeError):
        parser.exit(1, 'Could not enumerate HID devices. Check HIDAPI and device access.\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
