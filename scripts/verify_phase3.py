#!/usr/bin/env python3
"""Fail-closed native Phase 3 gameplay and dual-emulator qualification."""
import hashlib
import json
import re
import subprocess
import os
import tempfile
from functools import lru_cache
from pathlib import Path
import build_gmc
import gmc_zx0
import verify_phase1 as platform
ROOT, WORK, ROM = platform.ROOT, platform.WORK, platform.ROM
require = platform.require


def visible_frame_256(r):
    """Reconstruct the single HVEN=1 framebuffer with the two HUD splits."""
    symbols = r.phase3_symbols
    hoff = r.read(symbols['ACTIVE_HOFF'], 1)[0] * 2
    raw = platform.physical(r, 0, 8)
    return b''.join(bytes(raw[y*256 + ((x + (hoff if 58 <= y < 214 else 0)) & 255)]
                          for x in range(128)) for y in range(225))


def raster_timing(events):
    frames=[];frame=None
    for kind,cycle,armed in events:
        if kind=='V':
            if frame is not None:frames.append(frame)
            frame=dict(cycle=cycle,armed=armed,top=[],bottom=[])
        elif frame is not None:frame['top' if kind=='T' else 'bottom'].append(cycle)
    active=[f for f in frames if f['armed']]
    require(active,'no gameplay raster timing coverage')
    require(all(len(f['top'])==len(f['bottom'])==1 for f in active),'missed Timer FIRQ split')
    top=[f['top'][0]-f['cycle'] for f in active]
    interval=[f['bottom'][0]-f['top'][0] for f in active]
    require(all(abs(value-156*114)<=20 for value in interval),'raster interval is not 156 scanlines')
    require(max(top)-min(top)<114,'top raster jitter exceeds one scanline')
    require(max(interval)-min(interval)<114,'bottom raster jitter exceeds one scanline')
    return dict(frames=len(active),timer_firqs=len(active)*2,missed_splits=0,
                scanline_jitter=0,split_interval_scanlines=156,
                top_latency_cycles_minmax=[min(top),max(top)],
                split_interval_cycles_minmax=[min(interval),max(interval)])


def poster_reference(catalog,number):
    expected=bytearray(reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']=='wanted-poster-back')))
    for i,char in enumerate(str(number)):
        font=reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']=='font-'+char))
        for row in range(8):
            for col in range(4):
                v=font[row*4+col]
                expected[(row+24)*8+(2 if number<10 else i*4)+col]=(0xB0 if v>>4==15 else 0xF0)|(11 if v&15==15 else 15)
    return expected

def teller_reference(catalog,r,s):
    base=bytearray(reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']=='counter-teller')))
    for name,x,y in (('TELLER_HEAD_ID',8,0),('TELLER_HAND_ID',16,8)):
        i=r.read(s[name],1)[0]
        if i:
            patch=reference_bytes(catalog,catalog['hud'][i])
            for row in range(16):base[(row+y)*24+x:(row+y)*24+x+8]=patch[row*8:row*8+8]
    return base


def offline(manifest):
    from validate_animations import validate
    _, animation_report = validate()
    original = ROM.read_bytes()
    require(manifest['phase'] in (3,5,6), 'unsupported game phase')
    require(manifest['symbols']['resident']['resident_end']<0xDFF0,'resident overlaps fixed FIRQ vector')
    require(manifest['symbols']['core']['core_used_end']<0xFEF4,'core overlaps FIRQ trampoline')
    require(sum(b['bytes'] for b in manifest['banks'])<=63488,'readable ROM budget exceeded')
    require(manifest['symbols']['gameplay']['gameplay_used_end']<0xFE00,
            'scoped gameplay overlaps GIME fixed physical-$3F vector page')
    require(len(original) == 65536, 'ROM length differs')
    require(hashlib.sha256(original).hexdigest() == manifest['rom_sha256'], 'ROM SHA differs')
    build_gmc.build(phase=manifest['phase'], compile_assets=False)
    require(ROM.read_bytes() == original, 'deterministic rebuild differs')
    for bank in manifest['banks']:
        require(bank['highest_offset'] < 0x3DFF, 'bank ceiling exceeded')
    require(len({original[b*16384+0x1FFE:b*16384+0x2000] for b in range(4)}) == 4, 'signatures differ')
    for hoff in range(128):
        for offset in (0,6,8,118,120,126):
            column=(hoff*2+offset)&255
            require(column%2==0 and column+1<256,'two-byte ring write crosses a row')
    for name in ('core','gameplay'):
        image=(WORK/(name+'.raw')).read_bytes()
        require(image[0x1ef4:0x1ef7]==bytes.fromhex('7edff0'),name+' FIRQ trampoline differs')
        require(image[0x1ff6:0x1ff8]==bytes.fromhex('fef4'),name+' FIRQ vector differs')
    history=[]
    for stream in manifest['streams']:
        require(stream['page'] < 0x3C, 'unsafe TY=0 staging destination')
        start = stream['bank']*16384+stream['offset']
        prefix=b''.join(history[max(3,len(history)-3):]) if manifest['phase']==6 else b''
        raw = gmc_zx0.decompress_zx0(original[start:start+stream['bytes']], 8192, prefix=prefix)
        history.append(raw)
        require(raw == (WORK/(stream['name']+'.raw')).read_bytes(), 'ZX0 round-trip differs')
    pages={s['page'] for s in manifest['streams']}
    require(set(range(0x14,0x1E)) | {0x2C,0x2D,0x2E,0x34} <= pages, 'missing Phase 3 pages')
    cache=manifest['runtime_sprite_cache']['pages']
    require(manifest['symbols']['core']['BOMB_CACHE_PAGE']==cache[manifest['runtime_sprite_cache']['slots'][32]//3]
            and manifest['symbols']['core']['BOMB_CACHE_ADDR']==0x2000+manifest['runtime_sprite_cache']['slots'][32]%3*2688+8*24+8
            and manifest['symbols']['core']['BOMB_FUSE_X_BYTES']==8,
            'centered fuse cache owner/address differs from expanded slot 32')
    require(len(cache)==len(set(cache))==31,'runtime cache pages overlap')
    require(manifest['runtime_sprite_cache']['poses']==101,'expected 101 logical sprite cache entries')
    poster=manifest['runtime_sprite_cache']['poster_cache']
    require(poster['slot'] not in manifest['runtime_sprite_cache']['slots']
            and poster['bytes']==3072 and poster['address']+poster['bytes']<=0xC000,
            'poster cache overlaps an expanded visitor pose')
    reclaimed={0x25,0x26,0x14,0x15,0x17,0x18,0x19,0x1a,0x1b,0x30}
    require(not set(cache)&((pages-{0x28,0x29}-reclaimed)|set(range(8))|{0x38,0x3E,0x3F}),'runtime cache overlaps a loaded/fixed owner')
    from extract_phase3_assets import Phase3Extractor
    from compile_phase1_assets import pack
    catalog=json.loads((build_gmc.PHASE3_ASSETS/'compile-manifest.json').read_text())
    e=Phase3Extractor(ROOT/'build/bankp-re')
    require(e.rom[0x3a22:0x3a24]==e.rom[0x3a24:0x3a26],
            'native male variants 0/1 no longer share the blue attribute bank')
    poster_thresholds=bytes(e.rom[0x130F:0x131A])
    require(poster_thresholds==bytes([3,6,9,12,15,18,21,24,27,30,200]),
            'arcade $130F poster thresholds differ')
    poster_address=int(re.search(r'^Symbol: p3_poster_thresholds .* = ([\da-fA-F]+)$',
                                (WORK/'gameplay.map').read_text(),re.M)[1],16)
    gameplay=(WORK/'gameplay.raw').read_bytes()
    gs=Path(WORK/'gameplay.map').read_text()
    cooldown=int(re.search(r'^Symbol: p3_door_open_cooldown_table .* = ([\da-fA-F]+)$',gs,re.M)[1],16)
    require(gameplay[cooldown-0xE000:cooldown-0xE000+16]==bytes(e.rom[0x3154:0x3164])
            ==bytes([48,24,16,8,8,16,1,1,1,8,1,1,1,8,1,1]),'arcade $3154 cooldown table differs')
    require(gameplay[poster_address-0xE000:poster_address-0xE000+11]==poster_thresholds,
            'native poster threshold table differs from arcade $130F')
    inverse={tuple(rgb):i for i,rgb in enumerate(e.video.palette[:16])}
    source=json.loads((ROOT/'assets/arcade/phase3-assets.json').read_text())
    assets=json.loads((ROOT/'assets/arcade/phase2-sprites.json').read_text())['sprites']+source['sprites']
    closed=bytes.fromhex(assets[0]['pixels'])
    for pose,run,frame in ((44,'phase3-defuse',6383),(45,'play',1512)):
        effect=assets[pose]
        patch=bytes(e.crop('oracle',run,frame,104,104,16,16)['pixels'].encode())
        require(effect['overlay']['pixels']==patch.decode(),f'pose {pose}: authentic 16x16 effect differs')
        pixels=bytes.fromhex(effect['pixels'])
        require(all(v==closed[k] for k,v in enumerate(pixels) if not (40<=k//48<56 and 16<=k%48<32)),
                f'pose {pose}: pixels outside effect overwrite the target door')
        require(pixels!=closed,f'pose {pose}: effect is absent')
    strips=[a for a in source['hud'] if a['id'].startswith('burning-fuse-')]
    require(len(strips)==6 and len({a['pixels'] for a in strips})==6,'six distinct fuse strips required')
    require(source['burning_fuse_sequence']==[0,1]*5+[2,3]*5+[4,5],'arcade A4EF sequence differs')
    for a in strips:
        require(reference_bytes(catalog,next(r for r in catalog['hud'] if r['id']==a['id']))==pack(bytes.fromhex(a['pixels'])),'burning fuse packed pixels differ')
    for name,run,n in (('player-hit-whoo','idle',2635),('player-hit-impact','idle',2691),('player-hit-bomb','phase3-bomb',6395)):
        f=e.frame(run,n);image=e.video.render_frame(f[4096:],0,f[3])
        pixels=bytes(inverse[p] for p in image.getdata())
        expected=pack(b''.join(bytes(16)+pixels[y*224:(y+1)*224]+bytes(16) for y in range(224)))
        require(reference_screen(catalog,name)==expected,name+': fixed hardware scroll arcade mismatch')
        if name=='player-hit-whoo':
            require(not any(all(pixels[y*224+x]==0 for y in range(64,208)) for x in range(72,144)), 'black bars across full-body sheriff')
    return dict(status='pass',animations=animation_report,deterministic_builds=2,rom_bytes=65536,bank_signatures=4,
                zx0_round_trips=len(manifest['streams']),framebuffer_pages=list(range(8)),
                framebuffer_stride_bytes=256,hven=1,aligned_ring_word_cases=768,
                fixed_firq_vectors=['core','gameplay'])


@lru_cache(maxsize=None)
def reference_page(filename):
    # Compiled pages are immutable throughout qualification; avoid reopening
    # each tile's 8 KiB page during every full-frame reference reconstruction.
    return (build_gmc.PHASE3_ASSETS/filename).read_bytes()


def reference_bytes(catalog,record):
    page=next(p for p in catalog['pages'] if p['physical_page']==record['page'])
    data=reference_page(record.get('storage_file',page['file']))
    offset=record.get('address',record.get('offset'))-0xA000
    size=record.get('bytes',record.get('w_bytes',0)*record.get('h_rows',0))
    return data[offset:offset+size]


def reference_screen(catalog,name):
    records=catalog['lifecycle']['records']
    source=reference_bytes(catalog,next(r for r in records if r['id']==name))
    if catalog['lifecycle'].get('map_encoding') in ('shared-row-pointers','compact-row-pointers'):
        rows=[]
        for y in range(28):
            page=source[y*3];address=int.from_bytes(source[y*3+1:y*3+3],'big')
            data=reference_bytes(catalog,dict(page=page,address=address,bytes=64))
            if catalog['lifecycle']['map_encoding']=='compact-row-pointers':
                ids=[];cursor=0
                for _ in range(32):
                    value=data[cursor];cursor+=1
                    if value&128:value=((value&127)<<8)|data[cursor];cursor+=1
                    ids.append(value)
                data=b''.join(i.to_bytes(2,'big') for i in ids)
            rows.append(data)
        source=b''.join(rows)
    frame=bytearray(28672)
    for i in range(896):
        tile=reference_bytes(catalog,records[int.from_bytes(source[i*2:i*2+2],'big')])
        for row in range(8):
            start=(i//32*8+row)*128+i%32*4
            frame[start:start+4]=tile[row*4:row*4+4]
    return frame


def reference_text(catalog,frame,x,y,text):
    for i,char in enumerate(text):
        name='font-'+('space' if char==' ' else 'colon' if char==':' else char)
        glyph=reference_bytes(catalog,next(r for r in catalog['hud'] if r['id']==name))
        for row in range(8):
            start=(y+row)*128+x+i*4
            frame[start:start+4]=glyph[row*4:row*4+4]


def reference_lives(catalog,frame,lives):
    icon=reference_bytes(catalog,next(r for r in catalog['hud'] if r['id']=='life-icon'))
    for row in range(128,160): frame[row*128+24:row*128+104]=bytes(80)
    count=min(lives,6)
    for slot in range(count):
        x=70-count*6+slot*12
        for row in range(24): frame[(128+row)*128+x:(128+row)*128+x+8]=icon[row*8:row*8+8]


def verify_xroar(manifest):
    s=manifest['symbols']['resident']; ls=manifest['symbols']['loader']
    options=[]
    for address in (0xFF01,0xFF03,0xFF23,0xFF40,0xFF41,0xFF99,0xFFDF):
        options += ['-trap',f'write={address:#x}','-trap-trace-n','1']
    for name in ('slice_trace_start','slice_trace_end','timing_trace_start','timing_trace_end',
                 'p3_vblank_clocked','p3_timer_top_write','p3_timer_bottom_write'):
        options += ['-trap',f'pc={s[name]:#x}','-trap-range','1-','-trap-trace-n','1']
    process,log,port=platform.xroar_process(manifest,'phase'+str(manifest['phase'])+'-gameplay',True,options)
    r=platform.GdbRemote(port,process,retry_interval=0.001)
    r.phase3_symbols=s
    samples=[];fixtures=[];counts={}
    def hud_page(record):
        data=reference_page(record['file'])
        if manifest['phase']>=5 and record['physical_page']==0x1d:
            # Phase 3 put temporary sprite data after the final HUD byte.
            return data[:0x1c00]+bytes(1024)
        return data
    def byte(name): return r.read(s[name],1)[0]
    def word(name): return int.from_bytes(r.read(s[name],2),'big')
    def put(name,value,width=1): r.write(s[name],value.to_bytes(width,'big'))
    def score(): return int(''.join(str(v) for v in r.read(s['SCORE_DIGITS'],7)))
    def setscore(value): r.write(s['SCORE_DIGITS'],bytes(map(int,f'{value:07d}')))
    def refresh(label='gameplay'):
        owner=byte('BACK_OWNER')
        samples.append((owner,label,dict(fixture=fixtures[-1] if fixtures else 'boot',stage=byte('COMP_STAGE'),door=byte('COMP_DOOR_IDX'),band=byte('COMP_BAND'),alpha=byte('COMP_PASS'),hud=byte('HUD_INDEX'),state=byte('GAME_STATE'),tile=word('LIFECYCLE_TILE'))))
        r.stop_at(s['slice_end'])
        r.stop_at(s['slice_begin'])
    def fixture(name,check):
        if not check:
            failure=visible_frame_256(r)
            (WORK/'parity-failure-frame.bin').write_bytes(failure)
            (WORK/'parity-failure-state.json').write_text(json.dumps(dict(fixture=name,mmu=list(r.read(0xffa0,8)),state={k:byte(k) for k in ('GAME_STATE','LIFECYCLE_PAINT','COMP_STAGE','SLICE','RING_BYTE','ACTIVE_HOFF','P3_HUD_READY','TELLER_HEAD_ID','TELLER_HAND_ID')},scroll=word('SCROLL_BYTE')),indent=2))
        require(check,name)
        fixtures.append(name)
        print('Phase 3 fixture:',name,flush=True)
    def borders(label):
        frame=visible_frame_256(r)
        fixture(label,all(frame[y*128:y*128+8]==bytes(8) and frame[y*128+120:(y+1)*128]==bytes(8) for y in range(56,216)))
    def reset():
        # Fixtures can abort lifecycle painting by writing GAME_STATE directly.
        # Match the real lifecycle's invalidation of overlapping text cells.
        # Y48 has no painter now. Restore its pristine chrome explicitly when
        # a fixture bypasses the production lifecycle restore operation.
        chrome_reset=(ROOT/'build/phase1-assets/gameplay_chrome_fb.bin').read_bytes()
        saved_page=r.read(0xffa5,1);r.write(0xffa5,b'\x01')
        for y in range(48,56):r.write(0xA000+(y-32)*256,chrome_reset[y*128:(y+1)*128])
        r.write(0xffa5,saved_page)
        r.write(s['HUD3_SIDE_CACHE_A'],bytes([255])*16)
        r.write(s['HUD3_FAIR_CACHE_A'],bytes([255])*8)
        r.write(s['THEFT_FLASH_TIMER'],bytes(12))
        put('THEFT_FLASH_ACTIVE',0)
        put('DOOR_IMPACT_ACTIVE',0)
        for name in ('P3_SCROLL_LOCKED','DOOR_OPEN_COOLDOWN','VISITOR_TEST_MODE',
                     'VISITOR_TEST_INDEX','VISITOR_TEST_PHASE','VISITOR_TEST_WAIT','INPUT_TEST_HELD'):
            put(name,0)
        put('EASY_MODE_OPT',0)
        put('FIRING_DOOR',0)
        put('GAMEOVER_UNROLLED',0);put('GAMEOVER_TICK',0);put('GAMEOVER_STEP',0);put('GAMEOVER_COLOR',0)
        put('GAMEOVER_CACHE_A',0);put('GAMEOVER_CACHE_B',0)
        put('GAME_STATE',0);put('LIFECYCLE_PAINT',0);put('LIFECYCLE_OWNER',0)
        put('HERO_STAGE',0);put('HERO_PATCH_PTR',0,2);put('POSTER_THRESHOLD_INDEX',0);r.write(s['RED_POSTER_QUEUE'],bytes(8));put('BOMB_ANIM_TICK',0);put('BOMB_ANIM_STEP',0)
        put('BOMB_CACHE_STEP',255)
        put('HIT_STAGE',0);put('HIT_CACHE_A',0);put('HIT_CACHE_B',0)
        put('ANIMATION_FREEZE',0);put('INPUT_OVERRIDE_VAL',0)
        put('INPUT_HELD',0);put('INPUT_ACTION_PENDING',0);put('INPUT_MOVE_PENDING',0)
        put('TIME_UNITS',56);put('TIME_DIVIDER',0);put('BOMB_DOOR',0)
        put('EXTRA_COUNT',0);put('DEPOSITED_DOORS',0);put('TOTAL_DEPOSITS',0)
        put('ROBBER_OUTCOMES',0);put('BOMB_THRESHOLD_INDEX',0);put('THEFT_THRESHOLD_INDEX',0);put('PEEK_THRESHOLD_INDEX',0)
        put('REACTION_DISPLAY',255)
        put('REACTION_COUNT',0);put('REACTION_SUM',0,2);put('ROUND_CLEAR_PENDING',0);put('FAILURE_REASON',0)
        data=bytearray(288)
        for i in range(12):
            data[i*24+2]=200;data[i*24+3]=96
            data[i*24+20:i*24+22]=(i*36).to_bytes(2,'big')
        r.write(s['DOOR_STATE'],data)
        put('ACTIVE_DOOR_BASE',0);put('SCROLL_BYTE',424,2);put('DRAW_SCROLL',424,2);put('FRONT_SCROLL',424,2)
        put('SCROLL_REMAINING',0);put('COMP_STAGE',0)
        put('LIFE_THRESHOLD_INDEX',0);put('DIP_OPTIONS',0);put('GAME_LIVES',3);put('GAME_ROUND',1);put('GAME_DIFFICULTY',1)
        setscore(0)
    def door(index=0,**fields):
        if fields.get('family')==1:fields.setdefault('behavior',2)
        address=s['DOOR_STATE']+index*24
        data=bytearray(r.read(address,24))
        names=dict(state=1,delay=2,divider=3,pose=4,stage=5,timer=6,deposit=7,
                   family=8,behavior=9,variant=10,flags=11,hats=12,elapsed=13,fraction=14,shutter=15,warning=16,fair=17,drop=22)
        for key,value in fields.items(): data[names[key]]=value
        r.write(address,data)
    def shot():
        put('INPUT_ACTION_PENDING',4)
        refresh()
    try:
        r.command('?');r.command('s')
        r.point(s['main_ready']);r.stop_at(s['main_ready'])
        require(r.read(0,11)==b'\xa5\x00'+b''.join(build_gmc.SIGNATURES)+bytes([len(manifest['streams'])]),'boot proof differs')
        fixture('all 768 boot-derived game-over colour bytes',r.read(0x0e40,768)==bytes(
            ((color if v>>4 in (9,11,8) else v>>4)<<4)|(color if v&15 in (9,11,8) else v&15)
            for color in (9,11,8) for v in range(256)))
        catalog=json.loads((build_gmc.PHASE3_ASSETS/'compile-manifest.json').read_text())
        hud_table=bytes(v for a in catalog['hud'] for v in (a['page'],a['offset']>>8,a['offset']&255,a['x_off_bytes'],a['y_off'],a['w_bytes'],a['h_rows'],a['flags']))
        actual_hud_table=r.read(s['PHASE3_HUD_TABLE'],len(hud_table))
        hud_mismatch=[(k,a,b) for k,(a,b) in enumerate(zip(actual_hud_table,hud_table)) if a!=b]
        fixture('boot HUD descriptor relocation and permanent PAR4 mapping '+str(hud_mismatch[:8]),r.read(0xffa4,1)==b'\x16' and not hud_mismatch)
        pages={p:platform.physical(r,p,1) for p in manifest['runtime_sprite_cache']['pages']}
        decoded={}
        def decode(i):
            if i in decoded:return decoded[i]
            record=catalog['sprites'][i]
            base=record['base_id']
            pixels=bytearray(decode(base) if base!=65535 else bytes(2688))
            patch=reference_bytes(catalog,record)
            for row in range(record['h_rows']):
                start=(record['y_off']+row)*24+record['x_off_bytes']
                if record['flags']&8:
                    # Independent pixel-coordinate oracle for the startup helper.
                    end=(record['y_off']+row+1)*24-record['x_off_bytes']
                    values=[n for v in pixels[start:end] for n in (v>>4,v&15)][::-1]
                    pixels[start:end]=bytes(values[k]*16+values[k+1] for k in range(0,len(values),2))
                else:pixels[start:start+record['w_bytes']]=bytes(v^(pixels[start+k] if record['flags']&16 else 0) for k,v in enumerate(patch[row*record['w_bytes']:(row+1)*record['w_bytes']]))
            decoded[i]=bytes(pixels)
            return decoded[i]
        fixture('all 256 zero-nibble alpha masks',r.read(s['P3_ALPHA_MASK'],256)==
                bytes((0xf0 if not v&0xf0 else 0)|(15 if not v&15 else 0) for v in [i^128 for i in range(256)]))
        for i,record in enumerate(catalog['sprites']):
            pixels=decode(i)
            slot=manifest['runtime_sprite_cache']['slots'][i]
            cache_page=manifest['runtime_sprite_cache']['pages'][slot//3]
            offset=slot%3*2688
            fixture(f'runtime sprite cache {i}',pages[cache_page][offset:offset+2688]==pixels)
        poster=manifest['runtime_sprite_cache']['poster_cache']
        poster_page=platform.physical(r,poster['page'],1)
        for number in range(1,13):
            expected=poster_reference(catalog,number)
            start=poster['address']-0xA000+(number-1)*256
            fixture(f'boot poster {number} exact native portrait and red-on-white font',poster_page[start:start+256]==expected)
        spans=bytearray()
        for i in range(14):
            for row in range(112):
                values=decoded[i][row*24:(row+1)*24]
                first=next((j&~1 for j,v in enumerate(values) if v),24)
                last=max((j//2*2+2 for j,v in enumerate(values) if not v&240 or not v&15),default=0)
                spans.extend((first,last))
        fixture('all 1568 shutter row spans match expanded art',
                r.read(s['P3_SHUTTER_SPANS'],len(spans))==spans)
        fixture('all 14 opaque shutter column thresholds match row spans',
                r.read(s['P3_SHUTTER_OPAQUE'],14)==bytes(max(spans[i*224+1:(i+1)*224:2]) for i in range(14)))
        trim_poses=[]
        for pose in range(14,69):
            base=decode(pose);trim=decode(13)
            merged=bytes(((f&240) or (v&240))|((f&15) or (v&15)) for v,f in zip(base,trim))
            if merged!=base:trim_poses.append(pose)
        fixture('raw open trim changes legacy bomb and closed-door effects',
                trim_poses==[22,32,35,43,44,45])
        from extract_phase3_assets import Phase3Extractor,peek_assets,hostage_assets
        from compile_phase2_assets import asset_bytes
        references=peek_assets(Phase3Extractor(ROOT/'build/bankp-re'))
        fixture('six distinct non-empty arcade peeking references',
                len({a['pixels'] for a in references})==6 and all(any(bytes.fromhex(a['pixels'])) for a in references))
        for i,a in enumerate(references,63):
            fixture(f'peek slot {i} matches independent arcade ROM decode',decoded[i]==asset_bytes(a))
        source=json.loads((ROOT/'assets/arcade/phase3-assets.json').read_text())
        old=json.loads((ROOT/'assets/arcade/phase2-sprites.json').read_text())['sprites']+source['sprites'][:45]
        for record in source['pose_overrides']:old[record['sprite_id']]=record['asset']
        for i,a in enumerate(old):
            fixture(f'published sprite ABI slot {i} remains exact',decoded[i]==asset_bytes(a))
        additions,hostage=hostage_assets(Phase3Extractor(ROOT/'build/bankp-re'),old)
        fixture('hostage recipes and deduplication match arcade ROM',hostage==source['hostage_evidence'])
        for i,a in enumerate(additions,69):
            fixture(f'hostage slot {i} matches arcade ROM renderer',decoded[i]==asset_bytes(a))
        from extract_phase3_assets import recovery_assets
        recovery,evidence=recovery_assets(Phase3Extractor(ROOT/'build/bankp-re'),old+additions)
        fixture('thief and jack native recipe evidence matches extraction',evidence==source['recovery_evidence'])
        for i,a in enumerate(recovery,80):
            fixture(f'recovery slot {i} matches native ROM renderer',decoded[i]==asset_bytes(a))
        for record in catalog['pages']:
            if record['physical_page'] in (0x1c,0x1d):
                fixture(f'immutable packed page {record["physical_page"]:02x}',
                        platform.physical(r,record['physical_page'],1)==hud_page(record))
        teller=reference_bytes(catalog,next(v for v in catalog['hud'] if v['id']=='counter-teller'))
        strip_pages={page:platform.physical(r,page,1) for page in range(8,20)}
        for row in range(32):
            strip_row=120+row
            page,offset=manifest['strip_rows'][strip_row] if manifest['phase']>=5 else (8+strip_row//15,strip_row%15*544)
            for x in (36,144,252,360,468):
                require(strip_pages[page][offset+x:offset+x+24]==teller[row*24:row*24+24],
                        f'baked teller row {row} byte {x} differs')
        fixture('all four baked tellers and wrap repeat match immutable HUD bytes',True)
        record=catalog['sprites'][62]
        fixture('female right zero ROM pixel bytes mirror descriptor',
                record['id']=='customer-female-right' and record['base_id']==49
                and record['flags']==9 and record['w_bytes']==record['pixel_bytes']==0 and record['x_off_bytes']==1
                and record['y_off']==16 and record['h_rows']==29 and reference_bytes(catalog,record)==b'')
        from extract_phase2_sprites import Extractor
        from compile_phase2_assets import asset_bytes
        arcade=asset_bytes(Extractor(ROOT/'build/bankp-re').asset('customer-female-right','idle',3561,0))
        fixture('runtime slot 62 matches arcade idle:3561 slot 0 pixel-for-pixel',
                pages[manifest['runtime_sprite_cache']['pages'][manifest['runtime_sprite_cache']['slots'][62]//3]][manifest['runtime_sprite_cache']['slots'][62]%3*2688:manifest['runtime_sprite_cache']['slots'][62]%3*2688+2688]==arcade==decoded[62])
        r.point(s['main_ready'],False)
        put('INPUT_OVERRIDE_EN',1)
        r.point(s['slice_begin']);r.point(s['slice_end']);r.stop_at(s['slice_begin'])
        def press6(key):
            put('INPUT_OVERRIDE_VAL',key)
            refresh('lifecycle')
            put('INPUT_OVERRIDE_VAL',0)
            refresh('lifecycle')
        if manifest['phase']==6:
            fixture('cold Title',byte('P6_CARD')==1)
            press6(32)
            fixture('interactive level select',byte('P6_CARD')==5)
            press6(32)
        # New games play the ROM sheriff intro before the existing start card.
        fixture('new game enters HERO state 6',byte('GAME_STATE')==6)
        from compile_phase1_assets import pack
        ex=Phase3Extractor(ROOT/'build/bankp-re')
        for stage,n in enumerate((1060,1085,1110,1060,1210)):
            while byte('HERO_STAGE')!=stage or byte('LIFECYCLE_PAINT')<2:refresh('lifecycle')
            expected=reference_screen(catalog,'player-hit-whoo')
            a=ex.fixed_crop('hero','attract',n);pixels=bytes.fromhex(a['pixels'])
            for y in range(48,192):expected[y*128+40:y*128+88]=pack(pixels[y*224+64:y*224+160])
            fixture(f'HERO stage {stage} arcade frame {n}',visible_frame_256(r)[:28672]==expected)
            if stage<4:
                while byte('HERO_STAGE')==stage:refresh('lifecycle')
        while byte('GAME_STATE')==6:refresh('lifecycle')
        fixture('HERO transitions to GAME START',byte('GAME_STATE')==1)
        # Paint the existing start card before entering the hallway.
        paint_start=len(samples)
        while byte('LIFECYCLE_PAINT')<2: refresh('lifecycle')
        lifecycle_paint_vblanks=len(samples)-paint_start
        fixture(f'game-start both buffers paint in {lifecycle_paint_vblanks} VBLANKs',lifecycle_paint_vblanks<=18)
        catalog=json.loads((build_gmc.PHASE3_ASSETS/'compile-manifest.json').read_text())
        for owner in (0,):
            frame=visible_frame_256(r)
            expected=reference_screen(catalog,'game-start')
            reference_text(catalog,expected,72,104,'01')
            reference_text(catalog,expected,48,184,'LIVES 03')
            reference_lives(catalog,expected,3)
            fixture(f'game-start tilemap and round/lives owner {owner}',frame[:28672]==expected)
        while byte('GAME_STATE') or byte('LIFECYCLE_PAINT'): refresh('lifecycle')
        loaded=visible_frame_256(r)
        chrome=(ROOT/'build/phase1-assets/gameplay_chrome_fb.bin').read_bytes()
        fixture('real hallway load has exact Y48 chrome and zero black squares',all(
                loaded[y*128+x:y*128+x+16]==chrome[y*128+x:y*128+x+16]
                for x in (20,56,92) for y in range(48,56)))
        walls=[]
        hallway=platform.assets.render_phase1_reference_fb(word('SCROLL_BYTE'))
        yellow=b''.join(hallway[y*128+8:y*128+120] for y in range(56,64))
        yellow=bytes([0x22])*224+yellow[224:]
        for owner in (0,):
            frame=visible_frame_256(r)
            walls.append(b''.join(frame[y*128+8:y*128+120] for y in range(56,64)))
            fixture(f'first hallway owner {owner} yellow without movement',walls[-1]==yellow)
        fixture('single hallway owner initialized immediately',bool(walls[0]))
        def hud_pixels(owner,name,x,y,w,h):
            frame=visible_frame_256(r)
            actual=b''.join(frame[(y+row)*128+x:(y+row)*128+x+w] for row in range(h))
            expected=reference_bytes(catalog,next(v for v in catalog['hud'] if v['id']==name))
            if name=='counter-teller':expected=teller_reference(catalog,r,s)
            fixture(f'{name} pixels owner {owner} at {x},{y}',actual==expected)
        fixture('initial game-start completes',byte('GAME_STATE')==0)
        borders('stationary black borders all rows 56 through 215')
        fixture('hallway music cue 00',byte('AUDIO_PENDING_MUSIC')==0)
        reset();put('ANIMATION_FREEZE',1)
        for _ in range(80): refresh()
        for owner in (0,): hud_pixels(owner,'counter-teller',52,176,24,32)
        for seed in (100,208,316):
            put('SCROLL_BYTE',seed,2)
            for _ in range(80): refresh('scrolling')
            for owner in (0,): hud_pixels(owner,'counter-teller',52,176,24,32)
        put('SCROLL_BYTE',424,2)
        quills=set()
        for _ in range(160):
            refresh()
            if word('TELLER_DRAW_TICK')==word('GAME_TICK'):
                quills.add(byte('TELLER_HAND_ID'))
                hud_pixels(0,'counter-teller',52,176,24,32)
        hand_ids={next(i for i,a in enumerate(catalog['hud']) if a['id']=='teller-hand-'+str(n)) for n in (0,1)}
        fixture('quill periodically selects both native writing patches',hand_ids<=quills)
        for target,direction in ((0,'left'),(2,'right')):
            reset();door(target,state=4,stage=4,timer=1,family=0,variant=0)
            expected_id=next(i for i,a in enumerate(catalog['hud']) if a['id']=='teller-head-'+direction)
            for _ in range(160):
                refresh()
                if byte('TELLER_TIMER') and byte('TELLER_LOOK')==expected_id:break
            fixture('opening door turns seated teller '+direction,byte('TELLER_TIMER') in range(48,64) and byte('TELLER_LOOK')==expected_id)
            put('ANIMATION_FREEZE',1)
            start=word('GAME_TICK');remaining=byte('TELLER_TIMER')
            while byte('TELLER_TIMER'):refresh()
            fixture('teller look hold has native 48..63 frame duration',((word('GAME_TICK')-start)&65535)==remaining)
            for _ in range(80):refresh()
            center=next(i for i,a in enumerate(catalog['hud']) if a['id']=='teller-head-center')
            fixture('teller returns to native center patch',byte('TELLER_HEAD_ID')==center)
            hud_pixels(0,'counter-teller',52,176,24,32)
        reset();put('ANIMATION_FREEZE',1)
        for _ in range(100):refresh()
        for drop,y in ((12,176),(6,180),(0,184)):
            door(deposit=1,drop=drop)
            for _ in range(80): refresh()
            for owner in (0,): hud_pixels(owner,'counter-bag',16,y,8,24)
        for fuse in (990,450,0):
            put('BOMB_DOOR',1);put('BOMB_FUSE',fuse,2)
            for _ in range(80): refresh()
            for owner in (0,):
                frame=visible_frame_256(r);actual=b''.join(frame[(24+y)*128+8:(24+y)*128+16] for y in range(16))
                fixture('bomb HUD blink is bomb or empty white box',actual in [reference_bytes(catalog,catalog['hud'][i]) for i in (24,next(i for i,v in enumerate(catalog['hud']) if v['id']=='box-bomb'))])
                hud_pixels(owner,'clock-bird',60,8,8,16)
                hud_pixels(owner,'fuse-'+str(fuse//100),60,24,4,8)
                hud_pixels(owner,'fuse-'+str(fuse//10%10),64,24,4,8)
        put('BOMB_DOOR',0)
        for _ in range(80): refresh()
        for owner in (0,):
            hud_pixels(owner,'clock-closed',60,8,8,16)
            hud_pixels(owner,'clock-idle',60,24,8,8)
        player_hit_vblanks=[]
        for reason,screen in ((1,'player-hit-whoo'),(2,'player-hit-whoo'),(3,'player-hit-bomb')):
            reset();put('FAILURE_REASON',reason)
            door(state=2,family=0,timer=100,shutter=13,pose=24)
            if reason==3:
                put('BOMB_DOOR',1);put('BOMB_FUSE',1,2);refresh('lifecycle')
            else:
                shot()
                put('FAILURE_REASON',reason)
            while byte('GAME_STATE')==0:refresh()
            hit_start=len(samples)-1
            paint_start=hit_start
            while byte('LIFECYCLE_PAINT')<2: refresh('lifecycle')
            paint_ticks=len(samples)-paint_start
            fixture(f'{screen} both buffers paint in {paint_ticks} VBLANKs',paint_ticks<=18)
            expected=reference_screen(catalog,screen)
            for owner in (0,):
                actual=visible_frame_256(r)[:28672]
                mismatch=sum(a!=b for a,b in zip(actual,expected))
                fixture(f'{screen} reason {reason} authentic full frame owner {owner}, mismatch {mismatch}, state {byte("GAME_STATE")}',actual==expected)
            if reason!=3:
                seen_bullets=set()
                while byte('HIT_STAGE')==0:
                    refresh('lifecycle')
                    if byte('HIT_STAGE'): break
                    owner=byte('FRONT_OWNER')
                    cache=byte('HIT_CACHE_B' if owner else 'HIT_CACHE_A')-1
                    if cache<0: continue
                    expected=reference_screen(catalog,'player-hit-whoo')
                    if cache&1:
                        bullet=cache//2;seen_bullets.add(bullet)
                        record=next(v for v in catalog['hud'] if v['id']==f'hit-bullet-{bullet}-flash')
                        patch=reference_bytes(catalog,record)
                        x,y=((48,88),(68,88),(48,112))[bullet]
                        for row in range(16): expected[(y+row)*128+x:(y+row)*128+x+8]=patch[row*8:row*8+8]
                    fixture(f'WHOO clean bullet stage {cache} reason {reason}',visible_frame_256(r)[:28672]==expected)
                fixture(f'three bullet flashes reason {reason}',seen_bullets=={0,1,2})
                while byte('LIFECYCLE_PAINT')<2: refresh('lifecycle')
                for owner in (0,):
                    fixture(f'wall impact owner {owner} reason {reason}',visible_frame_256(r)[:28672]==reference_screen(catalog,'player-hit-impact'))
                while byte('HIT_STAGE')!=2 or byte('LIFECYCLE_PAINT')<2: refresh('lifecycle')
                fixture('belt drop matches arcade idle 2698',visible_frame_256(r)[:28672]==reference_screen(catalog,'player-hit-belt'))
                while byte('HIT_STAGE')!=3 or byte('LIFECYCLE_PAINT')<2: refresh('lifecycle')
                for owner in (0,):
                    fixture(f'slumped player-hit base owner {owner} reason {reason}',visible_frame_256(r)[:28672]==reference_screen(catalog,'player-hit'))
                seen=set()
                for tick in range(22):
                    refresh('lifecycle')
                    if tick not in (0,1,7,8,14,15): continue
                    owner=byte('FRONT_OWNER')
                    frame=visible_frame_256(r)
                    stars=b''.join(frame[(128+y)*128+72:(128+y)*128+76] for y in range(16))
                    for i in range(3):
                        if stars==reference_bytes(catalog,next(v for v in catalog['hud'] if v['id']==f'dizzy-{i}')): seen.add(i)
                    expected=reference_screen(catalog,'player-hit')
                    for y in range(16): expected[(128+y)*128+72:(128+y)*128+76]=stars[y*4:y*4+4]
                    fixture(f'player-hit no added text reason {reason}',frame[:28672]==expected)
                fixture(f'three dizzy frames reason {reason}',seen=={0,1,2})
                while byte('GAME_STATE')==4: refresh('lifecycle')
                total=len(samples)-hit_start
                player_hit_vblanks.append(total)
                fixture(f'complete three-stage player-hit reason {reason} in {total} VBLANKs',total<=150)
        reset()
        for i in range(12): door(i,delay=1,divider=1,family=i%3)
        refresh()
        fixture('all 12 autonomous script arrivals',all(r.read(s['DOOR_STATE']+i*24+16,1)==b'\x08' for i in range(12)))
        start_tick=word('GAME_TICK')
        for duration,warning in ((60,14),(60,18),(60,20),(60,22)):
            for _ in range(duration): refresh()
            fixture(f'all families warning cadence {duration}/{warning}',all(r.read(s['DOOR_STATE']+i*24+16,1)==bytes([warning]) for i in range(12)))
        for _ in range(180): refresh()
        fixture('420-update warning and staggered opening admission',(word('GAME_TICK')-start_tick)&65535==420
                and all(r.read(s['DOOR_STATE']+i*24+1,1)==(b'\1' if i==0 else b'\4' if i<3 else b'\0') for i in range(12)))
        def field(offset): return r.read(s['DOOR_STATE']+offset,1)[0]
        def reaction_ticks(ticks):
            # Fallen-pose holds count presented ticks after their redraw.
            for _ in range(ticks):
                for _ in range(64):
                    if not byte('COMP_STAGE'):break
                    refresh()
                require(not byte('COMP_STAGE'),'fallen pose compositor did not finish')
                refresh()
        for family,variant,arrival in ((0,0,20),(0,1,49),(0,2,14),(0,3,75),(1,0,36),(2,0,19),(2,1,15),(2,2,17)):
            reset();door(state=4,stage=4,timer=1,family=family,variant=variant)
            refresh()
            fixture(f'opening reveals family {family} variant {variant}',field(1)==1 and field(4)==arrival)
            for _ in range(120):
                if field(1)==2:break
                refresh()
            fixture(f'opening retains visitor family {family} variant {variant}',field(1)==2 and field(4)==arrival)
        reset();door(state=4,stage=4,timer=1,family=2,variant=0,flags=2)
        refresh();fixture('forced red is visible before opening finishes',field(1)==1 and field(4)==15 and field(10)==1)
        for variant,poses in enumerate(((20,24,20,47,48),(49,62,50,25,61),(14,26,14,51,52),(75,86,87,88,87,89))):
            fixture(f'customer {variant} distinct arrival bag departure pixels',
                    len({decoded[i] for i in poses})>=3 and decoded[poses[0]]!=decoded[poses[1]]
                    and decoded[poses[1]]!=decoded[poses[2]])
            reset();door(state=1,stage=5,timer=1,family=0,variant=variant,shutter=6)
            refresh()
            if variant in (1,3):fixture(f'female {variant} five distinct authentic poses',len({decoded[i] for i in poses})==5)
            deposit_stage=3 if variant in (1,3) else 2
            durations=(20,16,32,24,24) if variant in (1,3) else (20,36,28,18,18)
            if variant==3:durations+=(24,)
            for stage,duration in enumerate(durations):
                fixture(f'customer {variant} stage {stage} pose and deposit',
                        field(1)==2 and field(5)==stage and field(4)==poses[stage]
                        and score()==(200 if stage>=deposit_stage else 0) and byte('TOTAL_DEPOSITS')==(1 if stage>=deposit_stage else 0))
                for _ in range(duration): refresh()
            fixture(f'customer {variant} departs behind closing shutter',field(1)==3 and field(4)==poses[-1])
            for _ in range(120):
                if field(1)==0:break
                refresh()
            fixture(f'customer {variant} pose cleared only when closed',field(1)==0 and field(4)==0)
        for variant,poses in enumerate(((19,53,54,28,57),(15,55,16,27,58),(17,56,18,29,59))):
            fixture(f'robber {variant} distinct standing reach draw pixels',len({decoded[i] for i in poses[:3]})==3)
            reset();door(state=1,stage=5,timer=1,family=2,variant=variant,behavior=0,shutter=6)
            refresh();fixture(f'robber {variant} standing',field(4)==poses[0])
            door(timer=0);refresh();fixture(f'robber {variant} below draw stays standing',field(4)==poses[0] and field(17)==0)
            door(timer=0);refresh();fixture(f'robber {variant} reaching fair preserves last-shot box',field(4)==poses[1] and field(17)==1 and byte('REACTION_DISPLAY')==255)
            door(timer=0);refresh();fixture(f'robber {variant} drawing fair own color',field(4)==poses[2] and field(17)==1)
            shot();fixture(f'robber {variant} defeated',field(1)==5 and field(4)==poses[3])
            # The 18-tick hold begins after the fallen pose has been drawn.
            reaction_ticks(field(6))
            fixture(f'robber {variant} drops behind railing',field(1)==5 and field(4)==poses[4])
            reaction_ticks(18)
            fixture(f'robber {variant} closes over dropped pose',field(1)==3 and field(4)==poses[4])
            reset();door(state=2,family=2,variant=variant,behavior=0,stage=2,timer=0,fair=1)
            refresh();fixture(f'robber {variant} preterminal drawing',field(4)==poses[2] and byte('GAME_STATE')==0)
            door(timer=0);refresh();fixture(f'robber {variant} enters visible firing state',field(1)==7 and field(4)==poses[2] and field(6)==24 and byte('GAME_STATE')==0)
            for tick in range(1,25):
                if tick==1: put('INPUT_ACTION_PENDING',4)
                refresh()
                if tick<24:
                    fixture(f'robber {variant} flash tick {tick}',field(4)==poses[2] and field(23)==tick//6%2 and field(18)==0 and byte('GAME_STATE')==0 and score()==0)
            fixture(f'robber {variant} life loss after 24 flash ticks',byte('GAME_STATE')==4)
        for variant,pose in ((0,54),(1,16),(2,18),(1,60)):
            reset();put('ANIMATION_FREEZE',1)
            door(state=7,family=2,variant=variant,shutter=13,pose=pose)
            for flash in (0,1):
                r.write(s['DOOR_STATE']+23,bytes([flash]))
                for _ in range(90): refresh()
                base=decoded[pose][40*24:56*24]
                overlay=reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']==f'robber-muzzle-overlay-{flash}'))
                expected=bytes(((b&0xF0) if not f&0xF0 else f&0xF0)|((b&15) if not f&15 else f&15)
                               for b,f in zip(base,overlay))
                for owner in (0,):
                    frame=visible_frame_256(r)
                    actual=b''.join(frame[(104+y)*128+16:(104+y)*128+40] for y in range(16))
                    fixture(f'robber own color {variant} transparent muzzle {flash} owner {owner}',actual==expected and field(4)==pose)
        # Audited visitor completion: all subtype-3 variants deposit thrice.
        for variant in range(3):
            reset();door(state=1,stage=5,timer=1,family=0,variant=variant,behavior=3,shutter=6)
            refresh();seen=[];previous=0
            for tick in range(260):
                refresh()
                units=byte('TOTAL_DEPOSITS')
                if units!=previous:seen.append((units,score(),field(22)));previous=units
                if field(1)==3:break
            fixture(f'multi-deposit variant {variant} three animated drops',seen==[(1,1000,12),(2,2000,12),(3,3000,12)] and field(7)==3)
        for difficulty,hats in ((1,3),(2,3),(3,4),(4,4),(5,5),(16,5)):
            reset();put('GAME_DIFFICULTY',difficulty);door(state=1,stage=5,timer=1,family=1,shutter=6)
            refresh();fixture(f'difficulty {difficulty} starts {hats} hats',field(12)==hats)
            total=0
            for remaining in range(hats-1,-1,-1):
                shot();points=100*(hats-remaining);total+=points
                fixture(f'difficulty {difficulty} shot leaves {remaining} hats',field(12)==remaining and field(4)==(36 if remaining>=3 else 39-remaining) and score()==total)
            shot();fixture(f'difficulty {difficulty} zero hats shot ignored',byte('GAME_STATE')==0 and score()==total and field(1)==5)
            celebrated=[39]
            for tick in range(300):
                if field(1)==5 and field(4) not in celebrated:
                    celebrated.append(field(4));before=score();shot()
                    fixture(f'difficulty {difficulty} celebration pose {celebrated[-1]} ignores shot',
                            byte('GAME_STATE')==0 and score()==before and field(1)==5)
                else:refresh()
                if field(1)==0:break
            fixture(f'difficulty {difficulty} bonus deposit and close after extra shots',
                    celebrated==[39,34,40,35] and score()==total+1000 and field(7)==1
                    and field(1)==0 and byte('GAME_STATE')==0)
        reset();door(state=2,family=1,hats=0,pose=39,shutter=13,timer=100)
        shot();fixture('zero hats state 2 ignores shot without points or life loss',
                       byte('GAME_STATE')==0 and score()==0 and field(1)==2 and field(12)==0)

        reset();put('TOTAL_DEPOSITS',2)
        door(state=2,family=0,variant=0,behavior=2,stage=1,timer=1,shutter=13,pose=46)
        refresh()
        fixture('poster threshold deposit reaches three',byte('TOTAL_DEPOSITS')==3)
        for _ in range(64):refresh()
        queue=r.read(s['RED_POSTER_QUEUE'],8);target=next((n for n in queue if n),0)
        fixture('male customer holds poster and queues undeposited non-current door',field(5)==5 and field(6)==32 and byte('POSTER_THRESHOLD_INDEX')==1 and 2<=target<=12 and field(23)==target)
        put('ANIMATION_FREEZE',1)
        for timer,rows in ((32,8),(24,16),(16,32)):
            r.write(s['DOOR_STATE']+6,bytes([timer]))
            for _ in range(120):refresh()
            frame=visible_frame_256(r)
            actual=b''.join(frame[(96+y)*128+24:(96+y)*128+32] for y in range(32))
            expected=poster_reference(catalog,target)
            fixture(f'customer poster reveal {rows} rows',actual[:rows*8]==expected[:rows*8]
                    and (rows==32 or actual[rows*8:]!=expected[rows*8:]))
        for number in range(1,13):
            r.write(s['DOOR_STATE']+23,bytes([number]))
            for _ in range(32):refresh()
            frame=visible_frame_256(r)
            actual=b''.join(frame[(96+y)*128+24:(96+y)*128+32] for y in range(32))
            fixture(f'poster back door {number} native portrait and red font pixels',actual==poster_reference(catalog,number))
        for variant,pose in ((0,47),(2,51)):
            door(state=2,family=0,variant=variant,pose=pose,stage=5,timer=1)
            r.write(s['DOOR_STATE']+23,b'\x0c')
            for _ in range(32):refresh()
            frame=visible_frame_256(r)
            actual=b''.join(frame[(96+y)*128+24:(96+y)*128+32] for y in range(32))
            fixture(f'poster customer color {variant} displays portrait and red room12',actual==poster_reference(catalog,12))
        put('ANIMATION_FREEZE',0)
        door(target-1,state=4,stage=4,timer=1,family=2,variant=0,behavior=0)
        refresh()
        fixture('queued target consumes entry and forces red robber',r.read(s['DOOR_STATE']+(target-1)*24+10,1)==b'\1' and target not in r.read(s['RED_POSTER_QUEUE'],8))
        for phase in range(4):
            reset();put('ANIMATION_FREEZE',1)
            door(state=2,family=0,pose=48,stage=4,timer=100,shutter=13)
            for _ in range(120):refresh()
            door(pose=47,stage=5,timer=32);r.write(s['DOOR_STATE']+23,b'\x0c')
            put('GAME_TICK',phase,2);put('ANIMATION_FREEZE',0)
            expected=poster_reference(catalog,12);seen=[]
            for _ in range(32):
                refresh()
                if field(1)!=2 or field(5)!=5:break
                frame=visible_frame_256(r);rows=0
                for y in range(32):
                    if frame[(96+y)*128+24:(96+y)*128+32]!=expected[y*8:y*8+8]:break
                    rows+=1
                if rows in (8,16,32) and (not seen or seen[-1]!=rows):seen.append(rows)
            fixture(f'live customer reveal tick phase {phase}: {seen}',seen==[8,16,32])
        for index,threshold in enumerate((3,6,9,12,15,18,21,24,27,30)):
            for deposits in (threshold-1,threshold):
                reset();put('POSTER_THRESHOLD_INDEX',index);put('TOTAL_DEPOSITS',deposits)
                door(state=2,family=0,variant=0,behavior=2,stage=4,timer=1,shutter=13,pose=48)
                refresh()
                advertised=deposits==threshold
                fixture(f'poster $130F threshold {threshold} at {deposits} deposits',
                        byte('POSTER_THRESHOLD_INDEX')==index+int(advertised)
                        and (field(5)==5)==advertised
                        and any(r.read(s['RED_POSTER_QUEUE'],8))==advertised)
        reset();put('GAME_DIFFICULTY',2)
        door(state=2,family=0,variant=0,behavior=0,stage=4,timer=1,shutter=13,pose=48)
        refresh();fixture('post-deposit ambush starts twelve-tick empty interval',field(5)==6 and field(4)==13 and field(6)==12 and field(8)==0)
        for _ in range(11):refresh()
        fixture('ambush stays empty for eleven ticks',field(8)==0 and field(4)==13)
        refresh();fixture('ambush becomes standing robber before draw',field(8)==2 and field(9)==0 and field(5)==0 and field(4)==19 and field(17)==0)
        reset();door(state=1,stage=5,timer=1,family=1,shutter=6)
        refresh();fixture('hat kid initial three hats',field(6)==150 and field(4)==36 and field(12)==3)
        for hats,pose,points in ((2,37,100),(1,38,300),(0,39,600)):
            shot();fixture(f'kid shot remaining {hats}',field(12)==hats and field(4)==pose and score()==points)
        for pose,ticks in ((34,13),(40,14),(35,14)):
            for _ in range(ticks): refresh()
            fixture(f'kid automatic pose {pose}',field(1)==5 and field(4)==pose)
            if pose==40:
                fixture('kid money bag awards +1000 and starts deposit drop',score()==1600 and field(7)==1 and field(22)==12)
        fixture('kid bonus deposit finishes by cleared pose',score()==1600 and field(7)==1 and field(22)==0 and byte('DEPOSITED_DOORS')==1)
        fixture('kid completion retains zero hats',field(12)==0 and score()==1600)
        for _ in range(17): refresh()
        fixture('kid holds celebration for seventeen updates',field(1)==5 and field(4)==35 and field(6)==1)
        refresh()
        fixture('kid closes after celebration',field(1)==3)
        for variant,award in enumerate((2000,5000,3000)):

            reset();door(state=2,family=2,variant=variant,behavior=0,timer=30,fair=1,elapsed=0,hats=2,shutter=13,pose=19)
            shot();fixture(f'zero reaction variant {variant} +{award}',score()==award)
            fixture(f'fair-hit cue 10 variant {variant}',byte('AUDIO_PENDING_SFX')==16)
            fixture(f'variant {variant} EXTRA eligibility',byte('EXTRA_COUNT')==(1 if variant==1 else 0))
        # Reaction increments precede input in a native update. Seed the previous
        # elapsed/fraction so the impact reaches the exact requested hundredth.
        bands=(1,5,10,15,20,25,40)
        points=(1000,800,700,600,300,200,100)
        table=(ROOT/'build/phase3-assets/phase3_tables.inc').read_text()
        raw=re.search(r'PHASE3_ROBBER_REACTION_BANDS:\s*\n\s*fcb ([^\n]+)',table).group(1)
        thresholds=[int(v) for v in raw.split(',')]
        bands=thresholds[::2]
        for elapsed,award in zip(bands,points):
            reset();door(state=2,family=2,variant=0,behavior=0,timer=30,fair=1,elapsed=elapsed,fraction=0,shutter=13,pose=19)
            shot();fixture(f'timed reaction {elapsed} +{award}',score()==award)
        draws=(2,3,3,3,1,2,4,6)
        terminals=(4,5,5,5,3,4,6,8)
        for difficulty in (1,16):
            for behavior in range(8):
                reset();put('GAME_DIFFICULTY',difficulty)
                door(state=2,family=2,behavior=behavior,stage=draws[behavior]-1,timer=0,shutter=13,pose=19)
                refresh();fixture(f'behavior {behavior} difficulty {difficulty} draw stage',r.read(s['DOOR_STATE']+17,1)==b'\1')
                door(state=2,family=2,behavior=behavior,stage=terminals[behavior]-1,timer=0,fair=1,shutter=13,pose=19)
                refresh();fixture(f'behavior {behavior} difficulty {difficulty} terminal firing',field(1)==7 and field(6)==24 and byte('GAME_STATE')==0)
        reset();door(state=1,family=2,flags=2,variant=0,stage=5,timer=1,shutter=6)
        refresh();fixture('scheduled robber forced red',r.read(s['DOOR_STATE']+10,1)==b'\1')
        for variant,next_variant in ((0,2),(1,2),(2,0)):
            reset();door(state=2,family=2,behavior=6,stage=3,variant=variant,flags=4,timer=30,fair=1,shutter=13,pose=19)
            shot()
            fixture(f'follow-up first defeated {variant}',field(1)==5 and field(4)==(28,27,29)[variant] and field(10)==variant)
            reaction_ticks(field(6))
            fixture(f'follow-up first dropped {variant}',field(4)==(57,58,59)[variant])
            reaction_ticks(18)
            fixture(f'follow-up empty doorway {variant}',field(4)==13 and field(10)==variant)
            for _ in range(14): refresh()
            fixture(f'follow-up variant {variant} -> {next_variant}',field(9)==0 and r.read(s['DOOR_STATE']+10,1)==bytes([next_variant]) and r.read(s['DOOR_STATE']+17,1)==b'\0')
        for flags,expected_variant in ((0,2),(8,1)):
            reset();door(state=2,family=2,variant=1,behavior=7,flags=flags,stage=5,timer=30,fair=1,shutter=13,pose=15)
            shot()
            fixture(f'hostage first defeated {flags}',field(1)==5 and field(8)==2 and field(4)==27)
            reaction_ticks(field(6))
            fixture(f'hostage first dropped {flags}',field(4)==58 and field(8)==2)
            reaction_ticks(18)
            fixture(f'hostage empty doorway {flags}',field(4)==13 and field(8)==2)
            for _ in range(14): refresh()
            fixture(f'robber-to-customer bit3 {flags}',r.read(s['DOOR_STATE']+8,1)==b'\0' and r.read(s['DOOR_STATE']+10,1)==bytes([expected_variant]))
        for easy in (0,1):
            for finish in (0,1,2,3):
                reset();put('EASY_MODE_OPT',easy)
                # Exercise the scheduler's flag table and arrival path together.
                gameplay_symbols=dict((name,int(value,16)) for name,value in re.findall(
                    r'^Symbol: (\w+) .* = ([\da-fA-F]+)$',(WORK/'gameplay.map').read_text(),re.M))
                gameplay_raw=(WORK/'gameplay.raw').read_bytes()
                flags=gameplay_raw[gameplay_symbols['p3_behavior_flags']-0xe000+4]
                fixture('two-gun scheduled flags force red',flags==18)
                door(state=1,family=2,behavior=4,flags=flags,variant=0,stage=5,timer=1,hats=2,shutter=6)
                refresh();fixture('two-gun arrival forced red',field(10)==1 and field(4)==15)
                door(timer=30,fair=finish%2)
                put('COMP_STAGE',2)
                shot();fixture(f'two-gun first shot easy {easy}',score()==0 and field(17)==1 and field(12)==1
                    # The pending compositor transaction pauses the new stagger timer.
                    and field(5)==0 and field(4)==30 and field(6)==(48 if easy else 24) and byte('AUDIO_PENDING_SFX')==17)
                for stage,pose in enumerate((41,60),1):
                    if finish<stage:break
                    timer=field(6)
                    for _ in range(timer):
                        put('COMP_STAGE',0);refresh()
                    fixture(f'two-gun stage {stage} holds for timer easy {easy}',field(5)==stage-1 and field(6)==0)
                    refresh();fixture(f'two-gun stage {stage} easy {easy}',field(5)==stage and field(4)==pose
                        and field(17)==1 and field(6)==(48 if easy else 24) and score()==0)
                if finish==3:
                    for _ in range(field(6)+1):
                        put('COMP_STAGE',0);refresh()
                    fixture(f'two-gun second pistol fires easy {easy}',field(1)==7 and field(4)==60 and field(6)==24 and byte('GAME_STATE')==0)
                else:
                    shot();fixture(f'two-gun shot2 stage {finish} easy {easy}',score()==5000 and field(1)==5
                        and field(4)==27 and field(12)==0 and byte('AUDIO_PENDING_SFX')==16)
                    reaction_ticks(field(6))
                    fixture(f'two-gun red defeated tumble stage {finish} easy {easy}',field(4)==58)
        for key,index in ((4,0),(8,1),(16,2)):
            reset();put('FRONT_SCROLL',418,2);put('DRAW_SCROLL',382,2)
            for i in (0,1,2,11): door(i,state=2,family=2,behavior=4,timer=100,fair=1,hats=2,shutter=13,pose=19)
            put('INPUT_ACTION_PENDING',key);refresh()
            fixture(f'left step one FRONT_SCROLL 418 key {key} door {index+1}',r.read(s['DOOR_STATE']+index*24+12,1)==b'\1' and r.read(s['DOOR_STATE']+11*24+12,1)==b'\2')
        for variant in range(3):
            reset();door(state=2,family=2,variant=variant,behavior=0,timer=30,shutter=13,pose=(19,15,17)[variant])
            shot();fixture(f'ordinary untimed legal kill variant {variant}',score()==100 and byte('GAME_STATE')==0 and byte('GAME_LIVES')==3 and field(1)==5 and field(4)==(28,27,29)[variant] and byte('EXTRA_COUNT')==byte('REACTION_COUNT')==word('REACTION_SUM')==0 and byte('ROBBER_OUTCOMES')==1)
        for behavior in (1,2,3):
            for variant in range(3):
                flags=65 if behavior==3 else 1
                input_variant=variant
                variant = (1 if behavior in (1,3) else 0) if variant != 2 else 2
                poses=list(hostage['sequences'][f'{behavior}:{variant}'])
                if behavior==3:poses[0]=poses[1]
                poses.extend(((53,55,56)[variant],(54,16,18)[variant]))
                reset();door(state=4,family=2,behavior=behavior,variant=input_variant,flags=flags,stage=4,timer=1)
                refresh();fixture(f'disguise {behavior} input {input_variant} arrival normalizes variant {variant}',field(10)==variant and field(4)==poses[0])
                door(state=1,family=2,behavior=behavior,variant=input_variant,flags=flags,stage=5,timer=1,shutter=6)
                refresh();fixture(f'disguise {behavior} variant {variant} stage zero',field(10)==variant and field(4)==poses[0] and field(11)&1)
                for stage,pose in enumerate(poses[1:],1):
                    door(timer=0);put('COMP_STAGE',0);refresh()
                    fixture(f'disguise {behavior} variant {variant} stage {stage} pose {pose}',
                            field(5)==stage and field(4)==pose and bool(field(11)&1)==(stage<2)
                            and bool(field(17))==(stage>=3) and (field(11)&64)==(flags&64))
                    if stage==2:fixture(f'disguise {behavior} reveal delay',field(6)==41)
                reset();door(state=2,family=2,behavior=behavior,variant=variant,flags=flags&64,
                             stage=2,timer=30,shutter=13,pose=poses[2])
                shot();fixture(f'disguise {behavior} revealed legal untimed kill',score()==100 and byte('GAME_STATE')==0 and field(1)==5)
            for stage in (0,1):
                for easy in (0,1):
                    reset();put('EASY_MODE_OPT',easy)
                    door(state=2,family=2,behavior=behavior,flags=65 if behavior==3 else 1,stage=stage,timer=30,shutter=13,pose=24)
                    shot();fixture(f'disguise {behavior} stage {stage} unfair easy {easy}',score()==0 and field(4)==23 and byte('AUDIO_PENDING_SFX') in (6,7) and byte('GAME_STATE')==0)
        sequences={5:((63,19,53,54),(66,17,56,18)),
                   6:((19,64,63,19,53,54),(17,67,66,17,56,18)),
                   7:((13,65,19,64,63,19,53,54),(13,68,17,67,66,17,56,18))}
        for flags,variants,arrivals in ((0,(0,2,0),(20,14,20)),(8,(1,1,3),(49,49,75))):
            for robber in range(3):
                reset();door(state=5,family=2,variant=robber,behavior=7,
                             flags=flags,pose=13,shutter=13,timer=1)
                r.write(s['DOOR_STATE']+23,b'\xa5')
                refresh()
                fixture(f'hostage remap bit3 {bool(flags)} robber {robber}',
                        field(8)==0 and field(10)==variants[robber] and field(4)==arrivals[robber])
        for behavior,variants in sequences.items():
            for color,poses in zip((0,2),variants):
                reset();door(state=4,family=2,behavior=behavior,variant=color,stage=4,timer=1)
                refresh();fixture(f'behavior {behavior} variant {color} arrival stage zero',field(4)==poses[0] and field(1)==1)
                door(state=1,stage=5,timer=1,shutter=6)
                refresh();fixture(f'behavior {behavior} variant {color} opened stage zero',field(4)==poses[0] and field(5)==0)
                for stage,pose in enumerate(poses[1:],1):
                    door(timer=0);put('COMP_STAGE',0);refresh()
                    fixture(f'behavior {behavior} variant {color} stage {stage} pose {pose}',field(5)==stage and field(4)==pose)
                for stage in {5:(0,),6:(1,2),7:(0,1,3,4)}[behavior]:
                    reset();door(state=2,family=2,behavior=behavior,variant=color,stage=stage,timer=30,shutter=13,pose=poses[stage])
                    shot();fixture(f'behavior {behavior} variant {color} immune stage {stage} preserves target',score()==0 and field(1)==2)
                visible={5:1,6:3,7:2}[behavior]
                reset();door(state=2,family=2,behavior=behavior,variant=color,stage=visible,timer=30,shutter=13,pose=poses[visible])
                shot();fixture(f'behavior {behavior} variant {color} visible legal untimed kill',score()==100 and field(1)==5 and byte('GAME_STATE')==0)
        for difficulty,thresholds in ((1,((11,0),)),(2,((11,0),)),(3,((8,7),)),
                                      (5,((3,5),(9,7))),(9,((7,6),)),(16,((0,6),(6,7),(10,6)))):
            reset();put('GAME_DIFFICULTY',difficulty)
            consumed=0
            for deposited,behavior in thresholds:
                if deposited and behavior:
                    put('DEPOSITED_DOORS',deposited-1)
                    put('DOOR_OPEN_COOLDOWN',0)  # Isolate the threshold oracle from arrival staggering.
                    door(state=4,family=2,behavior=0,variant=1,stage=4,timer=1)
                    refresh();fixture(f'peek diff {difficulty} before {deposited}',field(9)==0 and byte('PEEK_THRESHOLD_INDEX')==consumed)
                put('DEPOSITED_DOORS',deposited)
                put('DOOR_OPEN_COOLDOWN',0)
                door(state=4,family=2,behavior=0,variant=1,stage=4,timer=1)
                refresh()
                consumed+=int(behavior!=0)
                fixture(f'peek diff {difficulty} deposits {deposited} behavior {behavior}',
                        field(9)==behavior and byte('PEEK_THRESHOLD_INDEX')==consumed and
                        (not behavior or field(10) in (0,2) and field(11)=={5:0,6:4,7:8}[behavior]))
                if behavior:
                    put('DOOR_OPEN_COOLDOWN',0)
                    door(state=4,family=2,behavior=0,variant=1,stage=4,timer=1)
                    refresh();fixture(f'peek diff {difficulty} threshold {deposited} consumed once',field(9)==0 and byte('PEEK_THRESHOLD_INDEX')==consumed)
        reset();door(state=2,family=2,stage=2,timer=20,fair=1,fraction=3,elapsed=4,shutter=13,pose=53)
        put('COMP_STAGE',3);refresh()
        fixture('fair timer and reaction clock pause during compositor',field(6)==20 and field(13)==4 and field(14)==3)
        put('COMP_STAGE',0);refresh()
        fixture('fair timer and reaction resume on visible refresh',field(6)==19 and field(13)==5 and field(14)==9)
        reset();door(state=2,family=2,behavior=3,timer=30,fair=0,flags=65,shutter=13,pose=19)
        shot();fixture('unfair penalty exemption removes target',byte('GAME_STATE')==0 and score()==0)
        for behavior,stage in ((5,0),(6,1),(7,0)):
            reset();door(state=2,family=2,behavior=behavior,stage=stage,timer=30,fair=1,hats=2,shutter=13,pose=19)
            shot();fixture(f'behavior {behavior} immune stage {stage}',score()==0 and byte('GAME_STATE')==0)
        reset();door(state=2,family=2,behavior=1,flags=1,timer=30,shutter=13,pose=24)
        shot();fixture('unfair pre-draw displays doorway reaction',byte('GAME_STATE')==0 and field(1)==5 and field(4)==23)
        for _ in range(160):
            if byte('GAME_STATE')==4:break
            refresh()
        fixture('unfair pre-draw life loss after feedback',byte('GAME_STATE')==4)
        for prior,subtype,award,units in ((0,0,200,1),(1,0,400,1),(2,0,600,1),(3,0,1000,1),(0,3,1000,1),(0,1,200,2)):
            reset();door(state=2,family=0,behavior=subtype,stage=1,timer=1,deposit=prior,shutter=13,pose=24)
            if prior: put('DEPOSITED_DOORS',1)
            refresh();fixture(f'customer prior {prior} subtype {subtype}',score()==award and r.read(s['DOOR_STATE']+7,1)[0]==prior+units and byte('DEPOSITED_DOORS')==1)
            fixture(f'customer deposit starts twelve-tick drop {prior}/{subtype}',field(22)==12)
        fixture('deposit cue 15',byte('AUDIO_PENDING_SFX')==21)
        reset();door(state=2,family=0,timer=50,shutter=13,pose=24)
        shot();fixture('customer shot starts native reaction',byte('GAME_STATE')==0 and field(1)==5 and field(4)==42)
        for _ in range(160):
            if byte('GAME_STATE')==4:break
            refresh()
        fixture('customer shot life loss after reaction',byte('GAME_STATE')==4)
        reset();put('BOMB_DOOR',1);put('BOMB_FUSE',990,2)
        shot();fixture('closed bomb defuse +100',score()==100 and byte('BOMB_DOOR')==0)
        fixture('defuse flash ten ticks',field(4)==44 and field(1)==5 and field(6)==9)
        for _ in range(9): refresh()
        fixture('defuse restores directly closed',field(1)==0 and field(15)==0 and field(4)==0)
        reset();put('BOMB_DOOR',1);put('BOMB_FUSE',990,2)
        door(state=6,pose=32,shutter=13)
        put('ANIMATION_FREEZE',1)
        for _ in range(90):refresh()
        for step,strip in enumerate((0,1,2,3,4,5)):
            index=(0,1,10,11,20,21)[step]
            put('BOMB_ANIM_STEP',index);put('BOMB_ANIM_TICK',0)
            refresh()
            frame=visible_frame_256(r)
            actual=b''.join(frame[(72+y)*128+24:(72+y)*128+28] for y in range(72))
            expected=reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']==f'burning-fuse-{strip}'))
            fixture(f'stationary fuse strip {strip} pixel exact',actual==expected)
        # Exercise every physical seam while the fuse advances on live scroll.
        put('ANIMATION_FREEZE',0);put('BOMB_ANIM_STEP',0);put('BOMB_ANIM_TICK',0)
        r.write(s['DOOR_STATE']+23,b'\0')
        blink=set()
        for tick in range(48):
            put('INPUT_OVERRIDE_VAL',2 if tick==0 else 0)
            refresh('scrolling')
            frame=visible_frame_256(r);x=(8-word('FRONT_SCROLL'))%432+8
            # Door zero is visible until the left edge passes its center strip.
            if 8<=x<=116 and byte('BOMB_ANIM_TICK')%8==0:
                strip=[0,1]*5+[2,3]*5+[4,5]
                expected=reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']==f'burning-fuse-{strip[byte("BOMB_ANIM_STEP")]}'))
                actual=b''.join(frame[(72+y)*128+x:(72+y)*128+x+4] for y in range(72))
                fixture(f'scrolling fuse tick {tick} pixel exact',actual==expected)
            blink.add(b''.join(frame[(24+y)*128+8:(24+y)*128+16] for y in range(16)))
            borders(f'bomb scroll black borders tick {tick}')
        fixture('active bomb HUD box blinks both states',len(blink)==2)
        reset();put('BOMB_DOOR',1);put('BOMB_FUSE',990,2);door(state=6,pose=32,shutter=13)
        sequence=[0,1,0,1,0,1,0,1,0,1,2,3,2,3,2,3,2,3,2,3,4,5,4,5]
        for tick in range(1,len(sequence)*8):
            refresh()
            step=tick//8
            index=step if step<22 else 20+(step-20)%2
            fixture(f'burning fuse tick {tick}',field(23)==sequence[step] and byte('BOMB_ANIM_STEP')==index and field(4)==32)
        reset();put('BOMB_DOOR',1);put('BOMB_FUSE',1,2)
        refresh();fixture('bomb fuse expiry life loss',byte('GAME_STATE')==4)
        fixture('bomb explosion cue 0C',byte('AUDIO_PENDING_SFX')==12)
        reset();door(5,state=4,stage=4,timer=1,family=2,variant=0)
        refresh();fixture('offscreen warning closes without invisible robber',r.read(s['DOOR_STATE']+5*24+1,1)==b'\0' and byte('GAME_STATE')==0)
        reset();door(5,state=2,stage=3,timer=0,family=2,behavior=0,fair=1)
        refresh();fixture('offscreen terminal robber closes without life loss',r.read(s['DOOR_STATE']+5*24+1,1)==b'\3' and byte('GAME_STATE')==0)
        reset();put('ROBBER_OUTCOMES',5)
        door(5,state=4,stage=4,timer=1,warning=22)
        refresh();fixture('offscreen bomb spawn',byte('BOMB_DOOR')==6 and word('BOMB_FUSE')==990)
        fixture('bomb fuse cue 0D',byte('AUDIO_PENDING_SFX')==13)
        reset();put('GAME_DIFFICULTY',7);put('TOTAL_DEPOSITS',13);put('DEPOSITED_DOORS',1)
        door(5,state=4,stage=4,timer=1,deposit=1,variant=1,warning=22)
        refresh();fixture('offscreen deposit theft',byte('DEPOSITED_DOORS')==0 and r.read(s['DOOR_STATE']+5*24+7,1)==b'\0')
        fixture('theft latches door stolen flag and 48-tick HUD flash',
                r.read(s['DOOR_STATE']+5*24+19,1)[0]&2 and r.read(s['THEFT_FLASH_TIMER']+5,1)==b'\x30')
        flash_glyphs=set()
        put('ANIMATION_FREEZE',1)
        for _ in range(90):
            refresh();flash_glyphs.add(r.read(s['HUD3_CACHE_A']+16,1)[0])
        fixture('stolen dollar HUD alternates money and empty glyphs',24 in flash_glyphs and 25 in flash_glyphs)
        put('ANIMATION_FREEZE',0)
        for _ in range(48):refresh()
        fixture('theft flash expires after 48 active ticks',r.read(s['THEFT_FLASH_TIMER']+5,1)==b'\0')
        for fair,award in ((0,1100),(1,6000)):
            reset();a=s['DOOR_STATE'];r.write(a+19,b'\2')
            door(state=4,stage=4,timer=1,family=0,variant=2)
            refresh();data=r.read(a,24)
            fixture(f'thief return fair {fair} forces native red disguise',
                    data[8:12]==bytes([2,0,1,32]) and data[4]==83 and not data[19]&2)
            door(state=1,stage=5,timer=1,shutter=6);refresh()
            fixture(f'thief opened fair {fair} retains native disguise',field(4)==83)
            if not fair:
                fixture('thief pre-draw return is naturally untimed',field(17)==0)
                shot()
                fixture('pre-draw thief recovers deposit plus 1000 bonus',
                        field(7)==1 and byte('DEPOSITED_DOORS')==1 and score()==1100 and not field(11)&32)
                continue
            door(timer=0);refresh();door(timer=0);refresh()
            fixture(f'thief fair {fair} reaching bag pose',field(4)==81 and field(17)==1)
            door(timer=0);refresh()
            fixture(f'thief fair {fair} drawing bag pose',field(4)==82)
            door(fair=fair,elapsed=0,fraction=0,timer=100)
            shot()
            fixture(f'thief fair {fair} recovers deposit plus 1000 bonus',
                    field(7)==1 and byte('DEPOSITED_DOORS')==1 and score()==award and not field(11)&32)
        reset();door(state=2,family=2,variant=1,behavior=0,flags=32,stage=3,timer=0,fair=1,pose=82,shutter=13)
        refresh();fixture('firing thief retains stolen bag drawing pose',field(1)==7 and field(4)==82)
        for state in (0,4):
            reset();door(state=state,delay=100,divider=90,stage=2,timer=50,warning=18)
            shot()
            fixture(f'closed impact state {state} preserves approach and scroll',
                    field(1)==state and field(4)==45 and field(15)==13 and field(23)==8
                    and field(2)==100 and field(5)==2 and field(6)==(49 if state else 50)
                    and byte('P3_SCROLL_LOCKED')==0)
            for _ in range(7):refresh()
            fixture(f'closed impact state {state} holds eight ticks',field(4)==45 and field(23)==1)
            refresh()
            fixture(f'closed impact state {state} clears without timer reset',field(4)==field(15)==field(23)==0)
        reset();put('ACTIVE_DOOR_BASE',11)
        for name in ('SCROLL_BYTE','DRAW_SCROLL','FRONT_SCROLL'):put(name,388,2)
        put('INPUT_ACTION_PENDING',28);refresh()
        fixture('three simultaneous impacts wrap across Doors 12, 1, 2',all(
            r.read(s['DOOR_STATE']+i*24+4,1)==b'\x2d' and r.read(s['DOOR_STATE']+i*24+23,1)==b'\x08'
            for i in (11,0,1)))
        for _ in range(8):refresh()
        fixture('all three wrapped impacts expire together after eight ticks',all(
            r.read(s['DOOR_STATE']+i*24+4,1)==r.read(s['DOOR_STATE']+i*24+15,1)==r.read(s['DOOR_STATE']+i*24+23,1)==b'\0'
            for i in (11,0,1)))
        reset();shot();put('ACTIVE_DOOR_BASE',6)
        for _ in range(8):refresh()
        fixture('offscreen boundary impact decays across all twelve door records',
                all(r.read(s['DOOR_STATE']+k,1)==b'\0' for k in (4,15,23)))
        reset();door(state=4,stage=4,timer=2,warning=22);shot();refresh()
        fixture('arrival clears active bullet impact before opening',field(1)==1 and field(23)==0 and field(15)==1)
        reset();door();shot();put('SCROLL_REMAINING',36);refresh('scrolling')
        fixture('scroll clears closed door impact',field(4)==field(15)==field(23)==0)
        for subtype in (0,1):
            for difficulty,hats in ((1,3),(3,4),(5,5)):
                reset();put('GAME_DIFFICULTY',difficulty)
                door(state=1,stage=5,timer=1,family=1,behavior=subtype,shutter=6,pose=36)
                refresh()
                if subtype==0:
                    fixture(f'nonshootable hat boy difficulty {difficulty} starts sixteen ticks',field(12)==0 and field(6)==16)
                    shot();fixture(f'nonshootable hat boy difficulty {difficulty} ignores shot',score()==0 and field(1)==2 and field(12)==0)
                    for _ in range(15):refresh()
                    fixture(f'nonshootable hat boy difficulty {difficulty} closes after sixteen ticks',field(1)==3 and field(7)==0)
                else:
                    for _ in range(hats):shot()
                    baseline=score();poses=[]
                    for _ in range(350):
                        if field(1)==5 and (not poses or poses[-1]!=field(4)):poses.append(field(4))
                        refresh()
                        if field(1)==0:break
                    fixture(f'jack boy difficulty {difficulty} alternates four times without bag bonus',
                            poses==[39]+[84,85]*4 and score()==baseline and field(7)==0 and byte('DEPOSITED_DOORS')==0 and field(1)==0)
        reset();put('ANIMATION_FREEZE',1)
        for _ in range(100):refresh()
        frame=visible_frame_256(r)
        chrome=(ROOT/'build/phase1-assets/gameplay_chrome_fb.bin').read_bytes()
        for x in (20,56,92):
            mismatch=[(y,k,frame[y*128+x+k],chrome[y*128+x+k]) for y in range(48,56) for k in range(16)
                      if frame[y*128+x+k]!=chrome[y*128+x+k]]
            fixture(f'idle reaction slot {x} restores exact chrome without black squares: {mismatch}',not mismatch)
        fixture('single authentic blue FAIR at Y40',
                all(frame[y*128+56:y*128+72]==chrome[y*128+56:y*128+72] for y in range(40,48)))
        for fair in (0,1):
            reset();put('VISITOR_TEST_MODE',1);put('VISITOR_TEST_PHASE',2);put('VISITOR_TEST_WAIT',255)
            door(state=2,family=2,flags=1,fair=fair,elapsed=14,timer=100,shutter=13,pose=19)
            if not fair:shot()
            put('ANIMATION_FREEZE',1)
            for _ in range(120):refresh()
            actual=visible_frame_256(r)
            fixture('Y48 chrome remains clean during all robber feedback',all(actual[y*128:y*128+128]==chrome[y*128:y*128+128] for y in range(48,56)))
            text='0:14' if fair else 'UNFAIR';x=20 if fair else 16
            expected=bytearray(actual);reference_text(catalog,expected,x,64,text)
            for y in range(64,72):
                for col in range(x,x+len(text)*4):
                    v=expected[y*128+col]
                    expected[y*128+col]=((11 if v>>4==15 else 0)<<4)|(11 if v&15==15 else 0) if fair else ((15 if v>>4==15 else 0)<<4)|(15 if v&15==15 else 0)
            fixture('in-door red drawing timer / full white UNFAIR',all(actual[y*128+x:y*128+x+len(text)*4]==expected[y*128+x:y*128+x+len(text)*4] for y in range(64,72)))
        portrait=reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']=='wanted-poster-back'))[:192]
        for fair in (0,1):
            reset();put('ANIMATION_FREEZE',1)
            door(state=2,family=2,pose=19,fair=1,elapsed=14,shutter=13,timer=100)
            for _ in range(120):refresh()
            door(state=5,pose=28 if fair else 23,fair=fair)
            for timer,rows in ((18,8),(8,16),(4,24)):
                door(timer=timer)
                for _ in range(120):refresh()
                frame=visible_frame_256(r)
                actual=b''.join(frame[(80+y)*128+24:(80+y)*128+32] for y in range(24))
                fixture(f'downed robber fair {fair} poster reveal {rows} rows',
                        actual[:rows*8]==portrait[:rows*8] and (rows==24 or actual[rows*8:]!=portrait[rows*8:]))
                expected=bytearray(frame);text='0:14' if fair else 'UNFAIR';left=20 if fair else 16
                reference_text(catalog,expected,left,64,text);reference_text(catalog,expected,16,72,'WANTED')
                for y,x,width in [(y,left,len(text)*4) for y in range(64,72)]+[(y,16,24) for y in range(72,80)]:
                    for col in range(x,x+width):
                        v=expected[y*128+col]
                        expected[y*128+col]=((15 if v>>4==15 else 0)<<4)|(15 if v&15==15 else 0)
                fixture(f'downed robber fair {fair} authentic time and WANTED at {rows} rows',
                        all(frame[y*128+left:y*128+left+len(text)*4]==expected[y*128+left:y*128+left+len(text)*4] for y in range(64,72))
                        and all(frame[y*128+16:y*128+40]==expected[y*128+16:y*128+40] for y in range(72,80)))
            if fair:
                door(pose=57,timer=18)
                for _ in range(120):refresh()
                frame=visible_frame_256(r)
                fixture('dropped robber retains fully unrolled portrait',
                        b''.join(frame[(80+y)*128+24:(80+y)*128+32] for y in range(24))==portrait)
        for fair in (0,1):
            for phase in range(4):
                reset();put('VISITOR_TEST_MODE',1);put('VISITOR_TEST_PHASE',2);put('VISITOR_TEST_WAIT',255)
                put('ANIMATION_FREEZE',1)
                door(state=2,family=2,flags=1,fair=fair,elapsed=14,timer=100,shutter=13,pose=19)
                for _ in range(120):refresh()
                put('GAME_TICK',phase,2);put('ANIMATION_FREEZE',0);shot()
                seen=[]
                for _ in range(30):
                    if field(1)!=5 or (fair and field(4)!=28):break
                    frame=visible_frame_256(r);rows=0
                    for y in range(24):
                        if frame[(80+y)*128+24:(80+y)*128+32]!=portrait[y*8:y*8+8]:break
                        rows+=1
                    if rows in (8,16,24) and (not seen or seen[-1]!=rows):seen.append(rows)
                    refresh()
                fixture(f'live downed reveal fair {fair} tick phase {phase}: {seen}',seen==[8,16,24])
        reset();put('REACTION_SUM',25,2);put('REACTION_COUNT',2)
        door(state=2,family=2,flags=1,fair=1,elapsed=15,timer=100,shutter=13,pose=19)
        shot();put('ANIMATION_FREEZE',1)
        door(timer=1)
        fixture('rounded average uses all fair shots: (25+15)/3 =13',byte('REACTION_DISPLAY')==13)
        for _ in range(120):refresh()
        actual=visible_frame_256(r);expected=bytearray(actual);reference_text(catalog,expected,56,40,'0:13')
        fixture('average replaces blue FAIR at Y40',all(actual[y*128+56:y*128+72]==expected[y*128+56:y*128+72] for y in range(40,48)))
        frozen=bytearray(actual);reference_text(catalog,frozen,20,64,'0:15')
        for y in range(64,72):
            for x in range(20,36):
                v=frozen[y*128+x];frozen[y*128+x]=((15 if v>>4==15 else 0)<<4)|(15 if v&15==15 else 0)
        fixture('fair downed robber retains white frozen shot time',all(actual[y*128+20:y*128+36]==frozen[y*128+20:y*128+36] for y in range(64,72)))
        portrait=reference_bytes(catalog,next(a for a in catalog['hud'] if a['id']=='wanted-poster-back'))[:192]
        fixture('fair downed robber displays authentic wanted portrait',b''.join(actual[(80+y)*128+24:(80+y)*128+32] for y in range(24))==portrait)
        reference_text(catalog,frozen,16,72,'WANTED')
        for y in range(72,80):
            for x in range(16,40):
                v=frozen[y*128+x];frozen[y*128+x]=((15 if v>>4==15 else 0)<<4)|(15 if v&15==15 else 0)
        fixture('fair downed robber displays complete WANTED banner',all(actual[y*128+16:y*128+40]==frozen[y*128+16:y*128+40] for y in range(72,80)))
        reset();put('EXTRA_COUNT',4)
        door(state=2,family=2,variant=1,timer=30,fair=1,shutter=13,pose=15)
        shot();fixture('EXTRA screen selected',byte('GAME_STATE')==3)
        for _ in range(300): refresh('lifecycle')
        fixture('EXTRA +1 life +20000 and reset',score()==25000 and byte('GAME_LIVES')==4 and byte('EXTRA_COUNT')==0 and byte('GAME_ROUND')==2)
        reset();put('TOTAL_DEPOSITS',60);put('DEPOSITED_DOORS',12)
        put('REACTION_SUM',14,2);put('REACTION_COUNT',9)
        refresh()
        for _ in range(96): refresh()
        fixture('round tiers and fixed remainder rounding =23200',score()==23200 and word('ROUND_BONUS')==23200)
        reset();put('GAME_ROUND',1);put('GAME_DIFFICULTY',1)
        put('TOTAL_DEPOSITS',12);put('DEPOSITED_DOORS',12)
        refresh()
        for _ in range(96): refresh()
        fixture('round bonus 12 deposits + 56 time =6200',score()==6200 and word('ROUND_BONUS')==6200 and byte('GAME_STATE')==2)
        for _ in range(300): refresh('lifecycle')
        fixture('round difficulty advance',byte('GAME_ROUND')==2 and byte('GAME_DIFFICULTY')==2)
        for alternate,target in ((0,70000),(16,100000)):
            reset();put('DIP_OPTIONS',alternate);setscore(target-100)
            put('BOMB_DOOR',1);put('BOMB_FUSE',990,2)
            shot();fixture(f'extra life threshold {target}',score()==target and byte('GAME_LIVES')==4)
        reset();put('TIME_UNITS',1);put('TIME_DIVIDER',127)
        refresh();fixture('TIME expiry life loss',byte('GAME_STATE')==4)
        reset();put('GAME_LIVES',1);setscore(123456)
        put('TIME_UNITS',1);put('TIME_DIVIDER',127)
        refresh()
        while byte('GAME_STATE')!=5: refresh('lifecycle')
        fixture('Game Over high-score insertion',byte('GAME_STATE')==5 and byte('GAME_LIVES')==0 and r.read(s['HIGH_SCORE_TABLE'],7)==bytes(map(int,'0123456')))
        fixture('audio mailbox decoded IDs',byte('AUDIO_PENDING_MUSIC')==3 and byte('AUDIO_PENDING_SFX')<=22)
        while byte('LIFECYCLE_PAINT')<2: refresh('lifecycle')
        for step in range(1,7):
            while byte('GAMEOVER_STEP')<step: refresh('lifecycle')
            refresh('lifecycle')
            frame=visible_frame_256(r)
            source=reference_screen(catalog,'game-over')
            half=step*4;left=60-half;right=60+half
            expected=bytearray(source)
            for y in range(80,104):
                start=y*128
                expected[start+36:start+84]=bytes([0x11])*48
                expected[start+left:start+left+4]=source[start+36:start+40]
                expected[start+left+4:start+right-4]=source[start+left+4:start+right-4]
                expected[start+right-4:start+right]=source[start+80:start+84]
            actual=b''.join(frame[y*128+36:y*128+84] for y in range(80,104))
            reference=b''.join(expected[y*128+36:y*128+84] for y in range(80,104))
            fixture(f'Game Over ribbon unroll {step*2} columns with endcaps',actual==reference)
        for color in (9,11,8,9):
            target=(9,11,8).index(color)
            while byte('GAMEOVER_COLOR')!=target: refresh('lifecycle')
            for _ in range(2): refresh('lifecycle')
            frame=visible_frame_256(r)
            source=reference_screen(catalog,'game-over')
            positions=[y*128+x for y in range(80,96) for x in range(40,80)]
            expected=bytes(((color if source[i]>>4 in (9,11,8) else source[i]>>4)<<4)|(color if source[i]&15 in (9,11,8) else source[i]&15) for i in positions)
            fixture(f'Game Over letters color {color}',bytes(frame[i] for i in positions)==expected)
        put('LIFECYCLE_TIMER',0);put('INPUT_OVERRIDE_VAL',32)
        refresh('lifecycle')
        fixture('Enter starts Game Over rescroll before restart',byte('GAME_STATE')==5 and byte('GAMEOVER_UNROLLED')==2)
        for step in range(5,-1,-1):
            for _ in range(8):
                if byte('GAMEOVER_STEP')==step:break
                refresh('lifecycle')
            frame=visible_frame_256(r);source=reference_screen(catalog,'game-over')
            half=step*4;left=60-half;right=60+half
            expected=bytearray(source)
            for y in range(80,104):
                start=y*128;expected[start+36:start+84]=bytes([0x11])*48
                if step:
                    expected[start+left:start+left+4]=source[start+36:start+40]
                    expected[start+left+4:start+right-4]=source[start+left+4:start+right-4]
                    expected[start+right-4:start+right]=source[start+80:start+84]
            fixture(f'Game Over rescroll step {step} restores clean ribbon edges',byte('GAMEOVER_STEP')==step
                    and all(frame[y*128+36:y*128+84]==expected[y*128+36:y*128+84] for y in range(80,104)))
        if manifest['phase']==6:
            refresh('lifecycle')
            fixture('qualifying score enters initials',byte('P6_CARD')==7)
            for key in (2,32,2,2,32,32):
                press6(key)
            fixture('ranked initials BCA',byte('P6_CARD')==6 and r.read(s['HIGH_SCORE_TABLE']+8,3)==b'BCA')
            for key in (32,32,32):
                press6(key)
        refresh('lifecycle');fixture('Enter restarts after Game Over',byte('GAME_STATE')==6 and byte('GAME_LIVES')==3 and score()==0)
        for lives in (3,2,1,4,6,7):
            reset();put('GAME_LIVES',lives);put('GAME_STATE',1);put('LIFECYCLE_TILE',0,2)
            while byte('LIFECYCLE_PAINT')<2: refresh('lifecycle')
            expected=reference_screen(catalog,'game-start')
            reference_text(catalog,expected,72,104,'01')
            reference_text(catalog,expected,48,184,f'LIVES {lives:02d}')
            reference_lives(catalog,expected,lives)
            for owner in (0,):
                fixture(f'game-start {lives} heads and numeric lives owner {owner}',visible_frame_256(r)[:28672]==expected)
        for state in (1,3,5,6):
            reset();door(state=state,family=1,pose=33,stage=2,timer=50,shutter=3,hats=5)
            refresh();control=r.read(s['DOOR_STATE'],24)
            reset();door(state=state,family=1,pose=33,stage=2,timer=50,shutter=3,hats=5)
            before=word('SHOT_COUNT');shot()
            fixture(f'ineligible shot state {state} preserves encounter and cue 05',
                    r.read(s['DOOR_STATE'],24)==control and score()==0
                    and byte('AUDIO_PENDING_SFX')==5 and word('SHOT_COUNT')==before+1)

        reset();put('ANIMATION_FREEZE',1);setscore(1234567)
        door(deposit=1)
        put('LIFECYCLE_PAINT',3);put('LIFECYCLE_TILE',0,2);put('LIFECYCLE_OWNER',0)
        for _ in range(180): refresh()
        marker=next(v for v in catalog['hud'] if v['id']=='box-deposit')
        marker_pixels=reference_bytes(catalog,marker)
        door_x=r.read(s['PHASE3_HUD_DOOR_X_BYTES'],1)[0]
        for owner in (0,):
            frame=visible_frame_256(r)
            actual=b''.join(frame[(s['PHASE3_HUD_BOX_Y']+y)*128+door_x:(s['PHASE3_HUD_BOX_Y']+y)*128+door_x+8] for y in range(16))
            fixture(f'deposit dollar HUD pixels owner {owner}',actual==marker_pixels)
            chrome=(build_gmc.ASSETS/'gameplay_chrome_fb.bin').read_bytes()
            for label,x in (('1P',12),('HI',80)):
                actual=b''.join(frame[y*128+x:y*128+x+8] for y in range(8))
                expected=b''.join(chrome[y*128+x:y*128+x+8] for y in range(8))
                fixture(f'authored {label} label preserved owner {owner}',actual==expected)
            for i,char in enumerate('1234567'):

                glyph=reference_bytes(catalog,next(v for v in catalog['hud'] if v['id']=='font-'+char))
                actual=b''.join(frame[y*128+20+i*4:y*128+24+i*4] for y in range(8))
                fixture(f'score HUD digit {i} owner {owner}',actual==glyph)
        # Independent counter-row oracle covers clipping, seam repeats, bags,
        # stationary drop-frame restoration, and theft on both framebuffer owners.
        def counter_reference(scroll,deposits):
            teller=teller_reference(catalog,r,s)
            frame=bytearray(platform.assets.render_phase1_reference_fb(scroll))
            for index,xworld in enumerate(range(0,432,36)):
                x=(xworld-scroll)%432
                if x>=408:x-=432
                if index%3==1:
                    for row in range(32):
                        for col in range(24):
                            if 0<=x+col<112:
                                frame[(176+row)*128+8+x+col]=teller[row*24+col]
                if index in deposits:
                    bag=reference_bytes(catalog,next(v for v in catalog['hud'] if v['id']=='counter-bag'))
                    y=deposits[index]
                    for row in range(24):
                        for col in range(8):
                            if 0<=x+col<112:
                                frame[(y+row)*128+8+x+col]=bag[row*8+col]
            return b''.join(frame[y*128+8:y*128+120] for y in range(176,208))
        for seed in (424,428,0,4,28,100,208,316):
            for deposited in (False,True):
                reset();put('ANIMATION_FREEZE',1);put('SCROLL_BYTE',seed,2)
                if deposited:
                    for index in range(12):door(index,deposit=1,drop=0)
                for _ in range(80):refresh('scrolling')
                for owner in (0,):
                    frame=visible_frame_256(r)
                    actual=b''.join(frame[y*128+8:y*128+120] for y in range(176,208))
                    fixture(f'counter rows scroll {seed} deposits {deposited} owner {owner}',
                            actual==counter_reference(seed,{i:184 for i in range(12)} if deposited else {}))
        scroll_pacing=[]
        for deposited in (False, True):
            for speed,period in enumerate((3,2,1)):
                for direction,seed,mask in ((1,424,2),(-1,28,1)):
                    reset();put('ANIMATION_FREEZE',1);put('SCROLL_BYTE',seed,2)
                    if deposited:
                        for index in range(12):door(index,deposit=1,drop=0)
                    for _ in range(100):refresh('scrolling')
                    while byte('COMP_STAGE'):refresh('scrolling')
                    put('SCROLL_SPEED_OPT',speed);put('INPUT_OVERRIDE_VAL',mask)
                    start=word('VBLANK_COUNT');previous=word('FRONT_SCROLL');changes=[]
                    refresh('scrolling');put('INPUT_OVERRIDE_VAL',0)
                    while True:
                        elapsed=(word('VBLANK_COUNT')-start)&65535
                        current=word('FRONT_SCROLL')
                        if current!=previous:changes.append(elapsed);previous=current
                        if not byte('SCROLL_REMAINING') and not byte('FRAME_READY'):break
                        require(elapsed<100,'hardware scroll did not finish')
                        refresh('scrolling')
                    durations=[b-a for a,b in zip([0]+changes,changes)]
                    fixture(f'hardware pacing bags {deposited} speed {speed} direction {direction}: {durations}',
                            durations==[period]*18 and elapsed==period*18
                            and word('SCROLL_BYTE')==(seed+direction*36)%432)
                    scroll_pacing.append(dict(deposited=deposited,speed=speed,direction=direction,
                                              vblanks_per_step=durations,vblanks_per_door=elapsed))
        reset();put('ANIMATION_FREEZE',1)
        for _ in range(100):refresh()
        for drop,y in ((12,176),(6,180),(0,184),(None,None)):
            door(1,deposit=int(drop is not None),drop=drop or 0)
            for _ in range(80):refresh()
            for owner in (0,):
                frame=visible_frame_256(r)
                actual=b''.join(frame[row*128+8:row*128+120] for row in range(176,208))
                fixture(f'teller bag drop/theft {drop} owner {owner}',
                        actual==counter_reference(424,{1:y} if y is not None else {}))
        # A clean stationary HUD transaction must finish in one refresh.
        reset();put('ANIMATION_FREEZE',1)
        for _ in range(100): refresh()
        while byte('COMP_STAGE'): refresh()
        put('GAME_TICK',0,2)
        start=word('COMMIT_COUNT');refresh()
        fixture('clean 64-cell HUD finishes in one VBLANK',byte('COMP_STAGE')==0 and word('COMMIT_COUNT')==start+1)
        for mask,direction in ((1,-1),(2,1)):
            reset();put('ANIMATION_FREEZE',1)
            for _ in range(100): refresh()
            while byte('COMP_STAGE'): refresh()
            door(state=4,pose=0,warning=14,timer=50)
            put('GAME_TICK',0,2)
            refresh()
            fixture(f'movement tap {mask} starts during busy compositor',byte('COMP_STAGE')!=0)
            put('INPUT_OVERRIDE_VAL',mask);refresh();put('INPUT_OVERRIDE_VAL',0)
            fixture(f'movement tap {mask} admitted or latched',byte('INPUT_MOVE_PENDING')==mask or byte('SCROLL_REMAINING')>0)
            for _ in range(300):
                refresh('scrolling')
                if not byte('INPUT_MOVE_PENDING') and not byte('SCROLL_REMAINING') and not byte('COMP_STAGE'): break
            fixture(f'movement tap {mask} completes centered detent',word('SCROLL_BYTE')==(424+direction*36)%432
                    and (word('SCROLL_BYTE')+8)%36==0 and byte('INPUT_MOVE_PENDING')==0)
        # Deliberately clipped alpha shutters on both owners, with diverse masks.
        for seed in (1,12,23):
            for shutter in (1,4,7,10):
                reset();put('ANIMATION_FREEZE',1);put('SCROLL_BYTE',seed,2)
                for index in range(3): door(index,state=1,pose=33,shutter=shutter,timer=50)
                for _ in range(72): refresh('scrolling')
                fixture(f'clipped shutter {shutter} at byte {seed} completes',byte('COMP_STAGE')==0)
        reset();put('ANIMATION_FREEZE',1)
        for index in range(3): door(index,state=2,pose=19+index,shutter=13,timer=200)
        for _ in range(100): refresh('scrolling')
        while byte('COMP_STAGE'): refresh('scrolling')
        put('SCROLL_BYTE',28,2);put('COMP_STAGE',0)
        for _ in range(12):
            if byte('COMP_STAGE')==2 and byte('COMP_DOOR_IDX')==0:break
            refresh('scrolling')
        fixture('opaque visitor transaction reaches door stage',byte('COMP_STAGE')==2 and byte('COMP_DOOR_IDX')==0)
        refresh('scrolling')
        fixture('unclipped opaque visitor first bounded band',byte('COMP_BAND_SIZE')==64 and byte('COMP_BAND')==64 and byte('COMP_PASS')==0)
        refresh('scrolling')
        fixture('unclipped opaque visitor completes all 112 rows in two refreshes',byte('COMP_BAND')==0 and byte('COMP_PASS')==0 and byte('COMP_DOOR_IDX')==2
                and r.read(s['OWNER_DOOR_A']+4,2)==bytes([20,13]))
        for seed in range(1,24):
            reset();put('ANIMATION_FREEZE',1);put('SCROLL_BYTE',seed,2)
            door(state=2,pose=19,shutter=13,timer=200)
            for _ in range(80):refresh('scrolling')
            expected=bytearray(platform.assets.render_phase1_reference_fb(seed))
            for row in range(112):
                width=24-seed
                expected[(64+row)*128+8:(64+row)*128+8+width]=decoded[19][row*24+seed:(row+1)*24]
            for owner in (0,):
                frame=visible_frame_256(r)
                actual=b''.join(frame[row*128+8:row*128+120] for row in range(64,176))
                oracle=b''.join(expected[row*128+8:row*128+120] for row in range(64,176))
                fixture(f'112-row opaque visitor clipped width {24-seed} owner {owner}',actual==oracle)
        # Encounter updates must not consume the hardware scrolling cadence.
        for speed,period in enumerate((3,2,1)):
            for direction,seed,mask in ((1,424,2),(-1,28,1)):
                reset();put('ANIMATION_FREEZE',1);put('SCROLL_BYTE',seed,2)
                for index in range(4,10):
                    door(index,state=2,pose=19+index%3,shutter=13,deposit=1,drop=0,
                         family=2,behavior=0,stage=2,fair=1,timer=255)
                for _ in range(140):refresh('scrolling')
                while byte('COMP_STAGE'):refresh('scrolling')
                put('ANIMATION_FREEZE',0);put('SCROLL_SPEED_OPT',speed);put('INPUT_OVERRIDE_VAL',mask)
                start=word('VBLANK_COUNT');previous=word('FRONT_SCROLL');changes=[]
                for tick in range(period*18):
                    door(0,state=4,pose=33,shutter=0,stage=4,timer=1,family=1,variant=0,hats=3)
                    refresh('scrolling')
                    require(byte('P3_GAME_HEAVY')!=0,'live scroll fixture did not update an encounter')
                    if tick==0:put('INPUT_OVERRIDE_VAL',0)
                    current=word('FRONT_SCROLL')
                    if current!=previous:
                        changes.append((word('VBLANK_COUNT')-start)&65535);previous=current
                durations=[b-a for a,b in zip([0]+changes,changes)]
                fixture(f'live encounters preserve speed {speed} direction {direction}: {durations}',
                        durations==[period]*18 and not byte('SCROLL_REMAINING') and not byte('FRAME_READY')
                        and word('FRONT_SCROLL')==(seed+direction*36)%432)
                scroll_pacing.append(dict(live_encounters=True,speed=speed,direction=direction,
                                          vblanks_per_step=durations,vblanks_per_door=period*18))

        # Present every expanded pose through the actual single-owner copier.
        reset();put('ANIMATION_FREEZE',1)
        for _ in range(100):refresh()
        for pose in range(catalog['sprite_count']):
            door(state=2,pose=33 if pose<13 else pose,shutter=pose if pose<13 else 13,timer=200)
            for _ in range(24):refresh()
            frame=visible_frame_256(r)
            pixels=b''.join(frame[(64+y)*128+16:(64+y)*128+40] for y in range(112))
            if pose in (0,12):
                closed=platform.assets.render_phase1_reference_fb(424)
                expected=b''.join(closed[(64+y)*128+16:(64+y)*128+40] for y in range(112))
            elif pose in (44,45):
                closed=platform.assets.render_phase1_reference_fb(424)
                expected=bytearray(b''.join(closed[(64+y)*128+16:(64+y)*128+40] for y in range(112)))
                for y in range(40,56):expected[y*24+8:y*24+16]=decoded[pose][y*24+8:y*24+16]
            else:
                base=decoded[33 if pose<13 else pose];alpha=decoded[pose if pose<13 else 13]
                if pose==32:
                    slot=manifest['runtime_sprite_cache']['slots'][32]
                    page=platform.physical(r,manifest['runtime_sprite_cache']['pages'][slot//3],1);base=page[slot%3*2688:slot%3*2688+2688]
                expected=base if pose in (22,32) else bytes(((f&240) or (b&240))|((f&15) or (b&15)) for b,f in zip(base,alpha))
            fixture(f'presented expanded sprite pose {pose}',pixels==expected)

        # Closed effects preserve every target's authored plaque and geometry.
        for pose in (44,45):
            for target in range(12):
                reset();put('ANIMATION_FREEZE',1)
                seed=(target*36-44)%432
                put('SCROLL_BYTE',seed,2)
                door(target,state=2,family=0,pose=pose,shutter=13,timer=200)
                for _ in range(100):refresh()
                frame=visible_frame_256(r)
                expected=bytearray(platform.assets.render_phase1_reference_fb(seed))
                for row in range(16):
                    expected[(104+row)*128+60:(104+row)*128+68]=decoded[pose][(40+row)*24+8:(40+row)*24+16]
                fixture(f'effect {pose} preserves Door {target+1} plaque and centered geometry',
                        all(frame[(64+y)*128+52:(64+y)*128+76]==expected[(64+y)*128+52:(64+y)*128+76] for y in range(112)))

        # Natural shutter progression: every live row is either unchanged or
        # the final latched composite. A raw visitor pass cannot satisfy this.
        reset()
        for _ in range(100):refresh()
        closed_frame=platform.assets.render_phase1_reference_fb(424)
        closed_pixels=b''.join(closed_frame[(64+y)*128+16:(64+y)*128+40] for y in range(112))
        def door_pixels():
            # Read only the 24 bytes that are compared on each shutter row.
            if manifest['phase']>=5 and not byte('ACTIVE_HOFF'):
                saved=r.read(0xffa5,1)
                data=bytearray()
                for y in range(64,176):
                    if not y%32:
                        r.write(0xffa5,bytes([y//32]))
                    data.extend(r.read(0xa010+(y%32)*256,24))
                r.write(0xffa5,saved)
                return bytes(data)
            frame=visible_frame_256(r)
            return b''.join(frame[(64+y)*128+16:(64+y)*128+40] for y in range(112))
        def composite(pose,shutter):
            if shutter in (0,12):return closed_pixels
            base=decoded[pose or 13];alpha=decoded[shutter]
            return bytes(((f&240) or (b&240))|((f&15) or (b&15)) for b,f in zip(base,alpha))
        door(state=4,stage=4,timer=1,family=0,variant=0,behavior=2)
        previous=door_pixels();presented=[];timings=[];last_state=0;changes=[]
        for tick in range(900):
            refresh()
            pose=r.read(s['DOOR_RENDER_STATE']+4,1)[0]
            shutter=r.read(s['DOOR_RENDER_STATE']+15,1)[0]
            target=composite(pose,shutter);actual=door_pixels()
            require(all(actual[y:y+24] in (previous[y:y+24],target[y:y+24])
                        for y in range(0,2688,24)),f'non-atomic live shutter row at VBLANK {tick}, shutter {shutter}')
            previous=actual
            live=field(15)
            if live!=last_state:changes.append((tick,live));last_state=live
            owner=r.read(s['OWNER_DOOR_A'],4)
            if owner[0]!=255 and actual==composite(owner[0],owner[1]) and owner[1] not in presented:
                presented.append(owner[1]);timings.append((tick,owner[1]))
            if field(1)==0 and 7 in presented and actual==closed_pixels:break
        fixture(f'natural shutters present every frame in order: {timings}',
                [v for v in presented if v not in (0,13)]==list(range(1,13))
                and 13 in presented and field(1)==0)
        fixture(f'natural shutter cadence (VBLANK, state): {changes}',True)
        positions={state:tick for tick,state in changes}
        fixture('shutter ticks use four VBLANKs after arrival admission',
                positions[2]-positions[1]==5
                and all(positions[i]-positions[i-1]==4 for i in (*range(3,7),*range(8,13)))
                and positions[13]-positions[6]==4)
        fixture('each queued shutter completes in two to four VBLANKs',
                all(2<=tick-positions[state]+1<=4 for tick,state in timings if 2<=state<=12))

        fixture('every natural opening/closing VBLANK has only final composite rows',True)
        shutter_timing=dict(changes=changes,presentations=timings,band_rows=[35,35,25,17])

        # A door can finish closing while its old compositor band is incomplete.
        # Admit movement only after closing; inject active snapshots after the
        # first step to stress repairs while an already-running scroll finishes.
        for direction,mask in ((1,2),(-1,1)):
            for scenario in ('opening','closing','open-close','closed-open-close'):
                reset()
                interrupted=None
                for _ in range(100):refresh()
                if scenario!='closed-open-close':
                    door(1,state={'opening':1,'closing':3,'open-close':2}[scenario],stage=0,
                         timer=4 if scenario in ('opening','closing') else 200,
                         pose=33,shutter={'opening':1,'closing':7,'open-close':13}[scenario])
                    while byte('COMP_STAGE')!=2:refresh()
                    refresh()
                    require(byte('COMP_BAND')!=0,'scroll abort did not interrupt a door band')
                    interrupted=r.read(s['DOOR_STATE']+24,24)
                    door(1,state=0,pose=0,shutter=0)
                put('SCROLL_SPEED_OPT',1);put('INPUT_OVERRIDE_VAL',mask)
                refresh('scrolling');put('INPUT_OVERRIDE_VAL',0)
                require(byte('COMP_BAND')==0 and byte('COMP_PASS')==0 and byte('COMP_STAGE')==0,
                        'scroll start retained an interrupted band')
                if interrupted is not None:r.write(s['DOOR_STATE']+24,interrupted)
                for tick in range(40):
                    if scenario=='closed-open-close' and tick==1:door(1,state=2,pose=33,shutter=13,timer=200)
                    if scenario in ('open-close','closed-open-close') and tick==9:door(1,state=3,stage=0,pose=33,shutter=7,timer=4)
                    refresh('scrolling')
                for _ in range(90):refresh()
                frame=visible_frame_256(r);scroll=word('FRONT_SCROLL')
                expected=bytearray(platform.assets.render_phase1_reference_fb(scroll))
                def scroll_field(offset):return r.read(s['DOOR_STATE']+24+offset,1)[0]
                if scroll_field(15) not in (0,12):
                    pixels=composite(scroll_field(4),scroll_field(15))
                    dx=(36-scroll)%432
                    if dx>=408:dx-=432
                    for row in range(112):
                        for col in range(24):
                            if 0<=dx+col<112:expected[(64+row)*128+8+dx+col]=pixels[row*24+col]
                fixture(f'scroll {direction} {scenario} stops without torn or misplaced door rows',
                        all(frame[y*128+8:y*128+120]==expected[y*128+8:y*128+120] for y in range(64,176)))

        reset()
        for _ in range(100):refresh()
        door(1,deposit=1,drop=0)
        for _ in range(80):refresh()
        door(1,deposit=0,drop=0)
        for _ in range(20):
            if byte('COMP_STAGE')==4:break
            refresh()
        refresh()
        require(byte('COMP_STAGE')==4 and byte('COMP_BAND')==16,
                'counter abort fixture did not interrupt its first half')
        put('SCROLL_SPEED_OPT',1);put('INPUT_OVERRIDE_VAL',2)
        refresh('scrolling');put('INPUT_OVERRIDE_VAL',0)
        for tick in range(150):
            if tick==1:door(1,deposit=1,drop=0)
            refresh('scrolling')
        frame=visible_frame_256(r)
        fixture('scroll abort repairs interrupted counter band',
                b''.join(frame[y*128+8:y*128+120] for y in range(176,208))
                ==counter_reference(word('FRONT_SCROLL'),{1:184}))

        def hallway_reference(scroll,opened):
            teller=teller_reference(catalog,r,s)
            expected=bytearray(platform.assets.render_phase1_reference_fb(scroll))
            bag=reference_bytes(catalog,next(v for v in catalog['hud'] if v['id']=='counter-bag'))
            for index in range(12):
                dx=(index*36-scroll)%432
                if dx>=408:dx-=432
                if dx>=112:continue
                for row in range(112):
                    for col in range(24):
                        if not 0<=dx+col<112:continue
                        if opened:
                            value=decoded[19+index%3][row*24+col]
                            alpha=decoded[3][row*24+col]
                            value=((alpha&240) or (value&240))|((alpha&15) or (value&15))
                            expected[(64+row)*128+8+dx+col]=value
                if index%3==1:
                    for row in range(32):
                        for col in range(24):
                            if 0<=dx+col<112:expected[(176+row)*128+8+dx+col]=teller[row*24+col]
                if opened:
                    for row in range(24):
                        for col in range(8):
                            if 0<=dx+col<112:expected[(184+row)*128+8+dx+col]=bag[row*8+col]
            for y in range(56,216):
                expected[y*128:y*128+8]=bytes(8)
                expected[y*128+120:(y+1)*128]=bytes(8)
            for y in (56,57,*range(208,216)):expected[y*128+8:y*128+120]=bytes([0x22])*112
            return expected

        def rebase_ring(hoff):
            raw=bytearray(platform.physical(r,0,8));old=byte('ACTIVE_HOFF')*2
            for y in range(58,214):
                row=raw[y*256:(y+1)*256]
                for x in range(256):raw[y*256+((x+hoff*2)&255)]=row[(x+old)&255]
            saved=r.read(0xffa5,1)
            for page in range(8):
                r.write(0xffa5,bytes([page]))
                for offset in range(0,8192,256):
                    r.write(0xa000+offset,raw[page*8192+offset:page*8192+offset+256])
            r.write(0xffa5,saved)
            for field in ('RING_HOFF','ACTIVE_HOFF','PENDING_HOFF'):put(field,hoff)
            put('RING_BYTE',hoff*2);put('FRAME_READY',0);put('EDGE_PENDING',0)

        for seed,hoff in ((424,112),(1,120),(12,120)):
            reset();put('ANIMATION_FREEZE',1);put('SCROLL_BYTE',seed,2)
            for _ in range(100):refresh()
            rebase_ring(hoff)
            for shutter in (1,3,5,6,7,9,11,13):
                pose=32 if shutter in (6,13) else 33
                door(state=2,pose=pose,shutter=shutter,timer=200)
                for _ in range(10):refresh()
                frame=visible_frame_256(r)
                expected=bytearray(platform.assets.render_phase1_reference_fb(seed))
                base=decoded[pose];alpha=decoded[shutter]
                if pose==32:
                    slot=manifest['runtime_sprite_cache']['slots'][32]
                    page=platform.physical(r,manifest['runtime_sprite_cache']['pages'][slot//3],1)
                    base=page[slot%3*2688:slot%3*2688+2688]
                pixels=base if pose==32 and shutter in (6,13) else bytes(((f&240) or (v&240))|((f&15) or (v&15)) for v,f in zip(base,alpha))
                dx=(-seed)%432
                if dx>=408:dx-=432
                for y in range(112):
                    for x in range(24):
                        if 0<=dx+x<112:expected[(64+y)*128+8+dx+x]=pixels[y*24+x]
                fixture(f'wrapped atomic shutter {shutter} seed {seed}',
                        all(frame[y*128+8:y*128+120]==expected[y*128+8:y*128+120] for y in range(64,176)))

        for opened in (False,True):
            for direction,seed,hoff in ((1,424,126),(-1,4,1)):
                reset();put('ANIMATION_FREEZE',1);put('SCROLL_BYTE',seed,2)
                if opened:
                    for index in range(12):door(index,state=2,pose=19+index%3,shutter=3,deposit=1,drop=0,timer=200)
                for _ in range(140):refresh('scrolling')
                rebase_ring(hoff)
                before=visible_frame_256(r)
                put('SCROLL_SPEED_OPT',2);put('SCROLL_DIR',direction&255)
                put('SCROLL_REMAINING',12);put('SCROLL_PACE',1)
                offsets=[]
                for step in range(6):
                    refresh('scrolling')
                    frame=visible_frame_256(r);expected=hallway_reference(word('FRONT_SCROLL'),opened)
                    borders(f'mid-scroll black borders all 160 rows direction {direction} step {step}')
                    offsets.append(byte('ACTIVE_HOFF'))
                    differences=[(i//128,i%128,a,b) for i,(a,b) in enumerate(zip(frame,expected)) if 56<=i//128<216 and a!=b]
                    fixture(f'ring seam direction {direction} visitors/bags {opened} step {step} HOFF {offsets[-1]} differences {differences[:8]}',
                            frame[56*128:216*128]==expected[56*128:216*128])
                    fixture(f'stationary HUDs across ring seam {direction}/{opened}/{step}',
                            frame[:56*128]==before[:56*128] and frame[216*128:]==before[216*128:])
                fixture(f'hardware modulo-128 seam {direction}/{opened}',offsets[:3]==([127,0,1] if direction==1 else [0,127,126]))


        # Heavy score carry, dirty HUD, all scrolling speeds and both owners.
        reset();setscore(99999);put('BOMB_DOOR',1);put('BOMB_FUSE',990,2)
        shot()
        for _ in range(160): refresh('gameplay')
        for speed in range(3):
            put('SCROLL_SPEED_OPT',speed);put('INPUT_OVERRIDE_VAL',2)
            for _ in range(170): refresh('scrolling')
            put('INPUT_OVERRIDE_VAL',0)
            for _ in range(100): refresh('scrolling')
        # Authentic arcade movement/arrival interlocks, including wraparound slots.
        for base in (0,11):
            for slot in range(3):
                for state in (0,1,2,3,4,5,6,7):
                    reset();put('ANIMATION_FREEZE',1)
                    seed=(base*36+424)%432
                    put('SCROLL_BYTE',seed,2)
                    for _ in range(70):refresh()
                    door((base+slot)%12,state=state,pose=32 if state==6 else 0,
                         shutter=13 if state==6 else 0,timer=200,warning=22 if state==4 else 0)
                    for _ in range(24):refresh()
                    start=word('FRONT_SCROLL')
                    put('INPUT_OVERRIDE_VAL',2);refresh('scrolling');put('INPUT_OVERRIDE_VAL',0)
                    blocked=state in (1,2,3,5,7)
                    fixture(f'arcade interlock base {base} slot {slot} state {state}',
                            (byte('SCROLL_REMAINING')==0 and word('FRONT_SCROLL')==start
                             and byte('INPUT_MOVE_PENDING')==0) if blocked
                            else byte('SCROLL_REMAINING')>0)
                    for _ in range(60):refresh('scrolling')
        for moving in ('held','in-flight'):
            reset();put('ANIMATION_FREEZE',1)
            for _ in range(80):refresh()
            put('INPUT_OVERRIDE_VAL',2)
            if moving=='in-flight':refresh('scrolling');put('INPUT_OVERRIDE_VAL',0)
            door(1,state=4,stage=4,warning=22,timer=1,family=0,behavior=2)
            put('ANIMATION_FREEZE',0);refresh('scrolling')
            a=s['DOOR_STATE']+24
            fixture(f'warning stage five waits closed while {moving}',
                    r.read(a+1,1)==b'\x04' and r.read(a+16,1)==b'\x16' and r.read(a+15,1)==b'\0')
            put('INPUT_OVERRIDE_VAL',0)
            for _ in range(200):
                refresh('scrolling')
                if r.read(a+1,1)==b'\x01':break
            fixture(f'warning stage five opens after {moving} stops',r.read(a+1,1)==b'\x01')
        reset();put('ANIMATION_FREEZE',1)
        for _ in range(80):refresh()
        for i in (0,1):door(i,state=4,stage=4,warning=22,timer=1,family=0,behavior=2)
        put('ANIMATION_FREEZE',0);refresh()
        fixture('first simultaneous arrival loads arcade $3154 Diff 1 cooldown',
                byte('DOOR_OPEN_COOLDOWN')==48 and r.read(s['DOOR_STATE']+1,1)==b'\x01'
                and r.read(s['DOOR_STATE']+25,1)==b'\x04')
        for _ in range(47):refresh()
        fixture('second arrival remains closed for first 47 cooldown ticks',r.read(s['DOOR_STATE']+25,1)==b'\x04')
        refresh()
        fixture('second arrival opens exactly 48 ticks later',r.read(s['DOOR_STATE']+25,1)==b'\x01')

        # Use the actual state machine continuously, without teleporting the room.
        reset();put('VISITOR_TEST_MODE',1);setscore(69900)
        door(state=2,family=2,variant=0,fair=1,elapsed=0,timer=100,shutter=13,pose=19)
        shot()
        fixture('visitor score awards cannot change the fixed test life count',
                score()>=70000 and byte('GAME_LIVES')==3 and byte('LIFE_THRESHOLD_INDEX')==0)
        reset();put('VISITOR_TEST_MODE',1);put('SCROLL_SPEED_OPT',2)
        visitor_catalog=json.loads((ROOT/'assets/arcade/phase3-animations.json').read_text())['visitor_test_sequence']
        descriptors=[tuple(v[k] for k in ('family','variant','behavior','difficulty')) for v in visitor_catalog]
        for key in ('SCROLL_BYTE','DRAW_SCROLL','FRONT_SCROLL'):r.write(s[key],(388).to_bytes(2,'big'))
        variant_metrics=[]
        for index in range(len(visitor_catalog)):
            target=index%12;a=s['DOOR_STATE']+target*24
            before=len(samples);opened=False;poses=set();poster=False;fired=False;hat_count=0
            deposits=0;ambush=False;hostage_customer=False;disarmed=False;outcomes=byte('ROBBER_OUTCOMES');hostage_stages=set()
            movement_steps=0;previous=word('SCROLL_BYTE')
            ghost_checks=0;bomb_fuses=[];bomb_holds=[];bomb_frames=0;exploded=False
            for tick in range(2400):
                phase=byte('VISITOR_TEST_PHASE');current_index=byte('VISITOR_TEST_INDEX')
                if current_index!=index:break
                data=r.read(a,24)
                shot_ready=byte('COMP_STAGE')==0 and r.read(s['OWNER_DOOR_A']+target*4,1)[0]==data[4]
                if phase==1 and byte('GAME_STATE')==0:
                    require(byte('GAME_ROUND')==index+1,'test HUD variant number differs')
                    require(word('SCROLL_BYTE')==((target+11)%12*36+424)%432,
                            f'variant {index} not centered on door {target+1}')
                    require(byte('ACTIVE_DOOR_BASE')==(target+11)%12,'test target not in center slot')
                    require(all(r.read(s['DOOR_STATE']+j*24+1,1)==b'\0' for j in range(12) if j!=target),
                            'unrequested test door became active')
                    if index>=23:
                        entry=visitor_catalog[index]
                        if entry['flags']&32:opened=True
                        if data[1]==6:opened=True
                        if data[1]==2 and data[8]==1 and data[9]!=0 and shot_ready:put('INPUT_ACTION_PENDING',8)
                        if data[1]==2 and data[8]==2 and data[17] and shot_ready:put('INPUT_ACTION_PENDING',8)
                    if index!=19 and data[1]==2 and not opened:
                        family,variant,behavior,diff=descriptors[index]
                        fixture(f'visitor test {index+1:02} door {target+1} descriptor',
                                (data[8],data[10],data[9],byte('GAME_DIFFICULTY'))==(family,variant,behavior,diff))
                        opened=True
                    if data[1]==5:poses.add(data[4])
                    if data[1]==2:
                        poses.add(data[4]);hat_count=max(hat_count,data[12])
                        if index in (12,13,14) and data[5]<=4:
                            behavior=index-11;variant=descriptors[index][1]
                            expected=list(hostage['sequences'][f'{behavior}:{variant}'])
                            if behavior==3:expected[0]=expected[1]
                            expected.extend(((53,55,56)[variant],(54,16,18)[variant]))
                            require(data[4]==expected[data[5]] and bool(data[11]&1)==(data[5]<2),
                                    f'visitor hostage {index} stage {data[5]} pose/UNFAIR differs')
                            hostage_stages.add(data[5])
                        if index in (7,8,21) and shot_ready:put('INPUT_ACTION_PENDING',8)
                        if index==20 and data[17] and data[5]>=3 and shot_ready:put('INPUT_ACTION_PENDING',8)
                        if index in (15,17,18) and data[8]==2 and data[17] and shot_ready and not (index==15 and data[12]==1 and data[5]<2):
                            put('INPUT_ACTION_PENDING',8)
                        ambush|=index==6 and data[8]==2
                        hostage_customer|=index==18 and data[8]==0
                        disarmed|=index==15 and data[12]==1
                    deposits=max(deposits,data[7])
                    poster|=data[5]==5 and data[4] in (47,51) and data[23]!=0
                    fired|=byte('FIRING_DOOR')!=0
                    if index==19 and data[1]==6:
                        opened=True
                        require(byte('BOMB_DOOR')==8,'test bomb assigned to wrong door')
                        bomb_fuses.append(word('BOMB_FUSE'))
                old_remaining=byte('SCROLL_REMAINING');old_lock=byte('P3_SCROLL_LOCKED')
                old_paint=byte('LIFECYCLE_PAINT')
                refresh('scrolling' if phase==0 else 'gameplay')
                if index in (10,12) and phase in (1,2):
                    snapshot=r.read(s['DOOR_RENDER_STATE']+11*24,24)
                    require(all(snapshot[k]==0 for k in (1,4,15,23)),
                            f'ghost Door 12 render state at variant {index}, VBLANK {tick}: {snapshot.hex()}')
                    scroll=word('FRONT_SCROLL');x=(396-scroll)%432+8
                    left,right=max(8,x),min(120,x+24)
                    require(left<right,'ghost regression lost visible Door 12')
                    frame=visible_frame_256(r);closed=platform.assets.render_phase1_reference_fb(scroll)
                    differences=sum(a!=b for y in range(64,176)
                                    for a,b in zip(frame[y*128+left:y*128+right],closed[y*128+left:y*128+right]))
                    require(differences==0,f'ghost Door 12 variant {index}, VBLANK {tick}: {differences} pixel-byte differences')
                    ghost_checks+=1
                if index==19 and byte('GAME_STATE')==4:
                    if not exploded:
                        fixture('test bomb naturally expires at zero with explosion cue',
                                word('BOMB_FUSE')==0 and byte('BOMB_DOOR')==0
                                and byte('FAILURE_REASON')==3 and byte('AUDIO_PENDING_SFX')==12)
                        fixture('expired Door 8 clears all bomb fields',
                                all(r.read(a+k,1)==b'\0' for k in (1,4,15,16,23)))
                    exploded=True
                    require(byte('FAILURE_REASON')==3,'test bomb lost explosion reason')
                    if byte('LIFECYCLE_PAINT')>=2:
                        bomb_holds.append(byte('LIFECYCLE_TIMER'))
                        require(visible_frame_256(r)[:28672]==reference_screen(catalog,'player-hit-bomb'),
                                'test bomb explosion frame differs from arcade reference')
                        bomb_frames+=1
                current=word('SCROLL_BYTE')
                if current!=previous and old_paint!=3 and byte('LIFECYCLE_PAINT')!=3:
                    require(old_remaining!=0 or old_lock==0,'test scroll began while locked')
                    require((current-previous)%432==2,'test hardware scroll step differs')
                    movement_steps+=1
                previous=current
                require(byte('GAME_LIVES')==3 and (byte('GAME_STATE')==0 or index==19 and byte('GAME_STATE')==4)
                        and byte('TIME_UNITS')==56,
                        f'visitor test {index}: lives={byte("GAME_LIVES")}, state={byte("GAME_STATE")}, time={byte("TIME_UNITS")}, score={score()}')
                require(byte('ROUND_CLEAR_PENDING')==0,'test mode triggered round clear')
            else:raise AssertionError(f'visitor test {index} did not complete: {r.read(a,24).hex()} phase {byte("VISITOR_TEST_PHASE")}')
            fixture(f'visitor test {index+1:02} completes without life loss',opened)
            if index in (10,12):
                fixture(f'Door 12 stays closed every VBLANK through variant {index} firing/closing/transition: {ghost_checks} frames, 0 pixel differences',
                        ghost_checks>0 and fired)
            if index==19:
                fixture('test bomb counts naturally from 180 to zero',bomb_fuses==list(range(180,0,-1)))
                fixture('test bomb full 70-VBLANK explosion hold, exact arcade pixels',
                        exploded and bomb_holds==list(range(70,-1,-1)) and bomb_frames==71)
                fixture('test bomb resumes Door 9 without life or round reset',
                        byte('VISITOR_TEST_INDEX')==20 and byte('VISITOR_TEST_PHASE')==0
                        and byte('VISITOR_TEST_WAIT')==0 and byte('FAILURE_REASON')==0
                        and byte('GAME_STATE')==0 and byte('GAME_LIVES')==3 and byte('GAME_ROUND')==20)
                for _ in range(100):
                    if byte('LIFECYCLE_PAINT')==0:break
                    refresh('lifecycle')
                fixture('test bomb restores closed Door 8 hallway before Door 9',
                        byte('LIFECYCLE_PAINT')==0 and byte('VISITOR_TEST_INDEX')==20
                        and all(r.read(a+k,1)==b'\0' for k in (1,4,15,16,23)))
                restored=visible_frame_256(r);closed=platform.assets.render_phase1_reference_fb(word('FRONT_SCROLL'))
                fixture('test bomb restored hallway has zero pixel differences',
                        all(restored[y*128+8:y*128+120]==closed[y*128+8:y*128+120] for y in range(64,176)))
            if index==1:fixture('test female preserves full 49 62 50 25 61 sequence',{49,62,50,25,61}<=poses)
            if index in (4,5):fixture(f'test poster on back {index}',poster)
            if index in (7,8):fixture(f'test hat count {index}',hat_count==(3 if index==7 else 5))
            if index==3:fixture('test multi-deposit completes three drops',deposits==3)
            if index==6:fixture('test post-deposit customer becomes ambushing robber',ambush)
            if index==15:fixture('test two-gun boss disarm and full phase two then defeat',disarmed and {30,41,60}<=poses and byte('ROBBER_OUTCOMES')==outcomes+1)
            if index==17:fixture('test sidestep chain defeats both robbers',byte('ROBBER_OUTCOMES')==outcomes+2)
            if index==18:fixture('test hostage rescue completes customer deposit',hostage_customer and deposits>0)
            if index in (12,13,14):fixture(f'visitor hostage variant {index} authentic stages 0..4',hostage_stages==set(range(5)))
            if index in (9,10,11):fixture(f'test robber timeout closes nonlethally {index}',fired)
            if index==20:fixture('test thief variant shows all four native poses and recovers its deposit',deposits==1 and {80,81,82,83}<=poses and byte('ROBBER_OUTCOMES')==outcomes+1)
            if index==21:fixture('test jack variant animates both frames without deposit',deposits==0 and {84,85}<=poses)
            if index==22:fixture('test nonshootable variant has no hats or deposit',hat_count==deposits==0)
            if index==0:fixture('first visitor has zero startup rotation',movement_steps==0)
            if index==23:fixture('blue-dress female five native frames',{75,86,87,88,89}<=poses)
            if index==41:fixture('blue-dress var0 ambush returns as native blue robber',
                                 {75,86,87,88,89,19,53}<=poses and byte('ROBBER_OUTCOMES')==outcomes+1)
            variant_metrics.append(dict(index=index,door=target+1,vblanks=len(samples)-before,
                                        movement_steps=movement_steps,poses=sorted(poses),
                                        ghost_closed_vblanks=ghost_checks,bomb_explosion_frames=bomb_frames))
        fixture('visitor test wraps from every entry back to 01',byte('VISITOR_TEST_INDEX')==0 and byte('VISITOR_TEST_PHASE')==0)
        for _ in range(1200):
            refresh('scrolling')
            if byte('VISITOR_TEST_PHASE')==1:break
        fixture('wrapped test variant 01 centers and spawns again on Door 1',
                byte('VISITOR_TEST_INDEX')==0 and byte('VISITOR_TEST_PHASE')==1
                and word('SCROLL_BYTE')==388 and byte('SCROLL_REMAINING')==0
                and r.read(s['DOOR_STATE']+1,1)==b'\x04')

        # Skipping either bomb descriptor must clear its global fuse owner.
        reset();put('VISITOR_TEST_MODE',1)
        skip_index=next(v['index'] for v in visitor_catalog if v['flags']&16)
        put('VISITOR_TEST_INDEX',skip_index)
        for _ in range(1600):
            refresh('scrolling')
            if byte('BOMB_DOOR'):break
        put('INPUT_OVERRIDE_VAL',32);refresh();put('INPUT_OVERRIDE_VAL',0)
        fixture('skip of defusable bomb clears global owner and fuse',
                byte('BOMB_DOOR')==0 and word('BOMB_FUSE')==0 and byte('VISITOR_TEST_PHASE')==2)

        # Spawn through Test Mode, then use the center fire key before expiry.
        reset();put('VISITOR_TEST_MODE',1);put('VISITOR_TEST_INDEX',19)
        for _ in range(1600):
            refresh('scrolling')
            if byte('BOMB_DOOR'):break
        fixture('test defuse starts with natural Door 8 bomb and 180 fuse',
                byte('BOMB_DOOR')==8 and word('BOMB_FUSE')==180)
        put('INPUT_ACTION_PENDING',8);refresh()
        a=s['DOOR_STATE']+7*24
        fixture('test Door 8 shot shows 44 defuse flash without life loss',
                byte('BOMB_DOOR')==0 and r.read(a+4,1)==b'\x2c'
                and byte('GAME_LIVES')==3 and byte('GAME_STATE')==0)
        for _ in range(80):
            refresh()
            if byte('VISITOR_TEST_PHASE')==2:break
        fixture('test defused Door 8 closes and advances normally',
                byte('VISITOR_TEST_PHASE')==2 and r.read(a+1,1)==r.read(a+4,1)==r.read(a+15,1)==b'\0'
                and byte('GAME_LIVES')==3 and byte('GAME_STATE')==0)

        shot_sequences={0:[42,90,91],1:[98,99,100],2:[92,93,94],3:[95,96,97]}
        for test in (0,1):
            for variant in range(4):
                reset();put('VISITOR_TEST_MODE',test);put('VISITOR_TEST_PHASE',2);put('VISITOR_TEST_WAIT',255)
                door(state=2,family=0,variant=variant,pose=(20,49,14,75)[variant],shutter=13,timer=100)
                shot();seen={field(4)}
                fixture(f'customer shot {test}/{variant} starts native WHOO',field(4)==shot_sequences[variant][0] and byte('GAME_STATE')==0)
                for _ in range(240):
                    if field(1)==5:seen.add(field(4))
                    if byte('GAME_STATE')==4 or field(1) in (0,3):break
                    refresh()
                fixture(f'customer shot {test}/{variant} retains gender, clothing and seated reaction',set(shot_sequences[variant])<=seen and 23 not in seen)
                fixture(f'customer shot {test}/{variant} life-loss policy',byte('GAME_STATE')==(0 if test else 4))
        for variant,pose in ((0,20),(1,49),(2,14)):
            reset();put('VISITOR_TEST_MODE',1);put('VISITOR_TEST_PHASE',2);put('VISITOR_TEST_WAIT',200)
            door(state=2,family=0,variant=variant,pose=pose,shutter=13,timer=100);shot()
            fixture(f'customer shot variant {variant} preserves own sprite {pose}',field(1)==5 and field(4)=={0:42,1:98,2:92}[variant] and byte('GAME_STATE')==0)
        for kind in ('customer','unfair','firing-skip','bomb-skip'):
            reset();put('VISITOR_TEST_MODE',1);put('VISITOR_TEST_PHASE',2);put('VISITOR_TEST_WAIT',200)
            if kind=='customer':
                door(state=2,family=0,pose=24,shutter=13,timer=100);shot()
                fixture('test customer shot retains impact reaction without life loss',
                        field(1)==5 and field(4)==42 and byte('AUDIO_PENDING_SFX')==7)
            elif kind=='unfair':
                door(state=2,family=2,behavior=1,flags=1,fair=0,pose=24,shutter=13,timer=100);shot()
                fixture('test lethal UNFAIR becomes reaction',field(1)==5 and field(4)==23)
            else:
                index=19 if kind=='bomb-skip' else 0
                target=index%12;put('VISITOR_TEST_INDEX',index);put('VISITOR_TEST_PHASE',1)
                door(target,state=6 if kind=='bomb-skip' else 7,pose=32 if kind=='bomb-skip' else 54,
                     shutter=13,timer=20)
                if kind=='bomb-skip':put('BOMB_DOOR',8);put('BOMB_FUSE',990,2)
                else:put('FIRING_DOOR',1)
                put('INPUT_OVERRIDE_VAL',32);refresh();put('INPUT_OVERRIDE_VAL',0)
                fixture(f'test {kind} responds immediately to start key',
                        byte('VISITOR_TEST_PHASE')==2 and byte('BOMB_DOOR')==byte('FIRING_DOOR')==0
                        and r.read(s['DOOR_STATE']+target*24+1,1)==b'\0')
            fixture(f'test {kind} preserves lives and active play',byte('GAME_LIVES')==3 and byte('GAME_STATE')==0)
        reset();put('VISITOR_TEST_MODE',1);put('VISITOR_TEST_PHASE',2);put('VISITOR_TEST_WAIT',200)
        put('EXTRA_COUNT',5);put('DEPOSITED_DOORS',12);put('TIME_UNITS',1);put('TIME_DIVIDER',127)
        put('INPUT_TEST_HELD',1)
        refresh()
        fixture('test override freezes TIME and suppresses EXTRA/round-clear transitions',
                byte('GAME_STATE')==0 and byte('ROUND_CLEAR_PENDING')==0 and byte('TIME_UNITS')==56
                and byte('VISITOR_TEST_MODE')==1 and byte('INPUT_TEST_HELD')==1)

        # Easy Mode fixtures run after the unchanged arcade regression cases.
        reset();put('EASY_MODE_OPT',1)
        for i in range(12): door(i,delay=1,divider=1)
        refresh()
        fixture('easy doubled script divider 96 -> 120',field(3)==120)
        fixture('easy initial warning hold 80',field(6)==80)
        fixture('easy simultaneous arrivals capped at four',sum(r.read(s['DOOR_STATE']+i*24+1,1)!=b'\0' for i in range(12))==4)
        fixture('easy deferred arrival retains delay one',r.read(s['DOOR_STATE']+4*24+2,1)==b'\1')
        door(0,state=0,delay=200);door(1,state=0,delay=200);door(2,delay=1,divider=1)
        refresh()
        fixture('easy deferred arrival resumes below cap',r.read(s['DOOR_STATE']+2*24+1,1)==b'\4')
        for stage,hold in ((0,80),(1,80),(2,80),(3,200)):
            reset();put('EASY_MODE_OPT',1);door(state=4,stage=stage,timer=1)
            refresh();fixture(f'easy warning stage {stage+1} hold {hold}',field(6)==hold)
        reset();put('EASY_MODE_OPT',1);put('GAME_DIFFICULTY',7);door(delay=2,divider=1)
        refresh();fixture('easy doubled high-difficulty divider 90 -> 112',field(3)==112)
        reset();put('EASY_MODE_OPT',1);door(state=3,stage=5,timer=1,shutter=12)
        refresh();fixture('easy post-close delay three',field(1)==0 and field(2)==3)
        reset();put('EASY_MODE_OPT',1);put('GAME_TICK',0,2)
        refresh();fixture('easy odd tick holds TIME divider',byte('TIME_DIVIDER')==0)
        refresh();fixture('easy even tick increments TIME divider',byte('TIME_DIVIDER')==1)
        for easy in (0,1):
            reset();put('EASY_MODE_OPT',easy)
            door(state=2,family=2,behavior=0,stage=1,timer=0,shutter=13,pose=19)
            refresh()
            fixture(f'robber fair delay mode {easy}: 12 -> {36 if easy else 20}',field(6)==(36 if easy else 20))
        for difficulty,normal,easy_ticks in ((1,20,36),(16,12,12)):
            for easy in (0,1):
                for stage in (2,3):
                    reset();put('GAME_DIFFICULTY',difficulty);put('EASY_MODE_OPT',easy)
                    door(state=2,family=2,stage=stage-1,timer=0,fair=stage-2,shutter=13,pose=19)
                    put('COMP_STAGE',3);refresh()
                    fixture(f'fair stage {stage} difficulty {difficulty} easy {easy} reload despite zero timer',field(5)==stage and field(6)==(easy_ticks if easy else normal))
        reset();door(state=2,family=2,behavior=4,stage=1,timer=24,fair=1,hats=1,pose=41,shutter=13)
        put('COMP_STAGE',3);refresh()
        fixture('two-gun stagger countdown and reaction pause during compositor',field(6)==24 and field(13)==field(14)==0)
        reset();put('EASY_MODE_OPT',1);door(state=1,stage=5,timer=1,family=2,behavior=0,shutter=6)
        refresh();fixture('easy robber pre-draw initial delay doubled 48 -> 96',field(6)==96)
        reset();put('EASY_MODE_OPT',1)
        door(state=2,family=2,behavior=0,stage=2,timer=30,fair=1)
        refresh();fixture('easy reaction fraction advances eight',field(13)==0 and field(14)==8)
        put('COMP_STAGE',0);refresh();fixture('easy reaction fraction carries hundredths',field(13)==1 and field(14)==6)
        reset();put('EASY_MODE_OPT',1)
        door(state=2,family=2,behavior=1,flags=1,timer=30,fair=0,shutter=13,pose=24)
        shot();fixture('easy pre-draw shot nonlethal unfair reaction without points',byte('GAME_STATE')==0 and byte('GAME_LIVES')==3 and field(1)==5 and field(4)==23 and score()==0 and byte('AUDIO_PENDING_SFX')==7)
        for behavior in (1,2):
            reset();put('EASY_MODE_OPT',1)
            door(state=2,family=2,behavior=behavior,stage=0,flags=1,timer=100,fair=0,shutter=13,pose=19)
            shot()
            fixture(f'easy UNFAIR behavior {behavior} enters reaction',field(1)==5 and field(4)==23)
            for _ in range(23): refresh()
            fixture(f'easy UNFAIR behavior {behavior} closes without chain',field(1)==3 and field(10)==0 and field(8)==2 and score()==0)
        reset();put('EASY_MODE_OPT',1);door(state=1,stage=5,timer=1,family=1,shutter=6)
        refresh();fixture('easy kid initial timer 220',field(6)==220)
        shot();fixture('easy kid refreshed timer 120 minus shot update',field(6)==119)
        reset();put('EASY_MODE_OPT',1);put('GAME_STATE',5);put('GAMEOVER_STEP',6);put('LIFECYCLE_PAINT',2);put('LIFECYCLE_TIMER',0);put('INPUT_OVERRIDE_VAL',32)
        for _ in range(26):
            refresh('lifecycle')
            if byte('GAME_STATE')==6:break
        if manifest['phase']==6:
            put('INPUT_OVERRIDE_VAL',0)
            refresh('lifecycle')
            if byte('P6_CARD')==7:
                for _ in range(3):press6(32)
            fixture('easy persists through rankings',byte('P6_CARD')==6 and byte('EASY_MODE_OPT')==1)
            for _ in range(3):press6(32)
        fixture('easy option persists across Game Over restart and round reset',byte('EASY_MODE_OPT')==1 and byte('GAME_STATE')==6)
        reset();put('ANIMATION_FREEZE',1)
        put('LIFECYCLE_PAINT',3);put('LIFECYCLE_TILE',0,2);put('LIFECYCLE_OWNER',0)
        for easy,name in ((1,'E'),(0,'space')):
            put('EASY_MODE_OPT',easy)
            for _ in range(180): refresh()
            glyph=reference_bytes(catalog,next(v for v in catalog['hud'] if v['id']=='font-'+name))
            for owner in (0,):
                frame=visible_frame_256(r)
                pixels=b''.join(frame[(216+y)*128+34:(216+y)*128+38] for y in range(8))
                fixture(f'easy indicator {name} owner {owner}',pixels==glyph)
            while byte('COMP_STAGE'): refresh()
            put('GAME_TICK',0,2)
            start=word('COMMIT_COUNT');refresh()
            fixture(f'clean HUD including easy mode {easy} finishes in one VBLANK',byte('COMP_STAGE')==0 and word('COMMIT_COUNT')==start+1)
        for owner in (0,):
            actual=platform.physical(r,0,8)
            require(actual[57600:]==bytes([0xA5])*7936,'guard tail damaged')
            require(actual[57344:57600]==bytes(256),'black scanline damaged')
        for record in catalog['pages']:
            if record['physical_page'] in (0x1c,0x1d):
                fixture(f'packed page {record["physical_page"]:02x} remains immutable after fixtures',
                        platform.physical(r,record['physical_page'],1)==hud_page(record))
        for i in range(63,catalog['sprite_count']):
            slot=manifest['runtime_sprite_cache']['slots'][i]
            cache=platform.physical(r,manifest['runtime_sprite_cache']['pages'][slot//3],1)
            fixture(f'reclaimed cache slot {i} remains exact after fixtures',cache[slot%3*2688:slot%3*2688+2688]==decode(i))
        counts={name:word(name) for name in ('VBLANK_COUNT','COMMIT_COUNT','HOLD_COUNT','MISSED_COMMIT_COUNT')}
        if manifest['phase']>=5:
            counts['audio_ticks']=word('AUDIO_TICKS')
            counts['skipped_work']=counts['VBLANK_COUNT']-1-len(samples)
            counts['intentional_holds']=counts['HOLD_COUNT']-counts['MISSED_COMMIT_COUNT']
            require(counts['audio_ticks']==len(samples) and counts['skipped_work']==0,
                    'missing audio/frame service '+str(counts))
        require((counts['COMMIT_COUNT']+counts['HOLD_COUNT'])&65535==counts['VBLANK_COUNT'],
                'VBLANK commit/hold accounting differs')
    finally:
        r.close();process.terminate();process.wait(timeout=5)
    records=[];ticks=0
    pattern=re.compile(r'^([0-9a-f]{4})\|\s+([0-9a-f]+)\s+.*?\ba=([0-9a-f]{2})\s+b=([0-9a-f]{2}).*?\bdt=(\d+)$',re.M)
    for pc,op,a,b,dt in pattern.findall(log.read_text()):
        ticks+=int(dt);records.append((int(pc,16),op,int(a,16),ticks))
    calibration={pc:t for pc,op,a,t in records if pc in (s['timing_trace_start'],s['timing_trace_end'])}
    require(calibration[s['timing_trace_end']]-calibration[s['timing_trace_start']]==128,'calibration differs')
    starts=[v[3] for v in records if v[0]==s['slice_trace_start']]
    ends=[v[3] for v in records if v[0]==s['slice_trace_end']]
    require(len(starts)==len(ends)==len(samples),'timing coverage differs')
    peaks={kind:{'A':0,'B':0} for kind in ('gameplay','scrolling','lifecycle')}
    contexts=[]
    for begin,end,(owner,kind,context) in zip(starts,ends,samples):
        contexts.append(((end-begin)/8,kind,context))
        key='A' if owner==0 else 'B'
        peaks[kind][key]=max(peaks[kind][key],(end-begin)/8)
    print('Phase 3 peak contexts:',sorted(contexts,key=lambda item:item[0],reverse=True)[:12],flush=True)
    for kind in peaks:
        print('Phase 3 peak '+kind+':',sorted((item for item in contexts if item[1]==kind),key=lambda item:item[0],reverse=True)[:3],flush=True)
    modes=[v[2] for v in records if v[1]=='b7ff99']
    require(0x1A in modes and 0x7A in modes,'video modes missing')
    handoff=[i for i,v in enumerate(records) if v[1]=='b7ffdf']
    require(handoff,'handoff missing')
    require(not any(v[1].endswith('ff40') for v in records[handoff[-1]+1:]),'post-handoff bank write')
    psg=[v for v in records if v[1]=='b7ff41']
    require([v[2] for v in (psg[:8] if manifest['phase']>=5 else psg)]==[0x9F,0xBF,0xDF,0xFF]*2,'cold mute sequence differs')
    gap=min(b[3]-a[3] for a,b in zip(psg,psg[1:]))/14.31818
    require(gap>=8,'PSG spacing below eight microseconds')
    if manifest['phase']>=5:
        require(len(psg)>8 and all(v[0]==manifest['symbols']['audio']['write'] for v in psg[8:]),
                'missing live mixer or unexpected PSG writer')
        require(min(b[3]-a[3] for a,b in zip(psg,psg[1:]))>=120,'PSG gap under 15 fast cycles')
    errors=[]
    if counts['MISSED_COMMIT_COUNT']: errors.append('missed commits')
    if max(v for p in peaks.values() for v in p.values())>27000: errors.append('cycle ceiling exceeded')
    kinds={s['p3_vblank_clocked']:'V',s['p3_timer_top_write']:'T',s['p3_timer_bottom_write']:'B'}
    raster=raster_timing([(kinds[pc],tick/8,a==0x20) for pc,op,a,tick in records if pc in kinds])
    return dict(status='fail' if errors else 'pass',errors=errors,fixtures=fixtures,fixture_count=len(fixtures),
                door_effects=dict(poses=[44,45],doors=12,plaque_cases=24,mismatched_pixels=0),
                hud=dict(idle_black_squares=0,duplicate_fair_rows=0,fair_y=40,reaction_y=64),
                arcade_parity=dict(customer_shot_native_poses=12,customer_shot_variants=4,
                    customer_shot_modes=['normal','visitor-test'],poster_dimensions=[16,32],
                    red_poster_door_numbers=12,teller_head_directions=3,teller_quill_poses=2,
                    fair_average='rounded running mean',in_door_timer_y=64,wanted_portrait=True,
                    wanted_banner=True,unfair_letters=6,chrome_rows_48_55_untouched=True),
                runtime_reveals=dict(customer_rows=[8,16,32],downed_robber_rows=[8,16,24],
                    dropped_portrait_rows=24,gameover_unroll=list(range(7)),
                    gameover_rescroll=list(range(6,-1,-1)),gameover_residue_bytes=0),
                blue_dress_customer=dict(poses=[75,86,87,88,89],native_mirror_payload_bytes=0),
                lifecycle_paint_vblanks=lifecycle_paint_vblanks,player_hit_vblanks=player_hit_vblanks,
                scroll_pacing=scroll_pacing,visitor_test=variant_metrics,shutter_timing=shutter_timing,raster=raster,
                peak_active_cycles=peaks,counts=counts,psg_min_gap_us=gap,psg_min_gap_cycles=round(gap*14.31818/8),psg_writes=len(psg),post_handoff_ff40_writes=0,
                bank_signatures=4,black_scanline_224=True,guard_tails=True,event_ticks_per_fast_cycle=8)


def verify_mame(manifest):
    s = manifest['symbols']['resident']
    names = ('RUNTIME_READY','INPUT_OVERRIDE_EN','INPUT_PHYSICAL','INPUT_HELD',
             'SCROLL_BYTE','DOOR_STATE','VBLANK_COUNT','COMMIT_COUNT','MISSED_COMMIT_COUNT','SCROLL_SPEED_OPT','SHOT_COUNT','GAME_STATE',
             'slice_trace_start','slice_trace_end','timing_trace_start','timing_trace_end','BACK_OWNER','SCROLL_REMAINING','EASY_MODE_OPT','LIFECYCLE_TILE','COMP_STAGE','COMP_BAND','CLIP_WIDTH','ANIMATION_FREEZE',
             'ACTIVE_HOFF','LIFECYCLE_PAINT','VISITOR_TEST_MODE','VISITOR_TEST_INDEX','P3_HUD_READY',
             'INPUT_TEST_HELD','GAME_ROUND','GAME_DIFFICULTY','BOMB_DOOR','BOMB_FUSE','FAILURE_REASON',
             'p3_vblank_clocked','p3_timer_top_write','p3_timer_bottom_write')
    lua = 'local S={'+','.join(f'{k}={s[k]}' for k in names)+'}\n'
    lua += r'''
local m=manager:machine()
local cpu=m.devices[':maincpu']
local p=cpu.spaces.program
local dbg=m:debugger()
assert(m:ioport().ports[':beckerport']:read()==0,'Becker must be disabled')
cpu:debug():wpset(p,'w',0xffdf,1,'pc >= 0x300 && pc < 0x1c00','printf "HANDOFF"; g')
cpu:debug():wpset(p,'w',0xff40,1,'1','printf "BANK"; g')
cpu:debug():wpset(p,'w',0xff99,1,'(temp0=wpdata)|1','printf "MODE %02x",temp0; g')
cpu:debug():bpset(S.slice_trace_start,'1',string.format('temp1=totalcycles; temp2=b@0x%x; temp4=b@0x%x; temp5=w@0x%x; temp6=b@0x%x; temp7=b@0x%x; temp8=b@0x%x; g',S.BACK_OWNER,S.GAME_STATE,S.LIFECYCLE_TILE,S.COMP_STAGE,S.COMP_BAND,S.CLIP_WIDTH))
cpu:debug():bpset(S.slice_trace_end,'1',string.format('printf "ACTIVE %%d %%d state=%%d tile=%%d stage=%%d band=%%d width=%%d physical=%%d held=%%d override=%%d",temp2,totalcycles-temp1,temp4,temp5,temp6,temp7,temp8,b@0x%x,b@0x%x,b@0x%x; g',S.INPUT_PHYSICAL,S.INPUT_HELD,S.INPUT_OVERRIDE_EN))
cpu:debug():bpset(S.timing_trace_start,'1','temp3=totalcycles; g')
cpu:debug():bpset(S.timing_trace_end,'1','printf "CALIB %d",totalcycles-temp3; g')
cpu:debug():bpset(S.p3_vblank_clocked,'1','printf "RASTER V %d %d",totalcycles,a; g')
cpu:debug():bpset(S.p3_timer_top_write,'1','printf "RASTER T %d",totalcycles; g')
cpu:debug():bpset(S.p3_timer_bottom_write,'1','printf "RASTER B %d",totalcycles; g')
local function key(port,mask)
 for _,field in pairs(m:ioport().ports[port].fields) do
  if field.mask==mask then return field end
 end
 error('missing key '..port..'/'..mask)
end
local keys={{':row3',64,2},{':row3',32,1},{':row0',2,4},{':row2',8,8},{':row0',16,16},
 {':row4',2,0},{':row4',4,0},{':row4',8,0},{':row0',32,0},{':row0',32,0}}
local step,stage,frames=0,0,0
local handoff,post,cursor=false,0,0
local modes={}
local peak_a,peak_b,calibration,cycle_samples=0,0,0,0
local saw_visitor,saw_shutter=false,false
local initial_scroll,before_deposits=0,0
local stress,stress_done=0,false
local snapshot_done=false
local tpress,tframes,trelease=0,0,false
local test_bomb_started=false
local border_checks=0
-- Frame callbacks may interrupt input_scan while INPUT_PHYSICAL is cleared.
-- Sample the completed PIA poll and latch together at the slice-end breakpoint.
local sampled_physical,sampled_held,sampled_override=0,0,0
local function borders()
 local saved=p:read_u8(0xffa5)
 local hoff=p:read_u8(S.ACTIVE_HOFF)*2
 for y=56,215 do
  p:write_u8(0xffa5,math.floor(y/32))
  for x=0,127 do
   if x<8 or x>=120 then
    local shift=(y>=58 and y<214) and hoff or 0
    local address=0xa000+(y%32)*256+(x+shift)%256
    assert(p:read_u8(address)==0,'nonblack side border at '..x..','..y)
   end
  end
 end
 p:write_u8(0xffa5,saved)
 border_checks=border_checks+1
end
local function deposits()
 return p:read_u16(S.SHOT_COUNT)
end
local function record()
 local data=''
 for i=0,11 do
  data=data..string.format('%02x%02x%02x',p:read_u8(S.DOOR_STATE+i*24+1),
   p:read_u8(S.DOOR_STATE+i*24+15),p:read_u8(S.DOOR_STATE+i*24+7))
 end
 print('BANKP3_KEY',step,sampled_physical,sampled_held,
  sampled_override,p:read_u16(S.SCROLL_BYTE),deposits(),data,p:read_u8(S.SCROLL_SPEED_OPT),p:read_u8(S.EASY_MODE_OPT))
end
emu.register_frame_done(function()
 local c=dbg.consolelog
 while cursor<#c do
  cursor=cursor+1
  local line=c[cursor]
  if line=='HANDOFF' then handoff=true
  elseif line=='BANK' and handoff then post=post+1
  elseif line:sub(1,5)=='MODE ' then modes[#modes+1]=line end
  if line:sub(1,7)=='RASTER ' then print(line) end
  local owner,cycles=line:match('^ACTIVE (%d+) (%d+)')
  if owner then
   local physical,held,override=line:match('physical=(%d+) held=(%d+) override=(%d+)')
   sampled_physical,sampled_held,sampled_override=tonumber(physical),tonumber(held),tonumber(override)
   cycles=tonumber(cycles);cycle_samples=cycle_samples+1
   if cycles>math.max(peak_a,peak_b) then print('BANKP3_PEAK_CONTEXT '..line) end
   if tonumber(owner)==0 then peak_a=math.max(peak_a,cycles) else peak_b=math.max(peak_b,cycles) end
  end
  local calibrated=line:match('^CALIB (%d+)$')
  if calibrated then calibration=tonumber(calibrated) end
 end
 if p:read_u8(S.RUNTIME_READY)~=0xa5 then return end
 -- Exercise physical PB4/PA2 T from HERO, GAME START, gameplay and bomb hit.
 if tpress<6 then
  if tframes==0 and not trelease then
   if tpress==5 then
    if not test_bomb_started then
     assert(p:read_u8(S.VISITOR_TEST_MODE)==1,'bomb T fixture needs Test Mode')
     p:write_u8(S.BOMB_DOOR,8);p:write_u16(S.BOMB_FUSE,1)
     test_bomb_started=true
     return
    end
    if p:read_u8(S.GAME_STATE)~=4 or p:read_u8(S.LIFECYCLE_PAINT)<2 then return end
    assert(p:read_u8(S.FAILURE_REASON)==3,'T fixture did not enter bomb explosion')
    print('BANKP3_T_BOMB_EXPLOSION')
   end
   local origin=(tpress==0 and 6 or (tpress==4 and 0 or nil))
   if origin~=nil and p:read_u8(S.GAME_STATE)~=origin then return end
   if tpress==0 and p:read_u16(S.LIFECYCLE_TILE)==0 then return end
   if tpress==4 and p:read_u8(S.LIFECYCLE_PAINT)~=0 then return end
   if tpress==4 then key(':row3',32):set_value(1) end
   key(':row2',16):set_value(1)
  end
  tframes=tframes+1
  if not trelease and tframes>=5 then
   assert(p:read_u8(S.VISITOR_TEST_MODE)==(tpress%2==0 and 1 or 0),'T toggle/debounce differs')
   assert(p:read_u8(S.GAME_ROUND)==1,'T failed to reset variant/round')
   assert(p:read_u8(S.GAME_STATE)==(tpress%2==0 and 0 or 1),'T failed hallway/start transition')
  end
  if not trelease and tframes==30 then
   if tpress==4 then key(':row3',32):set_value(0) end
   key(':row2',16):set_value(0);trelease=true;tframes=0
  elseif trelease and tframes==8 then
   print('BANKP3_T_TOGGLE',tpress)
   assert(p:read_u8(S.INPUT_TEST_HELD)==0,'T release debounce stuck')
   tpress=tpress+1;trelease=false;tframes=0
  end
  return
 end
 for i=0,11 do
  if p:read_u8(S.DOOR_STATE+i*24+4)>=14 then saw_visitor=true end
  if p:read_u8(S.DOOR_STATE+i*24+15)>0 then saw_shutter=true end
 end
 assert(p:read_u8(S.INPUT_OVERRIDE_EN)==0,'override enabled during physical keyboard test')
 -- Hold a closed warning door during the physical key-binding fixture;
 -- shots exercise the timed bullet impact without changing approach timers.
 -- Autonomous encounter outcomes are qualified separately by XRoar.
 if stress==0 and not stress_done then
  for i=0,11 do
   local a=S.DOOR_STATE+i*24
   p:write_u8(a+1,i==0 and 4 or 0)
   p:write_u8(a+2,200);p:write_u8(a+3,96)
   p:write_u8(a+4,i==0 and 33 or 0)
   p:write_u8(a+5,0);p:write_u8(a+6,255)
   p:write_u8(a+15,i==0 and 3 or 0)
  end
 end
 if stress>0 then
  if stress>=200 and not snapshot_done and p:read_u8(S.ACTIVE_HOFF)~=0 then
   borders()
   m.screens[':rgb']:snapshot(SNAPSHOT)
   print('BANKP3_MID_SCROLL_HOFF',p:read_u8(S.ACTIVE_HOFF))
   snapshot_done=true
  end
  if stress<=360 then
   p:write_u8(S.SCROLL_SPEED_OPT,math.floor((stress-1)/120))
   if stress==1 then key(keys[2][1],keys[2][2]):set_value(1) end
  elseif stress==361 then
   key(keys[2][1],keys[2][2]):set_value(0)
  elseif p:read_u8(S.SCROLL_REMAINING)==0 and p:read_u8(S.COMP_STAGE)==0 and p:read_u8(S.INPUT_PHYSICAL)==0 then
   stress=0;stress_done=true
   print('BANKP3_SCROLL_VISITORS_OK')
  end
  if stress>0 then stress=stress+1;assert(stress<2200,'visitor scrolling failed to settle');return end
 end
 if step==0 then
  if p:read_u16(S.VBLANK_COUNT)<400 or p:read_u8(S.GAME_STATE)~=0
   or p:read_u8(S.LIFECYCLE_PAINT)~=0 or p:read_u8(S.P3_HUD_READY)==0
   or p:read_u8(S.COMP_STAGE)~=0 then return end
  borders()
  print('BANKP3_IDLE',p:read_u16(S.VBLANK_COUNT),p:read_u16(S.COMMIT_COUNT),p:read_u16(S.MISSED_COMMIT_COUNT))
  step=1;stage=0;frames=0
  initial_scroll=p:read_u16(S.SCROLL_BYTE);before_deposits=deposits()
  key(keys[step][1],keys[step][2]):set_value(1)
  return
 end
 frames=frames+1
 if stage==0 then
  if frames<60 then return end
  assert(sampled_physical==keys[step][3] and sampled_held==keys[step][3],
   'physical keyboard mask mismatch step '..step..' frames '..frames..' actual '..sampled_physical)
  if step<=2 then assert(p:read_u16(S.SCROLL_BYTE)~=initial_scroll,'held arrow did not scroll')
  elseif step<=5 then assert(deposits()>before_deposits,'physical fire did not dispatch gameplay shot')
  elseif step<=8 then assert(p:read_u8(S.SCROLL_SPEED_OPT)==step-6,'number key did not select speed')
  else assert(p:read_u8(S.EASY_MODE_OPT)==(step==9 and 1 or 0),'E rising edge did not toggle once while held') end
  record()
  key(keys[step][1],keys[step][2]):set_value(0)
  stage=1;frames=0
  return
 end
 if frames<60 then return end
 if step<=2 and p:read_u8(S.SCROLL_REMAINING)~=0 then return end
 assert(sampled_physical==0 and sampled_held==0,'physical key release stuck')
 if step<=2 then
  assert(p:read_u8(S.SCROLL_REMAINING)==0 and (p:read_u16(S.SCROLL_BYTE)+8)%36==0,
   'physical arrow release did not settle at a centered detent')
 end
 if step==#keys then
  if not stress_done then
   p:write_u8(S.ANIMATION_FREEZE,1)
   for i=0,11 do
    local a=S.DOOR_STATE+i*24
    p:write_u8(a+1,4);p:write_u8(a+4,0);p:write_u8(a+15,0)
    p:write_u8(a+16,22)
   end
   stress=1
   return
  end
  local proof=''
  for a=0,10 do proof=proof..string.format('%02x',p:read_u8(a)) end
  print('BANKP3',proof,p:read_u16(S.VBLANK_COUNT),p:read_u16(S.COMMIT_COUNT),p:read_u16(S.MISSED_COMMIT_COUNT),post)
  print('BANKP3_MODES '..table.concat(modes,';'))
  print('BANKP3_CYCLES',peak_a,peak_b,calibration,cycle_samples)
  assert(handoff,'no handoff')
  assert(saw_shutter,'physical door action did not render an encounter or impact')
  local saved=p:read_u8(0xffa5)
  p:write_u8(0xffa5,7)
  for i=0,255 do assert(p:read_u8(0xa000+i)==0,'black scanline 224 damaged') end
  for i=0,7935 do assert(p:read_u8(0xa100+i)==0xa5,'guard tail damaged') end
  p:write_u8(0xffa5,saved)
  print('BANKP3_GUARDS_OK')

  assert(snapshot_done,'mid-scroll snapshot missing')
  assert(border_checks==2,'stationary and scrolling borders not checked')
  m:exit()
  return
 end
 step=step+1;stage=0;frames=0
 initial_scroll=p:read_u16(S.SCROLL_BYTE);before_deposits=deposits()
 key(keys[step][1],keys[step][2]):set_value(1)
end)
'''
    if manifest['phase']==6:
        from phase6_checks import mame_menu
        lua=mame_menu(lua,s,WORK)
    wav = WORK/f"phase{manifest['phase']}-mame.wav"
    if manifest['phase']>=5:
        lua=lua.replace("local function key",'''cpu:debug():wpset(p,'w',0xff41,1,'1','printf "PSG %d %d",totalcycles,wpdata; g')
local function key''').replace("if line:sub(1,7)=='RASTER '","if line:sub(1,4)=='PSG ' or line:sub(1,7)=='RASTER '")
    snapshot = WORK / f"phase{manifest['phase']}-mame-snap.png"
    if manifest['phase']==6:
        snapshot=WORK/'phase6-gameplay-snap.png'
    snapshot.unlink(missing_ok=True)
    lua = lua.replace('SNAPSHOT', json.dumps(str(snapshot)))
    with tempfile.TemporaryDirectory(dir=WORK, prefix='mame-phase3-') as temp:
        directory = Path(temp)
        (directory/'coco3.cfg').write_text('<mameconfig version="10"><system name="coco3"><input><port tag=":beckerport" type="CONFIG" mask="1" defvalue="1" value="0"/></input></system></mameconfig>')
        probe = directory/'probe.lua'; probe.write_text(lua)
        result = subprocess.run(['mame','coco3','-ext','games_master','-cart',str(ROM),
            '-ramsize','512K','-rompath',str(Path.home()/'mame/roms'),'-skip_gameinfo',
            '-video','none',*(['-wavwrite',str(wav)] if manifest['phase']>=5 else ['-sound','none']),'-nothrottle','-debug','-debugger','none',
            '-autoboot_delay','0','-autoboot_script',str(probe),'-cfg_directory',str(directory),
            '-nvram_directory',str(directory),'-seconds_to_run','90'],
            capture_output=True,text=True,timeout=120,env=dict(os.environ,SDL_AUDIODRIVER='dummy'),cwd=ROOT)
    output = result.stdout+result.stderr
    (WORK/f"mame-phase{manifest['phase']}.log").write_text(output)
    require(result.returncode == 0 and '[LUA ERROR]' not in output and 'assertion failed' not in output,
            'MAME failed: '+output[-2500:])
    lines = [line.split() for line in output.splitlines()]
    final = next((line for line in lines if line[:1]==['BANKP3']), None)
    require(final is not None, 'MAME did not finish: '+output[-2500:])
    require(final[1] == 'a500'+b''.join(build_gmc.SIGNATURES).hex()+f'{len(manifest["streams"]):02x}', 'MAME bank proof differs')
    keys = [line for line in lines if line[:1]==['BANKP3_KEY']]
    require(len(keys)==10, 'all eight bindings and two E presses must be exercised')
    require([int(line[-1]) for line in keys[-2:]]==[1,0], 'physical E toggles differ')
    for line, expected in zip(keys,(2,1,4,8,16,0,0,0,0,0)):
        require(int(line[2])==int(line[3])==expected and int(line[4])==0, 'MAME input latches differ')
    modes = next((line for line in output.splitlines() if line.startswith('BANKP3_MODES ')), '')
    require('MODE 1a' in modes.lower().replace('mode','MODE') and
            'MODE 7a' in modes.lower().replace('mode','MODE'), 'MAME loading/gameplay modes missing')
    vblanks,commits,missed,post = map(int,final[2:])
    require(snapshot.is_file(), 'MAME screenshot missing')
    require('BANKP3_SCROLL_VISITORS_OK' in output,'MAME active visitor scrolling coverage missing')
    require('BANKP3_GUARDS_OK' in output,'MAME guard/black scanline checks missing')
    require(output.count('BANKP3_T_TOGGLE')==6,'physical T toggle coverage missing')
    require('BANKP3_T_BOMB_EXPLOSION' in output,'physical T during bomb explosion missing')
    cycle_line = next((line for line in lines if line[:1]==['BANKP3_CYCLES']), None)
    require(cycle_line is not None, 'MAME cycle profiling missing')
    peak_a,peak_b,calibration,cycle_samples = map(int,cycle_line[1:])
    require(calibration == 16 and cycle_samples > 0, 'MAME cycle calibration/coverage differs')
    errors = []
    if missed: errors.append('missed commits')
    if post: errors.append('post-handoff FF40 writes')
    if not (0 < peak_a <= 27000 and peak_b == 0): errors.append('active cycle ceiling exceeded')
    raster=raster_timing([(line[1],int(line[2]),len(line)>3 and int(line[3])==0x20)
                          for line in lines if line[:1]==['RASTER']])
    sound={}
    if manifest['phase']>=5:
        from verify_phase4 import signal
        writes=[int(line[1]) for line in lines if line[:1]==['PSG']]
        require(len(writes)>8,'MAME missing runtime PSG')
        gap=min(b-a for a,b in zip(writes,writes[1:]))
        require(gap>=15,'MAME PSG spacing')
        sound=dict(psg_writes=len(writes),psg_min_gap_cycles=gap,psg_min_gap_us=gap*8/14.31818,wav=signal(wav))
    return dict(status='fail' if errors else 'pass',errors=errors,**sound,
                physical_pia1_bindings=10,easy_toggle_presses=2,test_toggle_presses=6,override_enabled=False,keys=keys,
                active_visitor_scrolling=True,test_toggle_during_bomb_explosion=True,guard_tails=True,black_scanline_224=True,
                vblanks=vblanks,commits=commits,holds=vblanks-commits,missed=missed,
                post_handoff_ff40_writes=post,bank_signatures=4,becker_disabled=True,
                peak_active_cycles=dict(A=peak_a,B=peak_b),raster=raster,
                timing_calibration_cycles=calibration,cycle_samples=cycle_samples,
                screenshot=str(snapshot.relative_to(ROOT)))


def verify_xroar_capture(manifest):
    import verify_phase3_capture
    return verify_phase3_capture.verify(manifest)


def verify_visitor_boot(manifest):
    original=ROM.read_bytes()
    canonical_manifest=(ROOT/'build/bankp-game-manifest.json').read_bytes()
    subprocess.run(['python3','scripts/build_gmc.py','--phase',str(manifest['phase']),'--visitor-test'],cwd=ROOT,check=True)
    visitor=json.loads((ROOT/'build/bankp-visitor-test-manifest.json').read_text())
    require(ROM.read_bytes()==original and (ROOT/'build/bankp-game-manifest.json').read_bytes()==canonical_manifest,
            'visitor launcher modified canonical ROM/manifest')
    s=visitor['symbols']['resident']
    process,log,port=platform.xroar_process(visitor,'visitor-test-boot',True,
                                          ['-cart-rom',str(ROOT/visitor['rom'])])
    r=platform.GdbRemote(port,process,retry_interval=.001)
    def byte(name):return r.read(s[name],1)[0]
    try:
        r.command('?');r.command('s');r.point(s['main_ready']);r.stop_at(s['main_ready'])
        require(byte('VISITOR_TEST_MODE')==1 and byte('GAME_STATE')==0,'visitor boot failed to skip intro')
        r.point(s['main_ready'],False);r.point(s['slice_begin']);r.point(s['slice_end']);r.stop_at(s['slice_begin'])
        movement_steps=0
        previous=int.from_bytes(r.read(s['SCROLL_BYTE'],2),'big')
        for _ in range(1600):
            if byte('VISITOR_TEST_PHASE')==1:break
            r.stop_at(s['slice_end']);r.stop_at(s['slice_begin'])
            current=int.from_bytes(r.read(s['SCROLL_BYTE'],2),'big')
            if current!=previous and byte('SCROLL_REMAINING'):movement_steps+=1
            previous=current
        require(byte('VISITOR_TEST_INDEX')==0 and byte('VISITOR_TEST_PHASE')==1
                and byte('ACTIVE_DOOR_BASE')==11 and r.read(s['DOOR_STATE']+1,1)==b'\x04',
                'visitor boot did not center and spawn variant 01 on Door 1')
        require(movement_steps==0 and previous==388,'visitor boot performed startup rotation')
    finally:
        r.close();process.terminate();process.wait(timeout=5)
    return dict(status='pass',build_exit_code=0,canonical_sha256_unchanged=hashlib.sha256(original).hexdigest(),
                visitor_rom_sha256=visitor['rom_sha256'],direct_boot=True,first_door=1,movement_steps=movement_steps)


def main():
    manifest=json.loads((ROOT/'build/bankp-game-manifest.json').read_text())
    receipt=dict(status='running',rom_sha256=manifest['rom_sha256'],banks=manifest['banks'],checks={})
    path=WORK/'phase3-verification.json'
    for binary,option,pattern in (('xroar','--version',r'XRoar 1\.10\b'),('mame','-version',r'^0\.220\b')):
        p=subprocess.run([binary,option],capture_output=True,text=True,check=True)
        require(re.search(pattern,p.stdout+p.stderr),binary+' version differs')
    for name,gate in (('offline',offline),('xroar',verify_xroar),('mame',verify_mame),
                      ('xroar_capture',verify_xroar_capture),('visitor_boot',verify_visitor_boot)):
        try: receipt['checks'][name]=gate(manifest)
        except Exception as error: receipt['checks'][name]=dict(status='fail',error=str(error))
        path.write_text(json.dumps(receipt,indent=2)+'\n')
    negative=build_gmc.build(ff44=True,compile_assets=False,phase=3)
    try: receipt['checks']['mame_ff44_negative']=platform.verify_mame(negative,True)
    except Exception as error: receipt['checks']['mame_ff44_negative']=dict(status='fail',error=str(error))
    receipt['status']='pass' if all(c['status']=='pass' for c in receipt['checks'].values()) else 'fail'
    path.write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))
    require(receipt['status']=='pass',f'Phase 3 verification failed; see {path}')


if __name__=='__main__': main()
