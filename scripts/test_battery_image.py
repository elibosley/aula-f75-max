#!/usr/bin/env python3
"""Gauge framing, failure handling and Home labels in the linked ARM image."""
import argparse,os,json,struct,hashlib
from pathlib import Path
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('image',type=Path);parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
if args.image.suffix!='.bin' or args.output.suffix!='.json':
 parser.error('Use a .bin input image and a separate .json output receipt')
os.environ['F75_IMAGE']=str(args.image.resolve())
from test_keyboard_image import Candidate,SYMBOLS,SCRATCH,TILE,IMAGE,GPIO

results={}
# Actual GPIO bit-banging: three acknowledgments and the eight data bits.
for nack in [False,True]:
 fw=Candidate();fw.word(GPIO[0],(1<<14)|(1<<15));fw.word(GPIO[0]+4,(1<<14)|(1<<15))
 samples=[1] if nack else [0,0,0]+[(0xab>>i)&1 for i in range(7,-1,-1)]
 remaining=list(samples)
 def read(cpu,access,address,size,value,data):
  if address==GPIO[0]:
   assert remaining,'unexpected gauge sample'
   bit=remaining.pop(0);fw.word(address,(fw.word(address)&~(1<<15))|(bit<<15))
 fw.cpu.hook_add(UC_HOOK_MEM_READ,read)
 assert bool(fw.call('f75_battery_read_register',4,SCRATCH))!=nack
 assert not remaining
 if not nack:assert fw.byte(SCRATCH)==0xab
results['gpio_read_and_nack']=True
# Coherent voltage/SOC, validation, stale data and unavailable sensor.
fw=Candidate();registers={2:0x32,3:0,4:0x30,5:0};calls=[]
def gauge(args):
 calls.append(args[0]);fw.byte(args[1],registers[args[0]]);return 1
fw.callback('f75_battery_read_register',gauge)
for t in range(1000,1004):fw.call('f75_battery_task',t)
assert calls==[2,3,4,5]
assert fw.call('f75_battery_percent',SCRATCH)==1 and fw.byte(SCRATCH)==50
assert fw.call('f75_battery_raw_soc',SCRATCH)==1 and fw.cpu.mem_read(SCRATCH,2)==b'\x00\x30'
fw.call('f75_battery_diagnostics',SCRATCH)
assert struct.unpack('<6I',fw.cpu.mem_read(SCRATCH,24))[:4]==(1,50,4000,1)
fw.callback('f75_battery_read_register',lambda args:0)
fw.call('f75_battery_task',40000);assert fw.call('f75_battery_percent',SCRATCH)==0
fw.byte(SCRATCH,0xa5);assert fw.call('f75_battery_raw_soc',SCRATCH)==0 and fw.byte(SCRATCH)==0xa5
for values in [(0,0,0x30,0),(0x32,0,0xff,0xff)]:
 fw=Candidate();registers=dict(zip(range(2,6),values));fw.callback('f75_battery_read_register',gauge)
 registers.update({8: 0, 0x0b: 0x80})
 for t in range(1000,1004):fw.call('f75_battery_task',t)
 assert fw.call('f75_battery_percent',SCRATCH)==0
results['coherent_percent_voltage_invalid_and_stale']=True


def wake_fixture(config, acknowledgments, alert=0x80):
    firmware = Candidate()
    registers = {2: 0, 3: 0, 4: 0, 5: 0, 8: config, 0x0b: alert}
    registers.update(dict.fromkeys(range(0x10, 0x60), 0))
    reads = []
    clock_bits = []
    replies = iter(acknowledgments)

    def read_register(args):
        register, out, *_ = args
        reads.append(register)
        if registers[register] is None:
            return 0
        firmware.byte(out, registers[register])
        return 1

    def read_data(cpu, access, address, size, value, user):
        if address == GPIO[0]:
            bit = next(replies)
            firmware.word(address, (firmware.word(address) & ~(1 << 15)) | (bit << 15))
            if not bit and len(clock_bits) == 28:
                _, register, written = written_bytes(clock_bits + [0])
                registers[register] = written

    def clock_rise(cpu, access, address, size, value, user):
        if value & (1 << 14):
            clock_bits.append(int(not firmware.word(GPIO[0] + 4) & (1 << 15)))

    firmware.callback('f75_battery_read_register', read_register)
    firmware.cpu.hook_add(UC_HOOK_MEM_READ, read_data, begin=GPIO[0], end=GPIO[0])
    firmware.cpu.hook_add(UC_HOOK_MEM_WRITE, clock_rise, begin=GPIO[0]+0x24, end=GPIO[0]+0x24)
    return firmware, registers, reads, clock_bits


def written_bytes(clock_bits):
    assert len(clock_bits) == 29
    return [sum(bit << (7 - i) for i, bit in enumerate(clock_bits[start:start+8]))
            for start in (1, 10, 19)]


f75max = 's75pro' not in json.loads(IMAGE.with_suffix('.json').read_text())['target']
if f75max:
    for config in (0xf0, 0x30):
        firmware, registers, reads, clock_bits = wake_fixture(config, [0] * 6)
        for timestamp in range(1000, 1004):
            firmware.call('f75_battery_task', timestamp)
        assert reads == [2, 3, 4, 5, 8, 0x0b] and not clock_bits
        restart_time = 1023
        if config == 0xf0:
            firmware.call('f75_battery_task', 1004)
            assert written_bytes(clock_bits) == [0xc6, 0x08, 0x30]
            restart_time = 1024
        clock_bits.clear()
        firmware.call('f75_battery_task', restart_time - 1)
        assert not clock_bits
        firmware.call('f75_battery_task', restart_time)
        assert written_bytes(clock_bits) == [0xc6, 0x08, 0x00]
        assert firmware.call('f75_battery_percent', SCRATCH) == 0
        registers.update({2: 0x32, 4: 0x30, 8: 0})
        for timestamp in range(restart_time + 5000, restart_time + 5004):
            firmware.call('f75_battery_task', timestamp)
        assert firmware.call('f75_battery_percent', SCRATCH) == 1
        assert firmware.byte(SCRATCH) == 50
    for config, expected_reads in ((0, [8, 0x0b]), (0xff, [8]), (None, [8])):
        firmware, _, reads, clock_bits = wake_fixture(config, [])
        for timestamp in range(1000, 1004):
            firmware.call('f75_battery_task', timestamp)
        assert reads == [2, 3, 4, 5] + expected_reads and not clock_bits
    firmware, _, _, clock_bits = wake_fixture(0xf0, [1])
    for timestamp in range(1000, 1004):
        firmware.call('f75_battery_task', timestamp)
    firmware.call('f75_battery_task', 1004)
    assert len(clock_bits) == 11  # first byte NACK, then STOP
    firmware.call('f75_battery_task', 1023)
    assert len(clock_bits) == 11  # no second write after a NACK
    firmware, _, reads, clock_bits = wake_fixture(0x30, [1, 0, 0, 0])
    for timestamp in range(1000, 1004):
        firmware.call('f75_battery_task', timestamp)
    firmware.call('f75_battery_task', 1023)
    assert len(clock_bits) == 11
    firmware.call('f75_battery_task', 6022)
    assert reads == [2, 3, 4, 5, 8, 0x0b]
    for timestamp in range(6023, 6027):
        firmware.call('f75_battery_task', timestamp)
    assert reads == [2, 3, 4, 5, 8, 0x0b] * 2
    clock_bits.clear()
    firmware.call('f75_battery_task', 6046)
    assert written_bytes(clock_bits) == [0xc6, 0x08, 0x00]
    results['cw2017_wake_and_retry'] = True

    for config in (0x00, 0xf0):
        firmware, registers, _, clock_bits = wake_fixture(config, [0] * 300, alert=0x14)
        if config == 0x00:
            registers.update({2: 0x34, 3: 0x80, 4: 0xfe, 5: 0xe8})
        registers[0x10] = 0x32  # interrupted restoration can resume
        writes = []
        for timestamp in range(1000, 1400):
            clock_bits.clear()
            firmware.call('f75_battery_task', timestamp)
            if clock_bits:
                writes.append(written_bytes(clock_bits))
        assert writes[0] == [0xc6, 0x08, 0xf0]
        assert writes[-3:] == [[0xc6, 0x0b, 0x94], [0xc6, 0x08, 0x30], [0xc6, 0x08, 0x00]]
        assert all(address == 0xc6 and 0x11 <= register < 0x60 for address, register, _ in writes[1:-3])
        profile = bytes(registers[reg] for reg in range(0x10, 0x60))
        assert hashlib.sha256(profile).hexdigest() == '5a38b6b6d84b74294e10a10409607f6fbe7e5e53aa471a86d61152b4ce1e360b'
        assert firmware.call('f75_battery_percent', SCRATCH) == 0
        registers.update({2: 0x32, 3: 0, 4: 0x30, 5: 0})
        for timestamp in range(7000, 7004):
            firmware.call('f75_battery_task', timestamp)
        assert firmware.call('f75_battery_percent', SCRATCH) == 1
        assert firmware.byte(SCRATCH) == 50

    firmware, registers, reads, clock_bits = wake_fixture(0xf0, [], alert=0)
    registers[0x5f] = 0x81  # an existing different profile must be preserved
    for timestamp in range(1000, 1100):
        firmware.call('f75_battery_task', timestamp)
    assert 0x5f in reads and not clock_bits
    results['cw2017_factory_profile_recovery'] = True
else:
    firmware, _, reads, clock_bits = wake_fixture(0xf0, [])
    for timestamp in range(1000, 1004):
        firmware.call('f75_battery_task', timestamp)
    assert reads == [2, 3, 4, 5] and not clock_bits
    results['no_gauge_wake_on_s75pro'] = True

fw=Candidate();fw.initialize_app();fw.byte(SYMBOLS['active_slot'],1)
fw.callback('f75_radio_connected',lambda args:1)
fw.callback('f75_battery_task',lambda args:0)
fw.callback('f75_radio_task',lambda args:0)
fw.callback('f75_panel_tile',lambda args:1)
fw.byte(SYMBOLS['panel_ready'],1)
def draw(now):
 fw.now=now;fw.byte(SYMBOLS['frame_pending'],0);fw.word(SYMBOLS['last_frame'],0)
 fw.call('housekeeping_task_user')
draw(5000)
def fields():
 data=bytes(fw.cpu.mem_read(SYMBOLS['frame'],180))
 return data[8:16].split(b'\0')[0],data[136:157].split(b'\0')[0]
assert fields()==(b'--%',b''),fields()
def known(args):fw.cpu.mem_write(args[0],struct.pack('<H',22364));return 1
fw.callback('f75_battery_raw_soc',known);draw(5010)
assert fields()==(b'91.0%',b''),fields()
fw.callback('f75_radio_connected',lambda args:0);draw(5020)
assert fields()[1]==b'Offline / Fn+P',fields()
fw.byte(SYMBOLS['active_slot'],4);draw(5030)
assert fields()[1]==b'Receiver offline',fields()
results['header_percent_and_contextual_pair_hint']=True
out={'status':'passed','candidate_sha256':hashlib.sha256(IMAGE.read_bytes()).hexdigest(),'checks':results,'hardware_writes':False}
args.output.write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out))
