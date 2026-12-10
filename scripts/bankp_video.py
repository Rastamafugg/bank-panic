"""Bank Panic ROM verification, graphics decode, and MAME 0.220 RGB renderer."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import zipfile
import zlib
from functools import lru_cache

from PIL import Image


SOURCE_ROOT = "https://github.com/mamedev/mame/blob/mame0220/src/mame"
DRIVER_SOURCE = f"{SOURCE_ROOT}/drivers/bankp.cpp"
VIDEO_SOURCE = f"{SOURCE_ROOT}/video/bankp.cpp"
DEFAULT_ROM_ZIP = "/home/rastamafugg/mame/roms/bankp.zip"
VIEWPORT = (24, 16, 248, 240)  # left, top, right exclusive, bottom exclusive

# Region, filename, load offset, byte size, CRC32, SHA-1
ROM_MEMBERS = (
    ("maincpu", "epr-6175.7e", 0x0000, 0x4000, "044552b8", "8d50ba062483d4789cfd3ed86cea53dff0ff6968"),
    ("maincpu", "epr-6174.7f", 0x4000, 0x4000, "d29b1598", "8c1ee4d23d8d6f93af3e22f2cba189b0055994fb"),
    ("maincpu", "epr-6173.7h", 0x8000, 0x4000, "b8405d38", "0f62a972f38b4ddcea77eb0e1d76c70ddbcb7b11"),
    ("maincpu", "epr-6176.7d", 0xC000, 0x2000, "c98ac200", "1bdb87868deebe03da18280e617530c24118da1c"),
    ("gfx1", "epr-6165.5l", 0x0000, 0x2000, "aef34a93", "513895cd3144977b3d9b5ac7f2bf40384d69e157"),
    ("gfx1", "epr-6166.5k", 0x2000, 0x2000, "ca13cb11", "3aca0b0d3f052a742e1cd0b96bfad834e78fcd7d"),
    ("gfx2", "epr-6172.5b", 0x0000, 0x2000, "c4c4878b", "423143d81408eda96f87bdc3a306517c473cbe00"),
    ("gfx2", "epr-6171.5d", 0x2000, 0x2000, "a18165a1", "9a7513ea84f9231edba4e637df28a1705c8cdeb0"),
    ("gfx2", "epr-6170.5e", 0x4000, 0x2000, "b58aa8fa", "432b43cd9af4e3dab579cfd191b731aa11ceb121"),
    ("gfx2", "epr-6169.5f", 0x6000, 0x2000, "1aa37fce", "6e2402683145de8972a53c9ec01da9a422392bed"),
    ("gfx2", "epr-6168.5h", 0x8000, 0x2000, "05f3a867", "9da11c3cea967c5f0d7397c0ff4f87b4b1446c4c"),
    ("gfx2", "epr-6167.5i", 0xA000, 0x2000, "3fa337e1", "5fdc45436be27cceb5157bd6201c30e3de28fd7b"),
    ("proms", "pr-6177.8a", 0x0000, 0x0020, "eb70c5ae", "13613dad6c14004278f777d6f3f62712a2a85773"),
    ("proms", "pr-6178.6f", 0x0020, 0x0100, "0acca001", "54c354d825a24a9085867b114a2cd6835baebe55"),
    ("proms", "pr-6179.5a", 0x0120, 0x0100, "e53bafdb", "7a414f6db5476dd7d0217e5b846ed931381eda02"),
    ("user1", "315-5074.2c.bin", 0x0000, 0x025B, "2e57bbba", "c3e45e8a972342779442e50872a2f5f2d61e9c0a"),
)


def load_rom_archive(path: str | Path | None = None) -> tuple[dict, dict[str, bytes]]:
    """Return the manifest and member contents after verifying the entire archive."""
    if path is None:
        path = os.environ.get("BANKP_ROM_ZIP") or DEFAULT_ROM_ZIP
    archive_bytes = Path(path).read_bytes()
    members = {}
    records = []
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        expected_names = {name for _, name, *_ in ROM_MEMBERS}
        names = archive.namelist()
        if len(names) != len(expected_names) or set(names) != expected_names:
            raise ValueError("archive must contain the 16 dumped MAME 0.220 bankp ROMs exactly once")
        for region, name, offset, size, crc32, sha1 in ROM_MEMBERS:
            if archive.getinfo(name).file_size != size:
                raise ValueError(f"{name}: expected {size} bytes")
            data = archive.read(name)
            if f"{zlib.crc32(data):08x}" != crc32 or hashlib.sha1(data).hexdigest() != sha1:
                raise ValueError(f"{name}: CRC32 or SHA-1 differs from MAME 0.220")
            members[name] = data
            records.append({
                "name": name, "region": region, "offset": offset, "size": size,
                "crc32": crc32, "sha1": sha1,
                "sha256": hashlib.sha256(data).hexdigest(),
            })
    manifest = {
        "driver": "bankp",
        "source": DRIVER_SOURCE,
        "archive_sha256": hashlib.sha256(archive_bytes).hexdigest(),
        "files": records,
        "undumped": [{"name": "315-5073.pal16l4", "region": "user1"}],
    }
    return manifest, members


def decode_palette_prom(prom: bytes) -> list[tuple[int, int, int]]:
    """Decode the 32 master colors with MAME's integer resistor weights."""
    if len(prom) != 32:
        raise ValueError("master palette PROM must contain 32 bytes")

    def weighted(value: int, weights: tuple[int, ...]) -> int:
        return sum((value >> bit & 1) * weight for bit, weight in enumerate(weights))

    rgb_weights = (0x21, 0x47, 0x97)
    return [
        (weighted(value, rgb_weights), weighted(value >> 3, rgb_weights),
         weighted(value >> 6, rgb_weights[1:]))
        for value in prom
    ]


def decode_color_lookup(prom: bytes, bits_per_pixel: int) -> list[list[int]]:
    """Return the active color groups and their indirect palette indices."""
    if len(prom) != 256 or bits_per_pixel not in (2, 3):
        raise ValueError("expected a 256-byte lookup PROM for 2-bit or 3-bit graphics")
    pens = 1 << bits_per_pixel
    return [[value & 0x0F for value in prom[start:start + pens]]
            for start in range(0, 128, pens)]


def decode_tiles(data: bytes, layer_id: str) -> list[bytes]:
    """Decode MAME's MSB-numbered bit offsets; first plane is highest pen bit."""
    if layer_id == "gfx1":
        count, size, planes, xs, stride = 1024, 0x4000, (0, 4), (67, 66, 65, 64, 3, 2, 1, 0), 128
    elif layer_id == "gfx2":
        count, size, planes, xs, stride = 2048, 0xC000, (0, 131072, 262144), tuple(range(7, -1, -1)), 64
    else:
        raise ValueError("layer_id must be 'gfx1' or 'gfx2'")
    if len(data) != size:
        raise ValueError(f"{layer_id}: expected {size} region bytes")
    return [bytes(sum(((data[(n * stride + y * 8 + x + p) // 8]
                        >> (7 - (n * stride + y * 8 + x + p) % 8)) & 1)
                       << (len(planes) - 1 - b) for b, p in enumerate(planes))
                  for y in range(8) for x in xs) for n in range(count)]


class BankPVideo:
    """Verified ROM assets and the MAME 0.220 tilemap compositor."""

    def __init__(self, path: str | Path | None = None):
        self.manifest, self.members = load_rom_archive(path)
        self.palette = decode_palette_prom(self.members["pr-6177.8a"])
        self.lookups = {name: decode_color_lookup(self.members[prom], bits)
                        for name, prom, bits in (("gfx1", "pr-6178.6f", 2), ("gfx2", "pr-6179.5a", 3))}
        self.tiles = {}
        for name in ("gfx1", "gfx2"):
            region = b"".join(self.members[filename] for r, filename, *_ in ROM_MEMBERS if r == name)
            self.tiles[name] = decode_tiles(region, name)

    def render_layer(self, layer_id: str, vram_4096: bytes, scroll_x: int = 0,
                     priority_reg: int = 0, *, transparent: bool = True) -> Image.Image:
        """Return the visible 224x224 RGBA layer; alpha is based on indirect color 0.

        VRAM is the contiguous F000-FFFF range. priority_reg is the full port 07
        value, including flip-screen bit 5. gfx1 alone uses port 05 scrolling.
        """
        if len(vram_4096) != 4096:
            raise ValueError("vram_4096 must contain exactly F000-FFFF (4096 bytes)")
        if layer_id not in self.tiles:
            raise ValueError("layer_id must be 'gfx1' or 'gfx2'")
        fg = layer_id == "gfx1"
        base = 0 if fg else 2048
        flipped = bool(priority_reg & 0x20)
        scroll = (scroll_x & 255) if fg else 0
        pixels = []
        for sy in range(VIEWPORT[1], VIEWPORT[3]):
            for sx in range(VIEWPORT[0], VIEWPORT[2]):
                x, y = (sx + scroll) & 255, sy
                if flipped:
                    # MAME flips around visible center x=136: xextent=272.
                    # Its 240-scroll register plus xextent-256 cancels to 256-scroll.
                    x, y = (255 - sx - scroll) & 255, 255 - sy
                index = (y // 8) * 32 + x // 8
                attr = vram_4096[base + 1024 + index]
                code = vram_4096[base + index] + 256 * (attr & (3 if fg else 7))
                color = attr >> (3 if fg else 4)
                tx = (x & 7) ^ (7 if attr & (4 if fg else 8) else 0)
                pen = self.tiles[layer_id][code][(y & 7) * 8 + tx]
                indirect = self.lookups[layer_id][color][pen]
                pixels.append(self.palette[indirect] + (0 if transparent and indirect == 0 else 255,))
        image = Image.new("RGBA", (224, 224))
        image.putdata(pixels)
        return image

    def render_frame(self, vram_4096: bytes, scroll_x: int = 0, priority_reg: int = 0) -> Image.Image:
        bottom, top = ("gfx2", "gfx1") if (priority_reg & 3) < 2 else ("gfx1", "gfx2")
        image = self.render_layer(bottom, vram_4096, scroll_x, priority_reg, transparent=False)
        image.alpha_composite(self.render_layer(top, vram_4096, scroll_x, priority_reg))
        return image.convert("RGB")


@lru_cache(maxsize=4)
def _video(path: str) -> BankPVideo:
    return BankPVideo(path)


def render_frame(vram_4096: bytes, scroll_x: int = 0, priority_reg: int = 0) -> Image.Image:
    return _video(os.environ.get("BANKP_ROM_ZIP") or DEFAULT_ROM_ZIP).render_frame(vram_4096, scroll_x, priority_reg)


def render_layer(layer_id: str, vram_4096: bytes, scroll_x: int = 0,
                 priority_reg: int = 0, *, transparent: bool = True) -> Image.Image:
    return _video(os.environ.get("BANKP_ROM_ZIP") or DEFAULT_ROM_ZIP).render_layer(
        layer_id, vram_4096, scroll_x, priority_reg, transparent=transparent)
