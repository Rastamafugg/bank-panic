#!/usr/bin/env python3
"""Compile Phase 2 4bpp art, HUD cells, keyboard masks and reference frames.

Run under WSL with Pillow and cc. --check rebuilds and recompresses everything
without writing phase2-assets. Source extraction is a separate explicit step.

Reference API: door_states contains exactly twelve dictionaries. An empty dict
or {"shutter": "closed"} restores that door's authored closed hallway. Use
{"pose": "asset-id"} for a complete captured pose, or {"visitor": "asset-id",
"shutter": "shutter-opening-2"} to place an authentic shutter over a visitor.
"open" aliases open-empty. HUD keys are optional: active_doors is a sequence
of 1-based door IDs; deposits is twelve booleans; warnings is twelve entries
(None preserves chrome, an integer selects the catalog index, or use an ID).
An empty HUD dictionary preserves the authored Phase 1 chrome exactly.
"""
from __future__ import annotations
import argparse
from functools import lru_cache
import json
from pathlib import Path
import sys
from typing import Sequence
import xml.etree.ElementTree as ET

try:
    from .compile_phase1_assets import (Artwork, PAGE, ROOT, FRAME_BYTES, composite,
                                       reference_components, hallway_tables, pack,
                                       properties, integer, require, sha)
    from .gmc_zx0 import compress_zx0, decompress_zx0
except ImportError:
    from compile_phase1_assets import (Artwork, PAGE, ROOT, FRAME_BYTES, composite,
                                      reference_components, hallway_tables, pack,
                                      properties, integer, require, sha)
    from gmc_zx0 import compress_zx0, decompress_zx0

OUT = ROOT / 'build/phase2-assets'
SPRITES = ROOT / 'assets/arcade/phase2-sprites.json'
KEYBINDS = ROOT / 'tiled/screens/coco-keybinds.tmx'


def asset_bytes(asset):
    pixels = bytes.fromhex(asset['pixels'])
    require(len(pixels) == asset['width'] * asset['height'], f"{asset['id']}: dimensions differ")
    require(asset['width'] % 2 == 0 and all(p < 16 for p in pixels), 'invalid 4bpp sprite')
    return pack(pixels)


class Design:
    def __init__(self):
        self.art = Artwork()
        self.chrome, self.strip = reference_components(self.art)
        _, self.slots = hallway_tables(self.art)
        self.catalog = json.loads(self.art.read(SPRITES))
        require(self.catalog['schema'] == 'bankp-phase2-sprites-v1', 'invalid Phase 2 schema')
        require(self.catalog['slot'] == [48, 112], 'unexpected sprite slot geometry')
        self.sprites = {a['id']: a for a in self.catalog['sprites']}
        self.hud = self.catalog['hud']
        all_assets = self.catalog['sprites'] + self.hud['numbers'] + self.hud['boxes'] + self.hud['warnings']
        require(len({a['id'] for a in all_assets}) == len(all_assets), 'duplicate asset IDs')
        self.assets = {a['id']: a for a in all_assets}
        self.packed = {key: asset_bytes(a) for key, a in self.assets.items()}
        self.validate_tile_pixels(all_assets)
        regions = {o.get('name'): o for o in self.art.group('gameplay', 'UI Regions').findall('object')}
        require(tuple(integer(regions['door-bar'], k) for k in ('x', 'y', 'width', 'height')) == (16, 24, 224, 28),
                'gameplay door-bar geometry differs')
        require(self.hud['x_bytes'] == [8, 16, 24, 32, 40, 48, 72, 80, 88, 96, 104, 112],
                'HUD door column positions differ')
        self.input_records = self.keyboard()

    def validate_tile_pixels(self, assets):
        """Independently reconstruct every capture/ROM grid with authored TSX art."""
        sets = self.art.maps['gameplay'][1]
        for asset in assets:
            width, height = asset['width'], asset['height']
            pixels = bytearray(width * height)
            for layer in asset['layers']:
                region, opaque = layer['region'], layer['opaque']
                columns, rows = layer['grid']
                require(rows * 8 == height and len(layer['codes']) == columns * rows == len(layer['attributes']),
                        'invalid source tile grid')
                require(len(layer['vram_addresses']) == columns * rows, 'missing tile provenance')
                fg = region == 'gfx1'
                require(region in ('gfx1', 'gfx2'), 'unknown ROM graphics region')
                first = (1 if fg else 65537) + (32768 if opaque else 0)
                for i, (code, attr) in enumerate(zip(layer['codes'], layer['attributes'])):
                    require(0 <= code < (1024 if fg else 2048) and 0 <= attr < 256, 'invalid ROM tile reference')
                    group = attr >> (3 if fg else 4)
                    gid = first + group * (1024 if fg else 2048) + code
                    if attr & (4 if fg else 8):
                        gid |= 0x80000000
                    tile = self.art.tile(gid, sets)
                    for yy in range(8):
                        for xx in range(8):
                            x = i % columns * 8 + xx - layer.get('source_x_offset', 0)
                            y = i // columns * 8 + yy
                            value = tile[yy * 8 + xx]
                            if value is not None and 0 <= x < width:
                                pixels[y * width + x] = value
            require(pixels == bytes.fromhex(asset['pixels']), f"{asset['id']}: ROM grid/CoCo atlas pixels disagree")

    def keyboard(self):
        root = ET.fromstring(self.art.read(KEYBINDS))
        group = root.find("objectgroup[@name='Key Bindings']")
        require(group is not None, 'missing Key Bindings')
        values = {o.get('name'): properties(o)['value'] for o in group.findall('object')}
        # CoCo keyboard electrical matrix: PA0..PA6 are active-low row
        # inputs at $FF00; PB0..PB7 active-low column outputs at $FF02.
        # Rows: @ABCDEFG / HIJKLMNO / PQRSTUVW / XYZ,up,down,left,right,space.
        matrix = {'LEFT': (3, 5), 'RIGHT': (3, 6), 'A': (0, 1), 'S': (2, 3), 'D': (0, 4)}
        records = []
        for action, obj in [('LEFT', 'left-scroll'), ('RIGHT', 'right-scroll'),
                            ('SHOOT_LEFT', 'shoot-left-door'), ('SHOOT_CENTER', 'shoot-center'),
                            ('SHOOT_RIGHT', 'shoot-right-door')]:
            key = values[obj]
            require(key in matrix, f'unsupported physical keyboard binding: {key}')
            row, column = matrix[key]
            records.append({'action': action, 'key': key, 'row': row, 'column': column,
                            'row_mask': 1 << row, 'column_select': 255 ^ (1 << column)})
        return records


@lru_cache(maxsize=1)
def _design():
    return Design()


def _states(design, door_states, hud_state):
    require(len(door_states) == 12 and all(isinstance(s, dict) for s in door_states), 'expected twelve door dictionaries')
    require(isinstance(hud_state, dict) and not set(hud_state) - {'active_doors', 'deposits', 'warnings'}, 'invalid HUD keys')
    resolved = []
    for state in door_states:
        require(not set(state) - {'pose', 'visitor', 'shutter'}, 'invalid door-state keys')
        require(not ('pose' in state and ('visitor' in state or 'shutter' in state)), 'pose cannot be combined with visitor/shutter')
        if 'pose' in state:
            require(state['pose'] in design.sprites, 'unknown pose')
            resolved.append([] if state['pose'] in ('closed', 'shutter-closing-5') else [(state['pose'], False)])
            continue
        shutter = state.get('shutter', 'open' if state.get('visitor') else 'closed')
        if shutter in ('closed', 'shutter-closing-5'):
            resolved.append([])
            continue
        shutter = 'open-empty' if shutter == 'open' else shutter
        require(shutter in design.sprites and (shutter.startswith('shutter-') or shutter == 'open-empty'), 'unknown shutter')
        visitor = state.get('visitor')
        layers = [('open-empty', False)]
        if visitor:
            require(visitor in design.catalog['visitor_poses'], 'unknown visitor/effect')
            layers.append((visitor, False))
        layers.append((shutter, bool(visitor)))
        resolved.append(layers)
    hud = []
    if 'active_doors' in hud_state:
        active = hud_state['active_doors']
        require(all(type(d) is int and 1 <= d <= 12 for d in active), 'active_doors must contain IDs 1..12')
        for i, x in enumerate(design.hud['x_bytes']):
            hud.append((f"number-{i + 1:02}-{'active' if i + 1 in active else 'normal'}", x, design.hud['number_y']))
    if 'deposits' in hud_state:
        deposits = hud_state['deposits']
        require(len(deposits) == 12 and all(type(v) is bool for v in deposits), 'deposits must contain twelve booleans')
        for i, x in enumerate(design.hud['x_bytes']):
            hud.append(('box-deposit' if deposits[i] else 'box-empty', x, design.hud['box_y']))
    if 'warnings' in hud_state:
        warnings = hud_state['warnings']
        require(len(warnings) == 12, 'warnings must contain twelve cell IDs or None')
        valid = {a['id'] for a in design.hud['warnings']}
        for i, value in enumerate(warnings):
            if value is None:
                continue
            key = f'warning-{value:02}' if type(value) is int else value
            require(key in valid, 'unknown warning cell ID')
            hud.append((key, design.hud['x_bytes'][i], design.hud['warning_y']))
    return resolved, hud


def _merge(destination, offset, source, transparent):
    if not transparent:
        destination[offset:offset + len(source)] = source
        return
    for j, value in enumerate(source):
        old = destination[offset + j]
        destination[offset + j] = ((value & 0xF0) or (old & 0xF0)) | ((value & 15) or (old & 15))


def _render(design, scroll_byte, door_states, hud_state):
    layers, hud = _states(design, door_states, hud_state)
    strip = bytearray(design.strip)
    for slot, selected in zip(design.slots, layers):
        for key, transparent in selected:
            source = design.packed[key]
            for row in range(112):
                dest = (slot['slot_y'] - 56 + row) * 432 + slot['slot_x'] // 2
                _merge(strip, dest, source[row * 24:(row + 1) * 24], transparent)
    frame = bytearray(composite(design.chrome, strip, scroll_byte))
    for key, x, y in hud:
        asset, source = design.assets[key], design.packed[key]
        width = asset['width'] // 2
        for row in range(asset['height']):
            frame[(y + row) * 128 + x:(y + row) * 128 + x + width] = source[row * width:(row + 1) * width]
    require(len(frame) == FRAME_BYTES and not any(frame[224 * 128:]), 'invalid Phase 2 framebuffer')
    return bytes(frame)


def render_phase2_reference_fb(scroll_byte: int, door_states: Sequence[dict], hud_state: dict) -> bytes:
    """Return 28,800 packed bytes; x-even pixels occupy the high nibble.

    Camera positions are absolute bytes 0..431. World door x comes from the
    hallway TMX; destination viewport is bytes 8..119, y56..223. All twelve
    world slots are composed before circular clipping, including both seams.
    Call _design.cache_clear() after modifying inputs in a persistent process.
    """
    require(type(scroll_byte) is int and 0 <= scroll_byte < 432, 'scroll_byte must be in 0..431')
    return _render(_design(), scroll_byte, door_states, hud_state)


def symbol(value):
    return value.upper().replace('-', '_')


def allocate(assets, packed, first, capacity):
    pages, used, descriptors, dedup = [bytearray(PAGE)], [0], [], {}
    for asset in assets:
        data = packed[asset['id']]
        require(0 < len(data) <= PAGE, 'asset exceeds one physical page')
        if data not in dedup:
            if used[-1] + len(data) > PAGE:
                pages.append(bytearray(PAGE)); used.append(0)
            require(len(pages) <= capacity, 'graphics exceed memory-map page owner')
            page, offset = len(pages) - 1, used[-1]
            pages[page][offset:offset + len(data)] = data
            used[-1] += len(data)
            dedup[data] = (first + page, 0xA000 + offset)
        page, offset = dedup[data]
        descriptors.append({'id': asset['id'], 'page': page, 'offset': offset,
                            'x_off_bytes': 0, 'y_off': 0, 'w_bytes': asset['width'] // 2,
                            'h_rows': asset['height'], 'flags': (5 if asset['id'] in ('closed', 'shutter-closing-5')
                                                               else 2 if asset['id'].startswith('shutter-') else 1)})
        require(0xA000 <= offset and offset + len(data) <= 0xC000, 'sprite crosses PAR5 window')
    return pages, used, descriptors


def descriptor_include(prefix, records):
    lines = ['; Generated. PAR5=$A000-$BFFF. Words are big-endian 6809 words.\n',
             '; Record (8 bytes): page,u16 address,x_off_bytes,y_off,w_bytes,h_rows,flags\n',
             '; flags: 1=opaque full rectangle; 2=zero-index transparent shutter overlay\n',
             '; bit2=closed completion: restore this world door from the authored strip (retains its number)\n',
             f'{prefix}_COUNT equ {len(records)}\n', f'{prefix}_RECORD_BYTES equ 8\n']
    lines += [f'{prefix}_{symbol(r["id"])} equ {i}\n' for i, r in enumerate(records)]
    lines.append(f'{prefix}_TABLE:\n')
    for r in records:
        lines += [f'; {r["id"]}\n', f'        fcb ${r["page"]:02X}\n',
                  f'        fdb ${r["offset"]:04X}\n',
                  f'        fcb {r["x_off_bytes"]},{r["y_off"]},{r["w_bytes"]},{r["h_rows"]},{r["flags"]}\n']
    return ''.join(lines)


def verify_reference(design):
    """Compare packed clipping with an independent pixel-coordinate oracle."""
    pose_ids = design.catalog['visitor_poses']
    states = [{'visitor': pose_ids[i % len(pose_ids)],
               'shutter': design.catalog['shutter_sequences']['opening'][i % 6]} for i in range(12)]
    hud = {'active_doors': [12, 1, 2], 'deposits': [i % 2 == 0 for i in range(12)],
           'warnings': [i % len(design.hud['warnings']) for i in range(12)]}
    selected, hud_selected = _states(design, states, hud)
    # Pixel-world oracle uses division/modulo in pixels, independent of packed
    # strip placement and the byte slicing used by the production reference.
    world = bytearray(len(design.strip) * 2)
    for i, b in enumerate(design.strip):
        world[2 * i], world[2 * i + 1] = b >> 4, b & 15
    for slot, layers in zip(design.slots, selected):
        for key, transparent in layers:
            pixels = bytes.fromhex(design.sprites[key]['pixels'])
            for row in range(112):
                for col in range(48):
                    value = pixels[row * 48 + col]
                    if not transparent or value:
                        world[(slot['slot_y'] - 56 + row) * 864 + slot['slot_x'] + col] = value
    chrome = bytearray(len(design.chrome) * 2)
    for i, b in enumerate(design.chrome):
        chrome[2 * i], chrome[2 * i + 1] = b >> 4, b & 15
    for scroll in range(432):
        oracle = bytearray(chrome)
        for row in range(168):
            for col in range(224):
                oracle[(56 + row) * 256 + 16 + col] = world[row * 864 + (scroll * 2 + col) % 864]
        for key, x, y in hud_selected:
            asset = design.assets[key]; pixels = bytes.fromhex(asset['pixels'])
            for row in range(asset['height']):
                start = (y + row) * 256 + x * 2
                oracle[start:start + asset['width']] = pixels[row * asset['width']:(row + 1) * asset['width']]
        require(pack(oracle) == _render(design, scroll, states, hud), f'pixel oracle differs at scroll {scroll}')
        require(_render(design, scroll, [{} for _ in range(12)], {}) == composite(design.chrome, design.strip, scroll),
                'default closed state differs from Phase 1')
    # Exercise every pose and both directions, beyond the mixed clipping case.
    for key in design.sprites:
        require(len(_render(design, 431, [{'pose': key} for _ in range(12)], {})) == FRAME_BYTES, 'pose render failed')
    return {'scroll_positions': 432, 'pixel_oracle_mismatched_bytes': 0,
            'default_closed_phase1_mismatched_bytes': 0, 'all_sprite_ids_rendered': len(design.sprites),
            'live_xroar_comparison': 'Not performed by asset compiler; use verify_phase2.py against runtime buffers.'}


def compile_assets(check=False):
    design = Design()
    outputs, pages_meta = {}, []
    sprite_pages, sprite_used, sprite_desc = allocate(design.catalog['sprites'], design.packed, 0x14, 8)
    hud_assets = design.hud['numbers'] + design.hud['boxes'] + design.hud['warnings']
    hud_pages, hud_used, hud_desc = allocate(hud_assets, design.packed, 0x1C, 4)
    for stem, pages, used, first in [('phase2_sprites', sprite_pages, sprite_used, 0x14),
                                     ('phase2_hud', hud_pages, hud_used, 0x1C)]:
        for i, page in enumerate(pages):
            data = bytes(page)
            compressed = compress_zx0(data, use_cache=not check)
            require(decompress_zx0(compressed, PAGE) == data, 'ZX0 round-trip failed')
            name = f'{stem}_p{i}.bin'
            outputs[name], outputs[name + '.zx0'] = data, compressed
            pages_meta.append({'file': name, 'physical_page': first + i, 'raw_bytes': PAGE,
                               'occupied_bytes': used[i], 'zx0_bytes': len(compressed),
                               'sha256': sha(data), 'zx0_sha256': sha(compressed)})
            print(f'{name}: page=${first + i:02X} raw={PAGE} ZX0={len(compressed)} round-trip=OK')
    sprite_inc = descriptor_include('PHASE2_SPRITE', sprite_desc)
    by_id = {r['id']: i for i, r in enumerate(sprite_desc)}
    for direction, ids in design.catalog['shutter_sequences'].items():
        sprite_inc += f'SHUTTER_{direction.upper()}_COUNT equ {len(ids)}\nSHUTTER_{direction.upper()}_IDS:\n        fcb '
        sprite_inc += ','.join(str(by_id[key]) for key in ids) + '\n'
        sprite_inc += f'SHUTTER_{direction.upper()}_DURATIONS:\n        fcb '
        sprite_inc += ','.join(str(design.sprites[key]['provenance']['duration_update_calls']) for key in ids) + '\n'
    outputs['phase2_sprites.inc'] = sprite_inc.encode()
    hud_inc = descriptor_include('PHASE2_HUD', hud_desc)
    hud_inc += 'HUD_DOOR_X_BYTES:\n        fcb ' + ','.join(map(str, design.hud['x_bytes'])) + '\n'
    hud_inc += f"HUD_NUMBER_Y equ {design.hud['number_y']}\nHUD_BOX_Y equ {design.hud['box_y']}\nHUD_WARNING_Y equ {design.hud['warning_y']}\n"
    for color in ('normal', 'active'):
        hud_inc += f'HUD_NUMBER_{color.upper()}_IDS:\n        fcb ' + ','.join(
            str(next(i for i, r in enumerate(hud_desc) if r['id'] == f'number-{d:02}-{color}')) for d in range(1, 13)) + '\n'
    hud_inc += 'HUD_BOX_IDS:\n        fcb PHASE2_HUD_BOX_EMPTY,PHASE2_HUD_BOX_DEPOSIT\n'
    hud_inc += f'HUD_WARNING_COUNT equ {len(design.hud["warnings"])}\nHUD_WARNING_IDS:\n        fcb ' + ','.join(
        str(i) for i, r in enumerate(hud_desc) if r['id'].startswith('warning-')) + '\n'
    outputs['phase2_hud.inc'] = hud_inc.encode()
    lines = ['; CoCo 3 PIA1: write column_select to $FF02; read $FF00 and test row_mask.\n',
             '; Active low: key pressed iff (read_value & row_mask)==0.\n',
             '; Matrix PA rows: @ABCDEFG / HIJKLMNO / PQRSTUVW / XYZ UP DOWN LEFT RIGHT SPACE.\n',
             'PHASE2_INPUT_COUNT equ 5\nPHASE2_INPUT_RECORD_BYTES equ 2\n',
             'PHASE2_INPUT_ROW_PORT equ $FF00\nPHASE2_INPUT_COLUMN_PORT equ $FF02\n',
             'PHASE2_INPUT_TABLE:\n']
    for record in design.input_records:
        lines.append(f'; {record["action"]}: {record["key"]}, PA{record["row"]}, PB{record["column"]}\n')
        lines.append(f'        fcb ${record["column_select"]:02X},${record["row_mask"]:02X}\n')
    outputs['phase2_input.inc'] = ''.join(lines).encode()
    verification = verify_reference(design)
    manifest = {'schema': 'bankp-phase2-compiled-v1', 'compiler': 'scripts/compile_phase2_assets.py',
                'pixel_format': '4bpp; high nibble first', 'framebuffer_bytes': FRAME_BYTES,
                'page_bytes': PAGE, 'mapping': {'par': 5, 'window': [0xA000, 0xBFFF],
                'sprite_owner': [0x14, 0x1B], 'hud_owner': [0x1C, 0x1F],
                'authority': 'wiki/memory-map.html'},
                'inputs': dict(sorted(design.art.inputs.items())), 'pages': pages_meta,
                'sprites': sprite_desc, 'hud': hud_desc, 'keyboard': design.input_records,
                'shutter_sequences': design.catalog['shutter_sequences'],
                'shutter_distinct_pixels': design.catalog['shutter_distinct_pixels'],
                'visitor_poses': design.catalog['visitor_poses'],
                'reference_api': __doc__, 'verification': dict(verification, errors=0),
                'outputs': {k: {'bytes': len(v), 'sha256': sha(v)} for k, v in sorted(outputs.items())}}
    outputs['compile-manifest.json'] = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode()
    errors = []
    if check:
        for name, data in outputs.items():
            path = OUT / name
            if not path.is_file() or path.read_bytes() != data:
                errors.append(f'missing or stale: {name}')
        if OUT.exists():
            errors += [f'unexpected: {p.name}' for p in OUT.iterdir() if p.name not in outputs]
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        for name, data in outputs.items():
            (OUT / name).write_bytes(data)
    for error in errors:
        print(error, file=sys.stderr)
    print(f"{'CHECK' if check else 'BUILD'} Phase 2: {len(outputs)} outputs; {len(sprite_pages)} sprite pages; "
          f'{len(hud_pages)} HUD pages; 432 scroll positions; 0 oracle mismatched bytes; {len(errors)} errors')
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        return compile_assets(args.check)
    except (ValueError, KeyError, OSError, ET.ParseError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
