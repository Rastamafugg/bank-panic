#!/usr/bin/env python3
"""Qualify the integrated cartridge against the Phase 3 art and Phase 4 captures."""
import json
import os
import re
import socket
import subprocess
import wave

import build_gmc
import compile_phase4_audio as audio
import phase5_assets
import verify_phase1 as platform
import verify_phase3 as game
from verify_phase4 import mix, signal

ROOT, WORK, ROM = platform.ROOT, platform.WORK, platform.ROM
require = platform.require
RECEIPT = WORK/'phase5-verification.json'


def offline(m):
    result = game.offline(m)
    raw = {s['page']:(WORK/(s['name']+'.raw')).read_bytes() for s in m['streams']}
    catalog = json.loads((build_gmc.PHASE3_ASSETS/'compile-manifest.json').read_text())
    pages = {p['physical_page']:game.reference_page(p['file']) for p in catalog['pages']}
    cache = m['runtime_sprite_cache']
    oracle = phase5_assets.poses(catalog,pages,cache['slots'])
    # Decode the ROM records independently of the palette/delta selector.
    rebuilt = {}
    for p in phase5_assets.STAGING:
        if p not in raw:
            break
        b = raw[p]
        pos = 0
        while b[pos]:
            page,hi,lo,parent,x,y = b[pos:pos+6]
            pos += 6
            palette = b[pos:pos+16]
            mask = b[pos+16:pos+352]
            pos += 352
            offset = x*256+y-8192
            source = rebuilt.get((parent&63,offset//2688*2688),bytes(2688))
            out = bytearray()
            for i in range(2688):
                v = source[i] if parent<128 else phase5_assets.SWAP[source[i//24*24+23-i%24]]
                v = palette[v>>4]*16+palette[v&15]
                if mask[i//8] & (128>>(i%8)):
                    v ^= b[pos]
                    pos += 1
                out.append(v)
            rebuilt[page,hi*256+lo-40960] = bytes(out)
    for i,expected in enumerate(oracle):
        require(rebuilt[cache['pages'][i//3],i%3*2688]==expected,f'pose slot {i}')
    for y,(p,o) in enumerate(m['strip_rows']):
        data=(build_gmc.ASSETS/f'hallway_strip_p{y//15:02}.bin').read_bytes()
        require(raw[p][o:o+544]==data[y%15*544:y%15*544+544],f'hallway row {y}')
    for p,end in [(28,8192),(29,7168),(44,8192),(45,8192),(46,8192),(47,0x1760),(39,4096)]:
        require(raw[p][:end]==pages[p][:end],f'visual page {p}')
    require(raw[22][:0x14d6]==pages[0][:0x14d6],'effects differ')
    for i in range(4):
        chrome=(build_gmc.ASSETS/f'gameplay_chrome_p{i}.bin').read_bytes()
        require(chrome==(raw[36+i] if i in (0,3) else raw[17]),'chrome differs')
    cues,streams=audio.compile_audio()
    require(cues==m['audio'] and len(cues['cues'])==23,'capture catalog differs')
    require((raw[18]+raw[19])[:cues['raw']]==b''.join(v[1] for v in streams.values()),'stream mismatch')
    occupied=sum(b['bytes'] for b in m['banks'])
    result.update(occupied=occupied,free=63488-occupied,net_saved_vs_phase3=63476-occupied,
                  ram_pages=m['ram_pages'],audio_cues=23,raw_bytes=cues['raw'],sprites=len(cache['slots']),
                  unique_poses=len(rebuilt),hallway_rows=len(m['strip_rows']),pixel_mismatches=0)
    return result


def live(m):
    """Compare every register write and shadow through a real hallway loop."""
    s=m['symbols']['resident']
    _,refs=audio.references()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    pcm=WORK/f"phase{m['phase']}-pcm.raw"
    log=WORK/f"phase{m['phase']}-audio.log"
    cmd=['xroar','-ui','null','-machine','coco3','-ram','512','-ram-init','random',
         '-cart-type','gmc','-cart-rom',str(ROM),'-cart-autorun','-gdb','-gdb-ip','127.0.0.1',
         '-gdb-port',str(port),'-trace-timing','-ao','sdl','-ao-format','s16le','-ao-rate','48000',
         '-ao-channels','2','-ratelimit']
    for a in (0xff01,0xff03,0xff23,0xff40,0xff41,0xffdf):
        cmd.extend(['-trap',f'write={a:#x}','-trap-range','1-','-trap-trace-n','1'])
    for name in ('slice_trace_start','slice_trace_end','timing_trace_start','timing_trace_end'):
        cmd.extend(['-trap',f'pc={s[name]:#x}','-trap-range','1-','-trap-trace-n','1'])
    with log.open('wb') as f:
        proc=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,
            env=dict(os.environ,SDL_AUDIODRIVER='disk',SDL_DISKAUDIOFILE=str(pcm)))
    g=platform.GdbRemote(port,proc)
    def byte(k):
        return g.read(s[k],1)[0]
    def put(k,v):
        g.write(s[k],bytes([v]))
    def request(kind,cue):
        put('AUDIO_PENDING_'+kind,cue)
        key='AUDIO_'+kind+'_SEQUENCE'
        put(key,(byte(key)+1)%256)
    def frame():
        g.stop_at(s['slice_end'])
        g.stop_at(s['slice_begin'])
    expected=[]
    steals=returns=0
    previous=[-1]*4
    try:
        g.connection.settimeout(100)
        g.command('?')
        g.point(s['main_ready'])
        g.stop_at(s['main_ready'])
        require(byte('AUDIO_PENDING_SFX')==15,'missing boot HERO request')
        put('INPUT_OVERRIDE_EN',1)
        g.point(s['main_ready'],False)
        g.point(s['slice_begin'])
        g.point(s['slice_end'])
        g.stop_at(s['slice_begin'])
        if m['phase']==6:
            for key in (32,0,32):
                put('INPUT_OVERRIDE_VAL',key)
                frame()
            put('INPUT_OVERRIDE_VAL',0)
        else:
            frame()
        require(g.read(0x93,11)==refs[15][0],'HERO was not consumed')
        for _ in range(400):
            if not byte('GAME_STATE') and not byte('LIFECYCLE_PAINT') and byte('P3_HUD_READY'):
                break
            frame()
        else:
            raise RuntimeError('hallway did not start')
        put('INPUT_OVERRIDE_VAL',4)
        frame()
        require(byte('AUDIO_PENDING_SFX')==5 and int.from_bytes(g.read(s['SHOT_COUNT'],2),'big')>0,
                'shot did not reach the mixer')
        put('INPUT_OVERRIDE_VAL',0)
        put('ANIMATION_FREEZE',1)
        request('MUSIC',254)
        frame()
        old=g.read(s['AUDIO_OUTPUT'],11)
        require(all(old[i]&15==15 for i in (2,5,8,10)),'stop did not silence voices')
        start=int.from_bytes(g.read(s['AUDIO_TICKS'],2),'big')
        # The first step starts all four tracks during fast actor-overlap scroll.
        put('SCROLL_SPEED_OPT',2)
        put('SCROLL_REMAINING',36)
        put('SCROLL_PACE',1)
        put('SCROLL_DIR',1)
        for i in range(12):
            door=s['DOOR_STATE']+24*i
            g.write(door+1,bytes([2,200,96,19+i%3]))
            g.write(door+15,bytes([13]))
        schedule={0:{0:0,1:5,2:16,3:13},150:{1:12,2:14,3:19},340:{1:5},560:{1:17},810:{1:6}}
        active={}
        for tick in range(len(refs[0])+48):
            if tick==18:
                put('INPUT_OVERRIDE_VAL',0)
            for track,cue in schedule.get(tick,{}).items():
                active[track]=(cue,tick)
                if tick==150 and track>1:
                    continue  # explosion fans out in the real runtime
                if track<2:
                    request(('MUSIC','SFX')[track],cue)
                else:
                    put(('AUDIO_EVENT','AUDIO_ALARM')[track-2],cue)
            states=[None]*4
            for track,(cue,begin) in active.items():
                n=tick-begin
                if not cue and n>=len(refs[0]):
                    n+=18-len(refs[0])
                if n<len(refs[cue]):
                    states[track]=refs[cue][n]
            old,writes,owners=mix(states,old)
            expected.append(writes)
            steals+=sum(x==0 and y>0 for x,y in zip(previous,owners))
            returns+=sum(x>0 and y==0 for x,y in zip(previous,owners))
            previous=owners
            frame()
            if tick==0:
                require(byte('SCROLL_REMAINING')==34,'simultaneous scroll did not move')
            actual=g.read(s['AUDIO_OUTPUT'],11)
            require(actual==old,f'PSG shadow at {tick}: {actual.hex()} vs {old.hex()}')
        require(steals and returns,'no stolen or restored voices')
        require(g.read(s['MISSED_COMMIT_COUNT'],2)==bytes(2),'audio run missed a commit')
        for _ in range(60):
            frame()
    finally:
        g.close()
        proc.terminate()
        proc.wait(timeout=5)
    trace=log.read_text()
    require('16-bit signed little-endian, stereo, 48000Hz' in trace,'SDL WAV format')
    path=WORK/f"phase{m['phase']}-xroar.wav"
    with wave.open(str(path),'wb') as w:
        w.setparams((2,2,48000,0,'NONE',''))
        w.writeframes(pcm.read_bytes())
    pattern=r'^(\w{4})\|\s+(\w+)\s+.*?\ba=(\w\w) b=(\w\w).*?\bdt=(\d+)$'
    ticks=0
    starts,ends,actual,psg,boot=[],[],[],[],[]
    handoff=False
    for pc,op,a,b,dt in re.findall(pattern,trace,re.M):
        ticks+=int(dt)
        pc=int(pc,16)
        if op=='b7ffdf' and 768<=pc<1280:
            handoff=True
        require(not (handoff and op.endswith('ff40')),'live bank write')
        if not handoff and 0xc000<=pc<0xc100:
            boot.append((op,int(b if op.startswith('f7') else a,16)))
        if op=='b7ff41':
            psg.append(ticks)
            if handoff:
                actual[-1].append(int(a,16))
        if handoff and pc==s['timing_trace_start']:
            calibration=ticks
        if handoff and pc==s['timing_trace_end']:
            require(ticks-calibration==128,'cycle calibration')
        if handoff and pc==s['slice_trace_start']:
            starts.append(ticks)
            actual.append(bytearray())
        if handoff and pc==s['slice_trace_end']:
            ends.append(ticks)
    mute=[('b7ff41',v) for v in (159,191,223,255)]
    require(boot==[('b7ff01',52),('f7ff03',60),('b7ff23',52)]+mute+[('b7ff23',60)]+mute,'PIA/mute order')
    for i,writes in enumerate(expected):
        require(actual[start+i]==writes,f'redundant/missing PSG write at tick {i}')
    gap=min(b-a for a,b in zip(psg,psg[1:]))/8
    cycles=[(b-a)/8 for a,b in zip(starts,ends)]
    require(gap>=15 and max(cycles)<=27000,f'PSG gap {gap}, peak {max(cycles)}')
    return dict(status='pass',wav=signal(path),loop_start=18,seam_ticks=48,steals=steals,
                same_tick_returns=returns,exact_register_ticks=len(expected),psg_writes=len(psg),
                min_gap_cycles=gap,min_gap_us=gap*8/14.31818,peak_active_cycles=max(cycles),
                simultaneous_music_shot_hit_alarm_scroll_cycles=cycles[start],
                explosion_cycles=cycles[start+150],post_handoff_ff40_writes=0)


def overlap(m):
    """Retrigger four voices on every fast scroll step over shutters and bags."""
    s=m['symbols']['resident']
    opts=[]
    for k in ('timing_trace_start','timing_trace_end','slice_trace_start','slice_trace_end',
              'p3_vblank_clocked','p3_timer_top_write','p3_timer_bottom_write'):
        opts.extend(['-trap',f'pc={s[k]:#x}','-trap-range','1-','-trap-trace-n','1'])
    for a in (0xff40,0xff41,0xffdf):
        opts.extend(['-trap',f'write={a:#x}','-trap-range','1-','-trap-trace-n','1'])
    proc,log,port=platform.xroar_process(m,'phase5-overlap',True,opts)
    g=platform.GdbRemote(port,proc)
    def byte(key):
        return g.read(s[key],1)[0]
    def setbyte(key,value):
        g.write(s[key],bytes([value]))
    def frame():
        g.stop_at(s['slice_end'])
        g.stop_at(s['slice_begin'])
    cases={}
    try:
        g.command('?')
        g.point(s['main_ready'])
        g.stop_at(s['main_ready'])
        g.point(s['main_ready'],False)
        g.point(s['slice_begin'])
        g.point(s['slice_end'])
        g.stop_at(s['slice_begin'])
        setbyte('INPUT_OVERRIDE_EN',1)
        if m['phase']==6:
            for key in (32,0,32,0):
                setbyte('INPUT_OVERRIDE_VAL',key)
                frame()
        for _ in range(400):
            if not byte('GAME_STATE') and not byte('LIFECYCLE_PAINT') and byte('P3_HUD_READY'):
                break
            frame()
        else:
            raise RuntimeError('game did not reach hallway')
        setbyte('ANIMATION_FREEZE',1)
        setbyte('SCROLL_SPEED_OPT',2)
        setbyte('INPUT_OVERRIDE_VAL',2)
        before=g.read(0xffa2,2)
        for i in range(12):
            door=s['DOOR_STATE']+i*24
            g.write(door+1,bytes([4,200,96,19+i%3,0,200,1]))
            g.write(door+15,bytes([3]))
        for tick in range(54):
            n=int.from_bytes(g.read(s['AUDIO_TICKS'],2),'big')
            for key,cue in [('MUSIC',0),('SFX',5)]:
                setbyte('AUDIO_PENDING_'+key,cue)
                seq='AUDIO_'+key+'_SEQUENCE'
                setbyte(seq,(byte(seq)+1)%256)
            setbyte('AUDIO_ALARM',13)
            setbyte('AUDIO_EVENT',16)
            frame()
            require(byte('SCROLL_REMAINING')==34-2*(tick%18),'scroll step skipped')
            require(g.read(0xffa2,2)==before and byte('GIME_PAR')==56 and
                    g.read(0xffa4,1)==bytes([22]) and g.read(0xffa7,1)==bytes([63]),'MMU restore')
            for i,cue in enumerate((0,5,16,13)):
                addr=int.from_bytes(g.read(128+16*i,2),'big')
                entry=m['audio']['cues'][cue]
                require(entry['address']<addr<entry['address']+entry['raw'],'track did not start')
            cases[n]=byte('SLIVER_LEFT')
        require(g.read(s['MISSED_COMMIT_COUNT'],2)==bytes(2),'missed stress commit')
        setbyte('INPUT_OVERRIDE_VAL',0)
        for _ in range(70):
            frame()
    finally:
        g.close()
        proc.terminate()
        proc.wait(timeout=5)
    ticks=0
    starts,ends,psg,events=[],[],[],[]
    kinds={s['p3_vblank_clocked']:'V',s['p3_timer_top_write']:'T',s['p3_timer_bottom_write']:'B'}
    handoff=False
    for pc,op,a,dt in re.findall(r'^(\w{4})\|\s+(\w+)\s+.*?\ba=(\w\w).*?\bdt=(\d+)$',log.read_text(),re.M):
        ticks+=int(dt)
        pc=int(pc,16)
        if op=='b7ffdf' and 768<=pc<1280:
            handoff=True
        if op=='b7ff41':
            psg.append(ticks)
        if not handoff:
            continue
        require(not op.endswith('ff40'),'bank switch in overlap')
        if pc in kinds:
            events.append((kinds[pc],ticks/8,int(a,16)==32))
        if pc==s['timing_trace_start']:
            calibration=ticks
        if pc==s['timing_trace_end']:
            require(ticks-calibration==128,'overlap calibration')
        if pc==s['slice_trace_start']:
            starts.append(ticks)
        if pc==s['slice_trace_end']:
            ends.append(ticks)
    costs=[(ends[n]-starts[n])/8 for n in cases]
    actor=[(ends[n]-starts[n])/8 for n,x in cases.items() if x<24]
    gap=min(b-a for a,b in zip(psg,psg[1:]))/8
    require(len(actor)==36 and max(costs)<=27000 and gap>=15,f'overlap {len(actor)} peak {max(costs)} gap {gap}')
    return dict(status='pass',simultaneous_starts=len(cases),actor_steps=len(actor),peak_active_cycles=max(costs),
                actor_peak=max(actor),raster=game.raster_timing(events),min_gap_cycles=gap,missed_commits=0,
                post_handoff_ff40_writes=0,mmu_restored=True)


def visitor(m):
    before=RECEIPT.read_bytes() if RECEIPT.exists() else None
    result=game.verify_visitor_boot(m)
    if before is not None:
        require(RECEIPT.read_bytes()==before,'visitor changed receipt')
    return result


def negative(m):
    return platform.verify_mame(build_gmc.build(ff44=True,compile_assets=False,phase=5),True)


def main():
    manifest=json.loads((ROOT/'build/bankp-game-manifest.json').read_text())
    require(manifest['phase']==5,'not Phase 5')
    receipt=dict(status='running',rom_sha256=manifest['rom_sha256'],banks=manifest['banks'],checks={})
    for binary,option,pattern in (('xroar','--version',r'XRoar 1\.10\b'),('mame','-version',r'^0\.220\b')):
        p=subprocess.run([binary,option],capture_output=True,text=True,check=True)
        require(re.search(pattern,p.stdout+p.stderr),binary+' version differs')
    for name,gate in [('offline',offline),('mame',game.verify_mame),('xroar',game.verify_xroar),
                      ('audio',live),('overlap',overlap),('visitor',visitor),('mame_ff44_negative',negative)]:
        try:
            receipt['checks'][name]=gate(manifest)
        except Exception as exc:
            receipt['checks'][name]=dict(status='fail',error=str(exc))
        RECEIPT.write_text(json.dumps(receipt,indent=2)+'\n')
        print(name,receipt['checks'][name]['status'],flush=True)
    receipt['status']='pass' if all(c['status']=='pass' for c in receipt['checks'].values()) else 'fail'
    RECEIPT.write_text(json.dumps(receipt,indent=2)+'\n')
    require(receipt['status']=='pass',f'integrated verification failed: {RECEIPT}')


if __name__=='__main__':
    main()
