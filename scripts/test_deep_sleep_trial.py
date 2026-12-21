#!/usr/bin/env python3
"""Exercise deep sleep in the linked F75 Max firmware."""

import argparse
import hashlib
import json
import os
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC


def run(image, automatic=False):
    os.environ['F75_IMAGE'] = str(image.resolve())
    from test_keyboard_image import Candidate, GPIO, SCRATCH, SYMBOLS

    pmu = 0x40032040
    rtc = 0x40012000
    reasons = {
        'rtc': (rtc + 12, 1, 1),
        'key': (GPIO[1] + 0x1c, 1 << 14, 2),
        'encoder': (GPIO[0] + 0x1c, 1 << 2, 4),
        'selector': (GPIO[1] + 0x1c, 1 << 2, 8),
        'radio': (GPIO[1] + 0x1c, 1 << 6, 16),
    }
    begin = SYMBOLS['deep_sleep_once']
    stop = min(address for address in SYMBOLS.values() if address > begin)

    def trial(reason='rtc', *, expected_reload=None):
        fw = Candidate()
        fw.word(GPIO[1], 1 << 6)  # BT selected, UART idle high
        fw.word(GPIO[0], 0xc)  # knob phases released
        fw.word(0x4006000c, 0x44)  # existing PLL selection
        fw.word(0x40060008, 0x41)  # PLL and IHRC ready
        fw.callback('chCoreAllocFromBase', lambda args: SCRATCH + 0x200)
        # Let QMK's timer_save call the real board callback. Model only the
        # scheduler-time reset that timer_restore performs after wake.
        fw.callback('timer_restore', lambda args: setattr(fw, 'now', fw.word(SCRATCH + 0x200 + 44)))
        wfi_count = []

        def clear_flags(cpu, access, address, size, value, user):
            status = address - 4
            fw.word(status, fw.word(status) & ~value)

        def inject(cpu, address, size, user):
            if bytes(cpu.mem_read(address, size)) != b'\x30\xbf':
                return
            assert fw.word(pmu) == 2
            if expected_reload is not None:
                assert fw.word(rtc+20) == expected_reload
            assert fw.word(GPIO[0]+4) & 0xf0 == 0xf0
            assert fw.word(GPIO[2]+4) & 0x43ff == 0x43ff
            assert [fw.word(GPIO[p]+0x18) for p in (0, 1, 3)] == [0xc040c, 0x8c044, 0x80000]
            assert fw.word(GPIO[0]+0x10) & 0x40c == 0x40c
            addr, value, mask = reasons[reason]
            fw.word(addr, value)
            fw.word(rtc+24, 4000)
            wfi_count.append(mask)
            cpu.reg_write(UC_ARM_REG_PC, (address + 2) | 1)

        for addr in (rtc+16, *(gpio+0x20 for gpio in (GPIO[0], GPIO[1], GPIO[3]))):
            fw.cpu.hook_add(UC_HOOK_MEM_WRITE, clear_flags, begin=addr, end=addr)
        fw.cpu.hook_add(UC_HOOK_CODE, inject, begin=begin, end=stop-1)
        return fw, wfi_count

    def command(fw, op=0, usb=True, now=1000):
        fw.cpu.mem_write(SCRATCH, bytes(24))
        fw.call('f75_deep_sleep_command', op, usb, now, SCRATCH)
        return struct.unpack('<6I', fw.cpu.mem_read(SCRATCH, 24))

    def ready(fw, now, usb=False, allowed=True, last_input=0):
        return fw.call('f75_deep_sleep_ready', now, last_input, usb, allowed)

    def calibrate(fw):
        assert command(fw, 1)[0] == 1
        fw.word(rtc+12, 1)
        assert ready(fw, 2000, usb=True) == 0
        assert command(fw)[4] == 16000

    if automatic:
        fw, waits = trial(expected_reload=0xfffff)
        assert not ready(fw, 1000, usb=True) and command(fw)[0] == 0
        assert not ready(fw, 2000, allowed=False) and command(fw)[0] == 0
        # The normal power-policy gate starts calibration without a USB arm.
        assert not ready(fw, 603000, last_input=3000) and command(fw)[0] == 1
        fw.word(rtc+12, 1)
        assert not ready(fw, 603500) and command(fw)[4] == 32000
        assert not ready(fw, 606500, allowed=False)
        # More than 90 seconds after calibration, the feature remains armed.
        assert ready(fw, 703000)
        fw.now = 703000
        assert not fw.call('f75_deep_sleep_cycle', 703000, False, 0) and not waits
        assert not fw.call('f75_deep_sleep_cycle', 703000, True, 0)
        assert waits == [1] and command(fw)[:4] == (3, 1, 1, 1)
        assert fw.now == 735767
        assert not fw.call('f75_deep_sleep_cycle', fw.now, True, 0)
        assert waits == [1, 1] and fw.now == 768535
        assert not ready(fw, 768540, usb=True) and command(fw)[0] == 5
        assert not ready(fw, 769000)
        assert ready(fw, 772000)
        assert command(fw, 2)[0] == 0 and not ready(fw, 800000)

        fw, waits = trial(expected_reload=40000)
        calibrate(fw)
        assert not ready(fw, 3000)
        fw.now = 6000
        assert ready(fw, fw.now)
        assert not fw.call('f75_deep_sleep_cycle', fw.now, True, 2500)
        assert waits == [1] and fw.now == 8500

        fw, waits = trial('key')
        assert not ready(fw, 603000)
        assert not ready(fw, 605101) and command(fw)[0] == 7
        assert not ready(fw, 606000) and not waits
        assert command(fw, 1, usb=True, now=607000)[0] == 1
        fw.word(rtc+12, 1)
        assert not ready(fw, 607500, usb=True)
        assert not ready(fw, 608000)
        fw.now = 611000
        assert ready(fw, 611000)
        assert fw.call('f75_deep_sleep_cycle', 611000, True, 0)
        assert command(fw)[:4] == (4, 1, 2, 2)
        assert not ready(fw, 611900, allowed=False, last_input=611000)
        assert ready(fw, 1212000, last_input=611000)
        return {
            'status': 'passed',
            'candidate_sha256': hashlib.sha256(image.read_bytes()).hexdigest(),
            'automatic_start_and_rtc_failure_fallback': True,
            'profile_admission_and_reentry': True,
            'rtc_wakes_at_counter_limit_without_usb_check_delay': True,
            'focus_deadline_can_wake_early': True,
            'usb_and_uncertain_radio_block_entry': True,
            'usb_cancel_and_rearm': True,
            'hardware_measured': False,
        }

    f, waits = trial()
    assert command(f, 1, usb=False)[0] == 0 and not waits
    assert command(f, 1)[0] == 1
    assert ready(f, 3200, usb=True) == 0 and command(f)[0] == 7 and not waits
    calibrate(f)
    assert ready(f, 2010) == 0
    assert ready(f, 5010, usb=True) == 0
    command(f, 2)
    assert not ready(f, 9010) and command(f)[0] == 0

    for name, (_, _, mask) in reasons.items():
        fw, waits = trial(name)
        calibrate(fw)
        assert not ready(fw, 2010)
        assert not ready(fw, 5010, allowed=False)
        assert not ready(fw, 5010, last_input=4500)
        assert ready(fw, 5010)
        assert not fw.call('f75_deep_sleep_cycle', 5010, False, 0)
        assert not waits
        fw.now = 5010
        finished = fw.call('f75_deep_sleep_cycle', 5010, True, 0)
        mode, visits, wake, sources, hz, saved_ms = command(fw)
        assert visits == 1 and wake == sources == mask and waits == [mask]
        assert fw.word(pmu) == 0 and fw.word(rtc) == 0
        assert not any(fw.word(GPIO[p]+0x18) for p in (0, 1, 3))
        assert not fw.word(GPIO[0]+4) & 0xf0 and not fw.word(GPIO[2]+4) & 0x43ff
        if name == 'rtc':
            assert not finished and mode == 3 and saved_ms == 5510
            assert not fw.call('f75_deep_sleep_cycle', 5511, True, 0) and len(waits) == 1
            assert not ready(fw, 5530, usb=True) and command(fw)[0] == 5
        else:
            assert finished and mode == 4 and saved_ms == 5260
            assert not ready(fw, 6000)

    fw, waits = trial()
    calibrate(fw)
    assert not ready(fw, 2010) and ready(fw, 5010)
    fw.word(GPIO[1], (1 << 6) | (1 << 14))  # key closes before WFI
    assert fw.call('f75_deep_sleep_cycle', 5010, True, 0) and not waits
    assert command(fw)[2] == 2
    assert fw.word(pmu) == 0
    return {
        'status': 'passed',
        'candidate_sha256': hashlib.sha256(image.read_bytes()).hexdigest(),
        'synthetic_wake_sources': list(reasons),
        'arm_requires_usb': True,
        'rtc_failure_prevents_deep_sleep': True,
        'paired_radio_idle_required': True,
        'usb_cable_grace_period_modeled': True,
        'clock_offset_and_gpio_restoration_modeled': True,
        'key_during_entry_prevents_deep_sleep': True,
        'hardware_measured': False,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--automatic', action='store_true')
    args = parser.parse_args()
    rendered = json.dumps(run(args.image, args.automatic), indent=2)
    args.output.write_text(rendered + '\n')
    print(rendered)
