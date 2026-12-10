#!/usr/bin/env python3
"""Extract Phase 2 art from verified ROM recipes and existing MAME 0.220 traces.

Run under WSL. Raw ROMs/traces remain outside the published asset inventory.
The JSON contains decoded tile references, palette indices and capture hashes.
"""
from __future__ import annotations
import argparse
from functools import lru_cache
import hashlib
import json
import mmap
from pathlib import Path

from PIL import Image, ImageDraw
from bankp_video import BankPVideo

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'assets/arcade/phase2-sprites.json'
PREVIEW = ROOT / 'assets/coco/screens/phase2-sprites-preview.png'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Extractor:
    def __init__(self, raw):
        self.raw = raw
        self.video = BankPVideo()
        self.rom = b''.join(self.video.members[n] for n in
                           ('epr-6175.7e', 'epr-6174.7f', 'epr-6173.7h', 'epr-6176.7d'))
        self.traces = {}
        self.sources = {}

    def frame(self, run, n):
        if run not in self.traces:
            path = self.raw / (run + '.bin')
            with path.open('rb') as f:
                self.traces[run] = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            self.sources[run] = {'frames': len(self.traces[run]) // 8192,
                                 'sha256': sha(self.traces[run])}
        data = self.traces[run][(n - 1) * 8192:n * 8192]
        assert len(data) == 8192
        return data

    @lru_cache(maxsize=None)
    def tile(self, which, code, attr, opaque):
        fg = which == 'gfx1'
        group = attr >> (3 if fg else 4)
        pens = self.video.tiles[which][code]
        flip = bool(attr & (4 if fg else 8))
        colors = self.video.lookups[which][group]
        return tuple(colors[pens[y * 8 + (7 - x if flip else x)]]
                     for y in range(8) for x in range(8))

    def region(self, frame, x, y, width, height, *, only=None):
        """Pixel-aligned MAME crop; retain both 6x14 source tile grids."""
        scroll, priority = frame[0x47], frame[3]
        assert not priority & 32, 'flipped capture is unsupported'
        assert x % 8 == y % 8 == width % 8 == height % 8 == 0
        grids = []
        order = ('gfx2', 'gfx1') if priority & 3 < 2 else ('gfx1', 'gfx2')
        pixels = bytearray(width * height)
        for which in order:
            if only and which != only:
                continue
            fg = which == 'gfx1'
            base = 4096 + (0 if fg else 2048)
            codes, attrs, addresses = [], [], []
            opaque = only is not None or which == order[0]
            source_x = 24 + x + (scroll if fg else 0)
            x_offset = source_x % 8
            columns = (width + x_offset + 7) // 8
            for ty in range(height // 8):
                for tx in range(columns):
                    sx = (source_x - x_offset + tx * 8) % 256
                    sy = 16 + y + ty * 8
                    index = sy // 8 * 32 + sx // 8
                    attr = frame[base + 1024 + index]
                    code = frame[base + index] + 256 * (attr & (3 if fg else 7))
                    codes.append(code)
                    attrs.append(attr)
                    addresses.append(0xF000 + base - 4096 + index)
                    tile = self.tile(which, code, attr, opaque)
                    for py in range(8):
                        for px in range(8):
                            p = tile[py * 8 + px]
                            dx = tx * 8 + px - x_offset
                            if 0 <= dx < width and (opaque or p):
                                pixels[(ty * 8 + py) * width + dx] = p
            grids.append({'region': which, 'opaque': opaque, 'codes': codes,
                          'attributes': attrs, 'vram_addresses': addresses,
                          'grid': [columns, height // 8], 'source_x_offset': x_offset})
        return grids, pixels

    def asset(self, name, run, n, slot=0, only=None):
        frame = self.frame(run, n)
        grids, pixels = self.region(frame, 16 + slot * 72, 64, 48, 112, only=only)
        # Independent MAME-driver renderer checks the crop and plane priority.
        if only:
            image = self.video.render_layer(only, frame[4096:], frame[0x47], frame[3], transparent=False).convert('RGB')
        else:
            image = self.video.render_frame(frame[4096:], frame[0x47], frame[3])
        inverse = {tuple(rgb): i for i, rgb in enumerate(self.video.palette[:16])}
        expected = bytes(inverse[p] for p in image.crop((16 + slot * 72, 64, 64 + slot * 72, 176)).getdata())
        assert expected == pixels, f'{name}: MAME crop differs'
        record = list(frame[0x460 + slot * 32:0x480 + slot * 32])
        return {'id': name, 'width': 48, 'height': 112, 'tile_grid': [6, 14],
                'layers': grids, 'pixels': pixels.hex(),
                'provenance': {'run': run, 'frame': n, 'slot': slot,
                               'crop': [16 + slot * 72, 64, 48, 112],
                               'scroll': frame[0x47], 'priority': frame[3],
                               'frame_sha256': sha(frame), 'visitor_record': record,
                               'family': record[3], 'variant': record[18]}}

    def shutters(self):
        # $1A26/$1AB2 select opening/closing tables; $1844/$187D draw
        # code/attribute rectangles. E02E relocates gfx1 columns. The source
        # recipes also touch y=56 and y>=176, outside the authored slot.
        baseline = self.frame('idle', 1470)
        result = [self.asset('closed', 'idle', 1470, only='gfx1')]
        sequences = {}
        for direction, table, attrs in [('opening', 0x7EC0, 0x7F08),
                                         ('closing', 0x7ECC, 0x7F2C)]:
            frame = bytearray(baseline)
            if direction == 'closing':
                # Closing starts from the completed opening, including regions
                # not overwritten by the first closing rectangle.
                frame = bytearray(open_frame)
            ids = []
            observed = ([1682, 1686, 1690, 1694, 1696, 1698] if direction == 'opening'
                        else [1827, 1829, 1831, 1833, 1837, 1841])
            for stage in range(6):
                address = int.from_bytes(self.rom[table + stage * 2:table + stage * 2 + 2], 'little')
                ap = int.from_bytes(self.rom[attrs + stage * 2:attrs + stage * 2 + 2], 'little')
                dest = int.from_bytes(self.rom[address:address + 2], 'little')
                w, h = self.rom[address + 2:address + 4]
                for yy in range(h):
                    for xx in range(w):
                        index = (dest - 0xF000) // 32 * 32 + yy * 32 + ((dest + baseline[0x2E] + xx) & 31)
                        frame[4096 + index] = self.rom[address + 4 + yy * w + xx]
                        frame[5120 + index] = self.rom[ap + yy * w + xx]
                if direction == 'closing' and stage == 5:
                    # The native completion callback restores the door-number
                    # sign in the same refresh as the final recipe. Retain the
                    # finished trace image, rather than publishing an interim
                    # sign-less rectangle that never reaches the display.
                    frame = bytearray(self.frame('idle', observed[stage]))
                grids, pixels = self.region(frame, 16, 64, 48, 112, only='gfx1')
                captured = self.frame('idle', observed[stage])
                assert pixels == self.region(captured, 16, 64, 48, 112, only='gfx1')[1], 'ROM shutter recipe disagrees with trace'
                name = f'shutter-{direction}-{stage}'
                ids.append(name)
                result.append({'id': name, 'width': 48, 'height': 112, 'tile_grid': [6, 14],
                               'layers': grids, 'pixels': pixels.hex(),
                               'provenance': {'maincpu_code_recipe': address,
                                              'maincpu_attribute_recipe': ap,
                                              'pointer_table': table, 'stage': stage,
                                              'duration_update_calls': self.rom[(0x7EB4 if direction == 'opening' else 0x7EBA) + stage] + 1,
                                              'routine': '$1A26/$1AB2 -> $1844/$187D',
                                              'baseline_run': 'idle', 'baseline_frame': 1470,
                                              'baseline_sha256': sha(baseline),
                                              'verified_run': 'idle', 'verified_frame': observed[stage],
                                              'verified_frame_sha256': sha(captured),
                                              'trace_mismatched_pixels': 0,
                                              'completion_restores_number': direction == 'closing' and stage == 5,
                                              'crop_policy': 'Only authored y=64..175; source decorations outside slot excluded'}})
            sequences[direction] = ids
            if direction == 'opening':
                open_frame = frame
        result.append(dict(result[6], id='open-empty'))
        return result, sequences

    def hud(self):
        xcoords = [0, 16, 32, 48, 64, 80, 128, 144, 160, 176, 192, 208]
        numbers = []
        base = self.frame('idle', 1470)
        # HUD gfx2 number palette groups: white=1, active red=4. Both
        # attributes occur in this capture; ROM artwork is unchanged.
        for door, x in enumerate(xcoords):
            for color, group in [('normal', 1), ('active', 4)]:
                frame = bytearray(base)
                for yy in (7, 8):
                    for xx in (3 + x // 8, 4 + x // 8):
                        at = 7168 + yy * 32 + xx
                        frame[at] = (frame[at] & 15) | group << 4
                grids, pix = self.region(frame, x, 40, 16, 16)
                numbers.append({'id': f'number-{door + 1:02}-{color}', 'width': 16, 'height': 16,
                                'pixels': pix.hex(), 'layers': grids,
                                'provenance': {'run': 'idle', 'frame': 1470, 'door': door + 1,
                                               'palette_group': group,
                                               'method': 'Captured glyph; observed gfx2 palette groups 1/4'}})
        # Capture all distinct warning cells observed during natural stationary
        # gameplay. Store source tile signatures so levels need no invented art.
        warning, warning_seen, boxes = [], {}, {}
        for run in ('idle', 'attract', 'play', 'level6'):
            data = self.frame(run, 1)  # load/hash trace once
            trace = self.traces[run]
            for n in range(1400, len(trace) // 8192 + 1):
                frame = trace[(n - 1) * 8192:n * 8192]
                if frame[0x47] % 8 or not frame[0x2D] & 0x10:
                    continue
                for door, x in enumerate(xcoords):
                    # Avoid re-rendering identical raw tile cell signatures.
                    inds = [(yy + 2) * 32 + 3 + x // 8 + xx for yy in (1, 2) for xx in (0, 1)]
                    signature = bytes(frame[6144 + k] for k in inds) + bytes(frame[7168 + k] for k in inds)
                    if signature in warning_seen:
                        continue
                    warning_seen[signature] = True
                    grids, pixels = self.region(frame, x, 8, 16, 16)
                    # Valid timer cells are gfx2 $012..$025 or $1A0..$1AE;
                    # exclude title/cards after gameplay exits.
                    codes = grids[0]['codes'] if grids[0]['region'] == 'gfx2' else grids[1]['codes']
                    if not all(0x10 <= c <= 0x25 or 0x180 <= c <= 0x1AE or c >= 0x7FE for c in codes):
                        continue
                    if pixels.hex() not in {a['pixels'] for a in warning}:
                        warning.append({'id': f'warning-{len(warning):02}', 'width': 16, 'height': 16,
                                        'pixels': pixels.hex(), 'layers': grids,
                                        'provenance': {'run': run, 'frame': n, 'door': door + 1}})
        for label, door in [('empty', 0), ('deposit', 2)]:
            grids, pix = self.region(base, xcoords[door], 24, 16, 16)
            boxes[label] = {'id': 'box-' + label, 'width': 16, 'height': 16,
                            'pixels': pix.hex(), 'layers': grids,
                            'provenance': {'run': 'idle', 'frame': 1470, 'door': door + 1}}
        return {'x_bytes': [(x + 16) // 2 for x in xcoords], 'number_y': 40,
                'box_y': 24, 'warning_y': 8, 'numbers': numbers,
                'boxes': list(boxes.values()), 'warnings': warning,
                'warning_semantics': 'Observed cell IDs, not inferred countdown values; select warning ID explicitly.'}


def generate(raw):
    e = Extractor(raw)
    sprites, sequences = e.shutters()
    # Family/variant are retained independently of visual color names.
    poses = [('customer-deposit', 'idle', 1760, 0),
             ('red-robber-standing', 'idle', 2480, 1),
             ('red-robber-drawing', 'idle', 2550, 1),
             ('green-robber-standing', 'idle', 8518, 0),
             ('green-robber-drawing', 'idle', 8560, 0),
             ('blue-robber', 'attract', 2540, 1),
             ('blue-visitor', 'idle', 4530, 0),
             ('hat-boy', 'attract', 4800, 0),
             ('bomb', 'attract', 6362, 1),
             ('unfair', 'attract', 2640, 1)]
    for name, run, n, slot in poses:
        sprites.append(e.asset(name, run, n, slot))
    sprites[-2]['provenance']['annotation'] = (
        'Pixels show the fuse/stack on the center door numbered 10. The older '
        'bomb-door.json displayed_door_number=11 annotation disagrees with its PNG; '
        'this extraction follows the pixels and matching raw trace, not that annotation.')
    hud = e.hud()
    palette = json.loads((ROOT / 'assets/coco/palettes/bankp-gime-palette.json').read_text())
    rgb = [c['coco_rgb'] for c in palette['colors']]
    sprite_rows = (len(sprites) + 7) // 8
    hud_count = len(hud['numbers']) + len(hud['boxes']) + len(hud['warnings'])
    canvas = Image.new('RGB', (8 * 160, sprite_rows * 144 + ((hud_count + 11) // 12) * 64))
    draw = ImageDraw.Draw(canvas)
    for i, asset in enumerate(sprites + hud['numbers'] + hud['boxes'] + hud['warnings']):
        if i < len(sprites):
            x, y = i % 8 * 160, i // 8 * 144
        else:
            j = i - len(sprites)
            x, y = j % 12 * 104, sprite_rows * 144 + j // 12 * 64
        im = Image.new('RGB', (asset['width'], asset['height']))
        im.putdata([tuple(rgb[p]) for p in bytes.fromhex(asset['pixels'])])
        canvas.paste(im, (x, y + (16 if i < len(sprites) else 32)))
        draw.text((x, y), asset['id'] if i < len(sprites) else asset['id'].replace('-', '\n', 1), fill='white')
    import io
    buf = io.BytesIO(); canvas.save(buf, format='PNG')
    result = {'schema': 'bankp-phase2-sprites-v1',
              'pixel_encoding': 'hex byte per palette index 0..15, row-major; not packed',
              'palette': 'assets/coco/palettes/bankp-gime-palette.json',
              'rom_archive_sha256': e.video.manifest['archive_sha256'],
              'maincpu_sha256': sha(e.rom), 'traces': e.sources,
              'tile_provenance': {'gfx1': '128 bits/tile; planes +0,+4; source regions epr-6165/6166',
                                  'gfx2': '64 bits/tile/plane; planes +0,+0x4000,+0x8000 bytes',
                                  'palette_proms': ['pr-6177.8a', 'pr-6178.6f', 'pr-6179.5a']},
              'slot': [48, 112], 'shutter_sequences': sequences,
              'shutter_distinct_pixels': len({s['pixels'] for s in sprites[:13]}),
              'visitor_poses': [p[0] for p in poses], 'sprites': sprites, 'hud': hud,
              'limits': ['Source shutter decorations above y64/below y175 are outside the authored slot.',
                         'HUD warning inventory covers the recorded traces; unobserved states are not claimed.',
                         'Visual standing/drawing labels are representative capture poses; no complete visitor animation claim.']}
    return (json.dumps(result, indent=2) + '\n').encode(), buf.getvalue()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--raw', type=Path, default=ROOT / 'build/bankp-re')
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    data, preview = generate(args.raw)
    for path, content in ((TARGET, data), (PREVIEW, preview)):
        if args.check:
            assert path.read_bytes() == content, f'stale: {path}'
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    o = json.loads(data)
    print(f"Phase 2 extraction: {o['shutter_distinct_pixels']} distinct shutters; "
          f"{len(o['visitor_poses'])} visitor/effect poses; {len(o['hud']['warnings'])} warning cells; 0 errors")


if __name__ == '__main__':
    main()
