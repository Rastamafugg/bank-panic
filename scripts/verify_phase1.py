#!/usr/bin/env python3
"""Evidence-based Phase 1 gates for XRoar 1.10 and MAME 0.220."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
import build_gmc
import compile_phase1_assets as assets
import gmc_zx0
ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'build/bankp-game'
ROM = ROOT / 'build/bankp-game.rom'

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

class GdbRemote:
    """Small GDB remote client for XRoar's built-in debugger."""

    def __init__(self, port: int, process: subprocess.Popen, retry_interval: float = 0.05) -> None:
        deadline = time.monotonic() + 10
        while True:
            try:
                self.connection = socket.create_connection(("127.0.0.1", port), timeout=2)
                break
            except OSError:
                if time.monotonic() >= deadline or process.poll() is not None:
                    raise
                time.sleep(retry_interval)
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.connection.settimeout(30)
        self.stream = self.connection.makefile("rb")
        self.connection.sendall(b"+")

    def command(self, command: str) -> str:
        body = command.encode("ascii")
        self.connection.sendall(b"$" + body + b"#" + (sum(body) & 255).to_bytes(1, "big").hex().encode("ascii"))
        prefix = self.stream.read(1)
        while prefix == b"+":
            # XRoar sends the protocol ACK and reply in separate packets.
            # Flush Linux's delayed transport ACK so the server's Nagle
            # timer cannot add 40 ms to each debugger transaction.
            if hasattr(socket, "TCP_QUICKACK"):
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
            prefix = self.stream.read(1)
        require(prefix == b"$", "GDB did not reply to {!r}: {!r}".format(command, prefix))
        reply = bytearray()
        while True:
            # Parse buffered chunks. The checksum still covers every byte
            # and bytes past the packet delimiter stay in the input stream.
            chunk = self.stream.peek(1)
            if not chunk:
                raise RuntimeError("truncated GDB packet for {!r}".format(command))
            end = chunk.find(b"#")
            if end >= 0:
                reply.extend(self.stream.read(end))
                self.stream.read(1)
                break
            reply.extend(self.stream.read(len(chunk)))
        checksum = int(self.stream.read(2), 16)
        require(checksum == (sum(reply) & 255), "GDB checksum mismatch for {!r}".format(command))
        self.connection.sendall(b"+")
        return reply.decode("ascii")

    def registers(self) -> Dict[str, int]:
        data = bytes.fromhex(self.command("g")[:28])
        return {
            "cc": data[0], "a": data[1], "b": data[2], "dp": data[3],
            "x": int.from_bytes(data[4:6], "big"), "y": int.from_bytes(data[6:8], "big"),
            "u": int.from_bytes(data[8:10], "big"), "sp": int.from_bytes(data[10:12], "big"),
            "pc": int.from_bytes(data[12:14], "big"),
        }

    def read(self, address: int, count: int) -> bytes:
        result = bytearray()
        for offset in range(0, count, 256):
            size = min(count - offset, 256)
            data = bytes.fromhex(self.command("m{:x},{:x}".format(address + offset, size)))
            require(len(data) == size, "short GDB memory read at ${:04X}".format(address + offset))
            result.extend(data)
        return bytes(result)

    def write(self, address: int, data: bytes) -> None:
        response = self.command("M{:x},{:x}:{}".format(address, len(data), data.hex()))
        require(response == "OK", "GDB memory write failed at ${:04X}: {}".format(address, response))

    def point(self, address: int, enabled: bool = True, kind: int = 0, size: int = 1) -> None:
        operation = "Z" if enabled else "z"
        response = self.command("{}{},{:x},{:x}".format(operation, kind, address, size))
        require(response == "OK", "GDB rejected point at ${:04X}: {}".format(address, response))

    def stop_at(self, address: int, command: str = "c") -> Dict[str, int]:
        result = self.command(command)
        require(result.startswith(("S", "T")), "GDB did not stop at ${:04X}: {}".format(address, result))
        registers = self.registers()
        require(registers["pc"] == address,
                "expected PC ${:04X}, stopped at ${:04X}".format(address, registers["pc"]))
        return registers

    def monitor(self, command: str) -> str:
        return self.command("qRcmd," + command.encode("ascii").hex())

    def close(self) -> None:
        try:
            self.stream.close()
        finally:
            self.connection.close()


def xroar_process(manifest: Dict[str, Any], name: str, autorun: bool,
                  trace_options: Iterable[str] = ()) -> Tuple[subprocess.Popen, Path, int]:
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    log = WORK / ("xroar-{}.log".format(name))
    command = [
        "xroar", "-ui", "null", "-ao", "null", "-machine", "coco3", "-ram", "512",
        "-ram-init", "random", "-cart-type", "gmc", "-cart-rom", str(ROM),
        "-tv-input", "rgb", "-gdb", "-gdb-ip", "127.0.0.1", "-gdb-port", str(port),
        "-trace-timing", "-no-ratelimit",
    ]
    command += ["-cart-autorun"] if autorun else ["-no-cart-autorun"]
    command.extend(trace_options)
    with log.open("wb") as output:
        process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT, cwd=str(ROOT))
    return process, log, port


def physical(remote, first, count):
    previous = remote.read(0xFFA5, 1)
    result = bytearray()
    for page in range(first, first+count):
        remote.write(0xFFA5, bytes([page]))
        result.extend(remote.read(0xA000, 8192))
    remote.write(0xFFA5, previous)
    return bytes(result)


def verify_xroar_autorun(manifest):
    """BIOS-driven cold start, without debugger register or RAM writes."""
    process, log, port = xroar_process(manifest, 'cold-autorun', True, ['-ratelimit'])
    remote = GdbRemote(port, process)
    try:
        remote.command('?')
        ready = manifest['symbols']['resident']['main_ready']
        remote.point(ready)
        remote.stop_at(ready)
        require(remote.read(0, 11) == b'\xa5\x00'+b''.join(build_gmc.SIGNATURES)+bytes([21]),
                'XRoar BIOS cold autorun boot proof differs')
        require(remote.read(manifest['symbols']['resident']['RUNTIME_READY'], 1) == b'\xa5',
                'XRoar cold autorun did not finish initialization')
    finally:
        remote.close()
        process.terminate()
        process.wait(timeout=5)
    print('XRoar BIOS cold autorun: resident ready, 4/4 signatures, BOOT_ERROR=0', flush=True)
    return dict(status='pass', bios_cold_autorun=True, debugger_bootstrap_writes=0, bank_signatures_verified=4)


def verify_xroar(manifest):
    rs = manifest['symbols']['resident']
    ls = manifest['symbols']['loader']
    bs = manifest['symbols']['boot']
    trace_options = []
    for address in (0xFF01, 0xFF03, 0xFF23, 0xFF40, 0xFF41, 0xFF98, 0xFF99, 0xFFDF):
        trace_options += ['-trap', f'write={address:#x}', '-trap-trace-n', '1']
    for name in ('slice_trace_start', 'slice_trace_end', 'timing_trace_start', 'timing_trace_end'):
        trace_options += ['-trap', f'pc={rs[name]:#x}', '-trap-range', '1-', '-trap-trace-n', '1']
    process, log, port = xroar_process(manifest, 'verify', False, trace_options)
    remote = GdbRemote(port, process)
    slice_owners = []
    slice_ticks = []
    snapshots = []
    coverage = {f'{direction}:{owner}': set() for direction in (1, -1) for owner in (0, 4)}
    try:
        remote.command('?')
        remote.write(0xFF90, b'\x6c\x00')
        remote.write(0xFFA6, b'\x3e\x3f')
        remote.write(0xFFDE, b'\x00')
        remote.write(0xFF40, b'\x00')
        require(remote.read(0xC000, 2) == b'DK', 'cartridge header not visible')
        require(remote.command(f'P8={bs["boot_entry"]:04x}') == 'OK', 'bootstrap PC reset failed')
        remote.point(ls['boot_halt'])
        visible = ls['loading_visible']
        remote.point(visible)
        remote.stop_at(visible)
        require(physical(remote, 4, 3) == (build_gmc.ASSETS / 'loading_fb.bin').read_bytes(),
                'live loading framebuffer differs')
        require(bytes(x & 63 for x in remote.read(0xFFB0, 16)) ==
                (build_gmc.ASSETS / 'gime_palette.bin').read_bytes(), 'loading palette differs')
        remote.point(visible, False)
        irq_save = 0xFE00+bs['loading_save_par']-bs['loading_irq']
        irq_restored = 0xFE00+bs['loading_restored']-bs['loading_irq']
        remote.point(irq_save)
        remote.stop_at(irq_save)
        par_before = remote.read(0xFFA0, 8)
        pixels_before = physical(remote, 6, 1)
        remote.point(irq_save, False)
        changed = False
        for attempt in range(3):
            remote.point(irq_restored)
            remote.stop_at(irq_restored)
            require(remote.read(0xFFA0, 8) == par_before, 'loading IRQ did not restore PAR mappings')
            changed = physical(remote, 6, 1) != pixels_before
            remote.point(irq_restored, False)
            if changed:
                break
            remote.point(irq_save)
            remote.stop_at(irq_save)
            par_before = remote.read(0xFFA0, 8)
            remote.point(irq_save, False)
        require(changed, 'loading IRQ did not change indicator pixels')
        remote.point(ls['boot_handoff'])
        remote.stop_at(ls['boot_handoff'])
        require(physical(remote, 0x3E, 1) == (WORK / 'resident.raw').read_bytes(), 'resident RAM identity differs')
        require(physical(remote, 0x3F, 1) == (WORK / 'core.raw').read_bytes(), 'core RAM identity differs')
        remote.point(ls['boot_handoff'], False)
        remote.point(rs['main_ready'])
        remote.stop_at(rs['main_ready'])
        require(remote.read(0, 11) == b'\xa5\x00'+b''.join(build_gmc.SIGNATURES)+bytes([21]), 'boot proof differs')
        require(remote.read(0xFFF8, 2) == b'\xfe\xf7', 'IRQ hardware vector differs')
        remote.point(rs['main_ready'], False)

        def word(name):
            return int.from_bytes(remote.read(rs[name], 2), 'big')

        def check_buffer(owner, scroll):
            fb = physical(remote, owner, 4)
            expected = assets.render_phase1_reference_fb(scroll)
            require(fb[:28800] == expected, f'buffer {owner} differs at scroll {scroll}: '+
                    str(sum(a != b for a,b in zip(fb[:28800], expected))))
            require(fb[28672:28800] == bytes(128), 'scanline 224 differs')
            require(fb[28800:] == bytes([0xA5 if owner == 0 else 0x5A])*3968, 'guard tail damaged')
            snapshots.append(dict(owner=owner, scroll_byte=scroll, compared_bytes=28800, mismatches=0))

        check_buffer(0, 0)
        check_buffer(4, 0)
        remote.point(rs['slice_begin'])
        remote.point(rs['slice_end'])
        remote.stop_at(rs['slice_begin'])
        for direction, seed in ((1, 430), (1, 429), (1, 428), (-1, 1), (-1, 2), (-1, 3)):
            require(remote.read(rs['SLICE'], 1) == b'\x00', 'scenario did not begin at slice zero')
            remote.write(rs['SCROLL_BYTE'], seed.to_bytes(2, 'big'))
            remote.write(rs['SCROLL_DIR'], bytes([direction & 255]))
            for commit in range(10):
                scroll = (seed+direction*(commit+1)) % 432
                owner = remote.read(rs['BACK_OWNER'], 1)[0]
                for part in range(4):
                    slice_owners.append(owner)
                    remote.stop_at(rs['slice_end'])
                    require(word('MISSED_COMMIT_COUNT') == 0, 'render slice missed refresh deadline')
                    if part < 3:
                        remote.stop_at(rs['slice_begin'])
                check_buffer(owner, scroll)
                coverage[f'{direction}:{owner}'].add(scroll)
                remote.stop_at(rs['slice_begin'])
                require(remote.read(rs['FRONT_OWNER'], 1)[0] == owner, 'published buffer owner differs')
                require(word('FRONT_SCROLL') == scroll, 'published scroll position differs')
                other = 4-owner
                check_buffer(other, word('OWNER_SCROLL_A' if other == 0 else 'OWNER_SCROLL_B'))
            print(f'XRoar direction {direction:+d}, seed {seed}: 10 commits verified', flush=True)
        vblanks, commits, holds, missed = (word(n) for n in ('VBLANK_COUNT', 'COMMIT_COUNT', 'HOLD_COUNT', 'MISSED_COMMIT_COUNT'))
        require(vblanks >= 120 and commits == 60 and holds+commits == vblanks and missed == 0,
                f'counter mismatch: {vblanks}, {commits}, {holds}, {missed}')
        for key, values in coverage.items():
            require({0, 1, 430, 431} <= values, f'wrap seam coverage incomplete for {key}: {values}')
    finally:
        remote.close()
        process.terminate()
        process.wait(timeout=5)
    pattern = re.compile(r'^([0-9a-f]{4})\|\s+([0-9a-f]+)\s+.*?\ba=([0-9a-f]{2})\s+b=([0-9a-f]{2}).*?\bdt=(\d+)$', re.M)
    records = []
    ticks = 0
    for pc,op,a,b,t in pattern.findall(log.read_text()):
        ticks += int(t)
        records.append((int(pc,16), op, int(a,16), int(b,16), ticks))
    require(records, 'XRoar timing trace is empty')
    calibration = {pc: t for pc,op,a,b,t in records if pc in (rs['timing_trace_start'], rs['timing_trace_end'])}
    calibration_ticks = calibration[rs['timing_trace_end']]-calibration[rs['timing_trace_start']]
    require(calibration_ticks == 128, f'eight NOPs took {calibration_ticks} event ticks, expected 128')
    measured_epoch = calibration[rs['timing_trace_end']]
    starts = [r[4] for r in records if r[0] == rs['slice_trace_start'] and r[4] > measured_epoch]
    ends = [r[4] for r in records if r[0] == rs['slice_trace_end'] and r[4] > measured_epoch]
    require(len(starts) == len(ends) == len(slice_owners),
            f'active slice trace coverage differs: {len(starts)} starts, {len(ends)} ends, {len(slice_owners)} expected')
    slice_ticks = [end-start for start,end in zip(starts, ends)]
    peaks = {0: 0, 4: 0}
    for elapsed, owner in zip(slice_ticks, slice_owners):
        cycles = elapsed/8
        require(0 < cycles <= 27000, f'active slice took {cycles} cycles')
        peaks[owner] = max(peaks[owner], cycles)
    # The debugger can attach after BIOS has already entered the cartridge.
    # Audit the complete, explicitly restarted native bootstrap measured above.
    psg = [r for r in records if r[1] == 'b7ff41'][-8:]
    require([r[2] for r in psg] == [0x9F, 0xBF, 0xDF, 0xFF]*2, 'cold double PSG mute differs')
    gap_ticks = min(b[4]-a[4] for a,b in zip(psg, psg[1:]))
    require(gap_ticks/8 >= 15 and gap_ticks/14.31818 >= 8, 'PSG write gap too short')
    handoffs = [i for i,r in enumerate(records) if r[0] == ls['boot_allram'] and r[1] == 'b7ffdf']
    require(handoffs, 'native TY=1 handoff not observed')
    require(not any(r[1].endswith('ff40') for r in records[handoffs[-1]+1:]), 'post-handoff bank write')
    print(f'XRoar peaks A={peaks[0]}, B={peaks[4]}, PSG gap={gap_ticks/8} cycles', flush=True)
    return dict(status='pass', loading_bytes=24576, palette_bytes=16, loading_irq_updates=True,
                loading_par_restoration=True, resident_core_identity=True, ty1_handoff=True,
                post_handoff_ff40_writes=0, vblanks=vblanks, commits=commits, holds=holds, missed=missed,
                peak_active_cycles=dict(A=peaks[0], B=peaks[4]), event_ticks_per_fast_cycle=8,
                timing_calibration=dict(nop_count=8, fast_cycles=16, event_ticks=calibration_ticks),
                measured_slice_count=len(slice_ticks),
                psg_min_gap_cycles=gap_ticks/8, psg_min_gap_us=gap_ticks/14.31818,
                wrap_coverage={k: sorted(v) for k,v in coverage.items()}, snapshots=snapshots)


def verify_mame(manifest, negative=False):
    rs = manifest['symbols']['resident']
    symbols = 'local S={'+','.join(f'{k}={rs[k]}' for k in (
        'RUNTIME_READY', 'BOOT_ERROR', 'VBLANK_COUNT', 'COMMIT_COUNT', 'MISSED_COMMIT_COUNT'))+'}\n'
    symbols += f'local BOOT_HALT={manifest["symbols"]["loader"]["boot_halt"]}\n'
    probe = symbols + r'''
local m=manager:machine()
local cpu=m.devices[':maincpu']
local p=cpu.spaces['program']
local dbg=m:debugger()
assert(m:ioport().ports[':beckerport']:read()==0,'Becker must be disabled')
cpu:debug():wpset(p,'w',0xffdf,1,'pc >= 0x300 && pc < 0x1c00','printf "HANDOFF"; g')
cpu:debug():wpset(p,'w',0xff40,1,'(temp0=wpdata)|1','printf "BANK %02x", temp0; g')
cpu:debug():wpset(p,'w',0xff98,2,'(temp0=wpaddr)|(temp1=wpdata)|1','printf "MODE %04x %02x", temp0,temp1; g')
cpu:debug():wpset(p,'w',0xff9d,2,'(temp0=wpaddr)|(temp1=wpdata)|1','printf "VOFF %04x %02x", temp0,temp1; g')
local handoff,post,done,cursor=false,0,false,0
local modes={}
local diagnostic=false
emu.register_frame_done(function()
  local c=dbg.consolelog
  while cursor < #c do
    cursor=cursor+1
    local line=c[cursor]
    if line=='HANDOFF' then handoff=true
    elseif line:sub(1,5)=='BANK ' and handoff then post=post+1
    elseif line:sub(1,5)=='MODE ' or line:sub(1,5)=='VOFF ' then modes[#modes+1]=line end
  end
  if done then return end
  if not diagnostic and emu.time()>23 then
    local proof=''
    for a=0,71 do proof=proof..string.format('%02x',p:read_u8(a)) end
    print('BANKP_DIAGNOSTIC',proof,string.format('%04x',cpu.state['PC'].value),p:read_u8(0xffa0),p:read_u8(0xffa6),p:read_u8(0xffa7))
    diagnostic=true
  end
  local error=p:read_u8(S.BOOT_ERROR)
  if NEGATIVE and error~=0 and cpu.state['PC'].value==BOOT_HALT then
    print('BANKP_NEGATIVE',error)
    done=true
  elseif not NEGATIVE and p:read_u8(S.RUNTIME_READY)==0xa5 and p:read_u16(S.VBLANK_COUNT)>=120 then
    local proof=''
    for a=0,10 do proof=proof..string.format('%02x',p:read_u8(a)) end
    print('BANKP',proof,p:read_u16(S.VBLANK_COUNT),p:read_u16(S.COMMIT_COUNT),p:read_u16(S.MISSED_COMMIT_COUNT),post,cpu.state['PC'].value)
    print('BANKP_MODES '..table.concat(modes,';'))
    assert(handoff,'handoff not seen')
    done=true
  end
end,'bankp-phase1')
'''
    probe = probe.replace('NEGATIVE', 'true' if negative else 'false')
    # Keep the output tag intact after replacing the Lua boolean placeholder.
    probe = probe.replace('BANKP_true', 'BANKP_NEGATIVE').replace('BANKP_false', 'BANKP_NEGATIVE')
    with tempfile.TemporaryDirectory(dir=WORK, prefix='mame-') as tmp:
        directory = Path(tmp)
        machine = 'coco3' if manifest['phase']>=5 else 'coco3h'
        (directory / (machine+'.cfg')).write_text('<mameconfig version="10"><system name="coco3h"><input><port tag=":beckerport" type="CONFIG" mask="1" defvalue="1" value="0"/></input></system></mameconfig>'.replace("coco3h",machine))
        lua = directory / 'probe.lua'
        lua.write_text(probe)
        command = ['mame', machine, '-ext', 'games_master', '-cart', str(ROOT / manifest['rom']),
                   '-ramsize', '512K', '-rompath', str(Path.home() / 'mame/roms'), '-skip_gameinfo',
                   '-video', 'none', '-sound', 'none', '-nothrottle', '-debug', '-debugger', 'none',
                   '-autoboot_delay', '0', '-autoboot_script', str(lua), '-cfg_directory', str(directory),
                   '-nvram_directory', str(directory), '-seconds_to_run', '25']
        result = subprocess.run(command, capture_output=True, text=True, timeout=50,
                                env=dict(os.environ, SDL_AUDIODRIVER='dummy'), cwd=ROOT)
    output = result.stdout+result.stderr
    (WORK / ('mame-negative.log' if negative else 'mame-verify.log')).write_text(output)
    require(result.returncode == 0 and '[LUA ERROR]' not in output and 'assertion failed' not in output,
            'MAME execution failed: '+output[-2000:])
    tag = 'BANKP_NEGATIVE' if negative else 'BANKP'
    line = next((line.split() for line in output.splitlines() if line.split()[:1] == [tag]), None)
    require(line is not None, 'MAME probe did not report '+tag+': '+output[-1500:])
    if negative:
        require(int(line[1]) == 0x11, 'mirror fixture did not reject bank 1 signature')
        return dict(status='pass', boot_error=int(line[1]), bank_signature_rejected=True)
    require(line[1] == 'a500'+b''.join(build_gmc.SIGNATURES).hex()+'15', 'MAME bank signatures differ')
    vblanks, commits, missed, post, pc = map(int, line[2:])
    require(vblanks >= 120 and commits >= 29 and missed == post == 0 and 0xC000 <= pc < 0xE000,
            'MAME runtime counters or PC differ: '+str(line))
    modes = next((line for line in output.splitlines() if line.startswith('BANKP_MODES ')), '')
    for expected in ('MODE ff98 80', 'MODE ff99 1a', 'MODE ff99 7a', 'VOFF ff9d 10', 'VOFF ff9d 00', 'VOFF ff9e 00'):
        require(expected in modes.lower().replace('mode', 'MODE').replace('voff', 'VOFF'), 'MAME missing '+expected)
    print(f'MAME: {vblanks} VBLANKs, {commits} commits, {missed} misses, {post} post-handoff bank writes', flush=True)
    return dict(status='pass', bank_signatures_verified=4, boot_error=0, vblanks=vblanks,
                commits=commits, missed=missed, post_handoff_ff40_writes=post,
                becker_disabled=True, resident_pc=pc, gime_writes_verified=True)


def main():
    receipt = dict(status='running', checks={})
    path = WORK / 'phase1-verification.json'
    try:
        versions = {}
        for binary, option, expression in (('xroar', '--version', r'XRoar 1\.10\b'),
                                            ('mame', '-version', r'^0\.220\b'), ('lwasm', '--version', r'lwasm')):
            result = subprocess.run([binary, option], capture_output=True, text=True, check=True)
            output = result.stdout+result.stderr
            require(re.search(expression, output, re.I), f'{binary} version differs: {output}')
            versions[binary] = output.splitlines()[0]
        manifest = json.loads((ROOT / 'build/bankp-game-manifest.json').read_text())
        original = ROM.read_bytes()
        require(len(original) == 65536, 'ROM must be 65536 bytes')
        require(hashlib.sha256(original).hexdigest() == manifest['rom_sha256'], 'ROM hash differs')
        second = build_gmc.build(compile_assets=False)
        require(ROM.read_bytes() == original, 'deterministic rebuild differs')
        for segment in manifest['segments']:
            require(segment['offset']+segment['bytes'] <= 0x3E00, 'segment crosses readable ceiling')
        signatures = [original[b*16384+0x1FFE:b*16384+0x2000] for b in range(4)]
        require(len(set(signatures)) == 4, 'bank signatures are not distinct')
        for stream in manifest['streams']:
            start = stream['bank']*16384+stream['offset']
            expanded = gmc_zx0.decompress_zx0(original[start:start+stream['bytes']], 8192)
            require(expanded == (WORK / f'{stream["name"]}.raw').read_bytes(), 'ZX0 stream round-trip differs')
        receipt.update(rom_sha256=manifest['rom_sha256'], versions=versions, banks=manifest['banks'])
        receipt['checks']['offline'] = dict(status='pass', deterministic_rebuild=True, rom_size=65536,
            readable_bank_ceiling=0x3DFF, distinct_bank_signatures=4, zx0_round_trips=len(manifest['streams']))
        receipt['checks']['xroar_cold_autorun'] = verify_xroar_autorun(manifest)
        receipt['checks']['xroar'] = verify_xroar(manifest)
        receipt['checks']['mame'] = verify_mame(manifest)
        negative = build_gmc.build(ff44=True, compile_assets=False)
        receipt['checks']['mame_ff44_negative'] = verify_mame(negative, True)
        receipt['status'] = 'pass'
    except Exception as error:
        receipt.update(status='fail', error=str(error))
        raise
    finally:
        path.write_text(json.dumps(receipt, indent=2)+'\n')
    print(f'PASS: {path}', flush=True)


if __name__ == '__main__':
    main()



