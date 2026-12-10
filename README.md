# Bank Panic for the CoCo 3/GMC

This project converts Bank Panic (1984, Sanritsu / Sega) to native 6809 code for a 512 KiB CoCo 3 and a four-bank, 64 KiB Games Master Cartridge (GMC). The arcade board runs a Z80 at 2.578080 MHz, displays 224×224 pixels at approximately 61.034 Hz, and uses three SN76489 chips. Its graphics lookups address 16 active colors from a 32-entry palette PROM. [Arcade evidence](wiki/extraction.html)

The target profile uses a 512 KiB CoCo 3 and a Games Master Cartridge (GMC) with a planned four-bank, 64 KiB ROM and one SN76489 programmable sound generator (PSG). The authored display profile is 256×225 with 16 RGB colors, 32×28 tiles of 8×8 pixels, a 128-byte row stride, and four memory management unit (MMU) pages per framebuffer. The centered 224×224 reference viewport has zero cropping. Each active arcade palette index maps to a distinct GIME color. Startup uses a separate 256×192 layout. [Display layouts](wiki/coco-layouts.html) · [Memory map](wiki/memory-map.html)

The Tiled workspace contains 8 external tilesets (TSX) and 46 maps (TMX). The maps cover 25 arcade tile compositions, one screenshot-backed arcade state record, 18 CoCo screen layouts, and two stitched 12-door hallway references, each 108×28 tiles (864×224 pixels). The `retro-design-v1` schema preserves semantic layers and typed objects for a future browser editor with Tiled import, export, and animation playback. The planned one-shot build compiles the extracted Bank Panic tilesets, 18 CoCo Bank Panic TMX screens, the 12-door closed-loop hallway TMX, 23 captured SN76489 audio cues and disassembled Z80 attract, demo and gameplay tables directly into the CoCo 3/GMC port. The compiler consumes `tiled/`, `assets/arcade/mechanics-reference.json`, `assets/arcade/attract-audit.json` and `assets/arcade/audio/cue-XX/events.tsv.gz`. [Roadmap](wiki/roadmap.html)

Phase 0 environment, graphics, audio and layout checks passed. Phase 1 emulator gates pass in XRoar 1.10 and MAME 0.220; physical CoCo 3 display, reset and GMC listening remain pending. See the [Phase 1 verification receipts](wiki/roadmap.html#phase1-verification).

## Build commands

Run the Bash commands from the project root in Ubuntu WSL. The PowerShell script forwards commands to WSL. `extract` requires the local ROM and capture inputs.

| Target | WSL | PowerShell | Status |
| --- | --- | --- | --- |
| `check-env` | `bash scripts/build.sh check-env` | `.\bank-panic.ps1 check-env` | Available. Checks Python and Pillow, assembler, emulators, C compiler and MAME ROM verification. |
| `extract` | `bash scripts/build.sh extract` | `.\bank-panic.ps1 extract` | Available. Regenerates graphics and screen exports from the required local inputs. |
| `check-assets` | `bash scripts/build.sh check-assets` | `.\bank-panic.ps1 check-assets` | Available. Verified with 0 errors across 46 TMX maps, 8 TSX tilesets and 19 CoCo PNG previews; 25/25 arcade tile compositions are pixel-identical, bomb-door is one additional state-only capture, and 23/23 audio events.tsv.gz files pass compressed and uncompressed SHA-256 checks. |
| `audio-tester` | `bash scripts/build.sh audio-tester` | `.\bank-panic.ps1 audio-tester` | Planned. Builds and verifies a standalone Games Master Cartridge (GMC) audio test. |
| `game-phase1` | `bash scripts/build.sh game-phase1` | `.\bank-panic.ps1 game-phase1` | Available. Compiles Phase 1 assets, builds the GMC ROM and verifies its emulator receipts. |
| `game-phase1-run` | `bash scripts/build.sh game-phase1-run` | `.\bank-panic.ps1 game-phase1-run` | Available. Runs the Phase 1 GMC ROM in XRoar. |
| `game` | `bash scripts/build.sh game` | `.\bank-panic.ps1 game` | Available. Alias for the Phase 1 build and verification. |
| `game-run` | `bash scripts/build.sh game-run` | `.\bank-panic.ps1 game-run` | Available. Alias for running the GMC ROM in XRoar. |

## Phase 1 milestone status

The receipts in `build/bankp-game/phase1-verification.json`, `build/bankp-game-manifest.json`, `build/phase1-assets/compile-manifest.json`, and `build/bankp-game/phase1-file-inventory.txt` record the following measured results:

- **ROM and compiler:** SHA-256 `7b6d167116c8ce1eac06a7ecbbf3dfaf90f2adb29471ebf0fcd995aa35e6dbcf`; 65,536 bytes. Four-bank use is `0: 3,443 B; 1: 786 B; 2: 883 B; 3: 534 B`; highest written offset `$1FFF`, within the `$3DFF` readable limit. Verified ZX0 streams are 601 B for loading, 849 B for gameplay chrome, and 1,690 B for all 12 hallway pages.
- **XRoar 1.10:** Cold autorun displayed the animated `256×192` loading screen and handed off to `256×225`. Across 241 refreshes there were 60 commits, 181 intentional holds and 0 misses. All 122 comparisons of 28,800-byte framebuffers were pixel-exact across both wrap directions and both buffers. Peak active cycles were 26,092 for A and B (`≤ 27,000`); minimum PSG spacing was 20 cycles / 11.1746 µs. There were 0 post-handoff `$FF40` writes; `$A5`/`$5A` guard tails remained intact and scanline 224 remained black.
- **MAME 0.220:** 120 refreshes, 29 commits and 0 misses; 4/4 `$FF40` bank signatures and GIME writes verified, Becker disabled, and 0 post-handoff `$FF40` writes. The `$FF44` mirror fixture was rejected with `BOOT_ERROR=$11`.
- **Hardware:** Physical CoCo 3 display, reset and GMC listening remain pending.

The `check-assets` target runs both read-only exporter checks below and verifies all 23 audio trace hashes without writing files.

```bash
python3 scripts/export_screens.py --check
python3 scripts/export_coco_screens.py --check
```

From PowerShell, prefix each line with `wsl`.

## Documentation

[Screen flow and pipeline](wiki/screen-flow-and-pipeline.html) · [Wiki](wiki/index.html) · [Game design](wiki/game-design.html) · [CoCo layouts](wiki/coco-layouts.html) · [Memory map](wiki/memory-map.html) · [Roadmap](wiki/roadmap.html) · [Extraction](wiki/extraction.html) · [Lessons](wiki/lessons.html) · [Hardware and assembly reference](wiki/release/reference/index.html)
