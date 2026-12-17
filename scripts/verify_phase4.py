"""Phase 4 emulator gates. Compare each service tick to the capture-derived oracle."""
import array
import json
import math
import os
import re
import socket
import subprocess
import tempfile
import wave
from pathlib import Path

from build_phase4_audio import OUT, ROM, NEG, build
from compile_phase4_audio import WORK, ROOT, references, sha
from verify_phase1 import GdbRemote

RESET_SHADOW = bytes.fromhex('ffff9f ffffbf ffffdf ffff')
PROOF = bytes.fromhex('a500503050315032503316')


def xroar(s, audio=False):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    args = ['xroar', '-ui', 'null', '-machine', 'coco3', '-ram', '512', '-ram-init', 'random',
            '-cart-type', 'gmc', '-cart-rom', str(ROM), '-cart-autorun', '-gdb', '-gdb-ip',
            '127.0.0.1', '-gdb-port', str(port), '-trace-timing']
    if audio:
        args += ['-ao', 'sdl', '-ao-format', 's16le', '-ao-rate', '48000', '-ao-channels', '2',
                 '-ratelimit']
    else:
        args += ['-ao', 'null', '-no-ratelimit']
    for a in (0xff40, 0xff41, 0xffdf, 0xff01, 0xff03, 0xff23):
        args += ['-trap', f'write={a:#x}', '-trap-range', '1-', '-trap-trace-n', '1']
    for label in ('service', 'done'):
        args += ['-trap', f'pc={s[label]:#x}', '-trap-range', '1-', '-trap-trace-n', '1']
    log = OUT/('audio.log' if audio else 'trace.log')
    with log.open('wb') as f:
        proc = subprocess.Popen(args, stdout=f, stderr=subprocess.STDOUT,
            env=dict(os.environ, SDL_AUDIODRIVER='disk', SDL_DISKAUDIOFILE=str(OUT/'pcm.raw')))
    try:
        g = GdbRemote(port, proc)
        g.command('?')
        g.point(s['ready'])
        g.point(s['halt'])
        g.stop_at(s['ready'])
        assert g.read(0, 11) == PROOF
        idle = int.from_bytes(g.read(32, 2), "big")
        g.point(s['ready'], False)
        g.point(s['done'])
        g.write(71, bytes([1]))
        expected, stats = exercise(g, audio)
        stats["idle_ticks_before_test"] = idle
        expected = [b""]*idle + expected
        # Flush the trace through the final tested tick with idle services.
        for _ in range(60):
            assert g.command("c").startswith("S")
        g.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    return audit(log, s, expected, stats, audio)


def mame(s, negative=False):
    wav = OUT/'phase4-mame.wav'
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        d = Path(temp)
        (d/'coco3.cfg').write_text('<mameconfig version="10"><system name="coco3"><input>'
            '<port tag=":beckerport" type="CONFIG" mask="1" defvalue="1" value="0"/>'
            '</input></system></mameconfig>')
        lua = d/'probe.lua'
        lua.write_text(f"local negative={str(negative).lower()}\nlocal halt={s['halt']}\n"+
                       (ROOT/'src/audio/probe.lua').read_text())
        cmd = ['mame', 'coco3', '-ext', 'games_master', '-cart', str(NEG if negative else ROM),
               '-ramsize', '512K', '-rompath', str(Path.home()/'mame/roms'), '-skip_gameinfo',
               '-video', 'none', '-nothrottle', '-debug', '-debugger', 'none',
               '-autoboot_delay', '0', '-autoboot_script', str(lua), '-cfg_directory', temp,
               '-nvram_directory', temp, '-snapshot_directory', str(OUT), '-seconds_to_run',
               '5' if negative else '10']
        if not negative:
            cmd += ['-wavwrite', str(wav)]
        r = subprocess.run(cmd, env=dict(os.environ, SDL_AUDIODRIVER='dummy'), timeout=45,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log = r.stdout
    (OUT/('negative.log' if negative else 'mame.log')).write_text(log)
    assert not r.returncode and 'LUA ERROR' not in log and 'assertion failed' not in log, log[-800:]
    if negative:
        assert 'NEGATIVE 17' in log
        return 17
    assert 'BOOT '+PROOF.hex() in log and 'HANDOFF' in log and 'BANK ' not in log.split('HANDOFF')[1]
    assert all('KEY '+k in log for k in ('PLAY', 'OVERLAP', 'STOP'))
    writes = [(int(v, 16), int(t)) for v, t in re.findall(r'^PSG (\w\w) (\d+)', log, re.M)]
    assert bytes(x[0] for x in writes[:8]) == bytes.fromhex('9fbfdfff')*2
    gap = min(b[1]-a[1] for a, b in zip(writes, writes[1:]))
    assert gap >= 15
    # P at frame 10, preset 1 at 60, stop at 180. Compare the physical
    # key path independently of XRoar's command mailbox.
    _, refs = references()
    old = RESET_SHADOW
    expected = bytearray()
    for tick in range(171):
        states = [None]*4
        if tick < 50:
            states[0] = refs[1][tick]
        elif tick < 170:
            states[0] = refs[0][tick-50]
            if tick-50 < len(refs[5]):
                states[1] = refs[5][tick-50]
        old, changes, _ = mix(states, old)
        expected.extend(changes)
    assert bytes(x[0] for x in writes[8:]) == expected
    return dict(register_trace_equal=True, machine='coco3', becker=False, signatures=4, post_handoff_bank_writes=0,
                keyboard=['D', 'P', '1', 'S'], psg_writes=len(writes), min_gap_cycles=gap,
                min_gap_us=gap*8/14.31818, wav=signal(wav))


def signal(path):
    with wave.open(str(path), 'rb') as w:
        assert w.getsampwidth() == 2
        samples = array.array('h', w.readframes(w.getnframes()))
        rate = w.getframerate()
        stride = rate*w.getnchannels()//10
    peak = max(map(abs, samples))
    rms = math.sqrt(sum(x*x for x in samples)/len(samples))
    # Reject digital silence, DC, and a recording containing only a boot click.
    windows = [samples[i:i+stride:2] for i in range(0, len(samples), stride)]
    active = sum(max(v)-min(v) > 200 for v in windows)
    assert 100 < peak < 32767 and rms > 20 and active >= 10, (peak, rms, active)
    return dict(path=str(path.relative_to(ROOT)), rate=rate, peak=peak, rms=rms,
                active_100ms_windows=active, clipping_samples=0, sha256=sha(path.read_bytes()))


def mix(states, old):
    # Independent highest-priority audible owner search for every channel.
    owners = [next((i for i in reversed(range(4)) if states[i] and
                    states[i][j] & 15 != 15), -1) for j in (2, 5, 8, 10)]
    n = owners[3]
    if n >= 0 and states[n][9] & 3 == 3:
        if owners[2] > n:
            owners[3] = -1
        else:
            owners[2] = n
    new = bytearray(old)
    writes = bytearray()
    for voice, owner in enumerate(owners):
        start = voice*3
        end = min(start+2, 10)
        if owner < 0:
            new[end] |= 15
        else:
            new[start:end+1] = states[owner][start:end+1]
        if new[start:end] != old[start:end]:
            writes.append(new[start])
            if voice < 3 and new[start+1] != old[start+1]:
                writes.append(new[start+1])
        if new[end] != old[end]:
            writes.append(new[end])
    return new, bytes(writes), owners


def exercise(g, audio):
    _, refs = references()
    expected = []
    old = RESET_SHADOW
    previous = [-1]*4
    tracks = [None]*4
    steals = [0]*4
    restores = [0]*4
    presets = [[0, 5], [0, 16], [0, 21], [0, 12, 14, 19], [0, 13]]

    def run(cmd, count):
        nonlocal tracks, old, previous
        if not cmd:
            pass  # Already seeded a synthetic hardware fixture.
        elif cmd == 255:
            tracks = [None]*4
        elif cmd >= 128:
            cues = presets[cmd-128]
            tracks = [(i, 0) for i in cues]+[None]*(4-len(cues))
        else:
            tracks[cmd >> 5] = ((cmd & 31)-1, 0)
        g.write(72, bytes([cmd]))
        for _ in range(count):
            assert g.command('c').startswith('S')
            live = g.read(80, 75)
            states = []
            for i, track in enumerate(tracks):
                state = None
                if track:
                    cue, frame = track
                    if frame == len(refs[cue]) and cue == 0:
                        frame = 18
                    if frame < len(refs[cue]):
                        state = refs[cue][frame]
                        tracks[i] = (cue, frame+1)
                    else:
                        tracks[i] = None
                slot = live[16*i:16*i+16]
                assert bool(slot[0]) == bool(state), (len(expected), i, track, slot.hex())
                assert not state or slot[3:14] == state, (track, state.hex(), slot.hex())
                states.append(state)
            new, writes, owners = mix(states, old)
            assert live[64:] == new, (len(expected), tracks, new.hex(), live[64:].hex())
            for j, (a, b) in enumerate(zip(previous, owners)):
                if b > a >= 0:
                    steals[j] += 1
                if a > b >= 0:
                    restores[j] += 1
            expected.append(writes)
            previous, old = owners, new

    if audio:
        run(1, 45)
        run(38, 100)
        run(131, 100)
        run(255, 1)
    else:
        for i, frames in enumerate(refs):
            run(i+1, len(frames)+(48 if i == 0 else 1))
            run(255, 1)
        for i in range(5):
            run(128+i, 145)
            run(255, 1)
        # Start on live music. Stack two noise requests with different tails.
        run(1, 31)
        run(33+14, 18)
        run(65+6, 140)
        run(255, 1)
        assert sum(steals[:3]) and sum(restores[:3]) and steals[3] and restores[3]
        # No captured cue uses a tone-clocked noise mode. Seed RAM tracks
        # ending on consecutive ticks to exercise both polarities and a
        # higher tone preempting noise, then exact restoration on END.
        g.write(0x100, bytes([0]))
        for control in (0xe3, 0xe7):
            base = bytes.fromhex('81009f a100bf c214d2 e5f2')
            noise = bytes.fromhex('81009f a100bf c518df')+bytes([control, 0xf1])
            top = bytes.fromhex('81009f a100bf c303d3 e0ff')
            for slot, state in enumerate([base, noise, top]):
                duration = 3-slot
                tracks[slot] = (len(refs), 0)
                refs.append([state]*duration)
                g.write(80+16*slot, bytes([1, 0, duration+1])+state)
            run(0, 4)
        assert all(restores)
    return expected, dict(ticks=len(expected), steals=steals, same_tick_returns=restores)


def audit(log, s, expected, stats, audio):
    ticks = 0
    starts, ends, psg, registers, actual = [], [], [], [], []
    handoff = False
    pattern = r'^(\w{4})\|\s+(\w+)\s+.*?\ba=(\w\w) b=(\w\w).*?\bdt=(\d+)$'
    for pc, op, a, b, dt in re.findall(pattern, log.read_text(), re.M):
        ticks += int(dt)
        pc = int(pc, 16)
        if op == 'b7ffdf' and 768 <= pc < 1280:
            handoff = True
        assert not (handoff and op.endswith('ff40'))
        if not handoff and 0xc000 <= pc < 0xc100:
            registers.append((op, int(b if op.startswith('f7') else a, 16)))
        if op == 'b7ff41':
            psg.append(ticks)
            if handoff:
                actual[-1].append(int(a, 16))
        if handoff and pc == s['service']:
            starts.append(ticks)
            actual.append(bytearray())
        if handoff and pc == s['done']:
            ends.append(ticks)
    mute = [('b7ff41', v) for v in [159, 191, 223, 255]]
    assert registers == [('b7ff01', 52), ('f7ff03', 60), ('b7ff23', 52)]+mute+[('b7ff23', 60)]+mute, registers
    assert handoff and len(ends) >= len(expected)
    for i, writes in enumerate(expected):
        assert actual[i] == writes, (i, actual[i].hex(), writes.hex())
    gap = min(b-a for a, b in zip(psg, psg[1:]))
    assert gap >= 120
    peak = max(b-a for a, b in zip(starts, ends))/8
    intervals = [(b-a)/8 for a, b in zip(starts, starts[1:])]
    assert 29000 < min(intervals) <= max(intervals) < 31000, (min(intervals), max(intervals))
    stats.update(signatures=4, post_handoff_bank_writes=0, cold_double_mute=True,
                 psg_writes=len(psg), min_gap_cycles=gap/8, min_gap_us=gap/14.31818,
                 peak_service_cycles=peak, vblank_cycles=[min(intervals), max(intervals)],
                 register_trace_equal=True)
    if audio:
        assert '16-bit signed little-endian, stereo, 48000Hz' in log.read_text()
        path = OUT/'phase4-xroar.wav'
        with wave.open(str(path), 'wb') as w:
            w.setparams((2, 2, 48000, 0, 'NONE', ''))
            w.writeframes((OUT/'pcm.raw').read_bytes())
        stats['wav'] = signal(path)
    else:
        stats.update(synthetic_tone2_noise=['E3', 'E7'], cues=23, one_shots_ended=22, loop_start=18, seam_ticks_checked=48)
    return stats


def verify():
    receipt = OUT/'phase4-verification.json'
    receipt.unlink(missing_ok=True)
    first, _ = build()
    image = ROM.read_bytes()
    result, s = build()
    assert image == ROM.read_bytes() and first == result
    assert json.loads((WORK/'compile-manifest.json').read_text()) == result
    report = dict(rom_sha256=sha(image), deterministic=True, banks=result['banks'],
                  raw=result['raw'], zx0=result['zx0'], offline_roundtrips=len(result['cues']),
                  versions={k: subprocess.check_output([k, opt], text=True, stderr=subprocess.STDOUT)
                            .splitlines()[0] for k, opt in [('xroar', '--version'), ('mame', '-version'),
                                                          ('lwasm', '--version')]})
    report['manifest_sha256'] = sha((WORK/'compile-manifest.json').read_bytes())
    report['ff44_boot_error'] = mame(s, True)
    report['mame'] = mame(s)
    report['xroar_audio'] = xroar(s, True)
    report['xroar'] = xroar(s)
    receipt.write_text(json.dumps(report, indent=2)+'\n')
    print(receipt.read_text())


if __name__ == '__main__':
    verify()
