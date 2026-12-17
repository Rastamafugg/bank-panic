"""Standalone Games Master cartridge. Only the relocated loader switches banks."""
import json
import re
import subprocess

from compile_phase4_audio import ROOT, WORK, compile_audio, sha
from gmc_zx0 import compress_zx0, decompress_zx0

OUT = ROOT/'build/bankp-audio'
ROM = ROOT/'build/bankp-audio-tester.rom'
NEG = OUT/'ff44.rom'


def assemble(name, select=0xff40):
    base = OUT/name
    subprocess.run(['lwasm', '-9', '-fraw', '-Isrc/audio', '-Isrc/game', f'-I{WORK}',
                    f'-DSELECT={select}', f'--map={base}.map', f'-o{base}.bin',
                    f'src/audio/{name}.s'], cwd=ROOT, check=True)
    syms = {k: int(v, 16) for k, v in re.findall(
        r'^Symbol: (\w+) .* = ([\da-fA-F]+)$', base.with_suffix('.map').read_text(), re.M)}
    return base.with_suffix('.bin').read_bytes(), syms


def build():
    OUT.mkdir(exist_ok=True, parents=True)
    result, streams = compile_audio()
    code, symbols = assemble('tester')
    assert len(code) <= 8192
    banks = [bytearray(16384) for _ in range(4)]
    offsets = [0x300, 0, 0, 0]
    table, layout = [], []
    for key, (addr, data, packed) in [('tester', (8192, code, compress_zx0(code))), *streams.items()]:
        bank = offsets.index(min(offsets))
        start = offsets[bank]
        end = start+len(packed)
        assert end <= 0x3dff and addr+len(data) <= 0x8000
        banks[bank][start:end] = packed
        offsets[bank] = end
        table.append(f'        fcb {bank}\n        fdb {49152+start},{addr},{49152+end},{addr+len(data)}\n')
        layout.append(dict(key=key, bank=bank, offset=start, address=addr, raw=len(data),
                           zx0=len(packed), sha256=sha(data)))
    (WORK/'streams.inc').write_text(''.join(table))
    for i, bank in enumerate(banks):
        bank[0x1ffe:0x2000] = bytes([80, 48+i])
        assert offsets[i] <= 0x1ffe
    for path, register in [(NEG, 0xff44), (ROM, 0xff40)]:
        boot, bs = assemble('boot', register)
        assert len(boot) <= 0x300
        banks[0][:len(boot)] = boot
        path.write_bytes(b''.join(banks))
    image = ROM.read_bytes()
    assert len(image) == 65536
    for item in layout:
        p = item['bank']*16384+item['offset']
        assert sha(decompress_zx0(image[p:p+item['zx0']], item['raw'])) == item['sha256']
    result.update(rom_sha256=sha(image), streams=layout, boot_bytes=len(boot),
                  banks=[dict(bank=i, used=n+2+(len(boot)-768 if i == 0 else 0),
                              payload_high=n-1, signature_high=8191) for i, n in enumerate(offsets)])
    (WORK/'compile-manifest.json').write_text(json.dumps(result, indent=2)+'\n')
    symbols['halt'] = bs['halt']-bs['loader']+768
    (OUT/'symbols.json').write_text(json.dumps(symbols, indent=2)+'\n')
    print(result['rom_sha256'], result['banks'], flush=True)
    return result, symbols


if __name__ == '__main__':
    build()
