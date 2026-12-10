"""Desktop USB installation of a bundled, model-qualified firmware release."""
from contextlib import closing
import hashlib
import json
import sys
import os
from pathlib import Path
import threading
import time
import uuid

from usb.core import USBError

from flash_keyboard import HidRom, Rom, UsbTargetNotFound, program, verify_system_checks
from keyboard_models import identify, model
from keyboard_customize import hid_backend
from keyboard_transport_lock import TransportLock
from recovery_image import verify_recovery

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
BOOTLOADER_WAIT_SECONDS = 8
PREVIEW_QUALIFICATION = 'experimental'


def stock_command_path(devices):
    paths = [device['path'] for device in devices
             if device.get('path') and (device.get('interface_number'),
                 device.get('usage_page'), device.get('usage')) == (3, 0xff13, 1)]
    return paths[0] if len(paths) == 1 else None


def wait_for_bootloader(location):
    deadline = time.monotonic() + BOOTLOADER_WAIT_SECONDS
    while True:
        try:
            return Rom(0x0c45, 0x7140, location=location)
        except (UsbTargetNotFound, USBError) as error:
            if time.monotonic() >= deadline:
                raise UsbTargetNotFound('Could not open the bootloader on the same USB port. '
                                        'No firmware was erased.') from error
            time.sleep(.1)


def load_bundle(model_id, directory, *, allow_preview=False):
    target = model(model_id)
    directory = Path(directory)
    manifest = json.loads((directory / 'release.json').read_text())
    qualification = manifest.get('qualification')
    preview = (allow_preview and model_id == 's75pro' and sys.platform == 'darwin'
               and qualification == PREVIEW_QUALIFICATION)
    if manifest.get('target') != model_id or (qualification != 'passed' and not preview):
        raise ValueError('This model has no qualified custom firmware release yet.')
    files = {}
    for name in ('firmware.bin', 'firmware.elf', 'build.json', 'adapter-tests.json', 'system-tests.json'):
        data = (directory / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != manifest['sha256'].get(name):
            raise ValueError('Firmware package verification failed. Reinstall the complete Studio application.')
        files[name] = data
    image = files['firmware.bin']
    if len(image) != 262144 or image[-4:] != bytes.fromhex('5555aaaa'):
        raise ValueError('Firmware image size or validity flag is incorrect.')
    build = json.loads(files['build.json'])
    if build.get('target') != model_id or build.get('display') != {key: target['display'][key] for key in ('width', 'height')}:
        raise ValueError('Firmware was built for a different keyboard or screen.')
    verify_recovery(image, build, json.loads(files['adapter-tests.json']))
    verify_system_checks(image, files['firmware.elf'], build, json.loads(files['system-tests.json']),
                         require_factory_loader=False)
    # The release owner must name the supported original firmware checksums.
    checksums = manifest.get('stock_checksums', [])
    if not checksums or any(type(value) is not int or not 0 <= value <= 65535 for value in checksums):
        raise ValueError('Firmware release has no supported stock firmware versions.')
    if preview and checksums != [int(target['research_firmware']['checksum'], 16)]:
        raise ValueError('The preview requires the original S75 Pro V1.10 checksum.')
    return image, checksums, preview


class FirmwareInstaller:
    def __init__(self, bundle_root=None, data_root=None):
        self.bundle_root = Path(bundle_root or ROOT / 'firmware/releases')
        self.data_root = Path(data_root or Path.home() / '.f75-studio/installations')
        self.lock = threading.Lock()
        self.state = dict(stage='idle', message='Connect your S75 Pro by USB.', busy=False)

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def update(self, **values):
        with self.lock:
            self.state.update(values)

    def availability(self):
        try:
            target = identify(hid_backend().enumerate(0x0c45, 0x800a))
            if target['id'] != 's75pro':
                raise ValueError('Connect an AULA S75 Pro by USB to install its firmware.')
            _, _, preview = load_bundle(target['id'], self.bundle_root / target['id'], allow_preview=True)
            if preview:
                return dict(available=True, preview=True, model=target['name'],
                            message='Experimental S75 Pro firmware. An interrupted first flash may leave the keyboard unusable.')
            return dict(available=True, model=target['name'], message='Ready to install custom firmware. The keyboard will restart with default custom settings.')
        except FileNotFoundError:
            return dict(available=False, model='AULA S75 Pro', message='S75 Pro firmware builds and runs in emulation. Installation awaits physical recovery and hardware validation.')
        except (OSError, ValueError, KeyError) as error:
            return dict(available=False, message=str(error))

    def start(self):
        with self.lock:
            if self.state['busy']:
                return dict(self.state)
            self.state = dict(stage='checking', message='Checking the connected keyboard and firmware.', busy=True)
        worker = threading.Thread(target=self.install, daemon=False)
        worker.start()
        return self.snapshot()

    def install(self):
        return_failed = False
        receipt = dict(attempt=uuid.uuid4().hex, erase_requested=False, program_verified=False,
                       bootloader_entry_requested=False, bootloader_opened=False)
        path = None
        def save():
            self.update(stage=receipt.get('stage', 'checking'), bytes_written=receipt.get('bytes_written', 0))
            temporary = path.with_suffix('.tmp')
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os,'O_NOFOLLOW',0), 0o600)
            with os.fdopen(descriptor,'w') as output:
                json.dump(receipt, output, indent=2)
                output.flush()
                os.fsync(output.fileno())
            temporary.replace(path)
        try:
            self.data_root.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = self.data_root / (receipt['attempt'] + '.json')
            with TransportLock(timeout=1):
                hid = hid_backend()
                devices = hid.enumerate(0x0c45, 0x800a)
                target = identify(devices)
                if target['id'] != 's75pro':
                    raise ValueError('The USB keyboard is not an S75 Pro.')
                image, stock_checksums, preview = load_bundle('s75pro', self.bundle_root / 's75pro',
                                                              allow_preview=True)
                s75_names = target['usb']['product_names']
                command_path = None
                if sys.platform == 'darwin':
                    command_path = stock_command_path(
                        device for device in devices if device.get('product_string') in s75_names)
                # No raw flashing path is exposed for other models or arbitrary files.
                receipt.update(target=target['id'], image_sha256=hashlib.sha256(image).hexdigest(),
                               experimental=preview, stage='entering_bootloader')
                save()
                with closing(Rom(0x0c45, 0x800a)) as stock:
                    location = stock.location
                    if location is None:
                        raise RuntimeError('Could not identify the keyboard’s USB port. No firmware was erased.')
                    receipt['bootloader_entry_requested'] = True
                    save()
                    try:
                        stock.write(bytes.fromhex('aa42895aff7162cc') + bytes(56))
                    except (USBError, RuntimeError):
                        # A successful handoff can disconnect before the write returns.
                        receipt['bootloader_entry_report_completed'] = False
                    else:
                        receipt['bootloader_entry_report_completed'] = True
                receipt['stage'] = 'waiting_for_bootloader'
                save()
                try:
                    rom = wait_for_bootloader(location)
                    receipt['bootloader_usb_id'] = '0c45:7140'
                except UsbTargetNotFound:
                    if command_path is None or stock_command_path(hid.enumerate(0x0c45, 0x800a)) != command_path:
                        raise
                    rom = HidRom(hid, command_path)
                    receipt['bootloader_usb_id'] = '0c45:800a'
                with closing(rom):
                    identified = False
                    try:
                        receipt['bootloader_opened'] = True
                        identity = rom.identify()
                        identified = True
                        current = rom.sum()
                        receipt.update(identity_before=identity, checksum_before=current)
                        save()
                        if current not in stock_checksums:
                            raise ValueError('Installed firmware version is unrecognized. Installation stopped before erase.')
                        self.update(message='Installing custom firmware. Keep the USB cable connected.')
                        program(rom, image, current, receipt, save)
                        receipt.update(stage='restarting', return_requested=True)
                        save()
                        rom.command(7)
                        receipt['stage'] = 'programmed_return_requested'
                        save()
                    except Exception:
                        if identified and not receipt['erase_requested']:
                            try:
                                rom.command(7)
                            except Exception:
                                return_failed = True
                        raise
            self.update(stage='complete', busy=False, message='Firmware programming and checksum verification completed. The keyboard is restarting.')
        except Exception as error:
            recovery = receipt['erase_requested'] or return_failed
            receipt.update(stage='recovery_required' if recovery else 'failed_before_erase', error=str(error))
            if path is not None:
                save()
            self.update(busy=False, message=str(error), recovery_required=recovery)
