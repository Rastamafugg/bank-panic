#!/usr/bin/env python3
"""Extract Phase 3 ROM/capture artwork. Run under WSL; --check writes nothing.

Missing controlled traces are captured with bounded MAME 0.220 runs in ignored
build/phase3-re. Published pixels retain source tile grids and trace hashes.
"""
import argparse
import concurrent.futures
import io
import json
import os
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw
from extract_phase2_sprites import Extractor, ROOT, sha

OUT = ROOT / 'assets/arcade/phase3-assets.json'
PREVIEW = ROOT / 'assets/coco/screens/phase3-assets-preview.png'
RAW = ROOT / 'build/phase3-re'


def captures(check=False):
    cases = [('phase3-hats-v2', 2300), ('phase3-customer', 2300), ('phase3-bomb', 6800), ('phase3-defuse',6500)]
    missing = [(mode, n) for mode, n in cases if not (RAW / (mode + '.bin')).exists()
               or (RAW / (mode + '.bin')).stat().st_size != n*8192]
    if not missing:
        return
    assert not check, 'Controlled traces missing; run extraction without --check first'
    RAW.mkdir(parents=True, exist_ok=True)
    src = (ROOT / 'scripts/probe_bankp_arcade.lua').read_text()
    src = src.replace("if mode~='attract' and mode~='silent' then", "if mode=='phase3-customer' then")
    injection = '''
 if mode=='phase3-hats-v2' and n==1640 then p:write_u8(0xe02d,p:read_u8(0xe02d)&0xfb) end
 if mode=='phase3-hats-v2' and n>1680 and n<2200 and n%64==0 then
  for i=0,2 do local a=0xe460+i*32
   if p:read_u8(a+3)==1 and (p:read_u8(a+1)&4)~=0 then p:write_u8(a+2,p:read_u8(a+2)|1) end
  end
 end
 if mode=='phase3-customer' and n==1760 then
  local pc=cpu.state.PC.value
  local code={0xf5,0xc5,0xd5,0xe5,0xdd,0xe5,0xfd,0xe5,0x3e,p:read_u8(0xe465),0xcd,0x7f,0x38,0xfd,0xe1,0xdd,0xe1,0xe1,0xd1,0xc1,0xf1,0xc3,pc&255,pc>>8}
  for i,v in ipairs(code) do p:write_u8(0xe900+i-1,v) end
  cpu.state.PC.value=0xe900
 end
 if mode=='phase3-bomb' and n==6380 then
  p:write_u8(0xe077,0);p:write_u8(0xe078,1);p:write_u8(0xe075,0)
 end
 if mode=='phase3-defuse' and n==6380 then
  local pc=cpu.state.PC.value
  p:write_u8(0xe052,1);p:write_u8(0xe053,p:read_u8(0xe4e2))
  local code={0xf5,0xc5,0xd5,0xe5,0xdd,0xe5,0xfd,0xe5,0xdd,0x21,0xca,0xe4,0xcd,0x2e,0x9c,0xfd,0xe1,0xdd,0xe1,0xe1,0xd1,0xc1,0xf1,0xc3,pc&255,pc>>8}
  for i,v in ipairs(code) do p:write_u8(0xe900+i-1,v) end
  p:write_u8(0xe02d,p:read_u8(0xe02d)&0xf7)
  cpu.state.PC.value=0xe900
 end
'''
    script = RAW / 'probe.lua'
    script.write_text(src.replace(' if n%step==0 then', injection + ' if n%step==0 then'))

    def run(case):
        mode, n = case
        cfg = RAW / (mode + '-cfg'); cfg.mkdir(exist_ok=True)
        cmd = ['/usr/games/mame', 'bankp', '-noreadconfig', '-rompath', '/home/rastamafugg/mame/roms',
               '-skip_gameinfo', '-nothrottle', '-video', 'none', '-sound', 'none', '-debug',
               '-debugger', 'none', '-autoboot_delay', '0', '-autoboot_script', str(script),
               '-cfg_directory', str(cfg), '-nvram_directory', str(cfg), '-seconds_to_run', '160']
        r = subprocess.run(cmd, cwd=RAW, capture_output=True, timeout=230,
                           env=dict(os.environ, BANKP_MODE=mode, BANKP_FRAMES=str(n),
                                    BANKP_SNAP_STEP='99999', SDL_AUDIODRIVER='dummy'))
        (RAW / (mode + '.log')).write_bytes(r.stdout + r.stderr)
        assert r.returncode == 0, mode + ': MAME failed'
        assert (RAW / (mode + '.bin')).stat().st_size == n * 8192, mode + ': incomplete trace'
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(run, missing))


class Phase3Extractor(Extractor):
    def region(self, frame, x, y, width, height, *, only=None):
        # Preserve native tile provenance while allowing off-grid door origins.
        left=x//8*8; delta=x-left; span=(width+delta+7)//8*8
        layers,pixels=super().region(frame,left,y,span,height,only=only)
        for layer in layers:
            layer['source_x_offset']=layer.get('source_x_offset',0)+delta
        return layers,bytearray(b''.join(pixels[row*span+delta:row*span+delta+width] for row in range(height)))

    def fixed_crop(self, name, run, n, x=0, y=0, w=224, h=224):
        original = self.frame(run, n)
        frame = bytearray(original)
        frame[0x47] = 0
        layers, pixels = self.region(frame, x, y, w, h)
        rendered = self.video.render_frame(original[4096:], 0, original[3])
        inverse = {tuple(rgb): i for i, rgb in enumerate(self.video.palette[:16])}
        assert bytes(inverse[p] for p in rendered.crop((x,y,x+w,y+h)).getdata()) == pixels
        return dict(id=name,width=w,height=h,pixels=pixels.hex(),layers=layers,
                    provenance=dict(run=run,frame=n,crop=[x,y,w,h],scroll=0,
                                    scroll_source='hardware port 0x05',frame_sha256=sha(original)))

    def frame(self, run, n):
        self.raw = RAW if run.startswith('phase3-') else ROOT / 'build/bankp-re'
        return super().frame(run, n)

    def crop(self, name, run, n, x, y, w, h, only=None):
        frame = self.frame(run, n)
        layers, pixels = self.region(frame, x, y, w, h, only=only)
        return dict(id=name, width=w, height=h, pixels=pixels.hex(), layers=layers,
                    provenance=dict(run=run, frame=n, crop=[x,y,w,h], frame_sha256=sha(frame)))



def peek_assets(e):
    """Decode $1844 6x16 blocks; doorway crops native rows 2..15."""
    baseline=e.frame('idle',2480)
    result=[]
    for color,recipes in (
        ('blue',((0xb951,0xbbf5),(0xb8ed,0xbb35),(0xb889,0xba75))),
        ('green',((0xb951,0xbc55),(0xb8ed,0xbb95),(0xb889,0xbad5)))):
        for stage,(codes,attrs) in zip(('peek-left','sidestep-left','peek-right'),recipes):
            frame=bytearray(baseline)
            dest=int.from_bytes(e.rom[codes:codes+2],'little')
            w,h=e.rom[codes+2:codes+4]
            assert (w,h)==(6,16)
            for yy in range(h):
                for xx in range(w):
                    index=dest-0xf800+yy*32+xx+9
                    frame[6144+index]=e.rom[codes+4+yy*w+xx]
                    frame[7168+index]=e.rom[attrs+yy*w+xx]
            layers,pixels=e.region(frame,88,64,48,112)
            image=e.video.render_frame(frame[4096:],frame[0x47],frame[3]).crop((88,64,136,176))
            inverse={tuple(rgb):i for i,rgb in enumerate(e.video.palette[:16])}
            assert bytes(inverse[p] for p in image.getdata())==pixels
            result.append(dict(id=f'robber-{color}-{stage}',width=48,height=112,
                tile_grid=[6,14],layers=layers,pixels=pixels.hex(),provenance=dict(
                    maincpu_code_recipe=codes,maincpu_attribute_recipe=attrs,
                    native_vram_address=dest,native_grid=[w,h],routine='$1844; $5D26',
                    variant=0 if color=='blue' else 2,variant_table='$54AC',
                    crop=[88,64,48,112],maincpu_sha256=sha(e.rom),
                    background_frame_sha256=sha(baseline))))
    assert len({a['pixels'] for a in result})==6
    return result


def hostage_assets(e, existing):
    """Execute the native $1844 rectangles on idle:2480, retaining overlays."""
    word=lambda a:int.from_bytes(e.rom[a:a+2],'little')
    baseline=e.frame('idle',2480)
    unique=[]; sequences={}; evidence=[]
    inverse={tuple(rgb):i for i,rgb in enumerate(e.video.palette[:16])}
    for behavior,code_root,attr_root in ((1,0x5c62,0x5d3c),(2,0x5c6e,0x5d42),(3,0x5c8c,0x5d48)):
        assert word(attr_root)==word(attr_root+2), 'blue/red disguise attributes differ'
        for variant in range(3):
            frame=bytearray(baseline); recipes=[]; ids=[]
            root=word(code_root+variant*2) if behavior==2 else code_root
            attrs_root=word(attr_root+variant*2)
            for stage in range(3):
                writes=[(word(root+stage*2),word(attrs_root+stage*2))]
                if stage==0 and behavior in (1,3):
                    writes.append((word(0x5c3c),word(word(0x5c3e+variant*2))))
                for codes,attrs in writes:
                    dest=word(codes);w,h=e.rom[codes+2:codes+4]
                    assert (dest,w,h) in ((0xf945,6,5),(0xf9e5,6,11),(0xf985,6,7),
                                         (0xf944,8,16),(0xf9c6,4,5),(0xf9c5,6,5))
                    for yy in range(h):
                        for xx in range(w):
                            index=dest-0xf800+yy*32+xx+9
                            frame[6144+index]=e.rom[codes+4+yy*w+xx]
                            frame[7168+index]=e.rom[attrs+yy*w+xx]
                    recipes.append(dict(codes=codes,attributes=attrs,destination=dest,grid=[w,h]))
                layers,pixels=e.region(frame,88,64,48,112)
                image=e.video.render_frame(frame[4096:],frame[0x47],frame[3]).crop((88,64,136,176))
                assert bytes(inverse[p] for p in image.getdata())==pixels, 'native renderer differs'
                a=dict(id=f'robber-hostage-{behavior}-'+('blue' if variant<2 else 'green')+f'-stage-{stage}',
                       width=48,height=112,tile_grid=[6,14],layers=layers,pixels=pixels.hex(),
                       provenance=dict(behavior=behavior,variant=variant,stage=stage,
                           code_root=code_root,attribute_root=attr_root,recipes=list(recipes),
                           routine='$5058-$50FA; $1814/$1844',crop=[88,64,48,112],
                           maincpu_sha256=sha(e.rom),background_frame_sha256=sha(baseline),
                           renderer_mismatched_pixels=0))
                match=next((i for i,p in enumerate(existing+unique) if p['pixels']==a['pixels']),None)
                if match is None:
                    match=len(existing)+len(unique);unique.append(a)
                ids.append(match)
                evidence.append(dict(behavior=behavior,variant=variant,stage=stage,sprite_id=match,
                                     recipes=list(recipes),renderer_mismatched_pixels=0))
            sequences[f'{behavior}:{variant}']=ids
    # Alternate +02 bit2 selects a TWO-entry family (ordinary/hostage), not
    # a third palette for behaviors 1..3. Its hostage prefix is identical.
    alt_code=word(0x5c98+2);alt_attrs=word(word(0x5db4+2))
    assert e.rom[alt_code:alt_code+6]==e.rom[0x5c62:0x5c62+6]
    assert e.rom[alt_attrs:alt_attrs+6]==e.rom[word(0x5d3c):word(0x5d3c)+6]
    return unique,dict(sequences=sequences,stages=evidence,
        alternate_table=dict(code_root=alt_code,attribute_root=alt_attrs,hostage_prefix_identical=True),
        behavior3_arrival_native_stage=1,
        behavior3_logical_stage_policy='Logical stages 0 and 1 retain native stage 1 sign; existing draw=3/terminal=5 timing retained.',
        alignment='$F944 width8: cropped columns1..6; $F945 width6: columns0..5; slot1 adds9 columns')


def recovery_assets(e,existing):
    """Replay native $1844 recipes and prove pixels against the arcade renderer."""
    baseline=e.frame('idle',2480)
    inverse={tuple(rgb):i for i,rgb in enumerate(e.video.palette[:16])}
    def write(frame,codes,attrs):
        dest=int.from_bytes(e.rom[codes:codes+2],'little');w,h=e.rom[codes+2:codes+4]
        for yy in range(h):
            for xx in range(w):
                at=dest-0xf800+yy*32+xx+9
                frame[6144+at]=e.rom[codes+4+yy*w+xx]
                frame[7168+at]=e.rom[attrs+yy*w+xx]
    def asset(name,recipes):
        frame=bytearray(baseline)
        if name.startswith('hat-jack-'):
            # Start with the actual opened box doorway; the native hat-boy
            # rectangles do not erase the entire previous visitor rectangle.
            for layer in existing[40]['layers']:
                base=4096 if layer['region']=='gfx1' else 6144
                for j,(code,attr) in enumerate(zip(layer['codes'],layer['attributes'])):
                    row,col=divmod(j,6)
                    at=(10+row)*32+((14+col+(frame[0x47]//8 if base==4096 else 0))%32)
                    frame[base+at]=code&255
                    frame[base+1024+at]=attr
        for codes,attrs in recipes:write(frame,codes,attrs)
        layers,pixels=e.region(frame,88,64,48,112)
        image=e.video.render_frame(frame[4096:],frame[0x47],frame[3]).crop((88,64,136,176))
        assert bytes(inverse[p] for p in image.getdata())==pixels,name+': renderer differs'
        return dict(id=name,width=48,height=112,tile_grid=[6,14],layers=layers,pixels=pixels.hex(),
            provenance=dict(recipes=[dict(codes=c,attributes=a) for c,a in recipes],
                routine='$1844; $5C9C/$5DB8 or $7608/$7898/$793C',crop=[88,64,48,112],
                maincpu_sha256=sha(e.rom),background_frame_sha256=sha(baseline),renderer_mismatched_pixels=0))
    result=[asset('robber-thief-'+stage,[(codes,attrs)]) for stage,codes,attrs in (
        ('standing',0x6209,0x6af4),('reach',0x626d,0x6b54),
        ('draw',0x62d1,0x6bb4))]
    disguise=asset('robber-thief-disguise',[(0x61a5,0x6a94)])
    match=next((i for i,a in enumerate(existing+result) if a['pixels']==disguise['pixels']),None)
    if match is None:match=len(existing)+len(result);result.append(disguise)
    # The jack is a partial rectangle over the opened box. Replay its entire
    # prefix so pixels outside its 2x5 overlay retain the native box artwork.
    word=lambda a:int.from_bytes(e.rom[a:a+2],'little')
    # $7608 selects code root $789E and attribute root $794A for subtype 1
    # with three hats. $7938 belongs to the separate hat-shot effect table.
    assert word(0x7898)==0x789e and word(word(0x793e))==0x794a
    prefix=[(word(0x789e+i*2),word(0x794a+i*2)) for i in range(4)]
    result.extend(asset('hat-jack-'+str(i),prefix+[(word(0x78a6+i*2),word(0x7952+i*2))]) for i in range(2))
    # $55D5 selects entry 3 of $3765. $0C0E adds seven decimal digits
    # backwards from the selected pointer, which points at the units digit.
    score_pointer=word(0x376b)
    score_digits=list(e.rom[score_pointer-6:score_pointer+1])
    assert e.rom[0x55d5:0x55da]==bytes.fromhex('3e03cd5a37')
    assert score_pointer==0x0f67 and score_digits==[0,0,0,1,0,0,0]
    return result,dict(disguise_sprite_id=match,disguise_recipe=[0x61a5,0x6a94],
                       recovery_bonus=dict(call_site=0x55d5,pointer_table=0x3765,
                           units_pointer=score_pointer,decimal_digits=score_digits,points=1000),
                       renderer_mismatched_pixels=0)


def parity_assets(e):
    word=lambda a:int.from_bytes(e.rom[a:a+2],'little')
    shots=[];sequences={}
    for name,cr,ar in (('male-blue',0x395e,0x3a28),('male-green',0x395e,0x3a4e),
                       ('female-blue',0x4491,0x4507),('female-red',0x44a9,0x451f)):
        frame=bytearray(e.frame('idle',2480));recipes=[];ids=[]
        for stage in range(8 if name.startswith('male') else 7):
            codes,attrs=word(cr+stage*2),word(ar+stage*2)
            dest=word(codes);w,h=e.rom[codes+2:codes+4]
            for y in range(h):
                for x in range(w):
                    at=dest-0xf800+y*32+x+9
                    frame[6144+at]=e.rom[codes+4+y*w+x]
                    frame[7168+at]=e.rom[attrs+y*w+x]
            recipes.append(dict(codes=codes,attributes=attrs,destination=dest,grid=[w,h]))
            if stage not in ((0,5,7) if name.startswith('male') else (0,5,6)):continue
            layers,pixels=e.region(frame,88,64,48,112)
            rendered=e.video.render_frame(frame[4096:],frame[0x47],frame[3]).crop((88,64,136,176))
            inverse={tuple(rgb):i for i,rgb in enumerate(e.video.palette[:16])}
            assert bytes(inverse[v] for v in rendered.getdata())==pixels
            a=dict(id='customer-shot' if not shots else f'customer-shot-{name}-{stage}',
                width=48,height=112,tile_grid=[6,14],pixels=pixels.hex(),layers=layers,
                provenance=dict(code_root=cr,attribute_root=ar,stage=stage,recipes=list(recipes),
                    routine='$36EE/$1844; $395E/$3A28/$3A4E; $4491/$44A9/$4507/$451F',
                    maincpu_sha256=sha(e.rom),renderer_mismatched_pixels=0))
            ids.append(42 if not shots else 89+len(shots));shots.append(a)
        sequences[name]=ids
    # The native back poster is 16x32: 24 rows of portrait, 8 rows of number.
    poster=e.crop('wanted-poster-back','phase3-customer',1802,32,96,16,32)
    # The number is variable. Preserve portrait and replace its last tile row
    # with white paper; boot writes original bank-7 foreground in red.
    pix=bytearray.fromhex(poster['pixels']);pix[16*24:]=bytes([15])*128
    poster['pixels']=pix.hex()
    # Keep tile-backed provenance for the portrait; the blank last row is an
    # explicit generated white-paper composite checked separately.
    poster['portrait_rows']=24
    return shots,sequences,poster


def generate(check=False):
    captures(check)
    e = Phase3Extractor(ROOT / 'build/bankp-re')
    poses = []
    def pose(name, run, n, slot):
        poses.append(e.asset(name, run, n, slot))
    for args in [
        ('customer-blue-standing','level6',1920,1),
        ('customer-female-standing','level6',1920,2),
        ('customer-green-deposit','attract',7680,1),
        ('robber-red-defeated','attract',7680,0),
        ('robber-blue-defeated','attract',2566,1),
        ('robber-green-defeated','attract',5640,1),
        ('robber-muzzle','idle',2572,1),
        ('round-clear-celebration','clear',2055,0),
        ('bomb-active','attract',6362,1),
        ('hat-stack-full','attract',1680,0),
        ('hat-stack-bonus','attract',1740,0),
        ('hat-stack-cleared','attract',1770,0),
    ]:
        pose(*args)
    # Extract Door10 at its true x100 origin. Its off-detent gfx2 plane and
    # the tiles under the fuse contain stale door details. Project only the
    # native dynamite/fuse tile rectangles onto the canonical closed door.
    source=e.frame('attract',6362)
    closed=bytearray(e.frame('idle',1470))
    assert source[0x47]==52 and closed[0x47]%8==0
    source_column=(24+100+source[0x47])//8
    closed_column=((24+16+closed[0x47])//8)%32
    effect_cells=[(x,y) for y in range(14) for x in range(6)
                  if (x==2 and 1<=y<=9) or (2<=x<=4 and (1<=y<=4 or 8<=y<=10))]
    for x,y in effect_cells:
        src=(10+y)*32+(source_column+x)%32
        dst=(10+y)*32+closed_column+x
        for plane in (4096,5120):closed[plane+dst]=source[plane+src]
    layers,pixels=e.region(closed,16,64,48,112,only='gfx1')
    poses[8]=dict(id='bomb-active',width=48,height=112,layers=layers,pixels=pixels.hex(),
        provenance=dict(run='attract',frame=6362,crop=[100,64,48,112],scroll=52,
            frame_sha256=sha(source),closed_background=['idle',1470,16,64,48,112],
            native_gfx1_effect_cells=effect_cells,
            projection='Native dynamite/fuse cells over canonical closed-door gfx1; exclude stale off-detent details'))
    for a in poses:
        if a['id'].startswith('robber-') and a['id'].endswith('-defeated'):
            variant={'blue':0,'red':1,'green':2}[a['id'].split('-')[1]]
            assert a['provenance']['family']==2 and a['provenance']['variant']==variant, a['id']+': taxonomy mismatch'
    # Select each actual hat animation stage, retaining ROM record values.
    seen = set()
    for n in range(1660, 2200):
        f = e.frame('phase3-hats-v2', n)
        if f[0x47] % 72:
            continue
        for s in range(3):
            r = f[0x460+s*32:0x480+s*32]
            if r[3] == 1 and r[7] not in seen:
                seen.add(r[7]); pose('hat-stage-' + str(r[7]), 'phase3-hats-v2', n, s)
    pose('customer-shot', 'phase3-customer', 1780, 0)
    poses[12] = e.asset('hat-stage-0', 'attract', 1675, 0)
    # Record both the explosion flash and final door restoration from native update.
    pose('bomb-expiry-blackout', 'phase3-bomb', 6390, 1)
    def closed_effect(name, run, n, slot):
        source=e.frame(run,n)
        frame=bytearray(e.frame('idle',1470))
        # Only the authentic central 2x2 tiles belong to the effect. Door
        # plaques and the surrounding closed-door pixels belong to the target.
        layers,pixels=e.region(frame,16,64,48,112)
        overlay=e.crop(name+'-patch',run,n,16+slot*72+16,104,16,16)
        patch=bytes.fromhex(overlay['pixels'])
        for y in range(16):pixels[(40+y)*48+16:(40+y)*48+32]=patch[y*16:(y+1)*16]
        poses.append(dict(id=name,width=48,height=112,layers=layers,pixels=pixels.hex(),overlay=overlay,
            provenance=dict(run=run,frame=n,frame_sha256=sha(source),
                crop=[16+slot*72+16,104,16,16],overlay_rectangle=[16,40,16,16],
                closed_background=['idle',1470,16,64,48,112])))
    closed_effect('bomb-defuse-flash','phase3-defuse',6383,1)
    # Closed-door impacts are effect records at E500/E520/E540. Select a
    # stationary empty-door shot with +01 bit2 from the natural play trace.
    closed_effect('closed-door-impact','play',1512,1)

    # Append only: IDs 0..45 are the published Phase 2/3 ABI.
    for args in [
        ('customer-blue-bag','level6',1894,1),
        ('customer-blue-walk1','level6',1974,1),
        ('customer-blue-walk2','level6',1986,1),
        ('customer-female-side','idle',3534,0),
        ('customer-female-bag','idle',3604,0),
        ('customer-green-walk1','idle',7042,0),
        ('customer-green-walk2','idle',7054,0),
    ]:
        pose(*args)

    def clean_robber(name, run, n, slot, group=None, append=True):
        a=e.asset(name,run,n,slot)
        frame=bytearray(e.frame(run,n))
        standing_run,standing_n,standing_slot=('idle',8558,0) if name=='green-robber-drawing' else ('idle',2520,1)
        baseline=e.frame(standing_run,standing_n)
        # Restore the entire top 16 pixels in both planes from a clean doorway.
        for fg in (False,True):
            base=4096 if fg else 6144
            for ty in (10,11):
                for tx in range(6):
                    sx=(40+slot*72+(frame[0x47] if fg else 0))%256
                    bx=(40+standing_slot*72+(baseline[0x47] if fg else 0))%256
                    dest=ty*32+(sx//8+tx)%32
                    source=ty*32+(bx//8+tx)%32
                    for delta in (0,1024): frame[base+delta+dest]=baseline[base+delta+source]
        if group is not None:
            for ty in range(10,24):
                for tx in range(6):
                    at=7168+ty*32+(5+slot*9+tx)%32
                    v=frame[at]
                    if v&0xf0 in (0x80,0x90,0xc0): frame[at]=(v&15)|group
            a['provenance']['palette_derivation']=dict(body_group=group,
                verified_run='attract',verified_frame=2534,
                method='Exact gfx2 tile grid; replace only robber body palette groups')
        layers,pix=e.region(frame,16+slot*72,64,48,112)
        a['layers']=layers;a['pixels']=pix.hex()
        a['provenance']['overlay_policy']=f'Both planes top 16 pixels restored from {standing_run}:{standing_n} slot{standing_slot}'
        a['provenance']['clean_doorway_frame_sha256']=sha(baseline)
        if append:poses.append(a)
        return a
    clean_robber('robber-blue-reach','idle',2532,1,0x90)
    clean_robber('robber-blue-drawing','idle',2546,1,0x90)
    clean_robber('robber-red-reach','idle',2532,1)
    clean_robber('robber-green-reach','idle',8572,0)
    clean_robber('robber-blue-drop','attract',2575,1)
    clean_robber('robber-red-drop','attract',4234,0)
    clean_robber('robber-green-drop','attract',5643,1)
    clean_robber('robber-muzzle-big','idle',2584,1)
    for i,name,run,n,slot in ((4,'robber-blue-defeated','attract',2566,1),(6,'robber-muzzle','idle',2572,1)):
        poses[i]=clean_robber(name,run,n,slot,append=False)
    # Native timer digits use gfx2 ASCII tiles $730..$739 and colon $75E.
    for a in [*poses[29:37], poses[4], poses[6]]:
        for layer in a['layers']:
            if layer['region']=='gfx2':
                assert not any(0x730<=c<=0x739 or c==0x75e for c in layer['codes'][:12]), a['id']+': baked timer'
    pose('customer-female-depart','idle',3688,0)
    pose('customer-female-right','idle',3561,0)
    assert len(poses)==39
    # Keep muzzle bursts outside the sprite cache. Their zero pixels are alpha.
    muzzle_sources=[poses[6],poses[36]]
    assert [a['id'] for a in muzzle_sources]==['robber-muzzle','robber-muzzle-big']
    muzzle_baseline=clean_robber('red-robber-drawing','idle',2546,1,append=False)
    muzzle_pixels=bytes.fromhex(muzzle_baseline['pixels'])
    muzzle_overlays=[]
    for i,a in enumerate(muzzle_sources):
        pixels=bytes.fromhex(a['pixels'])
        burst=bytes(v if v!=muzzle_pixels[k] else 0
                    for k,v in enumerate(pixels) if 40<=k//48<56)
        muzzle_overlays.append(dict(id=f'robber-muzzle-overlay-{i}',width=48,height=16,
                                    pixels=burst.hex(),provenance=a['provenance']))
    # $1844 writes a row-major gfx2 rectangle; retain native destination Y.
    # $7040 starts at $F985 (y80), unlike $6F78/$6FDC at $F945 (y64).
    standing=e.asset('red-robber-standing','idle',2480,1)
    baseline=e.frame('idle',2480)
    frame=bytearray(baseline)
    for slot,name,codes,attrs in (
        (30,'robber-red-disarmed',0x6f78,0x7347),
        (41,'robber-red-steam-reach',0x6fdc,0x73a7),
        (60,'robber-red-steam-draw',0x7040,0x7407)):
        dest=int.from_bytes(e.rom[codes:codes+2],'little')
        w,h=e.rom[codes+2:codes+4]
        assert w==6 and (dest,h) in ((0xf945,16),(0xf985,14))
        previous_top=bytes(e.region(frame,88,64,48,112)[1][:48*16])
        for yy in range(h):
            for xx in range(w):
                # Relocate native left doorway columns to standing capture slot1.
                index=dest-0xf800+yy*32+xx+9
                frame[6144+index]=e.rom[codes+4+yy*w+xx]
                frame[7168+index]=e.rom[attrs+yy*w+xx]
        layers,pixels=e.region(frame,88,64,48,112)
        if codes==0x7040:
            assert pixels[:48*16]==previous_top, name+': inherited doorway top differs'
        foreground=e.region(baseline,88,64,48,112,only='gfx1')[1]
        assert all(pixels[k]==v for k,v in enumerate(foreground) if k>=72*48 and v), name+': railing differs'
        assert next(l for l in layers if l['region']=='gfx1')==next(l for l in standing['layers'] if l['region']=='gfx1'), name+': doorway shifted'
        poses[slot-24]=dict(id=name,width=48,height=112,tile_grid=[6,14],
            layers=layers,pixels=pixels.hex(),provenance=dict(
                maincpu_code_recipe=codes,maincpu_attribute_recipe=attrs,
                native_vram_address=dest,native_grid=[w,h],routine='$5514-$5588; $1844',
                background=standing['provenance'],crop=[88,64,48,112]))
    poses.extend(peek_assets(e))
    # Correct inherited drawing captures. Slot 20 is blue standing; slot 24
    # deliberately retains the native bag pose (identical to slot 46).
    pose_overrides=[
        dict(sprite_id=16,asset=clean_robber('red-robber-drawing','idle',2546,1,append=False)),
        dict(sprite_id=18,asset=clean_robber('green-robber-drawing','idle',8584,0,append=False)),
    ]
    existing=json.loads((ROOT/'assets/arcade/phase2-sprites.json').read_text())['sprites']+poses
    for r in pose_overrides:existing[r['sprite_id']]=r['asset']
    assert len(existing)==69
    additions,hostage_evidence=hostage_assets(e,existing)
    poses.extend(additions)
    additions,recovery_evidence=recovery_assets(e,existing+additions)
    poses.extend(additions)

    # Female var0 uses its own native code/attribute sequence, not a recolor.
    blue_customer_ids=[]
    frame=bytearray(e.frame('idle',2480))
    word=lambda at:int.from_bytes(e.rom[at:at+2],'little')
    for stage in range(6):
        codes,attrs=word(0x4459+stage*2),word(0x44cf+stage*2)
        dest=word(codes);w,h=e.rom[codes+2:codes+4]
        for yy in range(h):
            for xx in range(w):
                at=dest-0xf800+yy*32+xx+9
                frame[6144+at]=e.rom[codes+4+yy*w+xx]
                frame[7168+at]=e.rom[attrs+yy*w+xx]
        layers,pixels=e.region(frame,88,64,48,112)
        all_assets=json.loads((ROOT/'assets/arcade/phase2-sprites.json').read_text())['sprites']+poses
        match=next((i for i,a in enumerate(all_assets) if a['pixels']==pixels.hex()),None)
        if match is None:
            match=len(all_assets)
            poses.append(dict(id='customer-female-blue-'+('arrival','right','bag','standing','bag-return','depart')[stage],
                width=48,height=112,layers=layers,pixels=pixels.hex(),
                provenance=dict(code_root=0x4459,attribute_root=0x44cf,stage=stage,
                    code_recipe=codes,attribute_recipe=attrs,maincpu_sha256=sha(e.rom))))
        blue_customer_ids.append(match)

    for record in pose_overrides[:2]:
        for layer in record['asset']['layers']:
            if layer['region']=='gfx2':
                assert not any(0x730<=c<=0x739 or c==0x75e for c in layer['codes'][:12]), record['asset']['id']+': baked timer'

    shot_assets,shot_sequences,back_poster=parity_assets(e)
    poses[42-24]=shot_assets[0]
    poses.extend(shot_assets[1:])

    # Native gfx2 bank-7 ASCII font ($0730-$0739 digits, $0741-$075A A-Z,
    # $075E colon observed in attract-customer-and-robber 0:12) with white-on-dark
    # attribute $37; space is the native blank tile $000 with attribute $10.
    glyphs=[]
    def rom_tile(name,code,attr,source):
        return dict(id=name,width=8,height=8,pixels=bytes(e.tile('gfx2',code,attr,True)).hex(),
                    layers=[dict(region='gfx2',opaque=True,codes=[code],attributes=[attr],vram_addresses=[None],grid=[1,1])],
                    provenance=source)
    for char in '0123456789: ABCDEFGHIJKLMNOPQRSTUVWXYZ':
        if char==' ':
            code,attr=0x000,0x10
        elif char==':':
            code,attr=0x75E,0x37
        else:
            code,attr=0x700+ord(char),0x37
        pix=bytes(e.tile('gfx2',code,attr,True))
        glyphs.append(dict(id='font-'+('space' if char==' ' else 'colon' if char==':' else char),
                           character=char,width=8,height=8,pixels=pix.hex(),
                           layers=[dict(region='gfx2',opaque=True,codes=[code],attributes=[attr],
                                        vram_addresses=[None],grid=[1,1])],
                           provenance=dict(method='ROM gfx2 bank-7 text tile code ($0700+ASCII, $075E colon, $000 space; $C12A-$C14F)',code=code,attribute=attr)))
    hud=[]
    for i in range(4):hud.append(e.crop('fair-blue-'+str(i),'idle',1470,96+i*8,40,8,8))
    # $A505 selects six 1x9 gfx1 code/attribute strips. $9920 writes
    # paired bytes vertically at $F160+door column; capture has scroll 52.
    fuse_background=e.frame('attract',6362)
    fuse_strips=[]
    for i in range(6):
        address=int.from_bytes(e.rom[0xa505+i*2:0xa507+i*2],'little')
        frame=bytearray(fuse_background)
        for row in range(9):
            at=0x178+row*32
            frame[4096+at],frame[5120+at]=e.rom[address+row*2:address+row*2+2]
        # Native x192 at scroll52 is visible x116: inset16 in door x100.
        layers,pixels=e.region(frame,116,72,8,72,only='gfx1')
        fuse_strips.append(dict(id=f'burning-fuse-{i}',width=8,height=72,
            pixels=pixels.hex(),layers=layers,provenance=dict(pointer_table=0xa505,
            address=address,background_frame_sha256=sha(fuse_background),routine='$A462-$A5D5; $9920')))
    assert len({a['pixels'] for a in fuse_strips})==6
    hud.extend(fuse_strips)
    for i,char in enumerate('EXTRA'):
        low,high=e.rom[0xc26e+i*2:0xc270+i*2]
        for state,group in [('unlit',0x70),('lit',0x40)]:
            attr=high|group;code=low+(attr&7)*256
            hud.append(rom_tile('extra-'+char+'-'+state,code,attr,dict(rom_table=0xc26e+i*2,routine='$C23D-$C26D',attribute=attr)))
    for digit in range(10):
        hud.append(rom_tile('fuse-'+str(digit),0x730+digit,0x27,dict(routine='$22F0->$0C51; ASCII base $30, attribute $27')))
    for address in range(0xec9,0xee1,2):
        low,attr=e.rom[address:address+2];code=low+(attr&7)*256
        hud.append(rom_tile('time-step-'+format(address,'04X'),code,attr,dict(rom_table=address,routine='$0E8D; four quarter-tile fill patterns per region')))
    # Runtime consumes only four TIME label tiles; omit unused full-band copies.
    for run,n,label in [('idle',1470,'time-full'),('play',8430,'time-expired'),('extra',2055,'extra-lit')]:
        for y in (208,216):
            for x in range(0,224,8):
                if label == 'time-full' and y == 216 and 64 <= x < 96:
                    hud.append(e.crop(f'{label}-{x//8:02}-{y}',run,n,x,y,8,8))
    # Fuse digits have their own native gfx1 tile style; decoded below from
    # the game's ROM table rather than substituting the score font.
    hud.append(e.crop('life-icon','idle',1110,88,128,16,24))
    hud.append(e.crop('game-over-banner-tail','idle',9090,56,96,96,8))
    for name,run,n,x,y,w,h in [
        ('counter-teller','attract',1750,88,176,48,32),
        ('counter-bag','attract',1750,152,184,16,24),
        ('box-bomb','phase3-bomb',6362,176,24,16,16),
        ('clock-bird','phase3-bomb',6362,104,8,16,16),
        ('clock-closed','idle',1470,104,8,16,16),
        ('clock-idle','idle',1470,104,24,16,8),
        *[(f'dizzy-{i}','idle',n,128,128,8,16) for i,n in enumerate((8900,8907,8914))],
    ]:
        hud.append(e.crop(name,run,n,x,y,w,h))
    for i,(n,x,y) in enumerate(((2637,80,88),(2645,120,88),(2653,80,112))):
        for kind,frame in (('flash',n),('restore',2635)):
            a=e.fixed_crop(f'hit-bullet-{i}-{kind}','idle',frame,x,y,16,16)
            a['screen_position']=[x+16,y]
            hud.append(a)
    hud.append(back_poster)
    for i,n in enumerate((1400,1408,1696,1708)):
        hud.append(e.crop('teller-hand-'+str(i),'idle',n,120,184,16,16))
    for direction,entry in [('left',0),('right',1),('center',2)]:
        frame=bytearray(e.frame('idle',1400));address=int.from_bytes(e.rom[0xadee+entry*2:0xadf0+entry*2],'little')
        for y in range(2):
            for x in range(2):
                at=0x300+y*32+x+((24+104+frame[0x47])//8)%32
                frame[4096+at],frame[5120+at]=e.rom[address+(y*2+x)*2:address+(y*2+x)*2+2]
        layers,pixels=e.region(frame,104,176,16,16,only='gfx1')
        hud.append(dict(id='teller-head-'+direction,width=16,height=16,layers=layers,pixels=pixels.hex(),provenance=dict(routine='$AD5D/$ADA2',pointer_table=0xadee,address=address)))
    source_captures={}
    screen_manifest=json.loads((ROOT/'assets/arcade/screens/screens-manifest.json').read_text())
    capture_runs={s['name']:s['run'] for s in screen_manifest['screens']}
    for name in ('level-six-two-visitors','attract-customer-and-robber','round-clear-doors','bomb-door','hallway','time-expired'):
        path=ROOT/'assets/arcade/screens'/ (name+'.json');content=path.read_bytes();capture=json.loads(content)
        frame=e.frame(capture_runs[name],capture['frame'])
        if 'videoram' in capture:
            vram=b''.join(bytes(capture[k]) for k in ('videoram','colorram','videoram2','colorram2'))
            assert vram==frame[4096:], name+': published capture and raw trace disagree'
        else:
            png=path.parent/capture['mame_png']
            assert sha(png.read_bytes())==capture['png_sha256'],name+': PNG hash mismatch'
            expected=Image.open(png).convert('RGB')
            actual=e.video.render_frame(frame[4096:],frame[0x47],frame[3])
            assert expected.tobytes()==actual.tobytes(),name+': PNG rendering mismatch'
            source_captures[str(png.relative_to(ROOT))]=sha(png.read_bytes())
        source_captures[str(path.relative_to(ROOT))]=sha(content)
    source_captures['assets/arcade/screens/screens-manifest.json']=sha((ROOT/'assets/arcade/screens/screens-manifest.json').read_bytes())
    result=dict(schema='bankp-phase3-assets-v1',slot=[48,112],source_captures=source_captures,
                rom_archive_sha256=e.video.manifest['archive_sha256'],maincpu_sha256=sha(e.rom),
                phase2_id_policy='Original sprites remain first, IDs 0..23; additional IDs append.',
                sprites=poses,customer_shot_sequences=shot_sequences,hostage_evidence=hostage_evidence,recovery_evidence=recovery_evidence,pose_overrides=pose_overrides,muzzle_overlays=muzzle_overlays,glyphs=glyphs,hud=hud,traces=e.sources,
                blue_customer_evidence=dict(native_sprite_ids=blue_customer_ids,code_root=0x4459,
                    attribute_root=0x44cf,palette_group=8,arrival_alias=75,
                    alternation_table_address=0x3876,alternation_bytes=list(e.rom[0x3876:0x387f])),
                lifecycle_screens=[e.fixed_crop(name,run,n) for name,run,n in (
                    ('player-hit-whoo','idle',2635),('player-hit-bomb','phase3-bomb',6395),
                    ('player-hit-impact','idle',2691),('player-hit-belt','idle',2698),('player-hit','idle',2699),
                    ('hero-ready','attract',1060),('hero-twirl','attract',1085),
                    ('hero-holster','attract',1110),('hero-banner','attract',1210))],
                controlled_capture_methods={
                    'phase3-hats-v2':'At frame1640 disable demo input substitution; set native family1 shot flag every64 frames during1680..2199. Original ROM performs hat animation.',
                    'phase3-customer':'Coin/start as idle; at frame1760 call ROM $387F with left visible visitor position, preserving CPU registers and returning to foreground PC.',
                    'phase3-bomb':'Natural attract; at6380 shorten fuse to01 and divider0. Original ROM performs expiry/life loss.',
                    'phase3-defuse':'Natural attract; at6380 call native $9C2E with IX=$E4CA, selected center door E052=1 and E053=bomb door; clear active effect flag as $9B74 does.'},
                high_score_initial_records=list(e.frame('idle',180)[0x590:0x630]),
                high_score_initial_evidence='Reset RAM capture idle frame180; ROM reset clears RAM, no nonzero default ranking table established.',
                bomb_fuse_pairs=[[n//10,n%10] for n in range(100)],
                burning_fuse_sequence=list(e.rom[0xa4ef:0xa505]),
                time_bar=dict(initial_units=56,unit_pixels=2,source_rectangle=[104,216,112,8],coco_rectangle=[120,216,112,8],
                              evidence='$0E8D: units>>2 selects 8px tile, units&3 selects quarter-tile recipe; $FBB0 position'),
                limits=['Bomb expiry and customer-hit controlled captures mutate gameplay state; natural timing is not claimed.',
                        'Bomb expiry produces a global blackout/life-loss transition in this capture, not a distinct doorway explosion sprite.',
                        'Initial high-score rows are zeroed reset RAM; no ROM-backed nonzero ten-row default table is established.',
                        'Hat stage names are native animation stage values, not inferred remaining-hat counts.'])
    # ROM-only supplementary hazard tables, with addresses and exact bytes.
    rows=[]
    for diff in range(2):
        address=int.from_bytes(e.rom[0x1472+diff*2:0x1474+diff*2],'little')
        end=address
        while e.rom[end]!=200: end+=1
        rows.append(dict(difficulty_index=diff,address=address,bytes=list(e.rom[address:end+1])))
    result['theft_thresholds']=rows
    palette=json.loads((ROOT/'assets/coco/palettes/bankp-gime-palette.json').read_text())
    rgb=[tuple(c['coco_rgb']) for c in palette['colors']]
    items=poses+glyphs+hud
    canvas=Image.new('RGB',(8*184,((len(items)+7)//8)*152));draw=ImageDraw.Draw(canvas)
    for i,a in enumerate(items):
        x=i%8*184;y=i//8*152
        im=Image.new('RGB',(a['width'],a['height']));im.putdata([rgb[p] for p in bytes.fromhex(a['pixels'])])
        if im.width>180: im=im.resize((im.width//2,im.height))
        canvas.paste(im,(x,y+30));draw.text((x,y),a['id'],fill='white')
    buf=io.BytesIO();canvas.save(buf,format='PNG')
    return (json.dumps(result,indent=2)+'\n').encode(),buf.getvalue()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',action='store_true');args=p.parse_args()
    data,preview=generate(args.check)
    for path,content in [(OUT,data),(PREVIEW,preview)]:
        if args.check: assert path.read_bytes()==content, 'stale: '+str(path)
        else: path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
    d=json.loads(data)
    print(f"Phase 3 extraction: {len(d['sprites'])} additional poses; {len(d['glyphs'])} font glyphs; {len(d['hud'])} HUD assets; 0 errors")


if __name__=='__main__': main()
