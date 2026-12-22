#!/usr/bin/env python3
"""Arm, cancel, or inspect the optional F75 Max deep-sleep trial over USB."""

import argparse
import json
import struct

from keyboard_customize import Keyboard


ACTIONS = {'status': 0, 'arm': 1, 'cancel': 2}
STATES = (
    'disarmed', 'checking_rtc', 'armed', 'running', 'input_wake',
    'usb_reconnected', 'expired', 'rtc_check_failed', 'wake_uncertain',
)
WAKE_SOURCES = ('rtc', 'key', 'encoder', 'selector', 'radio')


def wake_sources(mask):
    if mask >= 1 << len(WAKE_SOURCES):
        raise RuntimeError('Unknown wake source in the diagnostic reply')
    return [name for bit, name in enumerate(WAKE_SOURCES) if mask & (1 << bit)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=ACTIONS)
    parser.add_argument('--board', required=True, help='Expected USB board identity')
    args = parser.parse_args()
    keyboard = Keyboard()
    keyboard.expected_board = args.board
    with keyboard:
        reply = keyboard.raw_request(b'F75Q', b'DEEPTEST' + bytes([ACTIONS[args.action]]))
    if reply[:4] != b'F75Q':
        raise RuntimeError('The attached firmware did not return a deep-sleep trial status')
    state, visits, last_wake, sources, rtc_hz, adjusted_clock_ms = struct.unpack_from('<6I', reply, 8)
    if state >= len(STATES):
        raise RuntimeError('Unknown deep-sleep trial state')
    print(json.dumps(dict(state=STATES[state], visits=visits, last_wake=wake_sources(last_wake),
                          wake_sources=wake_sources(sources), rtc_hz=rtc_hz,
                          adjusted_clock_ms=adjusted_clock_ms), indent=2))


if __name__ == '__main__':
    main()
