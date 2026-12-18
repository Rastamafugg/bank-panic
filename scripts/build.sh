#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

usage() {
  echo "usage: bash scripts/build.sh {check-env|extract|check-assets|game-phase1|game-phase1-run|game-phase2|game-phase2-run|game-phase3|game-phase3-run|game-phase3-visitor-test|audio-phase4|audio-phase4-run|game-phase5|game-phase5-run|game-phase5-visitor-test|game-phase6|game-phase6-run|game-phase6-visitor-test|game|game-run|game-visitor-test}" >&2
}

version_line() {
  local tool="$1"
  shift
  local path version
  path=$(command -v "$tool" || true)
  if [[ -z "$path" ]]; then
    printf 'MISSING: %s\n' "$tool"
    ENV_FAILED=1
    return
  fi
  version=$("$@" 2>&1) || true
  version=${version%%$'\n'*}
  printf '%s: %s (%s)\n' "$tool" "$path" "$version"
}

check_env() {
  ENV_FAILED=0
  version_line python3 python3 --version
  if command -v python3 >/dev/null 2>&1; then
    if ! python3 -c 'import PIL; print("Pillow:", PIL.__version__)'; then
      echo 'Pillow import check failed for python3.' >&2
      ENV_FAILED=1
    fi
  else
    echo 'Pillow import check skipped: python3 is missing.' >&2
    ENV_FAILED=1
  fi
  version_line lwasm lwasm --version
  version_line xroar xroar --version
  version_line mame mame -version
  version_line cc cc --version

  if command -v mame >/dev/null 2>&1; then
    echo 'MAME ROM verification: mame -verifyroms bankp'
    if mame -verifyroms bankp; then
      echo 'MAME ROM verification passed.'
    else
      status=$?
      printf 'MAME ROM verification failed (exit %s).\n' "$status" >&2
      ENV_FAILED=1
    fi
  else
    echo 'MAME ROM verification skipped: mame is missing.' >&2
    ENV_FAILED=1
  fi

  if (( ENV_FAILED )); then
    echo 'Environment check failed.' >&2
    return 1
  fi
  echo 'Environment check passed.'
}

extract() {
  local script
  for script in extract_arcade_gfx.py export_screens.py export_coco_screens.py; do
    printf 'Running scripts/%s\n' "$script"
    python3 "scripts/$script"
  done
  echo 'Note: scripts/capture_cues.py and scripts/probe_bankp_arcade.lua run on demand when re-capturing from MAME.'
}

check_assets() {
  python3 scripts/validate_animations.py --check
  python3 scripts/export_screens.py --check
  python3 scripts/export_coco_screens.py --check
  python3 - <<'PY'
import gzip
import hashlib
import json
from pathlib import Path

audio = Path('assets/arcade/audio')
manifest = json.loads((audio / 'audio-manifest.json').read_text())
captures = manifest.get('captures', [])
if len(captures) != 23:
    raise SystemExit('AUDIO CHECK FAILED: expected 23 manifest captures, found {}'.format(len(captures)))

errors = []
for capture in captures:
    relative = capture.get('events', '')
    path = audio / relative
    try:
        compressed = path.read_bytes()
        expanded = gzip.decompress(compressed)
    except Exception as exc:
        errors.append('{}: cannot read/decompress ({})'.format(relative, exc))
        continue
    compressed_hash = hashlib.sha256(compressed).hexdigest()
    expanded_hash = hashlib.sha256(expanded).hexdigest()
    if compressed_hash != capture.get('sha256'):
        errors.append('{}: compressed SHA-256 mismatch'.format(relative))
    if expanded_hash != capture.get('uncompressed_sha256'):
        errors.append('{}: uncompressed SHA-256 mismatch'.format(relative))

if errors:
    raise SystemExit('AUDIO CHECK FAILED:\n' + '\n'.join(errors))
print('AUDIO CHECK: 23/23 gzip files decompressed; compressed and uncompressed SHA-256 hashes matched')
PY
}

# Non-login WSL shells can find an OSS/Pulse-only XRoar before the
# SDL-enabled installation. The disk capture gates require SDL2 audio.
case "${1:-check-env}" in
  audio-phase4|game-phase5|game-phase6|game)
    if ! xroar -ao help 2>&1 | grep -qE '^[[:space:]]*sdl[[:space:]]' &&
       [[ -x "$HOME/.local/bin/xroar" ]] &&
       "$HOME/.local/bin/xroar" -ao help 2>&1 | grep -qE '^[[:space:]]*sdl[[:space:]]'; then
      export PATH="$HOME/.local/bin:$PATH"
    fi
    ;;
esac

case "${1:-check-env}" in
  audio-phase4)
    python3 scripts/verify_phase4.py
    ;;
  audio-phase4-run)
    python3 scripts/build_phase4_audio.py
    exec xroar -machine coco3 -ram 512 -cart-type gmc -cart-rom "$ROOT/build/bankp-audio-tester.rom" -cart-autorun -tv-input rgb -ratelimit
    ;;
  game-phase1)
    python3 scripts/compile_phase1_assets.py
    python3 scripts/build_gmc.py --phase 1 --no-compile-assets
    python3 scripts/verify_phase1.py
    ;;
  game-phase1-run)
    python3 scripts/build_gmc.py --phase 1
    exec xroar -machine coco3 -ram 512 -cart-type gmc -cart-rom "$ROOT/build/bankp-game.rom" -cart-autorun -tv-input rgb
    ;;
  game-phase2)
    python3 scripts/compile_phase1_assets.py
    python3 scripts/compile_phase2_assets.py
    python3 scripts/build_gmc.py --phase 2 --no-compile-assets
    python3 scripts/verify_phase2.py
    ;;
  game-phase2-run)
    python3 scripts/build_gmc.py --phase 2
    exec xroar -machine coco3 -ram 512 -cart-type gmc -cart-rom "$ROOT/build/bankp-game.rom" -cart-autorun -tv-input rgb
    ;;
  game-phase3)
    python3 scripts/compile_phase1_assets.py
    python3 scripts/compile_phase2_assets.py
    python3 scripts/compile_phase3_assets.py
    python3 scripts/build_gmc.py --phase 3 --no-compile-assets
    python3 scripts/verify_phase3.py
    ;;
  game-phase3-run)
    python3 scripts/build_gmc.py --phase 3
    exec xroar -machine coco3 -ram 512 -cart-type gmc -cart-rom "$ROOT/build/bankp-game.rom" -cart-autorun -tv-input rgb
    ;;
  game-phase3-visitor-test)
    python3 scripts/compile_phase1_assets.py
    python3 scripts/compile_phase2_assets.py
    python3 scripts/compile_phase3_assets.py
    python3 scripts/build_gmc.py --phase 3 --no-compile-assets --visitor-test
    ;;
  game-phase5)
    python3 scripts/build_gmc.py --phase 5
    python3 scripts/verify_phase5.py
    ;;
  game-phase5-run)
    python3 scripts/build_gmc.py --phase 5
    exec xroar -machine coco3 -ram 512 -cart-type gmc -cart-rom "$ROOT/build/bankp-game.rom" -cart-autorun -tv-input rgb -ratelimit
    ;;
  game-phase5-visitor-test)
    python3 scripts/build_gmc.py --phase 5 --visitor-test
    ;;
  game-phase6|game)
    python3 scripts/build_gmc.py --phase 6
    python3 scripts/verify_phase6.py
    ;;
  game-phase6-run|game-run)
    python3 scripts/build_gmc.py --phase 6
    exec xroar -machine coco3 -ram 512 -cart-type gmc -cart-rom "$ROOT/build/bankp-game.rom" -cart-autorun -tv-input rgb -ratelimit
    ;;
  game-phase6-visitor-test|game-visitor-test)
    python3 scripts/build_gmc.py --phase 6 --visitor-test
    ;;
  check-env)
    check_env
    ;;
  extract)
    extract
    ;;
  check-assets)
    check_assets
    ;;
  *)
    echo "Unknown build action: ${1}" >&2
    usage
    exit 2
    ;;
esac
