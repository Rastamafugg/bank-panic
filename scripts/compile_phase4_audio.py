"""Capture frames 1..duration become zero-based service ticks. One tick per VBLANK."""
import gzip
import hashlib
import json
from pathlib import Path

from gmc_zx0 import compress_zx0, decompress_zx0

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'assets/arcade/audio'
WORK = ROOT / 'build/phase4-audio'
BASE = 0x4000
SILENT = bytes.fromhex('81009f a100bf c100df e0ff')
ALIASES = {11: 12, 18: 19}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def references():
    manifest = json.loads((SOURCE/'audio-manifest.json').read_text())
    catalog = json.loads((SOURCE/'cue-catalog.json').read_text())
    assert catalog['hardware']['clock_hz'] == manifest['cpu_clock_hz'] == 2578080
    assert len(manifest['captures']) == len(catalog['cues']) == 23
    refs = []
    for i, c in enumerate(manifest['captures']):
        assert c['id'] == catalog['cues'][i]['id'] == i
        assert c['events'] == f'cue-{i:02x}/events.tsv.gz'
        raw = (SOURCE/c['events']).read_bytes()
        assert sha(raw) == c['sha256']
        data = gzip.decompress(raw)
        assert sha(data) == c['uncompressed_sha256']
        rows = data.decode().splitlines()[1:]
        assert len(rows) == c['write_count'] and c['reset_preamble_writes'] == 42
        # Each descriptor targets exactly one of the three independently latched chips.
        chip = catalog['cues'][i]['output_port']
        assert c['active_chips'] == [chip]
        frames = [[] for _ in range(c['duration_frames'])]
        for row in rows[42:]:
            f, _, port, value, _ = row.split()
            assert int(port) == chip and 1 <= int(f) <= len(frames)
            frames[int(f)-1].append(int(value, 16))
        regs = [0, 15, 0, 15, 0, 15, 0, 15]
        timeline = []
        for writes in frames:
            for v in writes:
                if v & 128:
                    r = (v >> 4) & 7
                    regs[r] = (regs[r] & 1008) | (v & 15)
                elif r in (0, 2, 4):
                    regs[r] = (regs[r] & 15) | ((v & 63) << 4)
                else:
                    regs[r] = v & 15
            state = bytearray()
            for r in (0, 2, 4):
                period = min(1023, max(1, round(regs[r]*4000000/2578080)))
                state.extend([128+r*16+(period & 15), period >> 4, 144+r*16+regs[r+1]])
            state.extend([224+(regs[6] & 7), 240+regs[7]])
            timeline.append(bytes(state))
        refs.append(timeline)
    return manifest, refs


def encode(frames, loop, base):
    # 01..7F delay, 81..8B slot+value, 00 stop, 80 absolute jump.
    out = bytearray()
    last = SILENT
    tick = 0
    for t, state in enumerate(frames):
        if state == last and t != loop and t-tick < 127:
            continue
        if t > tick:
            out.append(t-tick)
        if t == loop:
            target = base+len(out)
        for j, v in enumerate(state):
            if v != last[j] or t == loop:
                out.extend([129+j, v])
        tick, last = t, state
    out.append(len(frames)-tick)
    out.extend(b'\x00' if loop is None else b'\x80'+target.to_bytes(2, 'big'))
    return bytes(out)


def roundtrip(data, frames, loop, base):
    state = bytearray(SILENT)
    pos = tick = 0
    looped = False
    while True:
        op = data[pos]
        pos += 1
        if op in (0, 128):
            assert tick == len(frames)
            if loop is None:
                assert op == 0 and pos == len(data)
                return
            assert op == 128 and pos+2 == len(data)
            if looped:
                return
            pos = int.from_bytes(data[pos:], 'big')-base
            tick = loop
            looped = True
        elif op < 128:
            assert frames[tick:tick+op] == [bytes(state)]*op
            tick += op
        else:
            state[op-129] = data[pos]
            pos += 1


def compile_audio():
    WORK.mkdir(parents=True, exist_ok=True)
    source, refs = references()
    streams, entries = {}, []
    addr = BASE
    for i, frames in enumerate(refs):
        key = ALIASES.get(i, i)
        if i != 18:
            assert frames == refs[key]
        c = source['captures'][i]
        loop = 18 if i == 0 else None
        assert c.get('loop_start_frame') == loop
        if key not in streams:
            data = encode(frames, loop, addr)
            # Chip 0 starts noise one capture frame earlier than chip 2.
            # 13 enters a four-byte prefix, 12 enters the common body.
            if key == 19:
                assert refs[18][1:] == refs[19][1:]
                data = bytes([138, refs[19][0][9], 139, refs[19][0][10]]) + data
            packed = compress_zx0(data)
            streams[key] = (addr, data, packed)
            addr += len(data)
        start, data, packed = streams[key]
        offset = 4 if i == 18 else 0
        roundtrip(decompress_zx0(packed, len(data))[offset:], frames, loop, start+offset)
        entries.append(dict(id=i, canonical=key, name=c['name'], source=c['events'],
                            sha256=c['sha256'], frames=len(frames), loop=loop,
                            address=start+offset, entry_offset=offset, raw=len(data), zx0=len(packed),
                            timeline_sha256=sha(b''.join(frames)), roundtrip=True))
    assert addr <= 0x8000
    result = dict(cues=entries, source_hz=source['frame_rate_hz'], source_clock=2578080,
                  target_clock=4000000, raw=addr-BASE, zx0=sum(len(s[2]) for s in streams.values()))
    (WORK/'dispatch.inc').write_text('dispatch fdb '+','.join(str(c['address']) for c in entries)+'\n')
    for key, (_, _, packed) in streams.items():
        (WORK/f'{key:02x}.zx0').write_bytes(packed)
    (WORK/'compile-manifest.json').write_text(json.dumps(result, indent=2)+'\n')
    return result, streams


if __name__ == '__main__':
    compile_audio()
