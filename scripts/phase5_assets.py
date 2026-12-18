"""Lossless Phase 5 cartridge layout. Phase 3 is the independent art oracle."""
from collections import Counter
from functools import lru_cache
import re
import zlib

PAGE = 8192
STAGING = [0x14, 0x15, 0x17, 0x18, 0x19, 0x1a, 0x1b, 0x30, 0x25, 0x26, 0, 1, 2, 3, 7]
IDENTITY = bytes(range(16))


def strip(work, assets):
    unique, rows, code = {}, [], ['        org $9500']
    last = None
    for y in range(168):
        data = (assets / f'hallway_strip_p{y//15:02}.bin').read_bytes()
        row = data[y%15*544:y%15*544+544]
        # The boot painter writes different teller pixels into these rows.
        key = (row, y if 120 <= y < 152 else None)
        n = unique.setdefault(key, len(unique))
        page, offset = 8+n//15, n%15*544
        rows.append((page, offset))
        if y < 160:
            if page != last:
                code.extend([f'        lda #{page}', '        sta $ffa5'])
                last = page
            code.extend([f'        ldd {offset},u', '        std ,x++'])
    # One byte encodes both physical page and row. Expand in place
    # before the first draw, keeping the existing five-byte renderer ABI.
    indices = [(p-8)*16+o//544 for p,o in rows]
    (work/'rows.inc').write_text('        fcb '+','.join(map(str,indices))+'\n        fill 0,672\n')
    (work/'strip.s').write_text('\n'.join(code+['        rts','']))
    data = list(unique)
    pages = [b''.join(row for row,_ in data[i:i+15]).ljust(PAGE,b'\0')
             for i in range(0,len(data),15)]
    assert len(pages) <= 10
    return rows, pages


def screens(work, assets):
    # Verify the implicit tile stride before replacing the literal table.
    text = (assets/'phase3_screens.inc').read_text()
    header, rest = text.split('PHASE3_SCREEN_TILE_TABLE:')
    table, tail = rest.split('PHASE3_SCREEN_MAP_TABLE:')
    addresses = re.findall(r'fcb \$(\w+)\s+fdb \$(\w+)', table)
    assert len(addresses) == int(re.search(r'TILE_COUNT equ (\d+)',header)[1])
    for i,(p,a) in enumerate(addresses):
        assert (int(p,16),int(a,16)) == (44+i//256,40960+i%256*32)
    (work/'phase5_screens.inc').write_text(header+
        'PHASE3_SCREEN_TILE_TABLE:\n        fill 0,3*PHASE3_SCREEN_TILE_COUNT\nPHASE3_SCREEN_MAP_TABLE:'+tail)


def poses(catalog, pages, slots):
    @lru_cache(None)
    def decode(i):
        if i == 65535:
            return bytes(2688)
        r = catalog['sprites'][i]
        out = bytearray(decode(r['base_id']))
        for y in range(r['h_rows']):
            start = (r['y_off']+y)*24+r['x_off_bytes']
            if r['flags'] & 8:
                end = start+24-2*r['x_off_bytes']
                out[start:end] = out[start:end][::-1].translate(SWAP)
            else:
                pos = r['offset']-40960+y*r['w_bytes']
                for x in range(r['w_bytes']):
                    out[start+x] ^= pages[r['page']][pos+x]
        return bytes(out)
    result = {}
    for i,slot in enumerate(slots):
        assert result.setdefault(slot,decode(i)) == decode(i)
    return list(result.values())


SWAP = bytes(i%16*16+i//16 for i in range(256))


def unpack(data):
    return bytes(v for c in data for v in (c>>4,c&15))


def xor(a,b):
    return (int.from_bytes(a,'big') ^ int.from_bytes(b,'big')).to_bytes(2688,'big')


def encode(full, cache):
    """Select among earlier poses and mirrors. A bit marks each XOR literal."""
    def pointer(i, window):
        return bytes([cache[i//3]])+(window+i%3*2688).to_bytes(2,'big')
    def cost(data):
        return len(zlib.compress(data,6))
    blocks = [bytearray()]
    bases = [bytes(2688)]
    pixels = [unpack(bases[0])]
    for i,a in enumerate(full):
        target = unpack(a)
        candidates = sorted((cost(xor(a,b)),j) for j,b in enumerate(bases))
        choices = []
        for _,j in candidates[:6]:
            palette = list(IDENTITY)
            seen = set()
            for (k,v),_ in Counter(zip(pixels[j],target)).most_common():
                if k not in seen:
                    palette[k] = v
                    seen.add(k)
            for m in (IDENTITY,bytes(palette)):
                lut = bytes(m[v>>4]*16+m[v&15] for v in range(256))
                d = xor(a,bases[j].translate(lut))
                mask = bytes(sum(128>>k for k in range(8) if d[n+k])
                             for n in range(0,len(d),8))
                raw = mask+d.replace(b'\0',b'')
                choices.append((cost(raw)+(0 if m==IDENTITY else 8),j,m,raw))
        _,j,m,raw = min(choices)
        # Window 1 reads the parent. A zero LUT makes the root independent
        # of power-up RAM. A mirrored parent starts at the rightmost byte.
        source = bytearray(pointer(max(0,(j-1)//2),0x2000))
        if j == 0:
            m = bytes([m[0]])*16
        elif j%2 == 0:
            source[0] |= 128
            source[2] += 23
        record = pointer(i,0xa000)+source+m+raw
        if len(blocks[-1])+len(record)+1 > PAGE:
            blocks.append(bytearray())
        assert cache[i//3] not in STAGING[len(blocks)-1:]
        blocks[-1].extend(record)
        mirror = b''.join(a[y:y+24][::-1] for y in range(0,len(a),24)).translate(SWAP)
        bases.extend([a,mirror])
        pixels.extend([target,unpack(mirror)])
    assert len(blocks) <= len(STAGING)
    return [bytes(b).ljust(PAGE,b'\0') for b in blocks]


def prepare(work, inputs, catalog, cache, slots, strip_pages, sliver):
    pages = {p:data for _,p,data in inputs}
    full = poses(catalog,pages,slots)
    blocks = encode(full,cache)
    (work/'pose_pages.inc').write_text('        fcb '+','.join(map(str,STAGING[:len(blocks)]+[255]))+'\n')
    effects = bytearray(pages[0])
    effects[0x14d6:] = bytes(PAGE-0x14d6)
    assert len(sliver) <= 0x5f8
    effects[0x1500:0x1500+len(sliver)] = sliver
    table = bytes(v for r in catalog['hud'] for v in (
        r['page'],r['offset']>>8,r['offset']&255,r['x_off_bytes'],r['y_off'],r['w_bytes'],r['h_rows'],r['flags']))
    assert PAGE-len(table) == 0x1af8
    effects[-len(table):] = table
    result = [(f'hallway_unique_{i}',8+i,data) for i,data in enumerate(strip_pages)]
    result += [('effects',0x16,bytes(effects))]
    result += [(f'pose_delta_{i}',STAGING[i],data) for i,data in enumerate(blocks)]
    for name,page,data in inputs:
        if page in (0x24,0x27,0x1c,0x1d,0x2c,0x2d,0x2e,0x2f):
            end = {0x27:0x1000,0x1d:0x1c00,0x2f:0x1760}.get(page,PAGE)
            result.append((name,page,data[:end].ljust(PAGE,b'\0')))
    return result
