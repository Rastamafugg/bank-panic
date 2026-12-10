#!/usr/bin/env python3
"""Capture isolated Bank Panic SN76489 writes with WSL MAME 0.220.

Run in WSL: python3 scripts/capture_cues.py
ROMs default to ~/mame/roms. Raw debugger logs stay in ignored build/.
The RAM harness calls the unchanged ROM start/update routines at video cadence.
"""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HZ = 15468480 / (3 * 264 * 320)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def lua_source(out, cap):
    return r'''
local m=manager:machine(); local cpu=m.devices[':maincpu']; local s=cpu.spaces.program
local dbg=m:debugger(); local out=assert(io.open('@@OUT@@','w'))
local frame,cursor,id,start=0,0,-1,0; local seen={}; local pending=false
cpu:debug():wpset(cpu.spaces.io,'w',0,3,'(temp0=totalcycles)|1','printf "P %X %X %X %X",temp0,frame,wpaddr,wpdata;g')
local function bytes(a,t) for i,v in ipairs(t) do s:write_u8(a+i-1,v) end end
local function drain()
 local con=dbg.consolelog
 for i=cursor+1,#con do if con[i] and con[i]:match('^P ') then out:write(con[i],'\n') end end
 cursor=#con
end
local function begin()
 id=id+1
 if id>22 then out:close();m:exit();return end
 s:write_u8(0xe001,0x10);s:write_u8(0xe003,0);cpu.spaces.io:write_u8(7,0)
 cpu.state.SP.value=0xeff0
 -- DI; CALL stop_all; LD A,id; LD DE,0; LD C,0; CALL start; JP park.
 bytes(0xe800,{0xf3,0xcd,0xf3,0xda,0x3e,id,0x11,0,0,0x0e,0,0xcd,4,0xda,0xc3,0x40,0xe8})
 bytes(0xe840,{0xc3,0x40,0xe8});bytes(0xe850,{0xcd,0x6b,0xdb,0xc3,0x40,0xe8})
 -- Stop writes establish silence but are excluded from cue events.
 out:write(string.format('BEGIN %d %d\n',id,frame));start=frame;seen={};pending=true
 cpu.state.PC.value=0xe800
end
emu.register_frame_done(function()
 frame=frame+1;drain()
 if frame==180 then begin();return end
 if id<0 or id>22 then return end
 local elapsed=frame-start
 local active=false;local state={}
 for slot=0,8 do
  local a=0xe240+slot*17
  if s:read_u8(a)>=128 then active=true end
  for j=0,16 do state[#state+1]=string.char(s:read_u8(a+j)) end
 end
 local key=table.concat(state);local loop=active and seen[key]~=nil and elapsed>4
 if elapsed>=@@CAP@@ or loop or (elapsed>4 and not active) then
  out:write(string.format('END %d %d %s %d\n',id,frame,loop and 'loop' or (active and 'capped' or 'completed'),seen[key] or -1))
  begin()
 else
  if not pending then seen[key]=frame end
  pending=false;cpu.state.PC.value=0xe850
 end
end)
'''.replace('@@OUT@@', out.as_posix()).replace('@@CAP@@', str(cap))

def analyze(events):
    regs=[[0,15,0,15,0,15,0,15] for _ in range(3)]
    latch=[0]*3; used=set(); peak_t=peak_n=peak_all=0; chip_peak=[0]*3
    for cycle,frame,chip,value in events:
        if value & 128:
            r=(value>>4)&7;latch[chip]=r
            if r%2 or r==6: regs[chip][r]=value&15
            else: regs[chip][r]=(regs[chip][r]&0x3f0)|(value&15)
        else:
            r=latch[chip]
            if r%2 or r==6: regs[chip][r]=value&15
            else: regs[chip][r]=(regs[chip][r]&15)|((value&63)<<4)
        tones=noises=0
        for c in range(3):
            active=[k for k in range(4) if regs[c][2*k+1]<15]
            chip_peak[c]=max(chip_peak[c],len(active))
            for k in active: used.add((c,k))
            tones+=sum(k<3 for k in active);noises+=int(3 in active)
        peak_t=max(peak_t,tones);peak_n=max(peak_n,noises);peak_all=max(peak_all,tones+noises)
    return dict(active_chips=sorted({c for c,k in used}),active_channels=[dict(chip=c,channel=('noise' if k==3 else f'tone{k}')) for c,k in sorted(used)],peak_active_tones=peak_t,peak_active_noise=peak_n,peak_active_total=peak_all,peak_active_per_chip=chip_peak)

def package(raw, destination):
    catalog=json.loads((destination/'cue-catalog.json').read_text())
    cases=[];current=None
    for line in raw.read_text().splitlines():
        if line.startswith('BEGIN '):
            _,i,f=line.split();current=dict(id=int(i),start=int(f),events=[])
        elif line.startswith('P ') and current is not None:
            cycle,frame,chip,value=(int(v,16) for v in line.split()[1:])
            current['events'].append((cycle,frame,chip,value))
        elif line.startswith('END '):
            _,i,f,status,repeat=line.split();assert int(i)==current['id']
            # stop_all runs before DA04 and emits 42 writes (14 per chip).
            # These writes reset the hardware to muted state and are useful as
            # a standalone replay preamble; retain and explicitly identify them.
            events=current.pop('events');assert events, f'Empty cue {i}'
            baseline=events[0][0]
            # MAME debugger's screen frame counter and frame_done callbacks
            # have distinct origins. Normalize each stream to its first write.
            frame_origin=events[0][1]
            payload='frame\tcycle\tchip\tbyte\tkind\n'+''.join(f'{fr-frame_origin}\t{cy-baseline}\t{ch}\t{v:02X}\t{"latch" if v&128 else "data"}\n' for cy,fr,ch,v in events)
            data=payload.encode();folder=destination/f'cue-{int(i):02x}';folder.mkdir(parents=True,exist_ok=True)
            compressed=gzip.compress(data,mtime=0);(folder/'events.tsv.gz').write_bytes(compressed)
            item=dict(id=int(i),name=catalog['cues'][int(i)]['name'],duration_frames=int(f)-current['start'],termination=status,loop_start_frame=(int(repeat)-current['start'] if status=='loop' else None),write_count=len(events),events=f'cue-{int(i):02x}/events.tsv.gz',sha256=sha(compressed),uncompressed_sha256=sha(data),reset_preamble_writes=42,**analyze(events))
            item['cue_write_count']=len(events)-42
            item['debugger_frame_origin']=frame_origin
            item['cpu_cycle_origin']=baseline
            assert item['cue_write_count']>0, f'No sequencer output for cue {i}'
            (folder/'metadata.json').write_text(json.dumps(item,indent=2)+'\n');cases.append(item);current=None
    assert len(cases)==23 and all(c['termination']!='capped' for c in cases)
    conflicts=[]
    music=cases[0]
    for c in cases[1:]:
        t=music['peak_active_tones']+c['peak_active_tones'];n=music['peak_active_noise']+c['peak_active_noise']
        conflicts.append(dict(cue_id=c['id'],sum_individual_peak_tones=t,sum_individual_peak_noise=n,exceeds_gmc_capacity=t>3 or n>1,kind='capacity upper bound; relative phase not simulated',shared_arcade_chips=sorted(set(music['active_chips'])&set(c['active_chips']))))
    manifest=dict(schema='bankp-audio-manifest-v1',driver='bankp',mame_version='0.220',frame_rate_hz=HZ,cpu_clock_hz=2578080,method='Original ROM DA04 and DB6B; A=ID DE=0 C=0; NMI disabled, foreground parked in RAM; DB6B invoked once per video frame. DA F3 resets and silences all chips before each cue.',timestamp='Relative CPU cycle, exact debugger totalcycles; frame is MAME debugger video frame relative to BEGIN.',loop_detection='Repeated complete 153-byte sequencer state after startup, with active voice; stored interval includes first repetition.',captures=cases,gmc_voice_reduction=dict(capacity=dict(tones=3,noise=1),music_sfx_capacity_bounds=conflicts,strategy=['Keep three logical music voices, but release the quietest/lowest-priority voice during critical player-shot, hit, bomb, or unfair effects.','Preserve attack transients and noise for gunshots/explosions; noise has a separate arbiter, with lethal/bomb effects above ambience.','Treat round-start, clear, game-over and EXTRA jingles as music replacements, not additive effects.','Merge only identical tone period/envelope streams; serialize remaining deposit/hat/tally effects or steal a music voice, restoring its current logical state afterward.'],limits='Peak counts measure non-muted PSG attenuation registers, not perceptual loudness. Pair bounds sum isolated peaks and do not prove exact worst-case timing overlap; same-chip ROM contexts can replace one another.'))
    provenance_path = raw.parent/'provenance.json'
    if provenance_path.exists():
        manifest['provenance'] = json.loads(provenance_path.read_text())
    manifest['raw_trace_sha256'] = sha(raw.read_bytes())
    manifest['timestamp'] = 'Frame and CPU cycle relative to the first reset-preamble write, from debugger screen frame and totalcycles. Frame_done callback numbering has a different origin and is used only for duration/loop intervals.'
    manifest['packaging_script_sha256'] = sha(Path(__file__).read_bytes())
    manifest['gmc_voice_reduction']['bomb_explosion'] = dict(
        simultaneous_cue_ids=[12,14,19],
        isolated_peak_sum=dict(tones=6,noise=3),
        limit='Capacity upper bound from isolated captures; native caller 221D-223B starts all three layers.')
    (destination/'audio-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(f'Captured {len(cases)} cues; {sum(c["write_count"] for c in cases)} writes; {sum(c["termination"]=="loop" for c in cases)} loops')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--mame',default='mame');parser.add_argument('--rompath',type=Path,default=Path.home()/'mame/roms');parser.add_argument('--cap-frames',type=int,default=7200);parser.add_argument('--package-only',action='store_true');args=parser.parse_args()
    out=ROOT/'build/audio-capture';out.mkdir(parents=True,exist_ok=True);raw=out/'events.log'
    if not args.package_only:
        version = subprocess.check_output([args.mame, '-version'], text=True).strip()
        archive = args.rompath/'bankp.zip'
        if not archive.is_file():
            raise FileNotFoundError(archive)
        provenance = dict(mame_version=version, rom_archive_sha256=sha(archive.read_bytes()),
                          capture_script_sha256=sha(Path(__file__).read_bytes()))
        program = ROOT/'build/bankp-re/maincpu.bin'
        if program.exists():
            provenance['maincpu_program_sha256'] = sha(program.read_bytes())
        (out/'provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
        script=out/'capture.lua';script.write_text(lua_source(raw,args.cap_frames))
        with tempfile.TemporaryDirectory() as cfg:
            cmd=[args.mame,'bankp','-noreadconfig','-rompath',str(args.rompath),'-skip_gameinfo','-nothrottle','-video','none','-sound','none','-debug','-debugger','none','-autoboot_delay','0','-autoboot_script',str(script),'-cfg_directory',cfg,'-nvram_directory',cfg,'-seconds_to_run','2900']
            process=subprocess.run(cmd,capture_output=True,text=True,timeout=240,env=dict(os.environ,SDL_AUDIODRIVER='dummy'))
        log=process.stdout+process.stderr;(out/'mame.log').write_text(log)
        if process.returncode or '[LUA ERROR]' in log: raise RuntimeError(log[-3000:])
    package(raw,ROOT/'assets/arcade/audio')

if __name__=='__main__':main()
