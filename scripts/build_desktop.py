#!/usr/bin/env python3
"""Bundle F75 Studio on the operating system it will run on."""
import argparse
import hashlib
import json
import plistlib
import re
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BOARD_MAP = ROOT / 'firmware' / 'targets' / 'f75max' / 'board-map.json'


def bundle_version():
    version = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))['version']
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Desktop bundle version must be a three-part numeric release version')
    return version


def stamp_macos_version(app, version):
    path = Path(app) / 'Contents/Info.plist'
    with path.open('rb') as stream:
        metadata = plistlib.load(stream)
    metadata.update(CFBundleShortVersionString=version, CFBundleVersion=version)
    with path.open('wb') as stream:
        plistlib.dump(metadata, stream)


def stage_s75_preview(source, work):
    from firmware_installer import PREVIEW_QUALIFICATION, load_bundle
    from keyboard_models import model

    destination = work / 'releases/s75pro'
    destination.mkdir(parents=True, exist_ok=True)
    files = {
        'firmware.bin': 's75pro-wired-test.bin',
        'firmware.elf': 's75pro-wired-test.elf',
        'build.json': 's75pro-wired-test.json',
        'adapter-tests.json': 'adapter-tests.json',
        'system-tests.json': 'system-tests.json',
    }
    hashes = {}
    for name, original in files.items():
        data = (source / original).read_bytes()
        if name.endswith('.json'):
            metadata = json.loads(data)
            if name == 'build.json':
                metadata.pop('size_output', None)
                metadata.pop('flash_authorized_by_user', None)
            data = (json.dumps(metadata, indent=2) + '\n').encode()
        (destination / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    manifest = dict(target='s75pro', qualification=PREVIEW_QUALIFICATION, sha256=hashes,
                    stock_checksums=[int(model('s75pro')['research_firmware']['checksum'], 16)])
    (destination / 'release.json').write_text(json.dumps(manifest, indent=2) + '\n')
    load_bundle('s75pro', destination, allow_preview=True)
    return destination.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-bluetooth', action='store_true',
                        help='Include the Mac Bluetooth helper for this checkout’s enrolled keyboard')
    parser.add_argument('--local-bluetooth-preview', action='store_true',
                        help='Build a Mac preview using this checkout’s enrolled keyboard')
    parser.add_argument('--s75-preview', type=Path, metavar='VERIFIED_FIRMWARE_DIR',
                        help='Bundle experimental S75 Pro firmware in a separate Apple Silicon Mac build')
    args = parser.parse_args()
    version = bundle_version()
    with_bluetooth = args.with_bluetooth or args.local_bluetooth_preview
    if with_bluetooth and sys.platform != 'darwin':
        parser.error('The Bluetooth helper requires macOS.')
    if args.s75_preview and (sys.platform != 'darwin' or with_bluetooth):
        parser.error('The S75 Pro preview requires macOS and excludes local Bluetooth enrollment.')
    subprocess.run([sys.executable, str(ROOT / 'scripts' / 'build_preview.py')], check=True)
    if sys.platform == 'darwin':
        subprocess.run([sys.executable, str(ROOT / 'scripts' / 'build_native.py')], check=True)
    suffix = '-s75-preview' if args.s75_preview else '-bluetooth-preview' if args.local_bluetooth_preview else ''
    work = ROOT / '.runtime' / ('desktop-build' + suffix)
    dist = ROOT / 'dist' / ('desktop' + suffix)
    work.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed', '--name', 'F75 Studio',
               '--workpath', str(work), '--specpath', str(work), '--distpath', str(dist),
               '--add-data', f'{ROOT / "package.json"}:.',
               '--add-data', f'{ROOT / "ui"}:ui', '--add-data', f'{BOARD_MAP}:firmware/targets/f75max',
               '--add-data', f'{ROOT / "firmware/targets/s75pro/model.json"}:firmware/targets/s75pro',
               '--add-data', f'{ROOT / "firmware/targets/s75pro/board-map.json"}:firmware/targets/s75pro',
               '--add-data', f'{ROOT / "LICENSE"}:licenses',
               '--add-data', f'{ROOT / "THIRD_PARTY_NOTICES.md"}:licenses']
    if sys.platform == 'darwin':
        command.extend(('--add-binary', '/opt/homebrew/lib/libusb-1.0.dylib:.',
                        '--add-data', f'{ROOT / "analysis/libf75.dylib"}:analysis'))
        command.extend(('--osx-bundle-identifier', 'com.f75studio.desktop' + suffix.replace('-', '.', 1)))
    if args.s75_preview:
        releases = stage_s75_preview(args.s75_preview, work)
        command.extend(('--add-data', f'{releases}:firmware/releases'))
    elif (ROOT / 'firmware/releases').is_dir():
        command.extend(('--add-data', f'{ROOT / "firmware/releases"}:firmware/releases'))
    command.append(str(ROOT / 'scripts' / 'desktop.py'))
    subprocess.run(command, cwd=ROOT, check=True)
    app = dist / 'F75 Studio.app'
    if sys.platform == 'darwin':
        stamp_macos_version(app, version)
    if with_bluetooth:
        subprocess.run([sys.executable, str(ROOT / 'scripts' / 'build_mac_wireless_probe.py')], check=True)
        app = dist / 'F75 Studio.app'
        helper = ROOT / '.runtime/F75 Wireless Probe.app'
        shutil.copytree(helper, app / 'Contents/Helpers' / helper.name, symlinks=True)
    if sys.platform == 'darwin':
        subprocess.run(['codesign', '--force', '--sign', '-', '--preserve-metadata=identifier,entitlements,flags',
                        str(app)], check=True)
        subprocess.run(['codesign', '--verify', '--deep', '--strict', str(app)], check=True)


if __name__ == '__main__':
    main()
