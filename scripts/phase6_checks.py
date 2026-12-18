"""Additional Phase 6 probes used by the shared integration gates."""
import json


def mame_menu(lua, symbols, work):
    for name in ('title','options'):
        (work/f'phase6-{name}-snap.png').unlink(missing_ok=True)
    injection = """
 if menu_tick<195 then
  menu_tick=menu_tick+1
  assert(p:read_u8(S.INPUT_OVERRIDE_EN)==0,'menu override')
  local card=p:read_u8(CARD_ADDRESS)
  if menu_tick==35 then
   assert(card==1,'cold title')
   m.screens[':rgb']:snapshot(TITLE_PATH)
  elseif menu_tick==85 then
   assert(card==2,'options')
   m.screens[':rgb']:snapshot(OPTIONS_PATH)
  elseif menu_tick==105 then
   assert(p:read_u8(OPTIONS_ADDRESS)==1,'difficulty unchanged')
  elseif menu_tick==145 then
   assert(card==1,'back to title')
  elseif menu_tick==185 then
   assert(card==5,'level select')
  end
  for _,k in ipairs(menu_keys) do
   if menu_tick==k[1] then key(':row3',k[2]):set_value(1) end
   if menu_tick==k[1]+3 then key(':row3',k[2]):set_value(0) end
  end
  return
 end
"""
    for name in ('title','options'):
        injection=injection.replace(name.upper()+'_PATH',json.dumps(str(work/f'phase6-{name}-snap.png')))
    injection=injection.replace('CARD_ADDRESS',str(symbols['P6_CARD'])).replace(
        'OPTIONS_ADDRESS',str(symbols['P6_OPTIONS']))
    return lua.replace('local snapshot_done=false','''local snapshot_done=false
local menu_tick=0
local menu_keys={{40,16},{47,128},{95,64},{108,32},{116,8},{126,128},{150,128},{189,128}}''').replace(
        ' -- Exercise physical',injection+' -- Exercise physical')


def verify_flow(m,verify_rankings):
    """Run a complete unassisted attract cycle before interrupt/option fixtures."""
    import re
    import verify_phase1 as platform
    import verify_phase3 as game
    require=platform.require
    s=m['symbols']['resident']
    opts=[]
    for name in ('timing_trace_start','timing_trace_end','slice_trace_start','slice_trace_end',
                 'p3_vblank_clocked','p3_timer_top_write','p3_timer_bottom_write'):
        opts.extend(['-trap',f'pc={s[name]:#x}','-trap-range','1-','-trap-trace-n','1'])
    for address in (0xff40,0xff41,0xffdf):
        opts.extend(['-trap',f'write={address:#x}','-trap-range','1-','-trap-trace-n','1'])
    proc,log,port=platform.xroar_process(m,'phase6-attract',True,opts)
    g=platform.GdbRemote(port,proc,retry_interval=.001)
    labels=[]
    def get(k,n=1):
        return int.from_bytes(g.read(s[k],n),'big')
    def put(k,v,n=1):
        g.write(s[k],v.to_bytes(n,'big'))
    def step(label,count=1):
        for _ in range(count):
            labels.append(label)
            g.stop_at(s['slice_end'])
            g.stop_at(s['slice_begin'])
    def press(key,label='menu'):
        put('INPUT_OVERRIDE_VAL',key)
        step(label)
        put('INPUT_OVERRIDE_VAL',0)
        step(label)
    def card(i):
        require(get('P6_CARD')==i,f'expected card {i} at {len(labels)}')
    def until(k,v,limit,label):
        for _ in range(limit):
            if get(k)==v:
                return
            step(label)
        raise RuntimeError(f'{label}: {k} never reached {v}')
    def guard():
        tail=platform.physical(g,7,1)
        require(tail==bytes(256)+bytes([165])*7936,'black line or guard damaged')
    try:
        g.command('?')
        g.point(s['main_ready'])
        g.stop_at(s['main_ready'])
        g.point(s['main_ready'],False)
        g.point(s['slice_begin'])
        g.point(s['slice_end'])
        g.stop_at(s['slice_begin'])
        card(1)
        guard()
        scenes=[]
        previous=None
        for frame in range(9600):
            state,lives=g.read(s['GAME_STATE'],2)
            scene=get('P6_CARD')
            index=scene,state,lives
            if index!=previous:
                scenes.append([frame,*index])
                previous=index
            if scene==1 and frame>500:
                break
            step({1:'title',5:'level',6:'rankings'}.get(scene,'demo' if state==0 else 'intro/hit'))
        require([r[1:3] for r in scenes]==[[1,7],[5,7],[0,6],[0,1],[0,0],[0,4],
                    [0,1],[0,0],[0,4],[0,1],[0,0],[0,4],[0,5],[6,7],[1,7]],str(scenes))
        require([r[0] for r in scenes][:3]==[0,456,851] and scenes[-2][0]==8917,'audit timing')
        guard()
        put('INPUT_OVERRIDE_EN',1)
        # Accelerate only the already verified idle holds for interrupt tests.
        for state in (7,6,1,0,4,5):
            put('P6_TIME',1,2)
            step('level')
            card(5)
            if state!=7:
                put('P6_TIME',1,2)
                step('intro/hit')
                if state in (4,5):
                    until('GAME_STATE',0,300,'intro/hit')
                    put('P6_TIME',m['symbols']['menu']['P6_EVENT0']-1,2)
                    step('intro/hit')
                    if state==5:
                        put('GAME_LIVES',1)
                        step('intro/hit',128)
                        put('P6_TIME',m['symbols']['menu']['P6_EVENT5']-1,2)
                until('GAME_STATE',state,350,'intro/hit')
            press(32)
            card(1)
            require(not get('P6_DEMO'),'interrupt left demo active')
        press(128)
        press(32)
        card(2)
        for i in range(9):
            press(2)
            press(128)
        require(g.read(s['P6_OPTIONS'],9)==bytes([1,1,1,1,1,0,1,2,1]),'option values')
        press(32)
        card(1)
        for n in (3,4):
            for _ in range(n-1):
                press(128)
            press(32)
            card(n)
            step('menu',28)
            press(32)
            card(1)
        # Disable only demo sounds, leaving live output at 100 percent.
        press(128)
        press(32)
        press(64)
        for _ in range(4):
            press(64)
        press(1)
        for _ in range(4):
            press(128)
        press(32)
        card(1)
        put('P6_TIME',1,2)
        step('title')
        put('P6_TIME',1,2)
        step('level')
        require(get('P6_SOUND_OFF')==1,'demo sound gate')
        step('muted demo',340)
        press(32)
        card(1)
        press(32)
        card(5)
        press(2)
        press(32)
        require([get(k) for k in ('GAME_STATE','GAME_ROUND','GAME_DIFFICULTY','GAME_LIVES',
                'DIP_OPTIONS','SCROLL_SPEED_OPT','EASY_MODE_OPT')]==[6,6,7,4,16,2,1],'handoff')
        until('GAME_STATE',0,350,'intro/hit')
        until('LIFECYCLE_PAINT',0,100,'intro/hit')
        # Distinct rows exercise the full backwards shift and all ten display slots.
        seeded=[bytes(map(int,f'{90000-i*1234:07d}'))+bytes([20+i])+bytes([67+i])*3+
                bytes([i, i%6, 9-i, 0, 0]) for i in range(10)]
        g.write(s['HIGH_SCORE_TABLE'],b''.join(seeded))
        for qualify in (True,False):
            if qualify:
                start=(get('VBLANK_COUNT',2)-13740)&65535
                put('P6_TIME',start,2)
            g.write(s['SCORE_DIGITS'],bytes([0,1,2,3,4,5,6]) if qualify else bytes(7))
            put('GAME_LIVES',1)
            put('TIME_UNITS',1)
            put('TIME_DIVIDER',127)
            until('GAME_STATE',5,400,'intro/hit')
            if qualify:
                seconds=((get('VBLANK_COUNT',2)-1-start)&65535)//60
                minutes,seconds=divmod(seconds,60)
                inserted=bytes(range(7))+bytes([6])+b'BAA'+bytes([minutes,*divmod(seconds,10),0,0])
            require(get('AUDIO_PENDING_MUSIC')==3,'game over music')
            until('P6_CARD',7 if qualify else 6,400,'game over')
            cache=g.read(s['HUD3_CACHE_A'],128)
            if qualify:
                press(2,'initials')
                until('P6_CARD',6,1810,'initials')
                require(g.read(s['HIGH_SCORE_TABLE']+8,3)==b'BAA','timer fallback')
            step('rankings',20)
            if qualify:
                ranking_pixels=verify_rankings(g,s,[inserted]+seeded[:9])
            press(32)
            card(1)
            require(g.read(s['HUD3_CACHE_A'],128)==cache,'menu damaged gameplay HUD cache')
            if qualify:
                press(32)
                press(32)
                until('GAME_STATE',0,350,'intro/hit')
                until('LIFECYCLE_PAINT',0,100,'intro/hit')
        guard()
        counts={k:get(k,2) for k in ('VBLANK_COUNT','HOLD_COUNT','COMMIT_COUNT','MISSED_COMMIT_COUNT','AUDIO_TICKS')}
        counts['intentional_holds']=counts['HOLD_COUNT']-counts['MISSED_COMMIT_COUNT']
        counts['skipped_work']=counts['VBLANK_COUNT']-1-len(labels)
        require(counts['AUDIO_TICKS']==len(labels) and not counts['skipped_work'] and
                not counts['MISSED_COMMIT_COUNT'] and
                counts['HOLD_COUNT']+counts['COMMIT_COUNT']==counts['VBLANK_COUNT'],str(counts))
    finally:
        g.close()
        proc.terminate()
        proc.wait(timeout=5)
    kinds={s['p3_vblank_clocked']:'V',s['p3_timer_top_write']:'T',s['p3_timer_bottom_write']:'B'}
    ticks=0
    starts,ends,events,psg=[],[],[],[]
    handoff=False
    for pc,op,a,dt in re.findall(r'^(\w{4})\|\s+(\w+)\s+.*?\ba=(\w\w).*?\bdt=(\d+)$',log.read_text(),re.M):
        ticks+=int(dt)
        pc=int(pc,16)
        if op=='b7ffdf' and 768<=pc<1280:
            handoff=True
        if not handoff:
            continue
        require(not op.endswith('ff40'),'bank switch after handoff')
        if op=='b7ff41':
            psg.append(ticks)
            require(labels[len(starts)-1]!='muted demo','muted demo wrote PSG')
        if pc in kinds:
            events.append((kinds[pc],ticks/8,int(a,16)==32))
        if pc==s['timing_trace_start']:
            calibration=ticks
        if pc==s['timing_trace_end']:
            require(ticks-calibration==128,'cycle calibration')
        if pc==s['slice_trace_start']:
            starts.append(ticks)
        if pc==s['slice_trace_end']:
            ends.append(ticks)
    require(len(starts)==len(ends)==len(labels),'trace coverage')
    peaks={}
    for label,a,b in zip(labels,starts,ends):
        peaks[label]=max(peaks.get(label,0),(b-a)/8)
    gap=min(b-a for a,b in zip(psg,psg[1:]))/14.31818
    require(max(peaks.values())<=27000 and gap>=8,str((peaks,gap)))
    return dict(status='pass',scenes=scenes,counts=counts,peak_active_cycles=peaks,
                raster=game.raster_timing(events),psg_min_gap_us=gap,psg_writes=len(psg),
                muted_demo_writes=0,post_handoff_ff40_writes=0,black_scanline_224=True,
                ranking_pixels=ranking_pixels,hud_cache_unchanged=True,
                guard_tails=True,options=9,interrupts=6,initials_timeout=True,nonqualifying=True)
