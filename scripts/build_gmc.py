#!/usr/bin/env python3
"""Build the native four-bank Games Master cartridge (all boot RAM below $3C)."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import gmc_zx0

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/game'
WORK = ROOT / 'build/bankp-game'
ASSETS = ROOT / 'build/phase1-assets'
PHASE2_ASSETS = ROOT / 'build/phase2-assets'
BUILD_PHASE = 1
SIGNATURES = [b'P0', b'P1', b'P2', b'P3']


def checksum(data):
    """Standard Fletcher-16: two modulo-255 sums, second sum most significant."""
    a = b = 0
    for value in data:
        a = (a + value) % 255
        b = (b + a) % 255
    return b * 256 + a


def assemble(name):
    base = WORK / name
    subprocess.run(['lwasm', '-9', '-fraw', f'-I{SOURCE}', f'-I{WORK}', f'-I{ASSETS}',
                    *(['-DPHASE2'] if BUILD_PHASE == 2 else []), f'-I{PHASE2_ASSETS}',
                    f'--map={base}.map', f'--symbol-dump={base}.sym',
                    f'--output={base}.bin', str(SOURCE / f'{name}.s')], check=True)
    symbols = {name: int(value, 16) for name, value in re.findall(
        r'^Symbol: (\w+) .* = ([\da-fA-F]+)$', Path(f'{base}.map').read_text(), re.M)}
    return Path(f'{base}.bin').read_bytes(), symbols


def compile_alpha_blitters():
    """Lower the compiled shutter transparency masks to 6809 row routines.

    No pixel values are duplicated: each routine still reads its art from the
    compiled PAR5 sprite page. Zero nibbles preserve the framebuffer nibble.
    """
    catalog = json.loads((PHASE2_ASSETS/'compile-manifest.json').read_text())
    pages = {p['physical_page']:(PHASE2_ASSETS/p['file']).read_bytes() for p in catalog['pages']}
    masks, tables = {}, []
    for sprite in catalog['sprites'][:14]:
        offset = sprite['offset']-0xA000
        source = pages[sprite['page']][offset:offset+2688]
        indices = []
        for y in range(112):
            mask = bytes((0xF0 if v & 0xF0 else 0) | (15 if v & 15 else 0)
                         for v in source[y*24:(y+1)*24])
            if mask not in masks:
                masks[mask] = len(masks)
            indices.append(masks[mask])
        tables += ['        fcb '+','.join(map(str,indices))]
    assert len(masks) < 128
    lines = ['alpha_mask_table']+tables+['alpha_routine_table',
             '        fdb '+','.join('alpha_mask_'+str(i) for i in range(len(masks)))]
    for mask,index in masks.items():
        lines.append('alpha_mask_'+str(index))
        x = 0
        while x < 24:
            if x+1 < 24 and mask[x:x+2] == b'\xff\xff':
                lines += [f'        ldd {x},u',f'        std {x},x']
                x += 2
                continue
            value = mask[x]
            if value == 255:
                lines += [f'        lda {x},u',f'        sta {x},x']
            elif value:
                lines += [f'        lda {x},x', f'        anda #${255^value:02X}',
                          f'        ora {x},u', f'        sta {x},x']
            x += 1
        lines.append('        rts')
    (WORK/'phase2_alpha.inc').write_text('\n'.join(lines)+'\n')


def build(ff44=False, compile_assets=True, phase=1):
    global BUILD_PHASE
    if phase not in (1, 2):
        raise ValueError("phase must be 1 or 2")
    BUILD_PHASE = phase
    WORK.mkdir(parents=True, exist_ok=True)
    if compile_assets:
        subprocess.run([sys.executable, str(ROOT / 'scripts/compile_phase1_assets.py')], check=True)
    if compile_assets and phase == 2:
        subprocess.run([sys.executable, str(ROOT / 'scripts/compile_phase2_assets.py')], check=True)
    (WORK / 'rows.inc').write_text(''.join(
        f'        fcb ${8+y//15:02X}\n        fdb ${0xA000+(y%15)*544:04X},${0x2000+(y+56)*128+8:04X}\n'
        for y in range(168)))
    (WORK / 'blast.inc').write_text('\n'.join(
        '        pulu d,x,y\n        pshs d,x,y' + ('\n        leau -12,u' if i < 17 else '')
        for i in range(18)) + '\n')
    if phase == 2:
        lines = ['copy_clipped_row', '        ldb CLIP_WIDTH', '        lslb',
                 '        ldy #copy_width_table', '        jmp [b,y]', 'copy_width_table',
                 '        fdb ' + ','.join('copy_width_'+str(i) for i in range(25))]
        # Each width has a straight-line word copy and an optional last byte.
        # X and U stay fixed: the caller owns row strides.
        for width in range(25):
            lines.append('copy_width_'+str(width))
            for offset in range(0, width-1, 2):
                lines += [f'        ldd {offset},u', f'        std {offset},x']
            if width % 2:
                lines += [f'        lda {width-1},u', f'        sta {width-1},x']
            lines.append('        rts')
        (WORK / 'phase2_copy.inc').write_text('\n'.join(lines)+'\n')
    if phase == 2:
        compile_alpha_blitters()
        core, cs = assemble('core')
        (WORK/'phase2_core.inc').write_text(''.join(
            f'{name.upper()} equ ${cs[name]:04X}\n' for name in ('alpha_mask_table','alpha_routine_table')))
        resident, rs = assemble('main')
    else:
        resident, rs = assemble('main')
        core, cs = assemble('core')
    assert len(resident) == len(core) == 8192
    inputs = [(f'loading_page_{i}', 4+i, (ASSETS / f'loading_page_{i}.bin').read_bytes()) for i in range(3)]
    inputs += [(f'hallway_strip_p{i:02}', 8+i, (ASSETS / f'hallway_strip_p{i:02}.bin').read_bytes()) for i in range(12)]
    inputs += [(f'gameplay_chrome_p{i}', 0x24+i, (ASSETS / f'gameplay_chrome_p{i}.bin').read_bytes()) for i in range(4)]
    inputs += [('resident', 0x28, resident), ('core', 0x29, core)]
    if phase == 2:
        catalog = json.loads((PHASE2_ASSETS / 'compile-manifest.json').read_text())
        inputs += [(Path(p['file']).stem, p['physical_page'],
                    (PHASE2_ASSETS / p['file']).read_bytes()) for p in catalog['pages']]
    streams = []
    for name, page, raw in inputs:
        compressed = gmc_zx0.compress_zx0(raw)
        assert gmc_zx0.decompress_zx0(compressed, len(raw)) == raw
        (WORK / f'{name}.raw').write_bytes(raw)
        (WORK / f'{name}.zx0').write_bytes(compressed)
        streams.append(dict(name=name, page=page, raw_bytes=len(raw), bytes=len(compressed),
                            checksum=checksum(raw), sha256=hashlib.sha256(raw).hexdigest()))
    def stream_table():
        lines = [f'BANK_SELECT equ ${0xFF44 if ff44 else 0xFF40:04X}',
                 f'BOOT_STREAM_COUNT equ {len(streams)}', 'bank_signatures',
                 '        fcb ' + ','.join(str(b) for sig in SIGNATURES for b in sig), 'boot_stream_table']
        for s in streams:
            lines += [f'        fcb {s.get("bank", 0)},${s["page"]:02X}',
                      f'        fdb ${0xC000+s.get("offset", 0):04X},${0xC000+s.get("offset", 0)+s["bytes"]:04X},${s["checksum"]:04X}']
        (WORK / 'streams.inc').write_text('\n'.join(lines) + '\n')
    stream_table()
    bootstrap, bs = assemble('gmc_bootstrap')
    assert len(bootstrap) < 0x1FFE
    offsets = [len(bootstrap), 0, 0, 0]
    segments = [dict(bank=0, name='bootstrap', offset=0, bytes=len(bootstrap))]
    # Spread streams across all banks, keeping the reserved signature hole clear.
    for i, s in enumerate(streams):
        def placement(bank):
            offset = offsets[bank]
            if offset < 0x2000 and offset+s['bytes'] > 0x1FFE:
                offset = 0x2000
            return offset
        candidates = [(i + 1) % 4] if phase == 1 else sorted(range(4), key=lambda b: offsets[b])
        bank = next((b for b in candidates if placement(b)+s['bytes'] <= 0x3E00), None)
        assert bank is not None, 'compressed streams exceed four readable GMC banks'
        offset = placement(bank)
        s.update(bank=bank, offset=offset, end=offset+s['bytes']-1)
        offsets[bank] = offset+s['bytes']
        segments.append(dict(bank=bank, name=s['name'], offset=offset, bytes=s['bytes']))
    stream_table()
    final_bootstrap, bs = assemble('gmc_bootstrap')
    assert len(final_bootstrap) == len(bootstrap)
    image = bytearray(b'\xFF' * 65536)
    image[:len(final_bootstrap)] = final_bootstrap
    for s in streams:
        start = s['bank']*16384+s['offset']
        image[start:start+s['bytes']] = (WORK / f'{s["name"]}.zx0').read_bytes()
    banks = []
    for bank in range(4):
        start = bank*16384+0x1FFE
        image[start:start+2] = SIGNATURES[bank]
        segments.append(dict(bank=bank, name='signature', offset=0x1FFE, bytes=2))
        own = [s for s in segments if s['bank'] == bank]
        banks.append(dict(bank=bank, bytes=sum(s['bytes'] for s in own),
                          highest_offset=max(s['offset']+s['bytes']-1 for s in own),
                          signature=SIGNATURES[bank].hex()))
    suffix = '-ff44' if ff44 else ''
    path = ROOT / f'build/bankp-game{suffix}.rom'
    path.write_bytes(image)
    relocated = {k: v-bs['loader_start']+0x300 for k, v in bs.items()
                 if bs['loader_start'] <= v < bs['loader_end']}
    manifest = dict(phase=phase, rom=str(path.relative_to(ROOT)), rom_size=len(image),
                    rom_sha256=hashlib.sha256(image).hexdigest(), bank_size=16384,
                    readable_bank_bytes=0x3E00, banks=banks, streams=streams, segments=segments,
                    symbols=dict(boot=bs, loader=relocated, resident=rs, core=cs), ff44_mirror=ff44,
                    checksum_algorithm='Fletcher-16/modulo-255')
    (ROOT / f'build/bankp-game{suffix}-manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    print(f'{path.name}: {manifest["rom_sha256"]}', flush=True)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ff44-mirror', action='store_true')
    parser.add_argument('--no-compile-assets', action='store_true')
    parser.add_argument('--phase', type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    build(args.ff44_mirror, not args.no_compile_assets, args.phase)
