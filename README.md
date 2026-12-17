# Bank Panic for the CoCo 3/GMC

This project converts Bank Panic (1984, Sanritsu / Sega) to native 6809 code for a 512 KiB CoCo 3 and a four-bank, 64 KiB Games Master Cartridge (GMC). The arcade board runs a Z80 at 2.578080 MHz, displays 224×224 pixels at approximately 61.034 Hz, and uses three SN76489 chips. Its graphics lookups address 16 active colors from a 32-entry palette PROM. [Arcade evidence](wiki/extraction.html)

The target profile uses a 512 KiB CoCo 3 and a Games Master Cartridge (GMC) with a four-bank, 64 KiB ROM and one SN76489 programmable sound generator (PSG). Phase 1 and Phase 2 use a 256×225 display with 16 RGB colors, 32×28 tiles of 8×8 pixels, a 128-byte row stride and two four-page framebuffer owners. Phase 3 uses pages `$00-$07` as one eight-page, 256-byte-stride circular ring framebuffer with GIME hardware scrolling. Each active arcade palette index maps to a distinct GIME color. Startup uses a separate 256×192 layout. [Display layouts](wiki/coco-layouts.html) · [Memory map](wiki/memory-map.html)

The Tiled workspace contains 8 external tilesets (TSX) and 46 maps (TMX). The maps cover 25 arcade tile compositions, one screenshot-backed arcade state record, 18 CoCo screen layouts, and two stitched 12-door hallway references, each 108×28 tiles (864×224 pixels). The `retro-design-v1` schema preserves semantic layers and typed objects for a future browser editor with Tiled import, export, and animation playback. Phase 1–3 build targets compile the extracted graphics, authored displays, hallway assets and gameplay tables; Phase 4 compiles and verifies the standalone audio tester. Attract work remains planned for later phases. The compiler consumes `tiled/`, `assets/arcade/mechanics-reference.json`, `assets/arcade/attract-audit.json` and `assets/arcade/audio/cue-XX/events.tsv.gz`. [Roadmap](wiki/roadmap.html)

Phase 0 checks passed. Phase 3 (Gameplay and Progression) and Phase 4 (Standalone GMC SN76489 Audio Tester) are complete and verified in XRoar 1.10 and MAME 0.220; `check-assets` and the Phase 1–3 regression targets pass. Phases 5–7 and physical CoCo 3 display, reset and GMC listening checks remain pending. See the [Phase 4 verification receipts](wiki/roadmap.html#phase4-verification), [Phase 3 verification receipts](wiki/roadmap.html#phase3-verification), [Phase 2 verification receipts](wiki/roadmap.html#phase2-verification) and [Phase 1 regression receipts](wiki/roadmap.html#phase1-verification).

## Build commands

Run the Bash commands from the project root in Ubuntu WSL. The PowerShell script forwards commands to WSL. `extract` requires the local ROM and capture inputs.

| Target | WSL | PowerShell | Status |
| --- | --- | --- | --- |
| `check-env` | `bash scripts/build.sh check-env` | `.\bank-panic.ps1 check-env` | Available. Checks Python and Pillow, assembler, emulators, C compiler and MAME ROM verification. |
| `extract` | `bash scripts/build.sh extract` | `.\bank-panic.ps1 extract` | Available. Regenerates graphics and screen exports from the required local inputs. |
| `check-assets` | `bash scripts/build.sh check-assets` | `.\bank-panic.ps1 check-assets` | Available. Verified with 0 errors across 46 TMX maps, 8 TSX tilesets and 19 CoCo PNG previews; 25/25 arcade tile compositions are pixel-identical, bomb-door is one additional state-only capture, and 23/23 audio events.tsv.gz files pass compressed and uncompressed SHA-256 checks. |
| `audio-phase4` | `bash scripts/build.sh audio-phase4` | `.\bank-panic.ps1 audio-phase4` | Available. Builds and verifies the standalone Phase 4 GMC audio tester. |
| `audio-phase4-run` | `bash scripts/build.sh audio-phase4-run` | `.\bank-panic.ps1 audio-phase4-run` | Available. Builds and runs the Phase 4 tester in XRoar. |
| `game-phase3` | `bash scripts/build.sh game-phase3` | `.\bank-panic.ps1 game-phase3` | Available. Compiles Phase 3 assets, builds `build/bankp-game.rom` and verifies XRoar and MAME receipts. |
| `game-phase3-run` | `bash scripts/build.sh game-phase3-run` | `.\bank-panic.ps1 game-phase3-run` | Available. Builds and runs the Phase 3 GMC ROM in XRoar (`E` toggles Easy Mode; `T` toggles Visitor-Variant Test Mode). |
| `game-phase3-visitor-test` | `bash scripts/build.sh game-phase3-visitor-test` | `.\bank-panic.ps1 game-phase3-visitor-test` | Available. Compiles Phase 3 assets and builds the direct-boot Visitor-Variant Test Mode ROM (`build/bankp-visitor-test.rom`), preserving canonical `build/bankp-game.rom` (alias: `game-visitor-test`). |
| `game-phase2` | `bash scripts/build.sh game-phase2` | `.\bank-panic.ps1 game-phase2` | Available. Compiles Phase 2 assets, builds the GMC ROM and verifies XRoar and MAME receipts. |
| `game-phase2-run` | `bash scripts/build.sh game-phase2-run` | `.\bank-panic.ps1 game-phase2-run` | Available. Runs the Phase 2 GMC ROM in XRoar. |
| `game-phase1` | `bash scripts/build.sh game-phase1` | `.\bank-panic.ps1 game-phase1` | Available. Retained Phase 1 regression build and verification. |
| `game-phase1-run` | `bash scripts/build.sh game-phase1-run` | `.\bank-panic.ps1 game-phase1-run` | Available. Runs the Phase 1 regression ROM in XRoar. |
| `game` | `bash scripts/build.sh game` | `.\bank-panic.ps1 game` | Available. Alias for the Phase 3 build and verification. |
| `game-run` | `bash scripts/build.sh game-run` | `.\bank-panic.ps1 game-run` | Available. Alias for running the Phase 3 GMC ROM in XRoar. |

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

## Phase 2 milestone status

The receipts in `build/bankp-game/phase2-verification.json`, `build/bankp-game-manifest.json` and `build/phase2-assets/compile-manifest.json` record these measured results:

- **ROM and compiled assets:** SHA-256 `1a58ea81ba97245276fe705626c53e8e3034b88ecb20cda1cd9b3c20dce95729`; 65,536 B. Four-bank use is `0: 3,924 B; 1: 4,343 B; 2: 4,059 B; 3: 4,427 B`. The highest written offset is `$1FFF`, below `$3DFF`. ZX0 assets remain sprites on `$14-$19` (8,041 B), HUD on `$1C` (507 B), and hallway on `$08-$13` (1,690 B).
- **XRoar 1.10:** 2,369 VBLANKs, 181 commits, 2,188 intentional holds and 0 misses. All 183 full-frame comparisons (5,270,400 B) had 0 mismatches across both buffers, both wrap directions, horizontal clipping, 12 shutter stages, 10 visitor poses, and the automatic warning/open/visitor/close lifecycle. Calibrated peaks were stationary A=17,697 / B=17,676 and scrolling A=22,873 / B=23,128 cycles (limit 27,000). PSG mute spacing was 11.175 microseconds; guard tails and black scanline 224 remained intact.
- **MAME 0.220:** 1,075 VBLANKs, 674 commits and 0 misses. All 8 physical PIA1 controls passed with `INPUT_OVERRIDE_EN=0`, including 1/2/3 speed selection; 4/4 `$FF40` signatures passed, Becker was disabled, post-handoff `$FF40` writes were 0, and `$FF44` was rejected. Independently calibrated active peaks were A=23,022 / B=23,062 cycles.
- **Descending warning:** Source cells 08 / 14 / 18 / 20 / 22 place the red bar in successive yellow boxes, top to bottom; cell 00 is idle. All three triggered doors show the sequence in both buffers, open automatically at the bottom, reveal visitors, close and restore their backgrounds.
- **Phase 1 regression and hardware:** `game-phase1` still passes with 26,092-cycle peaks and 0 misses. Physical CoCo 3 display, reset and GMC listening checks remain pending.
- **Interactive controls and detents:** Left/Right scroll; A/S/D trigger the Left/Center/Right doors; 1/2/3 select LOW / ARCADE / HIGH (50% / 100% / 200%). Closed-hallway door travel measured exactly 72 / 36 / 18 refreshes in both directions, including the wrap seam. Start byte 424 centers doors 1/2/3. Releasing during a door pitch automatically glides to `(d*36-8) mod 432`; direction stays locked until that detent. Active sprite composition uses additional bounded refresh passes.

## Phase 3 milestone status

The current receipts are recorded in `build/bankp-game/phase3-verification.json`, `build/bankp-game-manifest.json`, `build/phase3-assets/compile-manifest.json`, and `assets/arcade/phase3-animations.json`.

- **Canonical and Visitor Test Mode ROMs and capacity:** `build/bankp-game.rom` is a deterministic 65,536-byte image with SHA-256 `d0c16b8ba12a409c9a0e77e9c20055b21b9a8f879d1a58f3965b0a747792e15c`, and the direct-boot Visitor-Variant Test Mode ROM `build/bankp-visitor-test.rom` is 65,536 bytes with SHA-256 `04b7f3d0bd8deb8c19afa582d418974766de51b57bfd32ab071b77e56f62961e`. Each of the four 16,384-byte banks has its highest written offset below `$3DFF`: Bank 0 uses 15,871 B (`$3DFE`), Bank 1 uses 15,871 B (`$3DFE`), Bank 2 uses 15,868 B (`$3DFB`), and Bank 3 uses 15,866 B (`$3DF9`). Total occupied payload is 63,476 B of 63,488 readable bytes, leaving 12 readable B free. The ROM manifest records 43 ZX0 streams totaling 62,215 B, plus a 1,253-byte bootstrap and four 2-byte bank signatures (`62,215 + 1,253 + 8 = 63,476` B). The asset compile manifest records 22 Phase 3 ZX0 outputs totaling 43,383 B and a conservative archival ZX0 sum of 62,585 B across Phases 1–3 (903 readable B remaining). Code ends are `resident_end` `$DE4A` (`< $DFF0`), `core_used_end` `$FD16` (`< $FEF4`), and `gameplay_used_end` `$FDE5` (`< $FE00`).

- **Assets, HUD, animation catalog, and generated tables:** [`assets/arcade/phase3-animations.json`](assets/arcade/phase3-animations.json) uses schema `bank-panic-animations-v1` and contains 64 animations, 322 frames, 101 runtime sprite poses (IDs `0–100`, including 12 authentic male/female customer-shot reaction poses `[42, 90–100]`, five authentic blue-dress female customer frames `[75, 86, 87, 88, 89]` with zero native mirror payload bytes, and 16×16 plaque-preserving closed-door impact/defuse overlays), and 42 Visitor-Variant Test Mode entries. It is the shared source for validation, external UI/web tools, and the generated 6809 tables at [`build/phase3-assets/phase3_animations.inc`](build/phase3-assets/phase3_animations.inc), produced by `scripts/compile_phase3_assets.py`. The Phase 3 compile manifest records 161 HUD/overlay entries (including 38 authentic `gfx2` bank-7 font glyphs, a single blue `FAIR` readout at `Y = 40` transitioning to the rounded average `0:xx` via `$586C` with zero duplicate rows, clean `Y = 48..55` chrome with zero idle black squares and a live in-door red/white `0:xx` countdown and 6-letter white `UNFAIR` at `Y = 64` above the robber's head, progressive downward unscrolling for 16×32 customer-back wanted posters `8 -> 16 -> 32` rows with red door numbers `1–12` and downed-robber `$B0F7` wanted posters `8 -> 16 -> 24` rows, live bank teller quill-writing and left/right/center head-look animations, and Game Over banner outward unscrolling `0 -> 6`, color cycling, and inward rescrolling `6 -> 0`). [`scripts/validate_animations.py`](scripts/validate_animations.py) runs under `check-assets`; it checks schema and sprite references, runtime reveal stages, positive frame durations, 16-entry difficulty tables, documented character/color transitions, and closed-door alignment. Poses 32 (`bomb-active`), 44 (`bomb-defuse-flash`), and 45 (`closed-door-impact`) each match 3,456 structural pixels offline with zero mismatches, and runtime 16×16 plaque-preserving `pose 44`/`45` overlays preserve every target door's authored plaque across all 12 doors (24 plaque cases, 0 mismatched pixels).

- **Corrected bomb, customer, and animation mappings:** Bombs use centered pose 32 with native `x=100` dynamite/fuse projected over the closed door, fuse inset `(16,8)`, and no open-door trim. Behaviors 1/3 force red (`var 1`); behavior 2 forces blue (`var 0`) for non-green variants. Customer sequences are blue male `20 -> 24 -> 20 -> 47 -> 48`, red-dress female `49 -> 62 -> 50 -> 25 -> 61`, green male `14 -> 26 -> 14 -> 51 -> 52`, and authentic blue-dress female `75 -> 86 -> 87 -> 88 -> 87 -> 89` (used directly and on bit-3 green-robber hostage rescue). Hat-boy subtype 2 uses `39 -> 34 -> 40 -> 35`; subtype 1 uses `39 -> 84 <-> 85` and has no money-bag reward or deposit. Customer shots play authentic four-stage male/female seated reactions (`42 -> 90 -> 91 -> 90`, `92 -> 93 -> 94 -> 93`, `95 -> 96 -> 97 -> 96`, and `98 -> 99 -> 100 -> 99`) retaining gender and clothing without using `UNFAIR`, thief firing retains pose 82, and chained follow-up clears behavior to `0`.

- **Visitor-Variant Test Mode:** All 42 Visitor-Variant Test Mode entries start directly centered on Door 1 with zero startup rotation (`movement_steps = 0` on direct boot `build/bankp-visitor-test.rom`), covering every door sprite, hostage disguise, rescue, customer-shot reaction, multi-deposit, ambush, bomb, and closed-door impact combination across Doors 1–12 and wrapping cleanly back to Door 1. Door 12 leaves no ghost-robber closed-door residue across adjacent variants (249 and 291 checked closed VBLANKs with 0 pixel differences). Bomb test index 19 (Door 8) counts down naturally from 180 to 0, holds the explosion screen for 70 VBLANKs without losing a life, restores the closed Door 8 hallway with zero pixel differences, and advances to Door 9.

- **XRoar 1.10:** All 1,966 fixtures passed. The run recorded 52,263 VBLANKs, 30,822 commits, 21,441 holds, and 0 missed commits, missed splits, or scanline jitter (50,878 raster frames, 101,756 timer FIRQs). Peak active cycles were gameplay 26,065, scrolling 25,221, and lifecycle 26,486 (`<= 27,000`). The minimum PSG write gap was 11.175 us (`0` post-handoff `$FF40` writes). Guard tails and black scanline 224 remained intact.

- **MAME 0.220:** The run recorded 2,025 VBLANKs, 1,054 commits, 971 holds, 0 missed commits, missed splits, or scanline jitter (1,677 raster frames, 3,354 timer FIRQs), and a 26,695-cycle peak. All 10 physical PIA1 bindings passed, including `E` and `T` (with active visitor scrolling and test-mode toggling during bomb explosion); the `$FF44` negative check was rejected (`boot_error = 17`). Guard tails and black scanline 224 remained intact.

Phase 1 and Phase 2 regression receipts remain recorded. Phase 4 has separate audio verification receipts; Phases 5–7 and physical CoCo 3 display, reset, and GMC listening checks remain pending.

## Phase 4 milestone status

The standalone tester is `build/bankp-audio-tester.rom`: a deterministic 65,536-byte image across two builds with SHA-256 `15d415c96d535d6fb1acf48acc76bc7f8727fd1cab0a09f7a5582b705ac69112`. The compile manifest records all 23 captured cues (`0x00..0x16`) scaled from 2,578,080 Hz to 4,000,000 Hz, each passing exact register round-trip verification, with 14,010 raw bytes compressed to 3,778 ZX0 bytes. Four-bank payload use is 1,120 B (`$054E`), 1,392 B (`$056D`), 1,418 B (`$0587`) and 1,341 B (`$053A`); every payload ends below `$3DFF`, and bank signatures `$5030..$5033` passed.

The 4-track single-SN76489 mixer passed voice stealing, same-tick channel handback and restoration, 48 ticks of loop-seam continuity on cue `0x00`, all 22 one-shot completions (`0x01..0x16`), and synthetic `$E3`/`$E7` Tone-2-clocked noise tests. XRoar 1.10 and MAME 0.220 each verified 4/4 bank signatures and 0 post-handoff `$FF40` writes, with an 11.175 µs minimum PSG gap. XRoar recorded 7,925 PSG writes, 5,459 service ticks and a 3,837-cycle peak; its WAV measured RMS 2,617.41 and peak 17,914 with 0 clipped samples. MAME (`coco3` + `games_master`, Becker Port off) recorded 384 PSG writes, verified PIA1 keyboard input, rejected `$FF44` with `boot_error = 17`, and produced a WAV with RMS 4,433.12, peak 12,288 and 0 clipped samples.

Receipts: `build/bankp-audio/phase4-verification.json`, `build/phase4-audio/compile-manifest.json`, `build/bankp-audio/phase4-xroar.wav` and `build/bankp-audio/phase4-mame.wav`. Phases 5–7 and physical hardware checks remain pending.

## Documentation

[Screen flow and pipeline](wiki/screen-flow-and-pipeline.html) · [Wiki](wiki/index.html) · [Game design](wiki/game-design.html) · [CoCo layouts](wiki/coco-layouts.html) · [Memory map](wiki/memory-map.html) · [Roadmap](wiki/roadmap.html) · [Extraction](wiki/extraction.html) · [Lessons](wiki/lessons.html) · [Hardware and assembly reference](wiki/release/reference/index.html)
