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
PHASE3_ASSETS = ROOT / 'build/phase3-assets'
BUILD_PHASE = 1
VISITOR_TEST_BOOT = False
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
                    *(['-DPHASE2'] if BUILD_PHASE >= 2 else []),
                    *(['-DPHASE3'] if BUILD_PHASE >= 3 else []),
                    *(['-DPHASE6'] if BUILD_PHASE == 6 else []),
                    *(['-DPHASE5', f'-I{ROOT}/src/audio', f'-I{ROOT}/build/phase4-audio'] if BUILD_PHASE >= 5 else []),
                    *(['-DVISITOR_TEST_BOOT'] if VISITOR_TEST_BOOT and name == 'gameplay' else []),
                    f'-I{PHASE2_ASSETS}', f'-I{PHASE3_ASSETS}',
                    f'--map={base}.map', f'--symbol-dump={base}.sym',
                    f'--output={base}.bin', str((WORK if name == 'strip' else SOURCE) / f'{name}.s')], check=True)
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


def build(ff44=False, compile_assets=True, phase=1, visitor_test=False):
    global BUILD_PHASE, VISITOR_TEST_BOOT, WORK
    if phase not in (1, 2, 3, 5, 6):
        raise ValueError("phase must be 1, 2, 3, 5 or 6")
    if visitor_test and (phase < 3 or ff44):
        raise ValueError('visitor test requires Phase 3, 5 or 6 and the canonical bank register')
    BUILD_PHASE = phase
    VISITOR_TEST_BOOT = bool(visitor_test)
    WORK = ROOT / ('build/bankp-visitor-test' if visitor_test else 'build/bankp-game')
    if phase >= 5 and ff44:
        WORK = ROOT/'build/bankp-game-ff44'
    WORK.mkdir(parents=True, exist_ok=True)
    if compile_assets:
        subprocess.run([sys.executable, str(ROOT / 'scripts/compile_phase1_assets.py')], check=True)
    if compile_assets and phase >= 2:
        subprocess.run([sys.executable, str(ROOT / 'scripts/compile_phase2_assets.py')], check=True)
    if compile_assets and phase >= 3:
        subprocess.run([sys.executable, str(ROOT / 'scripts/compile_phase3_assets.py')], check=True)
    (WORK / 'rows.inc').write_text(''.join(
        f'        fcb ${8+y//15:02X}\n        fdb ${0xA000+(y%15)*544:04X},${0x2000+(y+56)*128+8:04X}\n'
        for y in range(168)))
    (WORK / 'blast.inc').write_text('\n'.join(
        '        pulu d,x,y\n        pshs d,x,y' + ('\n        leau -12,u' if i < 17 else '')
        for i in range(18)) + '\n')
    if phase >= 2:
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
    if phase >= 3:
        # Derived runtime cache: three complete 2,688-byte poses per RAM page.
        # No extra ROM graphics streams; leave all staging, screen and code owners intact.
        cache_pages = [*range(0x1E,0x24),0x2A,0x2B,0x28,0x29,*range(0x31,0x34),0x35,0x36,0x37,*range(0x39,0x3E),0x14,0x15,0x17,0x18,0x19,0x1A,0x1B,0x30,0x25,0x26]
        sprite_count = json.loads((PHASE3_ASSETS/'compile-manifest.json').read_text())['sprite_count']
        assert len(cache_pages) == 31 and sprite_count <= 101, 'runtime sprite cache capacity exceeded'
        # Exact duplicate images share an expanded slot. The four new native
        # customer poses reuse slots whose public IDs now alias their originals.
        assets=json.loads((ROOT/'assets/arcade/phase2-sprites.json').read_text())['sprites']+json.loads((ROOT/'assets/arcade/phase3-assets.json').read_text())['sprites']
        # Stable aliases precede their consumers, so expansion never reads an
        # overwritten source. Reclaim all eight exact duplicates, not four.
        cache_slots=[];seen={}
        for asset in assets:
            key=asset['pixels']
            if key not in seen:seen[key]=len(seen)
            cache_slots.append(seen[key])
        assert max(cache_slots)<len(cache_pages)*3
        poster_slot=-1
        poster_offset=0x1000
        (WORK/'phase3_poster_cache.inc').write_text(
            'PHASE3_POSTER_CACHE_PAGE equ $27\n'
            'PHASE3_POSTER_CACHE_ADDR equ $B000\n'
            'PHASE3_POSTER_BUILD_ADDR equ $3000\n')
        animations=json.loads((ROOT/'assets/arcade/phase3-animations.json').read_text())
        bomb=next(a for a in animations['animations'] if a['id']=='bomb-burning-fuse')
        bomb_id=bomb['base_sprite_id'];fuse_x,fuse_y=bomb['overlay_position']
        assert fuse_x%2==0, 'fuse must align to a 4bpp byte'
        fuse_address=0x2000+cache_slots[bomb_id]%3*2688+fuse_y*24+fuse_x//2
        (WORK/'phase3_fuse_cache.inc').write_text(
            f'BOMB_CACHE_PAGE equ ${cache_pages[cache_slots[bomb_id]//3]:02X}\n'
            f'BOMB_CACHE_ADDR equ ${fuse_address:04X}\n'
            f'BOMB_FUSE_X_BYTES equ {fuse_x//2}\n')
        (WORK/'phase3_expanded.inc').write_text('PHASE3_EXPANDED_TABLE\n'+''.join(
            f'        fcb ${cache_pages[cache_slots[i]//3]:02X}\n        fdb ${0xA000+cache_slots[i]%3*2688:04X}\n'
            for i in range(sprite_count)))
        (WORK/'phase3_shutter_expanded.inc').write_text('PHASE3_EXPANDED_TABLE\n'+''.join(
            f'        fcb ${cache_pages[cache_slots[i]//3]:02X}\n        fdb ${0xA000+cache_slots[i]%3*2688:04X}\n'
            for i in range(14)))
        if phase >= 5:
            import phase5_assets as layout
            import compile_phase4_audio as audio
            strip_rows, strip_pages = layout.strip(WORK, ASSETS)
            layout.screens(WORK, PHASE3_ASSETS)
            (WORK/'phase5_solid.inc').write_text(''.join(
                f'        std {i},x\n' for i in range(-16,16,2)))
            (WORK/'phase5_row.inc').write_text(''.join(
                f'        pulu d,y\n        std {i},x\n        sty {i+2},x\n' for i in range(0,112,4)))
            sliver, _ = assemble('strip')
            catalog = json.loads((PHASE3_ASSETS/'compile-manifest.json').read_text())
            visual = layout.prepare(WORK, [(p['file'][:-4],p['physical_page'],
                (PHASE3_ASSETS/p['file']).read_bytes()) for p in catalog['pages']] +
                [('gameplay_chrome_p0',0x24,(ASSETS/'gameplay_chrome_p0.bin').read_bytes())],
                catalog, cache_pages, cache_slots, strip_pages, sliver)
            # Middle chrome pages are identical. Preserve one copy for the
            # complete Phase 3 source, including the hidden side decoration.
            middle = (ASSETS/'gameplay_chrome_p1.bin').read_bytes()
            assert middle == (ASSETS/'gameplay_chrome_p2.bin').read_bytes()
            visual.append(('chrome_middle',0x11,middle))
            cues, tracks = audio.compile_audio()
            mixer, ms = assemble('phase5_audio')
            wave = b''.join(data for _,data,_ in tracks.values())
            assert len(wave) == cues['raw'] <= 0x3800 and len(mixer) <= 0x800
            wave = (wave.ljust(0x3800,b'\0')+mixer).ljust(16384,b'\0')
            owners = {}
            for role, group in [('ring',range(8)), ('strip',range(8,8+len(strip_pages))),
                    ('audio',[18,19]), ('sprite',cache_pages), ('effects',[22]), ('HUD',[28,29]),
                    ('chrome',[17,36,39]), ('screens',range(44,48)), ('gameplay',[52]),
                    ('low',[56]), ('resident',[62]), ('core',[63])]:
                for page in group:
                    assert page not in owners, (role,page,owners.get(page))
                    owners[page] = role
            owners = [owners.get(i,'free') for i in range(64)]
        gameplay, gs = assemble('gameplay')
        (WORK/'phase3_game.inc').write_text(''.join(
            f'{name.upper()} equ ${gs[name]:04X}\n' for name in (('game_init','game_update','p3_new_game','game_reset_round','game_screen') if phase==6 else ('game_init','game_update'))))
        if phase == 6:
            import phase6_assets
            tiles, frames = phase6_assets.compile_cards(WORK)
            menu, menus = assemble('menu')
            assert len(menu) <= 8192
            for p in (15,16):
                assert owners[p]=='free'
                owners[p]='menu' if p==15 else 'tiles'
        core, cs = assemble('core')
        assert cs['core_used_end'] < 0xFEF4, 'core overlaps FIRQ trampoline'
        exports = [k for k in cs if k.startswith('PHASE3_') or k in ('lifecycle_refresh','hud_phase3_draw','hud_phase3_strip')]
        (WORK/'phase3_core.inc').write_text(''.join(f'{k.upper()} equ ${cs[k]:04X}\n' for k in exports))
        resident, rs = assemble('main')
        assert rs['resident_end'] < rs['P3_FIRQ_VECTOR'], 'resident overlaps FIRQ vector'
        assert gs['gameplay_used_end'] < 0xFEF4, 'gameplay overlaps FIRQ trampoline'
        assert gs['gameplay_used_end'] < 0xFE00, 'gameplay overlaps fixed physical-$3F vector page'
    elif phase == 2:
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
    if phase >= 3:
        inputs = [item for item in inputs if item[1] != 0x27]
        catalog = json.loads((PHASE3_ASSETS / 'compile-manifest.json').read_text())
        inputs += [(Path(p['file']).stem, p['physical_page'],
                    (PHASE3_ASSETS / p['file']).read_bytes()) for p in catalog['pages']]
        inputs += [('gameplay', 0x34, gameplay)]
    if phase >= 5:
        inputs = inputs[:3]+visual+[('audio0',18,wave[:8192]),('audio1',19,wave[8192:]),
            ('resident',40,resident),('core',41,core),('gameplay',52,gameplay)]
        if phase == 6:
            inputs.extend([('menu_tiles',16,tiles),('menu',15,menu.ljust(8192,b'\0'))])
        assert len(set(p for _,p,_ in inputs)) == len(inputs)
    assert all(page < 0x3C for _, page, _ in inputs), 'TY=0 staging page overlaps cartridge'
    streams = []
    for i,(name, page, raw) in enumerate(inputs):
        prefix = b''.join(d for _,_,d in inputs[max(3,i-3):i]) if phase==6 else b''
        compressed = gmc_zx0.compress_zx0(raw, prefix=prefix)
        assert gmc_zx0.decompress_zx0(compressed, len(raw), prefix=prefix) == raw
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
    packing_order=list(enumerate(streams))
    if phase>=2:packing_order.sort(key=lambda pair:(-pair[1]['bytes'],pair[0]))
    if phase>=3:
        # Keep both sides of every signature hole available. A crossing large
        # stream must not permanently abandon a tail that smaller streams fit.
        spans=[[b, len(bootstrap) if b==0 else 0, 0x1FFE] for b in range(4)]
        spans += [[b,0x2000,0x3DFF] for b in range(4)]
        # Tight builds can leave enough total space while best-fit fragments
        # the eight signature-separated spans. Solve a deterministic subset
        # partition instead; every stream remains whole and below $3DFF.
        import random
        rng=random.Random(0)
        span_order=sorted(range(8),key=lambda k:-(spans[k][2]-spans[k][1]))
        if phase>=5: print('Occupied:',len(bootstrap)+8+sum(s['bytes'] for s in streams),flush=True)
        assignment=None
        for attempt in range(4096):
            remaining=list(range(len(packing_order)));candidate={}
            rng.shuffle(remaining)
            for si in span_order:
                capacity=spans[si][2]-spans[si][1]
                rows=[1];mask=(1<<(capacity+1))-1
                for ri in remaining:
                    rows.append((rows[-1]|(rows[-1]<<packing_order[ri][1]['bytes']))&mask)
                value=rows[-1].bit_length()-1;chosen=[]
                for k in range(len(remaining)-1,-1,-1):
                    size=packing_order[remaining[k]][1]['bytes']
                    can_skip=bool(rows[k]>>value&1)
                    can_take=value>=size and bool(rows[k]>>(value-size)&1)
                    if can_take and (not can_skip or rng.getrandbits(1)):
                        chosen.append(remaining[k]);value-=size
                for ri in chosen:candidate[ri]=si
                remaining=[ri for ri in remaining if ri not in candidate]
            if not remaining:
                assignment=candidate
                break
        assert assignment is not None,'compressed streams exceed four readable GMC spans'
    for packing_index,(i, s) in enumerate(packing_order):
        def placement(bank):
            offset = offsets[bank]
            if offset < 0x2000 and offset+s['bytes'] > 0x1FFE:
                offset = 0x2000
            return offset
        candidates = [(i + 1) % 4] if phase == 1 else sorted(range(4), key=lambda b: offsets[b])
        if phase>=3:
            span=spans[assignment[packing_index]]
            assert span[1]+s['bytes']<=span[2]
            bank=span[0] if span is not None else None
        else:
            bank = next((b for b in candidates if placement(b)+s['bytes'] <= 0x3DFF), None)
        assert bank is not None, 'compressed streams exceed four readable GMC banks'
        offset = span[1] if phase>=3 else placement(bank)
        s.update(bank=bank, offset=offset, end=offset+s['bytes']-1)
        offsets[bank] = max(offsets[bank],offset+s['bytes'])
        if phase>=3:span[1]=offset+s['bytes']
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
    if visitor_test:
        path = ROOT / 'build/bankp-visitor-test.rom'
        manifest_path = ROOT / 'build/bankp-visitor-test-manifest.json'
    else:
        suffix = '-ff44' if ff44 else ''
        path = ROOT / f'build/bankp-game{suffix}.rom'
        manifest_path = ROOT / f'build/bankp-game{suffix}-manifest.json'
    path.write_bytes(image)
    relocated = {k: v-bs['loader_start']+0x300 for k, v in bs.items()
                 if bs['loader_start'] <= v < bs['loader_end']}
    manifest = dict(phase=phase, rom=str(path.relative_to(ROOT)), rom_size=len(image),
                    rom_sha256=hashlib.sha256(image).hexdigest(), bank_size=16384,
                    readable_bank_bytes=0x3E00, banks=banks, streams=streams, segments=segments,
                    symbols=dict(boot=bs, loader=relocated, resident=rs, core=cs), ff44_mirror=ff44,
                    checksum_algorithm='Fletcher-16/modulo-255')
    if visitor_test:
        manifest['visitor_test'] = True
    if phase >= 3:
        manifest['symbols']['gameplay'] = gs
        manifest['runtime_sprite_cache'] = dict(pages=cache_pages, poses=sprite_count, slots=cache_slots, bytes_per_pose=2688, source='lossless Phase 3 base/patch reconstruction at startup; exact duplicate aliases')
        manifest['runtime_sprite_cache']['poster_cache'] = dict(slot=poster_slot,
            page=0x27,address=0xB000,bytes=12*256)
    if phase >= 5:
        manifest.update(audio=cues, ram_pages=owners, strip_rows=strip_rows)
        manifest['symbols']['audio'] = ms
        manifest['runtime_sprite_cache']['source'] = 'palette, reflection and sparse XOR'
    if phase==6:
        manifest['symbols']['menu']=menus
        manifest['cards']=frames
    manifest_path.write_text(json.dumps(manifest, indent=2)+'\n')
    print(f'{path.name}: {manifest["rom_sha256"]}', flush=True)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ff44-mirror', action='store_true')
    parser.add_argument('--no-compile-assets', action='store_true')
    parser.add_argument('--phase', type=int, choices=(1, 2, 3, 5, 6), default=2)
    parser.add_argument('--visitor-test', action='store_true')
    args = parser.parse_args()
    build(args.ff44_mirror, not args.no_compile_assets, args.phase, args.visitor_test)
