"""A desktop installation must reject the wrong model or image before erasing."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from usb.core import USBError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from firmware_installer import FirmwareInstaller, load_bundle
from flash_keyboard import HidRom, Rom, UsbTargetNotFound
from keyboard_models import identify
from test_flash_protocol import IMAGE, SimulatedRom

S75 = dict(vendor_id=0x0c45, product_id=0x800a, product_string='AULA-S75Pro', path=b's75')
LOCATION = (3, (1, 4))
STOCK_BOOT_REPORT = bytes.fromhex('aa42895aff7162cc') + bytes(56)


class InstallerRom(SimulatedRom):
    def __init__(self):
        super().__init__()
        self.returned = self.closed = False

    def command(self, opcode, fields=None):
        if opcode == 7:
            self.returned = True
            return None
        return super().command(opcode, fields)

    def close(self):
        self.closed = True


class FirmwareInstallerTest(unittest.TestCase):
    def connect(self, stock, bootloader):
        def open_rom(vid, pid, *, location=None):
            if pid == 0x800a:
                self.assertEqual((vid, location), (0x0c45, None))
                return stock
            self.assertEqual((vid, pid, location), (0x0c45, 0x7140, LOCATION))
            stock.close.assert_called_once()
            stock.write.assert_called_once_with(STOCK_BOOT_REPORT)
            return bootloader()
        return patch('firmware_installer.Rom', side_effect=open_rom)

    def test_shared_vendor_product_id_is_not_a_model_match(self):
        with self.assertRaises(ValueError):
            identify([dict(S75, product_string='Other AULA keyboard')])
        self.assertEqual(identify([S75])['id'], 's75pro')
        with self.assertRaises(ValueError):
            identify([S75, dict(S75, product_string='AULA F75 Max')])

    def test_unqualified_and_corrupt_packages_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            (path/'release.json').write_text(json.dumps(dict(target='s75pro', qualification='pending')))
            with self.assertRaisesRegex(ValueError, 'no qualified'):
                load_bundle('s75pro', path)
            (path/'release.json').write_text(json.dumps(dict(target='s75pro', qualification='passed', sha256={})))
            (path/'firmware.bin').write_bytes(b'wrong image')
            with self.assertRaisesRegex(ValueError, 'verification failed'):
                load_bundle('s75pro', path)

    def test_release_absence_never_enters_bootloader(self):
        with tempfile.TemporaryDirectory() as temporary:
            installer = FirmwareInstaller(bundle_root=Path(temporary)/'releases', data_root=Path(temporary)/'records')
            with patch('firmware_installer.hid_backend', return_value=SimpleNamespace(enumerate=lambda *args: [S75])), patch('firmware_installer.Rom') as rom:
                installer.install()
            rom.assert_not_called()
            self.assertFalse(installer.snapshot()['recovery_required'])
            self.assertEqual(installer.snapshot()['stage'], 'failed_before_erase')

    def test_changed_stock_checksum_stops_before_erase_and_returns(self):
        with tempfile.TemporaryDirectory() as temporary:
            installer = FirmwareInstaller(data_root=temporary)
            stock = Mock(location=LOCATION)
            rom = InstallerRom()
            with patch('firmware_installer.hid_backend', return_value=SimpleNamespace(enumerate=lambda *args: [S75])), \
                    patch('firmware_installer.load_bundle', return_value=(IMAGE, [0x1234], False)), \
                    self.connect(stock, lambda: rom):
                installer.install()
            self.assertTrue(rom.returned and rom.closed)
            self.assertFalse(any(opcode == 4 for opcode, fields in rom.calls))
            self.assertEqual(installer.snapshot()['stage'], 'failed_before_erase')

    def test_programming_runs_existing_verified_protocol_and_retains_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            installer = FirmwareInstaller(data_root=temporary)
            stock = Mock(location=LOCATION)
            stock.write.side_effect = USBError('stock USB disconnected during handoff')
            rom = InstallerRom()
            bootloader = Mock(side_effect=[UsbTargetNotFound('still reconnecting'),
                                           USBError('bootloader temporarily unavailable'), rom])
            with patch('firmware_installer.hid_backend', return_value=SimpleNamespace(enumerate=lambda *args: [S75])), \
                    patch('firmware_installer.load_bundle', return_value=(IMAGE, [0x0e8e], False)), \
                    self.connect(stock, bootloader), patch('firmware_installer.time.sleep'), \
                    contextlib.redirect_stdout(io.StringIO()):
                installer.install()
            self.assertEqual(installer.snapshot()['stage'], 'complete')
            self.assertEqual(bootloader.call_args_list, [call(), call(), call()])
            self.assertTrue(rom.returned and rom.closed)
            receipt = json.loads(next(Path(temporary).glob('*.json')).read_text())
            self.assertTrue(receipt['program_verified'])
            self.assertTrue(receipt['bootloader_opened'])
            self.assertFalse(receipt['bootloader_entry_report_completed'])
            self.assertEqual(receipt['target'], 's75pro')

    def test_missing_bootloader_stops_before_erase(self):
        with tempfile.TemporaryDirectory() as temporary:
            installer = FirmwareInstaller(data_root=temporary)
            stock = Mock(location=LOCATION)
            bootloader = Mock(side_effect=UsbTargetNotFound('not on this port'))
            with patch('firmware_installer.hid_backend', return_value=SimpleNamespace(enumerate=lambda *args: [S75])), \
                    patch('firmware_installer.load_bundle', return_value=(IMAGE, [0x0e8e], False)), \
                    self.connect(stock, bootloader), patch('firmware_installer.BOOTLOADER_WAIT_SECONDS', 0):
                installer.install()
            bootloader.assert_called_once()
            self.assertEqual(installer.snapshot()['stage'], 'failed_before_erase')
            self.assertIn('same USB port', installer.snapshot()['message'])
            receipt = json.loads(next(Path(temporary).glob('*.json')).read_text())
            self.assertFalse(receipt['bootloader_opened'])
            self.assertFalse(receipt['erase_requested'])

    def test_missing_usb_topology_stops_before_bootloader_request(self):
        with tempfile.TemporaryDirectory() as temporary:
            installer = FirmwareInstaller(data_root=temporary)
            stock = Mock(location=None)
            with patch('firmware_installer.hid_backend', return_value=SimpleNamespace(enumerate=lambda *args: [S75])), \
                    patch('firmware_installer.load_bundle', return_value=(IMAGE, [0x0e8e], False)), \
                    patch('firmware_installer.Rom', return_value=stock) as opened:
                installer.install()
            opened.assert_called_once_with(0x0c45, 0x800a)
            stock.close.assert_called_once()
            stock.write.assert_not_called()
            self.assertEqual(installer.snapshot()['stage'], 'failed_before_erase')

    def test_bootloader_port_uses_bus_and_full_path_instead_of_address(self):
        matching = SimpleNamespace(bus=3, port_numbers=(1, 4), address=19, _ctx=Mock())
        other_hub = SimpleNamespace(bus=3, port_numbers=(2, 4), address=18, _ctx=Mock())
        other_bus = SimpleNamespace(bus=4, port_numbers=(1, 4), address=20, _ctx=Mock())
        with patch('flash_keyboard.usb.core.find', return_value=[other_hub, other_bus, matching]), \
                patch('flash_keyboard.usb.backend.libusb1.get_backend'):
            bootloader = Rom(0x0c45, 0x7140, location=LOCATION)
        self.assertIs(bootloader.device, matching)
        matching._ctx.managed_open.assert_called_once()
        other_hub._ctx.managed_open.assert_not_called()
        other_bus._ctx.managed_open.assert_not_called()
        with patch('flash_keyboard.usb.core.find', return_value=[other_hub, other_bus]), \
                patch('flash_keyboard.usb.backend.libusb1.get_backend'):
            with self.assertRaises(UsbTargetNotFound):
                Rom(0x0c45, 0x7140, location=LOCATION)

    def test_duplicate_clicks_start_one_worker(self):
        installer = FirmwareInstaller()
        with patch('firmware_installer.threading.Thread') as thread:
            installer.start()
            installer.start()
        thread.assert_called_once()

    def test_in_place_rom_requires_original_collection_and_valid_identity_before_erase(self):
        command = dict(S75, interface_number=3, usage_page=0xff13, usage=1)
        for changed, invalid_ack in ((False, False), (False, True), (True, False)):
            with self.subTest(changed=changed, invalid_ack=invalid_ack), tempfile.TemporaryDirectory() as temporary:
                installer = FirmwareInstaller(data_root=temporary)
                stock = Mock(location=LOCATION)
                rom = InstallerRom()
                if invalid_ack:
                    rom.identify = Mock(side_effect=RuntimeError('Invalid ROM ACK'))
                after = dict(command, path=b'changed' if changed else command['path'], product_string='')
                hid = Mock()
                hid.enumerate.side_effect = [[command], [after]]
                bootloader = Mock(side_effect=UsbTargetNotFound('no 7140'))
                with patch('firmware_installer.sys.platform', 'darwin'), \
                        patch('firmware_installer.hid_backend', return_value=hid), \
                        patch('firmware_installer.load_bundle', return_value=(IMAGE, [0x0e8e], True)), \
                        self.connect(stock, bootloader), \
                        patch('firmware_installer.BOOTLOADER_WAIT_SECONDS', 0), \
                        patch('firmware_installer.HidRom', return_value=rom) as open_hid, \
                        contextlib.redirect_stdout(io.StringIO()):
                    installer.install()
                receipt = json.loads(next(Path(temporary).glob('*.json')).read_text())
                if changed:
                    open_hid.assert_not_called()
                else:
                    open_hid.assert_called_once_with(hid, command['path'])
                    self.assertTrue(rom.closed)
                    self.assertEqual(receipt['bootloader_usb_id'], '0c45:800a')
                flashed = not (changed or invalid_ack)
                self.assertEqual(receipt['erase_requested'], flashed)
                self.assertEqual(receipt['program_verified'], flashed)
                self.assertEqual(rom.returned, flashed)

    def test_hid_rom_normalizes_unnumbered_reports_and_rejects_an_echo(self):
        hid = Mock()
        device = hid.device.return_value
        device.send_feature_report.return_value = 65
        response = bytes.fromhex('01aa5500fafafafa20050000ffff5a5a').ljust(64, b'\0')
        device.get_feature_report.side_effect = [b'\0' + response, response, b'\0' + bytes(64)]
        with contextlib.closing(HidRom(hid, b'path')) as rom:
            for _ in range(2):
                self.assertEqual(rom.identify()['chip'], 5)
            with self.assertRaisesRegex(RuntimeError, 'Invalid ROM ACK'):
                rom.identify()
        device.open_path.assert_called_once_with(b'path')
        device.close.assert_called_once()
        device.send_feature_report.assert_called_with(b'\0' + response[:4].ljust(64, b'\0'))
