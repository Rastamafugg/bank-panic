#!/usr/bin/env python3
"""Verify all Bank Panic ROMs and decode MAME 0.220 palettes and tile atlases."""

import argparse
import json
from pathlib import Path
import zipfile
import hashlib
from collections import Counter
from PIL import Image

from bankp_video import VIDEO_SOURCE, DRIVER_SOURCE, BankPVideo


ROOT = Path(__file__).resolve().parents[1]


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as target:
        json.dump(data, target, indent=2)
        target.write("\n")


def sheet(tiles, palette, lookup=None, columns=32, transparent=False):
    """Atlas tile ID = color * tile_count + code, in MAME's unrotated orientation."""
    count = len(tiles) * (len(lookup) if lookup else 1)
    image = Image.new("RGBA", (columns * 8, ((count + columns - 1) // columns) * 8))
    for color in range(len(lookup) if lookup else 1):
        for code, tile in enumerate(tiles):
            indices = [lookup[color][p] if lookup else p for p in tile]
            cell = Image.new("RGBA", (8, 8))
            cell.putdata([tuple(palette[i]) + (0 if transparent and i == 0 else 255,) for i in indices])
            gid = color * len(tiles) + code
            image.paste(cell, ((gid % columns) * 8, (gid // columns) * 8))
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, help="archive path (defaults to BANKP_ROM_ZIP or the WSL ROM path)")
    parser.add_argument("--out", type=Path, default=ROOT / "assets" / "arcade")
    args = parser.parse_args()
    try:
        video = BankPVideo(args.rom)
        manifest = video.manifest
        palette = {
            "source": VIDEO_SOURCE,
            "master_rgb": video.palette,
            "resistor_weights": {"red_green": [33, 71, 151], "blue": [71, 151]},
            "transparent_master_index": 0,
            "transparency_rule": "Every source pen whose lookup value is 0 is transparent, not necessarily source pen 0. Opaque passes ignore transparency.",
            "priority_modes": {"0": ["gfx2 opaque", "gfx1 transparent"], "1": ["gfx2 opaque", "gfx1 transparent"], "2": ["gfx1 opaque", "gfx2 transparent"], "3": ["gfx1 opaque", "gfx2 transparent (MAME labels mode 3 a guess)"]},
            "lookup_prom_usage": "First 128 bytes of each 256-byte PROM; low nibble only; both layers index master colors 0..15.",
        }
        for layer, lookup in video.lookups.items():
            palette[layer + "_lookup"] = lookup
            palette[layer + "_rgb"] = [[video.palette[i] for i in group] for group in lookup]
            palette[layer + "_transparent_pens"] = [[p for p, i in enumerate(group) if i == 0] for group in lookup]
            palette[layer + "_color_usage"] = {"lookup_entries_per_master_index": dict(sorted(Counter(i for group in lookup for i in group).items())), "source_pen_counts": dict(sorted(Counter(p for tile in video.tiles[layer] for p in tile).items()))}
        write_json(args.out / "rom-manifest.json", manifest)
        write_json(args.out / "gfx" / "palette.json", palette)
        gfx_manifest = {
            "sources": [DRIVER_SOURCE, VIDEO_SOURCE], "tile_size": [8, 8],
            "orientation": "ROT0", "tile_id_base": 0,
            "tiled_gid": "tileset firstgid + local tile ID",
            "decode": {
                "bit_numbering": "Offset 0 is byte bit 7; first plane contributes highest pen bit.",
                "gfx1": {"count": 1024, "plane_offsets_bits": [0, 4], "x_offsets_bits": [67, 66, 65, 64, 3, 2, 1, 0], "y_offsets_bits": list(range(0, 64, 8)), "stride_bits": 128},
                "gfx2": {"count": 2048, "plane_offsets_bits": [0, 131072, 262144], "x_offsets_bits": list(range(7, -1, -1)), "y_offsets_bits": list(range(0, 64, 8)), "stride_bits": 64},
            },
            "render": {
                "viewport_xyxy_exclusive": [24, 16, 248, 240],
                "vram": "F000-F3FF gfx1 codes; F400-F7FF gfx1 attributes; F800-FBFF gfx2 codes; FC00-FFFF gfx2 attributes; row-major 32x32 tiles",
                "gfx1": "code = byte + 256*(attr&3); color = attr>>3; flipX = bool(attr&4)",
                "gfx2": "code = byte + 256*(attr&7); color = attr>>4; flipX = bool(attr&8)",
                "unflipped_source_xy": "((screen_x + scroll)&255, screen_y)",
                "flipped_source_xy": "((255 - screen_x - scroll)&255, 255 - screen_y)",
                "scroll": "port 05 for gfx1; zero for gfx2; screen flip from port 07 bit 5",
            },
            "sheets": [],
        }
        for layer, tiles in video.tiles.items():
            for variant in ("raw", "sheet", "opaque"):
                raw = variant == "raw"
                colors = [(round(p * 255 / ((4 if layer == "gfx1" else 8) - 1)),) * 3 for p in range(4 if layer == "gfx1" else 8)] if raw else video.palette
                image = sheet(tiles, colors, None if raw else video.lookups[layer], 32 if raw else 256, variant == "sheet")
                filename = f"{layer}-{variant}.png"
                path = args.out / "gfx" / filename
                image.save(path)
                gfx_manifest["sheets"].append({"layer": layer, "variant": variant, "path": "gfx/" + filename, "width": image.width, "height": image.height, "columns": image.width // 8, "rows": image.height // 8, "tile_count": (image.width // 8) * (image.height // 8), "code_count": len(tiles), "color_count": 1 if raw else len(video.lookups[layer]), "local_tile_id": "code" if raw else f"color * {len(tiles)} + code", "alpha": "indirect master index 0" if variant == "sheet" else "opaque", "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        gfx_manifest["palette_sha256"] = hashlib.sha256((args.out / "gfx" / "palette.json").read_bytes()).hexdigest()
        write_json(args.out / "gfx" / "gfx-manifest.json", gfx_manifest)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Verified {len(manifest['files'])} ROMs and wrote palette metadata to {args.out}")


if __name__ == "__main__":
    main()
