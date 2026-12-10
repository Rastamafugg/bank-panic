#!/usr/bin/env python3
"""Compile authored retro-design-v1 TMX/TSX/PNG artwork into Phase 1 assets.

Requires Pillow and a host C compiler. Run under WSL from the repository root:
    python3 scripts/compile_phase1_assets.py
    python3 scripts/compile_phase1_assets.py --check

--check regenerates all bytes, reruns the compressor without its cache, and
compares every output and the manifest without modifying phase1-assets.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from PIL import Image

try:
    from .gmc_zx0 import compress_zx0, decompress_zx0
except ImportError:
    from gmc_zx0 import compress_zx0, decompress_zx0

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/phase1-assets"
PAGE = 8192
START_Y, ROWS, WRAP, VIEW, STRIDE, ROWS_PER_PAGE = 56, 168, 432, 112, 544, 15
FRAME_BYTES = 28800
SCHEMA = "retro-design-v1"
PALETTE_PATH = ROOT / "assets/coco/palettes/bankp-gime-palette.json"
EXPECTED_PALETTE = bytes.fromhex("00 30 22 06 26 0E 20 34 09 12 02 24 36 2E 04 3F")
MAP_PATHS = {
    "loading": ROOT / "tiled/screens/coco-loading-screen.tmx",
    "gameplay": ROOT / "tiled/screens/coco-gameplay.tmx",
    "hallway": ROOT / "tiled/hallway/coco-bank-hallway-loop.tmx",
}
LAYERS = {
    "loading": ["Loading Labels", "Progress Indicator"],
    "gameplay": ["Cabinet Border", "Hallway Viewport", "HUD & Door Bar",
                 "Door Overlays", "Cabinet Border Mask"],
    "hallway": ["Hallway Background", "Door Frames", "Door Numbers (01-12)",
                "Door Shutters (Closed)"],
}
GROUPS = {
    "loading": {"Progress Animation": 20},
    "gameplay": {"Viewport Window": 1, "Door Slots": 3, "Initial Actors": 3, "UI Regions": 3},
    "hallway": {"Door Slots": 12, "Viewport & Wrap": 2, "Initial Actors": 1},
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def properties(node):
    result = {}
    for prop in node.findall("properties/property"):
        name = prop.get("name")
        require(name and name not in result, "missing or duplicate property name")
        result[name] = prop.get("value", prop.text or "")
    return result


def integer(node, key, default=None):
    value = node.get(key, default)
    require(value is not None and float(value).is_integer(), f"noninteger {key}: {value}")
    return int(float(value))


def unshifted(node):
    for key in ("x", "y", "offsetx", "offsety"):
        require(float(node.get(key, "0")) == 0, f"{node.get('name')}: unsupported {key}")
    for key in ("opacity", "visible", "parallaxx", "parallaxy"):
        require(float(node.get(key, "1")) == 1, f"{node.get('name')}: unsupported {key}")
    require(node.get("tintcolor") is None, "tinted layers are unsupported")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pack(pixels):
    require(len(pixels) % 2 == 0 and all(0 <= p < 16 for p in pixels), "invalid 4bpp pixels")
    return bytes((a << 4) | b for a, b in zip(pixels[::2], pixels[1::2]))


@dataclass
class Tileset:
    first: int
    count: int
    columns: int
    image: Image.Image


class Artwork:
    """Strict loader; records every consumed design input and its content hash."""

    def __init__(self):
        self.inputs = {}
        self.tilesets = {}
        self.tiles = {}
        palette = json.loads(self.read(PALETTE_PATH))
        require(palette.get("schema_version") == SCHEMA, "invalid palette schema")
        colors = palette["colors"]
        require([c["index"] for c in colors] == list(range(16)), "palette must contain indices 0..15")
        self.palette = bytes(c["gime_byte"] for c in colors)
        require(self.palette == EXPECTED_PALETTE, "unexpected Phase 1 GIME palette")
        self.rgb = {tuple(c["coco_rgb"]): c["index"] for c in colors}
        require(len(self.rgb) == 16, "ambiguous palette RGB values")
        for c in colors:
            v = c["gime_byte"]
            decoded = [85 * (((v >> (5 - i)) & 1) * 2 + ((v >> (2 - i)) & 1)) for i in range(3)]
            require(decoded == c["coco_rgb"], "palette RGB disagrees with GIME bit encoding")
        self.maps = {name: self.load_map(name, path) for name, path in MAP_PATHS.items()}
        self.validate_objects()

    def validate_objects(self):
        viewport = self.group("gameplay", "Viewport Window").find("object")
        require(viewport.get("name") == "arcade_viewport" and
                tuple(integer(viewport, k) for k in ("x", "y", "width", "height")) == (16, 0, 224, 224),
                "invalid gameplay viewport object")
        regions = self.group("gameplay", "UI Regions").findall("object")
        require({o.get("name") for o in regions} == {"score", "door-bar", "extra-time"},
                "missing gameplay UI region objects")
        wrap = {o.get("name"): o for o in self.group("hallway", "Viewport & Wrap").findall("object")}
        require(set(wrap) == {"loop_wrap_seam", "visible_viewport_3doors"}, "missing hallway viewport/wrap objects")
        seam, view = wrap["loop_wrap_seam"], wrap["visible_viewport_3doors"]
        require(integer(seam, "x") == 864 and properties(seam).get("wrap_to_x") == "0",
                "invalid hallway wrap seam")
        require(tuple(integer(view, k) for k in ("x", "y", "width", "height")) == (0, 0, 224, 224) and
                properties(view).get("screen_x") == "16", "invalid hallway viewport")
        actor = self.group("hallway", "Initial Actors").find("object")
        initial = properties(actor)
        require(actor.get("name") == "hallway-state" and initial.get("scroll_x") == "0" and
                json.loads(initial.get("door_states", "null")) == ["closed"] * 12 and
                initial.get("visible_door_ids") == "1,2,3", "invalid initial hallway state")

    def read(self, path):
        path = path.resolve()
        try:
            relative = path.relative_to(ROOT)
        except ValueError:
            raise ValueError(f"input escapes repository: {path}") from None
        data = path.read_bytes()
        self.inputs[relative.as_posix()] = sha(data)
        return data

    def load_map(self, name, path):
        root = ET.fromstring(self.read(path))
        width, height = {"loading": (32, 24), "gameplay": (32, 28), "hallway": (108, 28)}[name]
        require(root.tag == "map" and properties(root).get("schema_version") == SCHEMA,
                f"{name}: expected {SCHEMA} map")
        expected = {"orientation": "orthogonal", "infinite": "0", "width": str(width),
                    "height": str(height), "tilewidth": "8", "tileheight": "8",
                    "renderorder": "right-down"}
        require(all(root.get(k) == v for k, v in expected.items()), f"{name}: invalid map geometry")
        require(root.get("backgroundcolor", "#000000") == "#000000", "nonblack map background")
        require(all(child.tag in {"properties", "tileset", "layer", "objectgroup"} for child in root),
                f"{name}: unsupported map element")
        sets = []
        for node in root.findall("tileset"):
            source = node.get("source", "")
            tsx = (path.parent / source).resolve()
            require(source and tsx.parent == ROOT / "tiled/tilesets" and
                    tsx.name in {"coco-gfx1.tsx", "coco-gfx1-opaque.tsx", "coco-gfx2.tsx", "coco-gfx2-opaque.tsx"},
                    f"{name}: invalid external TSX path {source}")
            first = integer(node, "firstgid")
            if tsx not in self.tilesets:
                tile_root = ET.fromstring(self.read(tsx))
                require(tile_root.tag == "tileset" and properties(tile_root).get("schema_version") == SCHEMA,
                        f"{tsx.name}: invalid tileset schema")
                require(tile_root.get("tilewidth") == tile_root.get("tileheight") == "8",
                        "tiles must be 8x8")
                require(not tile_root.findall("tile"), "per-tile images/animations are unsupported")
                image_node = tile_root.find("image")
                require(image_node is not None, "missing tileset image")
                image_path = (tsx.parent / image_node.get("source", "")).resolve()
                require(image_path.parent == ROOT / "assets/coco/gfx" and image_path.suffix == ".png",
                        "tileset must reference authored CoCo PNG")
                self.read(image_path)
                with Image.open(image_path) as opened:
                    image = opened.convert("RGBA")
                count, columns = integer(tile_root, "tilecount"), integer(tile_root, "columns")
                require(columns > 0 and count > 0 and count % columns == 0, "invalid tile grid")
                require(image.size == (columns * 8, count // columns * 8) ==
                        (integer(image_node, "width"), integer(image_node, "height")), "tileset image dimensions differ")
                require(integer(tile_root, "margin", "0") == integer(tile_root, "spacing", "0") == 0,
                        "tileset spacing/margins unsupported")
                transparent = image_node.get("trans")
                if transparent:
                    rgb = tuple(bytes.fromhex(transparent.lstrip("#")))
                    image.putdata([(*p[:3], 0 if p[:3] == rgb else p[3]) for p in image.getdata()])
                # Validate all source pixels, not only those used by this map.
                used = set(image.getdata())
                require(all(p[3] in (0, 255) for p in used), "partial alpha unsupported")
                require(all(tuple(p[:3]) in self.rgb for p in used), f"{image_path.name}: unmapped palette pixels")
                self.tilesets[tsx] = (count, columns, image)
            count, columns, image = self.tilesets[tsx]
            require(first > 0 and first + count <= 0x10000000, "invalid firstgid")
            sets.append(Tileset(first, count, columns, image))
        require(len(sets) == 4 and [s.first for s in sets] == sorted(s.first for s in sets),
                f"{name}: expected four ordered tilesets")
        require(all(a.first + a.count <= b.first for a, b in zip(sets, sets[1:])), "overlapping GID ranges")
        require([node.get("name") for node in root.findall("layer")] == LAYERS[name],
                f"{name}: required layer order differs")
        groups = root.findall("objectgroup")
        require({g.get("name"): len(g.findall("object")) for g in groups} == GROUPS[name] and
                len(groups) == len(GROUPS[name]), f"{name}: missing/duplicate required object groups")
        for group in groups:
            unshifted(group)
            require(len({o.get("name") for o in group.findall("object")}) == len(group.findall("object")),
                    "duplicate object names")
        cells = {}
        for layer in root.findall("layer"):
            unshifted(layer)
            require(integer(layer, "width") == width and integer(layer, "height") == height,
                    "layer dimensions differ")
            data = layer.find("data")
            require(data is not None and data.get("encoding") == "csv" and data.get("compression") is None,
                    "only uncompressed CSV tile layers supported")
            gids = [int(s.strip()) for s in (data.text or "").strip().split(",")]
            require(len(gids) == width * height, "layer cell count differs")
            for gid in set(gids):
                self.tile(gid, sets)
            cells[layer.get("name")] = gids
        return root, sets, cells

    def tile(self, gid, sets):
        require(0 <= gid <= 0xFFFFFFFF and not gid & 0x10000000, "invalid GID/hexagonal flip flag")
        base = gid & 0x0FFFFFFF
        if not base:
            require(gid == 0, "flip flags on empty GID")
            return (None,) * 64
        tileset = next((s for s in reversed(sets) if s.first <= base), None)
        require(tileset is not None and base < tileset.first + tileset.count, f"GID out of bounds: {gid}")
        key = (id(tileset.image), gid, tileset.first)
        if key not in self.tiles:
            index = base - tileset.first
            x, y = index % tileset.columns * 8, index // tileset.columns * 8
            pixels = list(tileset.image.crop((x, y, x + 8, y + 8)).getdata())
            tile = [None if p[3] == 0 else self.rgb[tuple(p[:3])] for p in pixels]
            # Tiled orthogonal transform order: diagonal swap, horizontal, vertical.
            if gid & 0x20000000:
                tile = [tile[x * 8 + y] for y in range(8) for x in range(8)]
            if gid & 0x80000000:
                tile = [tile[y * 8 + 7 - x] for y in range(8) for x in range(8)]
            if gid & 0x40000000:
                tile = [tile[(7 - y) * 8 + x] for y in range(8) for x in range(8)]
            self.tiles[key] = tuple(tile)
        return self.tiles[key]

    def render(self, name, selected=None):
        root, sets, cells = self.maps[name]
        width, height = integer(root, "width") * 8, integer(root, "height") * 8
        pixels = bytearray(width * height)
        for layer in root.findall("layer"):
            if selected is not None and layer.get("name") not in selected:
                continue
            props = properties(layer)
            clip = [int(props.get(k, default)) for k, default in
                    (("clip_x", 0), ("clip_y", 0), ("clip_width", width), ("clip_height", height))]
            cx, cy, cw, ch = clip
            require(0 <= cx <= cx + cw <= width and 0 <= cy <= cy + ch <= height, "invalid layer clip")
            for i, gid in enumerate(cells[layer.get("name")]):
                if gid == 0:
                    continue
                tile = self.tile(gid, sets)
                tx, ty = (i % (width // 8)) * 8, (i // (width // 8)) * 8
                for y in range(8):
                    for x in range(8):
                        value = tile[y * 8 + x]
                        if value is not None and cx <= tx + x < cx + cw and cy <= ty + y < cy + ch:
                            pixels[(ty + y) * width + tx + x] = value
        return pack(pixels)

    def group(self, name, group):
        return next(g for g in self.maps[name][0].findall("objectgroup") if g.get("name") == group)


def composite(chrome, strip, scroll_byte):
    require(type(scroll_byte) is int and 0 <= scroll_byte < WRAP, "scroll_byte must be an integer in 0..431")
    frame = bytearray(chrome)
    for row in range(ROWS):
        source = strip[row * WRAP:(row + 1) * WRAP]
        span = (source + source[:VIEW])[scroll_byte:scroll_byte + VIEW]
        dest = (START_Y + row) * 128 + 8
        frame[dest:dest + VIEW] = span
    require(len(frame) == FRAME_BYTES and frame[224 * 128:] == bytes(128), "invalid reference frame")
    return bytes(frame)


def reference_components(art):
    # HUD glyphs are transparent over Hallway Viewport artwork in the authored
    # map. Preserve that underlay in the fixed top 56 rows before clearing only
    # the scrolling rectangle; otherwise the compiled HUD loses its background.
    chrome = bytearray(art.render("gameplay", {"Cabinet Border", "Hallway Viewport",
                                              "HUD & Door Bar", "Cabinet Border Mask"}))
    chrome.extend(bytes(128))
    for y in range(START_Y, START_Y + ROWS):
        chrome[y * 128 + 8:y * 128 + 120] = bytes(VIEW)
    strip = art.render("hallway")[START_Y * WRAP:]
    require(len(strip) == ROWS * WRAP, "invalid hallway raw size")
    return bytes(chrome), strip


@lru_cache(maxsize=1)
def _reference_components():
    # Compile from authored assets, independent of any existing build directory.
    return reference_components(Artwork())


def render_phase1_reference_fb(scroll_byte: int) -> bytes:
    """Return a 256x225 packed reference at the absolute loop byte position.

    Byte zero starts at door 1's authored strip origin. Each increment advances
    two pixels; valid offsets are 0..431. Chrome stays fixed and row 224 is black.
    Input artwork is cached for this process; call _reference_components.cache_clear()
    after editing design inputs within a long-lived process.
    """
    return composite(*_reference_components(), scroll_byte)


def loading_progress(art):
    objects = art.group("loading", "Progress Animation").findall("object")
    require([o.get("name") for o in objects] == [f"progress-{i:02d}" for i in range(20)],
            "loading progress objects must be progress-00..progress-19 in order")
    records, empty, filled = [], set(), set()
    sets = art.maps["loading"][1]
    for i, obj in enumerate(objects):
        x, y = integer(obj, "x"), integer(obj, "y")
        require((integer(obj, "width"), integer(obj, "height")) == (8, 8) and
                x % 2 == 0 and 0 <= x <= 248 and 0 <= y <= 184, "invalid progress rectangle")
        props = properties(obj)
        for key, glyphs in (("empty_gid", empty), ("filled_gid", filled)):
            tile = art.tile(int(props[key]), sets)
            glyphs.add(pack([0 if p is None else p for p in tile]))
        threshold, period = int(props["progress_threshold"]), int(props["animation_period_frames"])
        require(0 <= threshold <= 100 and 1 <= period <= 255, "invalid progress timing")
        offset = y * 128 + x // 2
        require(offset // PAGE == (offset + 7 * 128 + 3) // PAGE, "progress glyph crosses page")
        initial = art.maps["loading"][2]["Progress Indicator"][(y // 8) * 32 + x // 8]
        records.append({"name": obj.get("name"), "x_byte": x // 2, "y": y,
                        "page": offset // PAGE, "page_offset": offset % PAGE,
                        "framebuffer_offset": offset, "threshold": threshold, "period": period,
                        "initial_layer_gid": initial, "empty_gid": int(props["empty_gid"]),
                        "filled_gid": int(props["filled_gid"])})
    require(len(empty) == len(filled) == 1, "progress objects must share their empty/filled glyphs")
    require([r["threshold"] for r in records] == sorted(r["threshold"] for r in records),
            "progress thresholds must increase")
    lines = ["; Generated from Progress Animation. Big-endian 6809 words.\n",
             "LOADING_PROGRESS_COUNT equ 20\n", "LOADING_PROGRESS_RECORD_BYTES equ 7\n",
             "; Record: fcb x_byte,y,page; fdb page_offset; fcb threshold,period\n",
             "LOADING_PROGRESS_TABLE:\n"]
    for r in records:
        lines += [f"; {r['name']} framebuffer offset ${r['framebuffer_offset']:04X}\n",
                  f"        fcb {r['x_byte']},{r['y']},{r['page']}\n",
                  f"        fdb ${r['page_offset']:04X}\n",
                  f"        fcb {r['threshold']},{r['period']}\n"]
    return empty.pop(), filled.pop(), "".join(lines).encode("ascii"), records


def hallway_tables(art):
    objects = art.group("hallway", "Door Slots").findall("object")
    records = []
    require([o.get("name") for o in objects] == [f"door-{i:02d}" for i in range(1, 13)],
            "expected door-01..door-12")
    for i, obj in enumerate(objects):
        p = properties(obj)
        values = {k: int(p[k]) for k in ("door_id", "slot_x", "slot_y", "slot_w", "slot_h",
                                        "indicator_index", "next_door")}
        require(values == {"door_id": i + 1, "slot_x": i * 72, "slot_y": 64, "slot_w": 48,
                           "slot_h": 112, "indicator_index": i, "next_door": (i + 1) % 12 + 1},
                f"{obj.get('name')}: invalid closed-loop slot geometry")
        require(tuple(integer(obj, k) for k in ("x", "y", "width", "height")) ==
                tuple(values[k] for k in ("slot_x", "slot_y", "slot_w", "slot_h")) and p["state"] == "closed",
                "door object rectangle/state differs from properties")
        records.append(values)
    equations = {"HALLWAY_START_Y": START_Y, "HALLWAY_ROWS": ROWS, "HALLWAY_ROW_STRIDE": STRIDE,
                 "HALLWAY_ROWS_PER_PAGE": ROWS_PER_PAGE, "HALLWAY_WRAP_BYTES": WRAP,
                 "HALLWAY_VIEW_BYTES": VIEW, "HALLWAY_DEST_X_BYTE": 8, "DOOR_PITCH_BYTES": 36,
                 "HALLWAY_FIRST_PAGE": 8, "HALLWAY_PAGE_COUNT": 12, "DOOR_SLOT_COUNT": 12,
                 "DOOR_SLOT_RECORD_BYTES": 8}
    lines = ["; Generated from closed-loop TMX. Big-endian 6809 words.\n"]
    lines += [f"{key} equ {value}\n" for key, value in equations.items()]
    lines += ["; Record: fcb door_id; fdb x_byte; fcb y,width_bytes,height,indicator_index,next_door\n",
              "DOOR_SLOT_TABLE:\n"]
    for r in records:
        lines += [f"        fcb {r['door_id']}\n", f"        fdb {r['slot_x'] // 2}\n",
                  f"        fcb {r['slot_y']},{r['slot_w'] // 2},{r['slot_h']},{r['indicator_index']},{r['next_door']}\n"]
    lines += ["; Row tables indexed by y-HALLWAY_START_Y; offsets are within the mapped 8 KiB page.\n",
              "HALLWAY_ROW_PAGE_TABLE:\n"]
    lines += ["        fcb " + ",".join(f"${8 + r // ROWS_PER_PAGE:02X}" for r in range(start, min(start + 16, ROWS))) + "\n"
              for start in range(0, ROWS, 16)]
    lines += ["HALLWAY_ROW_OFFSET_TABLE:\n"]
    lines += ["        fdb " + ",".join(f"${r % ROWS_PER_PAGE * STRIDE:04X}" for r in range(start, min(start + 8, ROWS))) + "\n"
              for start in range(0, ROWS, 8)]
    return "".join(lines).encode("ascii"), records


def alignment_report(art, chrome, strip):
    """Measure all offsets and retain exact-match status, including discrepancies."""
    authored = art.render("gameplay") + bytes(128)
    scores = []
    for scroll in range(WRAP):
        frame = composite(chrome, strip, scroll)
        scores.append(sum(a != b for a, b in zip(frame, authored)))
    minimum = min(scores)
    best = [s for s, score in enumerate(scores) if score == minimum]
    # Door slots provide an independent exact geometric alignment, even when
    # captured panels, lower UI, or door-number artwork differ from the strip.
    loop_slots = {int(properties(o)["door_id"]): integer(o, "x")
                  for o in art.group("hallway", "Door Slots").findall("object")}
    offsets = {(loop_slots[int(properties(o)["door_id"])] - (integer(o, "x") - 16)) % 864
               for o in art.group("gameplay", "Door Slots").findall("object")}
    require(len(offsets) == 1, "gameplay door slots do not share a strip alignment")
    geometry_x = offsets.pop()
    require(geometry_x % 2 == 0, "gameplay strip alignment is not byte aligned")
    frame = composite(chrome, strip, geometry_x // 2)
    rows = [y for y in range(225) if frame[y * 128:(y + 1) * 128] != authored[y * 128:(y + 1) * 128]]
    return {"authored_scroll_x_property": int(properties(art.maps["gameplay"][0])["scroll_x"]),
            "exact_frame_match_scroll_bytes": [s for s, score in enumerate(scores) if score == 0],
            "best_match_scroll_bytes": best, "best_match_scroll_x_pixels": [s * 2 for s in best],
            "best_match_mismatched_bytes": minimum,
            "door_slot_alignment_scroll_x_pixels": geometry_x,
            "door_slot_alignment_scroll_byte": geometry_x // 2,
            "door_slot_alignment_mismatched_bytes": scores[geometry_x // 2],
            "door_slot_alignment_mismatched_scanlines": rows,
            "base_frame_scroll_byte": 0,
            "base_frame_policy": "Static gameplay chrome plus closed-loop strip at absolute byte zero (doors 1..3).",
            "comparison_layers": LAYERS["gameplay"],
            "comparison_note": "Door Overlays contains captured architecture and actors; compare the full authored map, retaining any differences rather than treating geometry as pixel equality."}


def compile_assets(check=False):
    art = Artwork()
    outputs, streams, compressed = {}, {}, {}

    def emit(name, data, compress=False, **metadata):
        outputs[name] = data
        if compress:
            digest = sha(data)
            if digest not in compressed:
                compressed[digest] = compress_zx0(data, use_cache=not check)
            packed = compressed[digest]
            require(decompress_zx0(packed, len(data)) == data, f"{name}: ZX0 round trip differs")
            packed_name = name[:-4] + ".zx0"
            outputs[packed_name] = packed
            streams[name] = {"raw_bytes": len(data), "zx0_bytes": len(packed),
                             "zx0_file": packed_name, "round_trip_verified": True, **metadata}
            print(f"{name}: raw={len(data)} ZX0={len(packed)} round-trip=OK", flush=True)

    emit("gime_palette.bin", art.palette)
    loading = art.render("loading")
    require(len(loading) == 24576, "invalid loading framebuffer size")
    emit("loading_fb.bin", loading, True)
    for i in range(3):
        emit(f"loading_page_{i}.bin", loading[i * PAGE:(i + 1) * PAGE], True)
    empty, filled, progress_inc, progress = loading_progress(art)
    emit("loading_empty_glyph.bin", empty)
    emit("loading_filled_glyph.bin", filled)
    emit("loading_progress.inc", progress_inc)
    chrome, strip = reference_components(art)
    base = composite(chrome, strip, 0)
    for stem, frame in (("gameplay_base", base), ("gameplay_chrome", chrome)):
        require(len(frame) == FRAME_BYTES and not any(frame[224 * 128:]), "invalid gameplay frame")
        emit(f"{stem}_fb.bin", frame, True)
        padded = frame + bytes(4 * PAGE - len(frame))
        for i in range(4):
            emit(f"{stem}_p{i}.bin", padded[i * PAGE:(i + 1) * PAGE], True)
    emit("hallway_strip_raw.bin", strip)
    tables, doors = hallway_tables(art)
    emit("hallway_tables.inc", tables)
    pages = [bytearray(PAGE) for _ in range(12)]
    for row in range(ROWS):
        raw = strip[row * WRAP:(row + 1) * WRAP]
        page, offset = divmod(row, ROWS_PER_PAGE)
        offset *= STRIDE
        pages[page][offset:offset + STRIDE] = raw + raw[:VIEW]
    for i, page in enumerate(pages):
        occupied = min(ROWS_PER_PAGE, ROWS - i * ROWS_PER_PAGE) * STRIDE
        require(not any(page[occupied:]), "nonzero hallway page padding")
        emit(f"hallway_strip_p{i:02d}.bin", bytes(page), True, physical_page=8 + i,
             occupied_bytes=occupied, free_bytes=PAGE - occupied)
    emit("hallway_strip_pages.bin", b"".join(pages), True)
    # Verify every byte position against the circular raw strip and physical page
    # layout, including the last possible 112-byte source span of each row.
    for scroll in range(WRAP):
        frame = composite(chrome, strip, scroll)
        for row in range(ROWS):
            page, row_in_page = divmod(row, ROWS_PER_PAGE)
            offset = row_in_page * STRIDE + scroll
            expected = bytes(strip[row * WRAP + (scroll + j) % WRAP] for j in range(VIEW))
            require(offset + VIEW <= PAGE and bytes(pages[page][offset:offset + VIEW]) == expected,
                    f"strip span mismatch at row {row}, scroll {scroll}")
            dest = (START_Y + row) * 128 + 8
            require(frame[dest:dest + VIEW] == expected, "reference framebuffer differs from page layout")
    alignment = alignment_report(art, chrome, strip)
    manifest = {"schema_version": SCHEMA, "compiler": "compile_phase1_assets.py",
                "pixel_format": "4bpp; even x in high nibble; odd x in low nibble",
                "zx0_format": "classic forward (ZX0 v1-compatible)", "page_bytes": PAGE,
                "gameplay_dimensions": [256, 225], "loading_dimensions": [256, 192],
                "inputs": dict(sorted(art.inputs.items())),
                "outputs": {name: {"bytes": len(data), "sha256": sha(data)} for name, data in sorted(outputs.items())},
                "streams": dict(sorted(streams.items())), "loading_progress": progress, "door_slots": doors,
                "alignment": alignment,
                "verification": {"unmapped_pixels": 0, "zx0_round_trips": len(streams),
                                 "all_round_trips_verified": True, "scroll_positions_verified": WRAP,
                                 "strip_spans_verified": ROWS * WRAP, "errors": 0}}
    outputs["compile-manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    errors = []
    if check:
        for name, data in outputs.items():
            path = OUT / name
            if not path.exists() or path.read_bytes() != data:
                errors.append(f"missing or stale output: {name}")
        if OUT.exists():
            errors += [f"unexpected output: {p.name}" for p in OUT.iterdir() if p.name not in outputs]
        for error in errors:
            print(error, file=sys.stderr)
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        for name, data in outputs.items():
            (OUT / name).write_bytes(data)
    print("Alignment: door slots scroll_x=" + str(alignment["door_slot_alignment_scroll_x_pixels"]) +
          " px; best pixel match=" + str(alignment["best_match_scroll_x_pixels"]) +
          "; mismatched bytes=" + str(alignment["best_match_mismatched_bytes"]))
    print(f"{'CHECK' if check else 'BUILD'}: {len(outputs)} outputs; {len(streams)} ZX0 round-trips; "
          f"{ROWS * WRAP} strip spans; 0 unmapped pixels; {len(errors)} errors")
    return 1 if errors else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify deterministic outputs without replacing them")
    args = parser.parse_args()
    try:
        return compile_assets(args.check)
    except (ValueError, KeyError, OSError, ET.ParseError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
