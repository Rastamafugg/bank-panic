#!/usr/bin/env python3
"""Fail-closed Phase 2 gates: native ROM, live XRoar buffers and MAME keys."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import build_gmc
import compile_phase2_assets as assets
import gmc_zx0
import verify_phase1 as platform

ROOT, WORK, ROM = platform.ROOT, platform.WORK, platform.ROM
require = platform.require


def offline(manifest):
    original = ROM.read_bytes()
    require(manifest.get('phase') == 2, 'expected Phase 2 manifest')
    require(len(original) == 65536, 'ROM must be 65,536 bytes')
    require(hashlib.sha256(original).hexdigest() == manifest['rom_sha256'], 'ROM hash differs')
    build_gmc.build(phase=2, compile_assets=False)
    require(original == ROM.read_bytes(), 'deterministic rebuild differs')
    for segment in manifest['segments']:
        require(segment['offset']+segment['bytes'] <= 0x3E00, 'bank ceiling exceeded')
    require(len({original[b*16384+0x1FFE:b*16384+0x2000] for b in range(4)}) == 4,
            'bank signatures not distinct')
    for stream in manifest['streams']:
        start = stream['bank']*16384+stream['offset']
        require(gmc_zx0.decompress_zx0(original[start:start+stream['bytes']], 8192) ==
                (WORK / (stream['name']+'.raw')).read_bytes(), 'ZX0 round-trip differs')
    pages = {s['page'] for s in manifest['streams']}
    require(set(range(0x14, 0x1A)) | {0x1C} <= pages, 'Phase 2 graphics pages missing')
    # Color 11 is red in the source GIME palette. The five selected ROM cells
    # place its two-pixel bar successively in rows 1/2, 4/5, 7/8, 10/11, 13/14.
    warning_art = assets.Design().hud['warnings']
    for step,index in enumerate((8,14,18,20,22)):
        cell = warning_art[index]
        pixels = bytes.fromhex(cell['pixels'])
        rows = [y for y in range(16) if 11 in pixels[y*16:(y+1)*16]]
        require(rows == [1+step*3,2+step*3], 'warning red-bar source rows differ')
    require(11 not in bytes.fromhex(warning_art[0]['pixels']), 'idle warning contains red')
    return dict(status='pass', deterministic_builds=2, rom_bytes=65536,
                bank_signatures=4, zx0_round_trips=len(manifest['streams']))


def verify_xroar(manifest):
    s, ls = (manifest['symbols'][key] for key in ('resident', 'loader'))
    # Keep cold autorun at real-time speed so debugger attachment precedes
    # the one-shot loading-screen breakpoint, even on fast hosts.
    options = ['-ratelimit']
    options += ['-trap', f'pc={ls["loading_visible"]:#x}', '-trap-range', '1-', '-trap-trace-n', '1']
    for address in (0xFF01, 0xFF03, 0xFF23, 0xFF40, 0xFF41, 0xFF99, 0xFFDF):
        options += ['-trap', f'write={address:#x}', '-trap-trace-n', '1']
    for name in ('slice_trace_start', 'slice_trace_end', 'timing_trace_start', 'timing_trace_end'):
        options += ['-trap', f'pc={s[name]:#x}', '-trap-range', '1-', '-trap-trace-n', '1']
    process, log, port = platform.xroar_process(manifest, 'phase2', True, options)
    # The null audio backend can reach stream 3 within the shared client's
    # default 50 ms retry interval. Attach before the one-shot loading event.
    r = platform.GdbRemote(port, process, retry_interval=0.001)
    samples, snapshots, errors = [], [], []
    sample_context = []
    catalog = json.loads((build_gmc.PHASE2_ASSETS / 'compile-manifest.json').read_text())
    pose_names = [p['id'] for p in catalog['sprites']]
    state = [{} for _ in range(12)]
    deposits, warnings = [False]*12, [0]*12
    counts = {}
    try:
        r.command('?')
        # XRoar must complete one instruction before its PC breakpoint list
        # becomes effective after the initial asynchronous GDB connection.
        require(r.command('s').startswith(('S', 'T')), 'initial debugger step did not stop')
        initial_registers = r.registers()
        print(f'XRoar attach PC=${initial_registers["pc"]:04X}, streams={r.read(s["BOOT_STREAMS"],1)[0]}', flush=True)
        print('XRoar Phase 2: awaiting loading screen', flush=True)
        r.point(ls['loading_visible'])
        r.stop_at(ls['loading_visible'])
        print('XRoar Phase 2: loading pixels', flush=True)
        require(platform.physical(r, 4, 3) ==
                (build_gmc.ASSETS/'loading_fb.bin').read_bytes(), 'live loading framebuffer differs')
        require(bytes(v & 63 for v in r.read(0xFFB0,16)) ==
                (build_gmc.ASSETS/'gime_palette.bin').read_bytes(), 'loading palette differs')
        r.point(ls['loading_visible'], False)
        r.point(ls['boot_handoff'])
        r.stop_at(ls['boot_handoff'])
        print('XRoar Phase 2: RAM handoff', flush=True)
        for page,name in ((0x3E,'resident'),(0x3F,'core')):
            require(platform.physical(r,page,1) == (WORK/(name+'.raw')).read_bytes(),
                    f'{name} RAM identity differs')
        r.point(ls['boot_handoff'], False)
        r.point(s['main_ready'])
        r.stop_at(s['main_ready'])
        print('XRoar Phase 2: runtime ready', flush=True)
        proof = b'\xA5\x00'+b''.join(build_gmc.SIGNATURES)+bytes([len(manifest['streams'])])
        require(r.read(0, 11) == proof, 'cold autorun boot signatures/count differ')
        r.point(s['main_ready'], False)
        r.write(s['INPUT_OVERRIDE_EN'], b'\1')
        r.write(s['ANIMATION_FREEZE'], b'\1')
        r.point(s['slice_begin'])
        r.point(s['slice_end'])
        r.stop_at(s['slice_begin'])

        def byte(name): return r.read(s[name], 1)[0]
        def word(name): return int.from_bytes(r.read(s[name], 2), 'big')

        def check(owner, scroll, label):
            actual = platform.physical(r, owner, 4)
            active = [(((scroll+12)//36+i) % 12)+1 for i in range(3)]
            expected = assets.render_phase2_reference_fb(scroll, state,
                dict(active_doors=active, deposits=deposits, warnings=warnings))
            mismatch = sum(a != b for a,b in zip(actual[:28800], expected))
            snapshots.append(dict(scenario=label, owner=owner, scroll_byte=scroll,
                                  compared_bytes=28800, mismatches=mismatch))
            require(mismatch == 0, f'{label}: owner {owner}, scroll {scroll}: {mismatch} framebuffer bytes differ')
            require(actual[28800:] == bytes([0xA5 if owner == 0 else 0x5A])*3968, 'guard tail damaged')
            require(actual[28672:28800] == bytes(128), 'scanline 224 damaged')

        def frame(label, compare=True, live=False):
            nonlocal state, deposits, warnings
            owner = byte('BACK_OWNER')
            while True:
                moving = bool(byte('SCROLLING')) if byte('COMP_STAGE') else bool(
                    (byte('INPUT_OVERRIDE_VAL') & 3) or
                    word('OWNER_SCROLL_A' if owner == 0 else 'OWNER_SCROLL_B') != word('SCROLL_BYTE'))
                sample_context.append(dict(stage=byte('COMP_STAGE'), door=byte('COMP_DOOR_IDX'),
                    layer_pass=byte('COMP_PASS'), band=byte('COMP_BAND'), scenario=label))
                samples.append((owner, 'scrolling' if moving else 'stationary'))
                r.stop_at(s['slice_end'])
                ready = byte('FRAME_READY')
                if ready and live:
                    data = r.read(s['DOOR_STATE'], 288)
                    state = []
                    for i in range(12):
                        visitor, shutter = data[i*24+4], data[i*24+15]
                        if shutter in (0,12): state.append({})
                        elif visitor: state.append(dict(visitor=pose_names[visitor], shutter=pose_names[shutter]))
                        else: state.append(dict(shutter=pose_names[shutter]))
                    deposits = [bool(data[i*24+7]) for i in range(12)]
                    warnings = [data[i*24+16] for i in range(12)]
                if ready and compare:
                    check(owner, word('DRAW_SCROLL'), label)
                r.stop_at(s['slice_begin'])
                if ready:
                    require(byte('FRONT_OWNER') == owner, f'{label}: front/back did not flip: expected {owner}, got {byte("FRONT_OWNER")}; misses={word("MISSED_COMMIT_COUNT")}')
                    print(f'XRoar {label}: owner {owner}, scroll {word("DRAW_SCROLL")}', flush=True)
                    return

        require(word('SCROLL_BYTE') == 424 and byte('ACTIVE_DOOR_BASE') == 0,
                'initial centered 1/2/3 detent differs')
        require(byte('SCROLL_SPEED_OPT') == 1, 'default scroll speed must be ARCADE')
        check(0, 424, 'initial')
        check(4, 424, 'initial')
        for _ in range(4): frame('stationary-idle')
        require(word('HOLD_COUNT') <= 1, 'stationary idle held a frame')

        def install(scroll, poses, phase, hud=True):
            nonlocal state, deposits, warnings
            require(byte('COMP_STAGE') == 0, 'scenario must begin at transaction boundary')
            r.write(s['SCROLL_BYTE'], scroll.to_bytes(2, 'big'))
            r.write(s['SCROLL_REMAINING'], b'\0')
            data = bytearray(r.read(s['DOOR_STATE'], 288))
            state = []
            for i in range(12):
                visitor, shutter = poses[i]
                data[i*24+4], data[i*24+15] = visitor, shutter
                data[i*24+1] = 0
                data[i*24+7] = (i+phase) % 2 if hud else 0
                data[i*24+16] = (i+phase) % 24 if hud else 0
                if shutter in (0, 12): state.append({})
                elif visitor: state.append(dict(visitor=pose_names[visitor], shutter=pose_names[shutter]))
                else: state.append(dict(shutter=pose_names[shutter]))
            deposits = [bool(data[i*24+7]) for i in range(12)]
            warnings = [data[i*24+16] for i in range(12)]
            r.write(s['DOOR_STATE'], data)

        mixed = [(14+i % 10, 13) for i in range(12)]
        for scroll in (430, 431, 0, 1, 0, 431, 430):
            install(scroll, mixed, scroll % 24)
            frame('wrap-clipped')
            frame('wrap-clipped')
        # Release after the first commit: every speed must finish the full pitch
        # without input, cross the seam, and stay on the exact centered detent.
        speed_measurements = []
        for speed, expected in enumerate((72,36,18)):
            for direction, seed, mask in ((1,424,2), (-1,28,1)):
                install(seed, [(0,0)]*12, 0, False)
                frame('speed-seed'); frame('speed-seed')
                r.write(s['SCROLL_SPEED_OPT'], bytes([speed]))
                start = word('VBLANK_COUNT')
                r.write(s['INPUT_OVERRIDE_VAL'], bytes([mask]))
                frame(f'speed-{speed}-{direction}')
                require(byte('SCROLL_REMAINING') > 0, 'first step consumed an entire door')
                r.write(s['INPUT_OVERRIDE_VAL'], b'\0')
                while byte('SCROLL_REMAINING'):
                    frame(f'released-glide-{speed}-{direction}')
                refreshes = (word('VBLANK_COUNT')-start) & 65535
                target = (seed+direction*36) % 432
                require(word('SCROLL_BYTE') == target and (target+8)%36 == 0,
                        'release stopped outside the centered detent')
                require(refreshes == expected, f'speed {speed}: {refreshes} refreshes, expected {expected}')
                speed_measurements.append(dict(speed=('LOW','ARCADE','HIGH')[speed],
                    direction=direction,refreshes_per_door=refreshes,start=seed,stop=target))
                frame('detent-settled'); frame('detent-settled')
                require(word('SCROLL_BYTE') == target, 'released scroll did not stop')
        for shutter in range(1, 13):
            install(11, [(14+i % 10, shutter) for i in range(12)], shutter)
            frame('shutter-stage'); frame('shutter-stage')
        for pose in range(14, 24):
            install(0, [(14+(pose-14+i) % 10, 13) for i in range(12)], pose)
            frame('visitor-pose'); frame('visitor-pose')
        install(0, [(0,0)]*12, 0, False)
        frame('closed-restore'); frame('closed-restore')
        # Real action, live warning progression and automatic open/visitor/close.
        install(424, [(0,0)]*12, 0, False)
        frame('warning-seed'); frame('warning-seed')
        r.write(s['ANIMATION_FREEZE'], b'\0')
        r.write(s['INPUT_OVERRIDE_VAL'], b'\x1C')
        frame('warning-trigger', live=True)
        r.write(s['INPUT_OVERRIDE_VAL'], b'\0')
        seen = {owner:{i:[] for i in range(3)} for owner in (0,4)}
        opened, visitors, closed = set(), set(), set()
        for _ in range(180):
            frame('warning-live', live=True)
            owner = byte('FRONT_OWNER')
            data = r.read(s['DOOR_STATE'], 288)
            for i in range(3):
                value = data[i*24+16]
                if not seen[owner][i] or seen[owner][i][-1] != value: seen[owner][i].append(value)
            if data[15]: opened.add(owner)
            if data[4] >= 14: visitors.add(owner)
            if all(data[i*24+1] == data[i*24+16] == 0 for i in range(3)): closed.add(owner)
            if len(closed) == 2: break
        for owner in (0,4):
            for i in range(3):
                require(seen[owner][i] == [8,14,18,20,22,0],
                        f'owner {owner}, door {i}: warning descent differs: {seen[owner][i]}')
        require(opened == visitors == closed == {0,4}, 'warning lifecycle not visible in both buffers')
        warning_verification = dict(sequence=[8,14,18,20,22,0],owners=seen,
                                    automatic_open=True,visitor=True,closed_restore=True)
        r.write(s['ANIMATION_FREEZE'], b'\1')
        # One latch supplies simultaneous held direction and action press edges.
        r.write(s['ANIMATION_FREEZE'], b'\0')
        before = [r.read(s['DOOR_STATE']+i*24+7, 1)[0] for i in range(12)]
        r.write(s['INPUT_OVERRIDE_VAL'], b'\x1E')
        frame('scroll-plus-actions', live=True)
        require(byte('INPUT_HELD') == 0x1E, 'simultaneous direction/action latch differs')
        after = [r.read(s['DOOR_STATE']+i*24+7, 1)[0] for i in range(12)]
        require(sum(a != b for a,b in zip(before,after)) == 3, 'action did not toggle three deposits')
        counts = {name: word(name) for name in ('VBLANK_COUNT','COMMIT_COUNT','HOLD_COUNT','MISSED_COMMIT_COUNT')}
    finally:
        r.close(); process.terminate(); process.wait(timeout=5)
    records, ticks = [], 0
    pattern = re.compile(r'^([0-9a-f]{4})\|\s+([0-9a-f]+)\s+.*?\ba=([0-9a-f]{2})\s+b=([0-9a-f]{2}).*?\bdt=(\d+)$', re.M)
    for pc, op, a, b, dt in pattern.findall(log.read_text()):
        ticks += int(dt)
        records.append((int(pc,16), op, int(a,16), int(b,16), ticks))
    calibration = {pc:t for pc,op,a,b,t in records if pc in (s['timing_trace_start'],s['timing_trace_end'])}
    require(calibration[s['timing_trace_end']]-calibration[s['timing_trace_start']] == 128, 'timing calibration differs')
    starts = [v[4] for v in records if v[0] == s['slice_trace_start']]
    ends = [v[4] for v in records if v[0] == s['slice_trace_end']]
    require(len(starts) == len(ends) == len(samples), 'slice timing coverage differs')
    peaks = {kind:{'A':0,'B':0} for kind in ('stationary','scrolling')}
    for start,end,(owner,kind) in zip(starts,ends,samples):
        key = 'A' if owner == 0 else 'B'
        peaks[kind][key] = max(peaks[kind][key], (end-start)/8)
    worst = sorted(zip(((end-start)/8 for start,end in zip(starts,ends)), sample_context),
                   key=lambda item: item[0], reverse=True)[:8]
    print('XRoar peak refresh contexts:', worst, flush=True)
    if max(v for group in peaks.values() for v in group.values()) > 27000:
        errors.append('active cycle ceiling exceeded')
    if counts['MISSED_COMMIT_COUNT'] != 0: errors.append('missed VBLANK commits')
    modes = [v[2] for v in records if v[1] == 'b7ff99']
    require(0x1A in modes and 0x7A in modes, 'loading/gameplay mode writes missing')
    handoff = [i for i,v in enumerate(records) if v[1] == 'b7ffdf']
    require(handoff, 'TY=1 handoff missing')
    require(not any(v[1].endswith('ff40') for v in records[handoff[-1]+1:]), 'post-handoff FF40 write')
    for address,expected in (('ff01',0x30),('ff03',0x38),('ff23',0x38)):
        writes = [v[2] for v in records[handoff[-1]+1:] if v[1]=='b7'+address]
        require(all(value & 0x3B == expected for value in writes), 'PIA audio routing bits changed at '+address)
    psg = [v for v in records if v[1] == 'b7ff41'][-8:]
    require([v[2] for v in psg] == [0x9F,0xBF,0xDF,0xFF]*2, 'PSG mute sequence differs')
    gap = min(b[4]-a[4] for a,b in zip(psg,psg[1:]))/14.31818
    require(gap >= 8, 'PSG mute gap below 8 microseconds')
    return dict(status='fail' if errors else 'pass', errors=errors,
                cold_autorun=True, loading_compared_bytes=24576, resident_core_identity=True,
                bank_signatures=4, modes=[0x1A,0x7A],
                post_handoff_ff40_writes=0, pia_audio_routing_preserved=True,
                psg_min_gap_us=gap, counts=counts,
                event_ticks_per_fast_cycle=8, peak_active_cycles=peaks,
                frame_comparisons=len(snapshots), compared_bytes=len(snapshots)*28800,
                centered_detents=dict(initial=424,initial_active_doors=[1,2,3],
                    formula='(d*36-8)%432',release_glide_both_directions=True),
                scroll_speeds=speed_measurements, warning_descent=warning_verification,
                mismatched_bytes=sum(v['mismatches'] for v in snapshots), snapshots=snapshots)


def verify_mame(manifest):
    s = manifest['symbols']['resident']
    names = ('RUNTIME_READY','INPUT_OVERRIDE_EN','INPUT_PHYSICAL','INPUT_HELD',
             'SCROLL_BYTE','DOOR_STATE','VBLANK_COUNT','COMMIT_COUNT','MISSED_COMMIT_COUNT','SCROLL_SPEED_OPT',
             'slice_trace_start','slice_trace_end','timing_trace_start','timing_trace_end','BACK_OWNER','SCROLL_REMAINING')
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
cpu:debug():bpset(S.slice_trace_start,'1',string.format('temp1=totalcycles; temp2=b@0x%x; g',S.BACK_OWNER))
cpu:debug():bpset(S.slice_trace_end,'1','printf "ACTIVE %d %d",temp2,totalcycles-temp1; g')
cpu:debug():bpset(S.timing_trace_start,'1','temp3=totalcycles; g')
cpu:debug():bpset(S.timing_trace_end,'1','printf "CALIB %d",totalcycles-temp3; g')
local function key(port,mask)
 for _,field in pairs(m:ioport().ports[port].fields) do
  if field.mask==mask then return field end
 end
 error('missing key '..port..'/'..mask)
end
local keys={{':row3',64,2},{':row3',32,1},{':row0',2,4},{':row2',8,8},{':row0',16,16},
 {':row4',2,0},{':row4',4,0},{':row4',8,0}}
local step,stage,frames=0,0,0
local handoff,post,cursor=false,0,0
local modes={}
local peak_a,peak_b,calibration,cycle_samples=0,0,0,0
local saw_visitor,saw_shutter=false,false
local initial_scroll,before_deposits=0,0
local function deposits()
 local total=0
 for i=0,11 do total=total+p:read_u8(S.DOOR_STATE+i*24+7) end
 return total
end
local function record()
 local data=''
 for i=0,11 do
  data=data..string.format('%02x%02x%02x',p:read_u8(S.DOOR_STATE+i*24+1),
   p:read_u8(S.DOOR_STATE+i*24+15),p:read_u8(S.DOOR_STATE+i*24+7))
 end
 print('BANKP2_KEY',step,p:read_u8(S.INPUT_PHYSICAL),p:read_u8(S.INPUT_HELD),
  p:read_u8(S.INPUT_OVERRIDE_EN),p:read_u16(S.SCROLL_BYTE),deposits(),data,p:read_u8(S.SCROLL_SPEED_OPT))
end
emu.register_frame_done(function()
 local c=dbg.consolelog
 while cursor<#c do
  cursor=cursor+1
  local line=c[cursor]
  if line=='HANDOFF' then handoff=true
  elseif line=='BANK' and handoff then post=post+1
  elseif line:sub(1,5)=='MODE ' then modes[#modes+1]=line end
  local owner,cycles=line:match('^ACTIVE (%d+) (%d+)$')
  if owner then
   cycles=tonumber(cycles);cycle_samples=cycle_samples+1
   if tonumber(owner)==0 then peak_a=math.max(peak_a,cycles) else peak_b=math.max(peak_b,cycles) end
  end
  local calibrated=line:match('^CALIB (%d+)$')
  if calibrated then calibration=tonumber(calibrated) end
 end
 if p:read_u8(S.RUNTIME_READY)~=0xa5 then return end
 for i=0,11 do
  if p:read_u8(S.DOOR_STATE+i*24+4)>=14 then saw_visitor=true end
  if p:read_u8(S.DOOR_STATE+i*24+15)>0 then saw_shutter=true end
 end
 assert(p:read_u8(S.INPUT_OVERRIDE_EN)==0,'override enabled during physical keyboard test')
 if step==0 then
  if p:read_u16(S.VBLANK_COUNT)<120 then return end
  print('BANKP2_IDLE',p:read_u16(S.VBLANK_COUNT),p:read_u16(S.COMMIT_COUNT),p:read_u16(S.MISSED_COMMIT_COUNT))
  step=1;stage=0;frames=0
  initial_scroll=p:read_u16(S.SCROLL_BYTE);before_deposits=deposits()
  key(keys[step][1],keys[step][2]):set_value(1)
  return
 end
 frames=frames+1
 if stage==0 then
  if frames<60 then return end
  assert(p:read_u8(S.INPUT_PHYSICAL)==keys[step][3],'physical keyboard mask mismatch')
  if step<=2 then assert(p:read_u16(S.SCROLL_BYTE)~=initial_scroll,'held arrow did not scroll')
  elseif step<=5 then assert(deposits()~=before_deposits,'door action did not change deposits')
  else assert(p:read_u8(S.SCROLL_SPEED_OPT)==step-6,'number key did not select speed') end
  record()
  key(keys[step][1],keys[step][2]):set_value(0)
  stage=1;frames=0
  return
 end
 if frames<60 then return end
 assert(p:read_u8(S.INPUT_PHYSICAL)==0,'physical key release stuck')
 if step<=2 then
  assert(p:read_u8(S.SCROLL_REMAINING)==0 and (p:read_u16(S.SCROLL_BYTE)+8)%36==0,
   'physical arrow release did not settle at a centered detent')
 end
 if step==#keys then
  local proof=''
  for a=0,10 do proof=proof..string.format('%02x',p:read_u8(a)) end
  print('BANKP2',proof,p:read_u16(S.VBLANK_COUNT),p:read_u16(S.COMMIT_COUNT),p:read_u16(S.MISSED_COMMIT_COUNT),post)
  print('BANKP2_MODES '..table.concat(modes,';'))
  print('BANKP2_CYCLES',peak_a,peak_b,calibration,cycle_samples)
  assert(handoff,'no handoff')
  assert(saw_visitor and saw_shutter,'physical door action did not animate shutter/visitor')
  m.screens[':rgb']:snapshot(SNAPSHOT)
  m:exit()
  return
 end
 step=step+1;stage=0;frames=0
 initial_scroll=p:read_u16(S.SCROLL_BYTE);before_deposits=deposits()
 key(keys[step][1],keys[step][2]):set_value(1)
end)
'''
    snapshot = WORK / 'phase2-mame-snap.png'
    snapshot.unlink(missing_ok=True)
    lua = lua.replace('SNAPSHOT', json.dumps(str(snapshot)))
    with tempfile.TemporaryDirectory(dir=WORK, prefix='mame-phase2-') as temp:
        directory = Path(temp)
        (directory/'coco3h.cfg').write_text('<mameconfig version="10"><system name="coco3h"><input><port tag=":beckerport" type="CONFIG" mask="1" defvalue="1" value="0"/></input></system></mameconfig>')
        probe = directory/'probe.lua'; probe.write_text(lua)
        result = subprocess.run(['mame','coco3h','-ext','games_master','-cart',str(ROM),
            '-ramsize','512K','-rompath',str(Path.home()/'mame/roms'),'-skip_gameinfo',
            '-video','none','-sound','none','-nothrottle','-debug','-debugger','none',
            '-autoboot_delay','0','-autoboot_script',str(probe),'-cfg_directory',str(directory),
            '-nvram_directory',str(directory),'-seconds_to_run','45'],
            capture_output=True,text=True,timeout=90,env=dict(os.environ,SDL_AUDIODRIVER='dummy'),cwd=ROOT)
    output = result.stdout+result.stderr
    (WORK/'mame-phase2.log').write_text(output)
    require(result.returncode == 0 and '[LUA ERROR]' not in output and 'assertion failed' not in output,
            'MAME failed: '+output[-2500:])
    lines = [line.split() for line in output.splitlines()]
    final = next((line for line in lines if line[:1]==['BANKP2']), None)
    require(final is not None, 'MAME did not finish: '+output[-2500:])
    require(final[1] == 'a500'+b''.join(build_gmc.SIGNATURES).hex()+f'{len(manifest["streams"]):02x}', 'MAME bank proof differs')
    keys = [line for line in lines if line[:1]==['BANKP2_KEY']]
    require(len(keys)==8, 'all eight keyboard bindings must be exercised')
    for line, expected in zip(keys,(2,1,4,8,16,0,0,0)):
        require(int(line[2])==int(line[3])==expected and int(line[4])==0, 'MAME input latches differ')
    modes = next((line for line in output.splitlines() if line.startswith('BANKP2_MODES ')), '')
    require('MODE 1a' in modes.lower().replace('mode','MODE') and
            'MODE 7a' in modes.lower().replace('mode','MODE'), 'MAME loading/gameplay modes missing')
    vblanks,commits,missed,post = map(int,final[2:])
    require(snapshot.is_file(), 'MAME screenshot missing')
    cycle_line = next((line for line in lines if line[:1]==['BANKP2_CYCLES']), None)
    require(cycle_line is not None, 'MAME cycle profiling missing')
    peak_a,peak_b,calibration,cycle_samples = map(int,cycle_line[1:])
    require(calibration == 16 and cycle_samples > 0, 'MAME cycle calibration/coverage differs')
    errors = []
    if missed: errors.append('missed commits')
    if post: errors.append('post-handoff FF40 writes')
    if not (0 < peak_a <= 27000 and 0 < peak_b <= 27000): errors.append('active cycle ceiling exceeded')
    return dict(status='fail' if errors else 'pass',errors=errors,
                physical_pia1_bindings=8,override_enabled=False,keys=keys,
                vblanks=vblanks,commits=commits,missed=missed,
                post_handoff_ff40_writes=post,bank_signatures=4,becker_disabled=True,
                peak_active_cycles=dict(A=peak_a,B=peak_b),
                timing_calibration_cycles=calibration,cycle_samples=cycle_samples,
                screenshot=str(snapshot.relative_to(ROOT)))


def main():
    manifest = json.loads((ROOT / 'build/bankp-game-manifest.json').read_text())
    receipt = dict(status='running', rom_sha256=manifest['rom_sha256'], banks=manifest['banks'], checks={})
    path = WORK / 'phase2-verification.json'
    try:
        for binary, option, pattern in (('xroar','--version',r'XRoar 1\.10\b'),
                                         ('mame','-version',r'^0\.220\b')):
            result = subprocess.run([binary,option], capture_output=True,text=True,check=True)
            require(re.search(pattern,result.stdout+result.stderr), f'{binary} version differs')
        for name, gate in (('offline',offline), ('xroar',verify_xroar), ('mame',verify_mame)):
            try:
                receipt['checks'][name] = gate(manifest)
            except Exception as error:
                receipt['checks'][name] = dict(status='fail',error=str(error))
            path.write_text(json.dumps(receipt,indent=2)+'\n')
        negative = build_gmc.build(ff44=True, compile_assets=False, phase=2)
        try:
            receipt['checks']['mame_ff44_negative'] = platform.verify_mame(negative, True)
        except Exception as error:
            receipt['checks']['mame_ff44_negative'] = dict(status='fail',error=str(error))
        receipt['status'] = 'pass' if all(c['status']=='pass' for c in receipt['checks'].values()) else 'fail'
    finally:
        path.write_text(json.dumps(receipt,indent=2)+'\n')
    summary = json.loads(json.dumps(receipt))
    if 'xroar' in summary['checks']:
        summary['checks']['xroar'].pop('snapshots',None)
    print(json.dumps(summary,indent=2))
    require(receipt['status']=='pass', f'Phase 2 verification failed; see {path}')


if __name__ == '__main__':
    main()
