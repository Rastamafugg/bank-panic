#!/usr/bin/env python3
"""Qualify all positive gates on the same canonical Phase 6 image."""
import concurrent.futures
import hashlib
import json
import re
import subprocess
import traceback

import build_gmc
import verify_phase5 as integrated
from verify_phase5 import game, platform, ROOT, WORK, ROM, require

RECEIPT = WORK/'phase6-verification.json'
MANIFEST = ROOT/'build/bankp-game-manifest.json'


def verify_menu_ram(m):
    s=m['symbols']['resident']
    start,end=s['P6_ROW_BUFFER'],s['P6_ROW_END']
    require(start==m['symbols']['menu']['buffer'] and end-start==64 and
            s['HIGH_SCORE_TABLE']+160<=s['P6_CARD']<=s['P6_PREV']<start and
            end<=s['HUD3_CACHE_A'],'invalid menu row allocation')
    caches={key:width for key,width in [('HUD_CACHE',2),('HUD3_CACHE',64),
            ('HUD3_SIDE_CACHE',8),('HUD3_FAIR_CACHE',4),('HUD3_EASY_CACHE',1)]}
    for key,width in caches.items():
        for suffix in (('',) if key=='HUD_CACHE' else ('_A','_B')):
            addr=s[key+suffix]
            require(end<=addr or addr+width<=start,'menu row overlaps '+key+suffix)
    return dict(status='pass',start=start,end_exclusive=end,hud_overlap_bytes=0)


def verify_rankings(g,s,records):
    """Compare the painted 256-byte-stride display against compiled font pixels."""
    catalog=json.loads((build_gmc.PHASE3_ASSETS/'compile-manifest.json').read_text())
    require(g.read(s['HIGH_SCORE_TABLE'],160)==b''.join(records),'ranking records or shift')
    raw=platform.physical(g,0,7)
    for i,r in enumerate(records):
        fields={6:''.join(map(str,r[:7])),15:r[8:11].decode('ascii'),
                21:str(r[11]),23:f'{r[12]}{r[13]}',27:f'{r[7]:02d}'}
        for col,value in fields.items():
            expected=bytearray(8*128)
            game.reference_text(catalog,expected,0,0,value)
            for row in range(8):
                offset=((6+2*i)*8+row)*256+4*col
                size=4*len(value)
                require(raw[offset:offset+size]==expected[row*128:row*128+size],
                        f'rank {i+1} column {col} expected {value}, scanline {row}')
    first=records[0]
    return dict(rows=len(records),fields=['score','initials','time','level'],
                initials=first[8:11].decode(),level=first[7],
                elapsed=f'{first[11]}:{first[12]}{first[13]}')


def check(name, manifest):
    def negative(m):
        return platform.verify_mame(build_gmc.build(ff44=True,compile_assets=False,phase=6),True)

    def attract(m):
        from phase6_checks import verify_flow
        return verify_flow(m,verify_rankings)

    def mame(m):
        result=game.verify_mame(m)
        result['screenshots']=[]
        for label in ('title','options','gameplay'):
            snap=WORK/f'phase6-{label}-snap.png'
            require(snap.read_bytes().startswith(b'\x89PNG'),'missing '+label)
            result['screenshots'].append(str(snap.relative_to(ROOT)))
        require(result['cycle_samples']==result['vblanks'],'MAME skipped work')
        result.update(skipped_work=0,intentional_holds=result['holds']-result['missed'])
        return result

    gates={'offline':integrated.offline,'xroar':game.verify_xroar,'audio':integrated.live,
           'overlap':integrated.overlap,'mame':mame,'mame_ff44_negative':negative,
           'visitor':game.verify_visitor_boot,'attract':attract}
    digest=manifest['rom_sha256']
    for stage in ('before','after'):
        require(hashlib.sha256(ROM.read_bytes()).hexdigest()==digest,f'ROM changed {stage} {name}')
        if stage=='before':
            result=gates[name](manifest)
    return result


def main():
    m=json.loads(MANIFEST.read_text())
    require(m['phase']==6 and not m['ff44_mirror'],'expected canonical Phase 6 cartridge')
    receipt=dict(status='running',rom_sha256=m['rom_sha256'],banks=m['banks'],checks={},
                 ram_pages=m['ram_pages'],cards=m['cards'],tools={})
    receipt['checks']['menu_ram']=verify_menu_ram(m)
    receipt['ends']={key:m['symbols'][space][key] for space,key in
                     [('resident','resident_end'),('core','core_used_end'),('gameplay','gameplay_used_end')]}
    for cmd,pattern in [(['xroar','--version'],r'XRoar 1\.10\b'),(['mame','-version'],r'^0\.220\b')]:
        proc=subprocess.run(cmd,capture_output=True,text=True,check=True)
        version=(proc.stdout+proc.stderr).splitlines()[0]
        require(re.search(pattern,version),'unexpected emulator '+version)
        receipt['tools'][cmd[0]]=version
    def save():
        RECEIPT.write_text(json.dumps(receipt,indent=2)+'\n')
    save()
    # The deterministic second build must finish before any emulator opens
    # the image. The visitor gate owns the receipt-preservation window.
    receipt['checks']['offline']=check('offline',m)
    save()
    with concurrent.futures.ProcessPoolExecutor(max_workers=4) as pool:
        pending={pool.submit(check,k,m):k for k in
                 ('xroar','mame','audio','overlap','attract','mame_ff44_negative')}
        for future in concurrent.futures.as_completed(pending):
            name=pending[future]
            try:
                result=future.result()
            except Exception:
                result=dict(status='fail',error=traceback.format_exc())
            receipt['checks'][name]=result
            save()
            print(name,result['status'],result.get('error',''),flush=True)
    before=RECEIPT.read_bytes()
    receipt['checks']['visitor']=check('visitor',m)
    require(before==RECEIPT.read_bytes(),'visitor modified verification receipt')
    receipt['checks']['visitor']['canonical_receipt_unchanged']=True
    receipt['status']='pass' if all(v['status']=='pass' for v in receipt['checks'].values()) else 'fail'
    save()
    require(receipt['status']=='pass',f'Phase 6 verification failed, see {RECEIPT}')


if __name__=='__main__':
    main()
