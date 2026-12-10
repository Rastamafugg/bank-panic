#!/usr/bin/env python3
"""Analyze MAME 0.220 Bank Panic evidence without publishing ROM or full traces.

Run under WSL: python3 scripts/analyze_bankp_logic.py
Capture from build/bankp-re with probe_bankp_arcade.lua first. Pillow is required.
Raw frames are 8192 bytes: E000-EFFF work RAM followed by F000-FFFF VRAM.
This is an evidence inventory, not a claim that every game mechanic is decoded.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import mmap
from pathlib import Path
import re
import shutil

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
HZ = 61.034091
SCENES = {
    0x0242: 'attract-or-credit-reset', 0x0372: 'title-or-game-dispatch',
    0x8613: 'title-setup', 0xCAE2: 'title-animation', 0x039E: 'player-initialization',
    0x040B: 'level-select', 0xC5FF: 'level-select-draw',
    0x0431: 'round-start-setup', 0x045F: 'life-restart-setup',
    0x0535: 'extra-completion', 0x0553: 'round-clear',
    0x0604: 'life-lost-variant-0604', 0x0615: 'life-lost-variant-0615',
    0x0632: 'life-lost-variant-0632', 0x0652: 'time-expired',
    0x06C0: 'last-life-game-over', 0xBD67: 'high-score-qualification',
}
KEY_RAM = {
    'E000': 'scheduler_task_index', 'E001': 'mode_and_input_flags',
    'E002': 'subsystem_flags', 'E003': 'port_07_shadow',
    'E006': 'normalized_input', 'E007': 'DIP_shadow', 'E027': 'credits',
    'E02D': 'demo_and_subsystem_flags', 'E047': 'scroll_shadow',
    'E09A': 'demo_pair_remaining_frames', 'E0A0': 'lives',
    'E0A1': 'difficulty_table_level', 'E0A4': 'life_loss_index',
    'E0A5': 'extra_time_units', 'E0A6': 'extra_time_divider',
    'E0A7': 'extra_life_threshold_index', 'E0A8': 'elapsed_time_divider',
    'E0AC': 'displayed_round', 'E0AD': 'difficulty_wrap_index',
    'E0B0': 'door_count', 'E0CC': 'distinct_deposit_door_count',
    'E0CD': 'total_deposits',
}
CAPTURES = [
    ('attract-title', 'attract', 480, 'Title/logo with SEGA and money bag'),
    ('attract-level-select', 'attract', 840, 'Levels 1/3/6, selection bonuses and extra-life thresholds'),
    ('attract-player-ready', 'attract', 1200, 'Sheriff introduction before demo'),
    ('attract-game-start', 'attract', 1320, 'GAME START, round 01, lives and next extra point'),
    ('attract-hallway', 'attract', 1560, 'Active three-door hallway and all twelve HUD door indicators'),
    ('attract-unfair', 'attract', 2640, 'UNFAIR judgment on a robber'),
    ('attract-life-lost', 'attract', 3360, 'Sheriff covered by hat stack after life loss'),
    ('attract-game-start-two-lives', 'attract', 3720, 'Round restart with two lives'),
    ('attract-bonus-hat-boy', 'attract', 4800, 'BONUS 400 and hat-stack visitor'),
    ('attract-hat-stack', 'attract', 6600, 'Hat stack at door 10'),
    ('attract-customer-and-robber', 'attract', 7680, 'Two open adjacent doors, customer and green robber'),
    ('attract-game-over', 'attract', 9000, 'GAME OVER after three demo lives'),
    ('credit-push-start', 'credit', 300, 'Credited PUSH START screen'),
    ('level-select', 'idle', 390, 'Credited level selection'),
    ('player-ready', 'idle', 750, 'Credited sheriff introduction'),
    ('game-start', 'idle', 1110, 'Credited round 01 game-start card'),
    ('hallway', 'idle', 1470, 'Credited active hallway'),
    ('customer-deposit', 'idle', 1830, 'Customer with deposit'),
    ('red-robber', 'idle', 2550, 'Red robber with reaction-time display'),
    ('player-hit', 'idle', 2910, 'Life lost, sheriff and hats'),
    ('green-robber', 'idle', 4410, 'Green visitor and BONUS 1000 display'),
    ('blue-visitor', 'idle', 4530, 'Blue visitor carrying money bags'),
    ('hat-boy', 'idle', 5430, 'Numbered visitor, hat-boy classification unverified'),
    ('game-over', 'idle', 9090, 'Credited GAME OVER message'),
    ('initials-entry', 'idle', 9390, 'BEST SCORE ten-row table with active TIME countdown'),
    ('high-score-table', 'idle', 11220, 'BEST SCORE after initials countdown'),
    ('round-clear-doors', 'clear', 2055, 'Round completion animation at all three visible doors'),
    ('round-clear-bonus-tally', 'clear', 2295, 'DOLLARS 600PTS and BONUS counting'),
    ('round-clear-bonus-total', 'clear', 2535, 'Completed round bonus tally'),
    ('round-two-start', 'clear', 2655, 'GAME START round 02'),
    ('extra-completion', 'extra', 2055, 'CONGRATULATION EXTRA BY 1 PLAY PRESENT'),
    ('extra-bonus-tally', 'extra', 2175, 'EXTRA 20000-point award counting down'),
    ('extra-bonus-finish', 'extra', 2535, 'EXTRA tally near completion'),
    ('extra-four-lives', 'extra', 2655, 'Following round starts with four lives'),
    ('level-six-select', 'level6', 300, 'Natural button 3 selects level 6'),
    ('level-six-start', 'level6', 840, 'GAME START round 06'),
    ('level-six-two-visitors', 'level6', 1920, 'Adjacent blue and red visitors'),
    ('level-six-initials', 'level6', 5970, 'BEST SCORE at level 6'),
    ('scroll-wrap', 'play', 1710, 'Hallway movement through doors 10, 11 and 12'),
    ('time-expired', 'play', 8430, 'EXTRA TIME depleted'),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


class Trace:
    def __init__(self, path):
        self.file = path.open('rb')
        self.data = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
        assert len(self.data) % 8192 == 0, path
        self.frames = len(self.data) // 8192

    def frame(self, n):
        assert 1 <= n <= self.frames
        return self.data[(n-1)*8192:n*8192]


def read_events(path):
    result = []
    for line in path.read_text().splitlines():
        match = re.match(r'(\d+)\s+(PORT|SCENE|CUE)\s+([0-9A-F ]+)', line)
        if match:
            result.append((int(match[1]), match[2], [int(x, 16) for x in match[3].split()]))
    return result


def state(frame):
    result = {label: frame[int(a, 16)-0xE000] for a, label in KEY_RAM.items()}
    result['demo_pair_pointer'] = int.from_bytes(frame[0x98:0x9a], 'little')
    result['elapsed_ticks'] = int.from_bytes(frame[0xa9:0xab], 'little')
    result['score_digits_p1'] = list(frame[0x0a:0x11])
    result['high_score_digits'] = list(frame[0x18:0x1f])
    result['deposit_counts_x12'] = list(frame[0xce:0xda])
    result['door_records_x12'] = [list(frame[0x2e0+i*24:0x2e0+(i+1)*24]) for i in range(12)]
    result['visible_visitor_records_x3'] = [list(frame[0x460+i*32:0x480+i*32]) for i in range(3)]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, default=ROOT/'build/bankp-re')
    parser.add_argument('--snapshots', type=Path, default=Path('/home/rastamafugg/.mame/snap'))
    args = parser.parse_args()
    raw = args.evidence
    target = ROOT/'assets/arcade'
    rom = (raw/'maincpu.bin').read_bytes()
    traces = {p.stem: Trace(p) for p in raw.glob('*.bin') if p.stem != 'maincpu'}
    events = {name: read_events(raw/(name+'-ports.tsv')) for name in traces}
    runs = {}
    for name, trace in traces.items():
        ports = collections.Counter(e[2][0] & 255 for e in events[name] if e[1]=='PORT')
        runs[name] = {'frames': trace.frames, 'trace_sha256': digest(trace.data),
                      'port_write_counts': {f'0x{k:02X}': v for k,v in sorted(ports.items())},
                      'events_sha256': digest((raw/(name+'-ports.tsv')).read_bytes())}
        runs[name]['method'] = {
            'attract':'Fresh reset; no player input or RAM writes; Demo Sounds on.',
            'silent':'Fresh reset; no player input or RAM writes; Demo Sounds DIP user_value=0.',
            'idle':'Coin frames180-182; Start1 frames210-214; no subsequent controls.',
            'credit':'Coin frames180-182; no Start1.',
            'level6':'Coin/start as idle; shoot-right frames300-302 naturally selects level6.',
            'play':'Coin/start; alternating movement each600 frames, brief firing pulses every30 frames.',
            'clear':'Coin/start; frame1800 deposit counters and scheduler task0 injected; see probe.',
            'extra':'Coin/start; frame1800 EXTRA count and scheduler task0 injected; see probe.',
            'rare':'Diagnostic difficulty/task injection at1200 did not sustain intended round16; excluded from screen inventory and mechanics claims.',
        }.get(name,'See probe script.')
        # Frame-by-frame hashes and complete RAM stay in ignored build/.
        with (raw/(name+'-frame-hashes.tsv')).open('w') as out:
            out.write('frame\twork_ram_sha256\tvram_sha256\n')
            for n in range(1, trace.frames+1):
                frame = trace.frame(n)
                out.write(f'{n}\t{digest(frame[:4096])}\t{digest(frame[4096:])}\n')
    manifest = []
    for name, run, n, role in CAPTURES:
        trace = traces[run]
        frame = trace.frame(n)
        png = raw/f'{run}-{n:05d}.png'
        if not png.exists(): png = args.snapshots/png.name
        im = Image.open(png).convert('RGB')
        assert im.size == (224,224), (png, im.size)
        colors = im.getcolors(224*224)
        assert colors and len(colors)>1 and im.getbbox(), f'blank capture: {png}'
        latches = {5: 0, 7: 0}
        for f, kind, data in events[run]:
            if f>n: break
            if kind=='PORT' and data[0]&255 in latches: latches[data[0]&255]=data[1]
        poke = None
        if run=='clear' and n>=1800:
            poke = {'frame':1800,'purpose':'Force deposit-complete state and native round-clear task',
                    'writes': {'E0CE-E0D9':[1]*12,'E0CC':12,'E0CD':12,
                               'E002':'old | 0x10','E02D':'old & 0xFE',
                               'E7D0-E7D4':[4,0,0,0x53,5]},
                    'limitation':'Exercises native tally but does not prove a naturally achieved round.'}
        if run=='extra' and n>=1800:
            poke = {'frame':1800,'purpose':'Exercise native five-letter EXTRA completion',
                    'writes':{'E0AB':5,'E02D':'old | 1','E7D0-E7D4':[4,0,0,0x35,5]},
                    'limitation':'Native award sequence; collection of all five letters was injected.'}
        obj = {'driver':'bankp','mame_version':'0.220','run':run,'frame':n,
               'frame_numbering':'one-based register_frame_done', 'screen_role':role,
               'scroll_port_05':latches[5],'priority_flip_port_07':latches[7],
               'tilemap_width':32,'tilemap_height':32,
               'videoram':list(frame[4096:5120]),'colorram':list(frame[5120:6144]),
               'videoram2':list(frame[6144:7168]),'colorram2':list(frame[7168:8192]),
               'ram_state':state(frame),'poke':poke,'vram_sha256':digest(frame[4096:]),
               'png_sha256':digest(png.read_bytes()),'png_distinct_colors':len(colors)}
        write_json(target/'screens'/f'{name}.json',obj)
        shutil.copyfile(png,target/'screens'/f'{name}-mame.png')
        manifest.append({'name':name,'run':run,'frame':n,'role':role,
                         'tilemap':f'{name}.json','reference':f'{name}-mame.png',
                         'injected':poke is not None,'png_distinct_colors':len(colors)})
    write_json(target/'screens/screens-manifest.json',{
        'schema':'bankp-screens-v1','driver':'bankp','mame_version':'0.220',
        'viewport':[24,16,248,240],'dimensions':[224,224],
        'coverage_status':'partial; see mechanics-reference.json unresolved', 'screens':manifest})

    attract = events['attract']
    title_frames = [f for f,k,d in attract if k=='SCENE' and d[0]==0x8613]
    periods = [b-a for a,b in zip(title_frames,title_frames[1:])]
    transitions = [{'frame':f,'pc':f'0x{d[0]:04X}','role':SCENES[d[0]]}
                   for f,k,d in attract if k=='SCENE']
    main_entries = {0x8613,0x040b,0x0431,0x045f,0x0604,0x0615,0x0632,0x0652,0x06c0}
    spans = []
    entries = [(f,d[0]) for f,k,d in attract if k=='SCENE' and d[0] in main_entries]
    for (f,pc),(end,_) in zip(entries,entries[1:]):
        spans.append({'role':SCENES[pc],'entry_pc':f'0x{pc:04X}', 'first_frame':f,
                      'last_frame':end-1,'refreshes':end-f,'seconds':round((end-f)/HZ,9)})
    demo_inputs=[]
    door_events=[]
    previous_doors=[None]*12
    last=None
    for n in range(1,traces['attract'].frames+1):
        fr=traces['attract'].frame(n)
        # Only sample while demo input substitution is enabled.
        value=(int.from_bytes(fr[0x98:0x9a],'little'),fr[6])
        if fr[0x2d]&4 and not fr[1]&128 and value!=last:
            demo_inputs.append({'frame':n,'pair_address':f'0x{value[0]:04X}',
                                'input':value[1],'remaining':fr[0x9a]})
        if fr[2]&0x40:
            for door in range(12):
                r=fr[0x2e0+door*24:0x2e0+(door+1)*24]
                phase=(r[0],r[6])
                if phase!=previous_doors[door]:
                    door_events.append({'frame':n,'door':door+1,'enabled_state':r[0],
                                        'phase':r[6],'visible_slot':r[5],
                                        'script_pointer':f'0x{int.from_bytes(r[11:13],"little"):04X}'})
                    previous_doors[door]=phase
        last=value
    scripts=[]
    pointers=[int.from_bytes(rom[0xdf06+i*2:0xdf08+i*2],'little') for i in range(3)]
    for i,a in enumerate(pointers):
        end=pointers[i+1] if i<2 else 0xdfba
        pairs=[{'address':f'0x{p:04X}','input':rom[p],'duration':rom[p+1]} for p in range(a,end-1,2)]
        scripts.append({'life_loss_index':i,'base':f'0x{a:04X}','pairs':pairs,
                        'note':'Runtime advances by two before first read; final ROM padding is not an end opcode.'})
    sound_compare={}
    for name in ['attract','silent']:
        sound_compare[name]={'writes_frames_200_4000':sum(200<=f<=4000 and k=='PORT' and (d[0]&255)<3 for f,k,d in events[name]),
                             'E001_bit4_at_2000':bool(traces[name].frame(2000)[1]&16)}
    write_json(target/'attract-audit.json',{
        'schema':'bankp-attract-audit-v1','driver':'bankp','mame_version':'0.220',
        'refresh_hz':HZ,'record_bytes':8192,'frames':traces['attract'].frames,
        'frame_numbering':'one-based register_frame_done; entry events assigned to following frame-done callback',
        'provenance':{'main_program_sha256':digest(rom),'runs':runs},
        'title_entry_frames':title_frames,'cycle_periods_refreshes':periods,
        'full_cycle_seconds':[round(p/HZ,9) for p in periods],
        'cycle_definition':'title setup entry to next title setup entry; excludes boot self-test',
        'scene_markers':spans,'state_transitions':transitions,
        'screen_order':['title/logo animation','level select and bonus-life thresholds','sheriff ready introduction',
                        'GAME START round 01','demo hallway life 1','life lost','GAME START two lives',
                        'demo hallway life 2','life lost','GAME START one life','demo hallway life 3',
                        'life lost','GAME OVER','title/logo animation'],
        'absence_observations':[
            'No separate cast/scoring/rules page or standalone INSERT COIN page was observed in two complete fresh-reset cycles.',
            'BEST SCORE is a qualification/editor screen after credited play; empty initial table is bypassed after demo.'],
        'demo':{'reader_pc':'0xDEEC','initialize_pc':'0x99AD','pointer_table':'0xDF06',
                'pointer_ram':'0xE098','remaining_ram':'0xE09A','output_ram':'0xE006',
                'active_condition':'E02D bit 2 set and E001 bit 7 clear',
                'input_bits':{'1':'right','3':'left','4':'shoot left','5':'shoot center','6':'shoot right'},
                'rom_scripts':scripts,'runtime_input_transitions':demo_inputs,
                'door_phase_transitions':door_events,
                'door_phase_limit':'Raw door phase changes are measured; semantic names for every phase remain unresolved.',
                'determinism':'Scene durations repeat exactly; visitor timing can vary with the Z80 R-register random seed at $943B.'},
        'demo_sounds':{'DIP':'DSW1 mask 0x40; default on','code':'$037A-$038A sets E001 bit4; $DDF3-$DDFF gates OUT (C),A',
                       'comparison':sound_compare,'note':'Reset/mute writes precede demo sound gating; -sound none suppresses host output, not emulated chip writes.'},
        'measurement_limits':['Scene entries mark code dispatch, not the last pixel of a transition.',
                              'Port timestamps are frame-resolution and preserve within-frame event order.',
                              'Raw per-frame RAM, video hashes and port traces remain in ignored build/bankp-re.']})

    build_mechanics(target,rom,runs)
    build_audio(target,rom,events)
    print(json.dumps({'screens':len(manifest),'title_entries':title_frames,'cycle_periods':periods,
                      'runs':{k:v['frames'] for k,v in runs.items()},'sound_comparison':sound_compare},indent=2))


def build_mechanics(target,rom,runs):
    def entry(a,size,role,evidence,status='confirmed'):
        return {'address':a,'bytes':size,'role':role,'evidence':evidence,'status':status}
    ram=[
        entry('0xE000',1,'Current cooperative scheduler task index','$00B8-$00E6'),
        entry('0xE001',1,'Flags: bit7 credited game; bit6 two players; bit5 current player/cocktail; bit4 sound enable; bit1 scrolling active','$037A-$038A,$03CC,$0722,$9446,$DDF3'),
        entry('0xE002',1,'Subsystem enable flags; bit4 round completion pending','$17B8,$93F7-$9422'),
        entry('0xE003',1,'Output port 07 shadow','$01BF-$01C2'),
        entry('0xE004',2,'NMI saved stack pointer','$0066,$0098'),
        entry('0xE006',1,'Normalized movement/fire input','$9442-$9480,$DF02'),
        entry('0xE007',1,'DIP switch shadow','$0233-$0235,$0375'),
        entry('0xE00A',7,'Player 1 score, seven decimal digits, most significant first','$039E,$0C8F-$0CC3,$BD67'),
        entry('0xE011',7,'Player 2 score digits','$03A4,$0C9F'),
        entry('0xE018',7,'High-score decimal digits','$0CD6-$0CF6'),
        entry('0xE027',1,'Credits, capped at 99','$94F2-$951E'),
        entry('0xE028',2,'Random-state accumulator; Z80 R register mixed into low byte','$9437-$943F'),
        entry('0xE02D',1,'Subsystem flags; bit2 enables scripted demo input substitution','$9481-$948F,$99BE-$99C5'),
        entry('0xE036',3,'Three visible logical door indices','$95F0-$95FF,$9602'),
        entry('0xE039',3,'Three visible door activity state bytes','$99E1-$99E9,$84FB'),
        entry('0xE040',1,'Subtile scroll progress, increments by 2 to 8','$95BA-$95C8'),
        entry('0xE041',1,'Scroll tile counter, wraps at 9','$95CB-$95D7'),
        entry('0xE043',1,'Door index modulo 12','$9602-$960B'),
        entry('0xE047',1,'Scroll latch shadow','$95B0-$95B8'),
        entry('0xE098',2,'Demo input/duration pair pointer','$99B1-$99BA,$DEEC-$DEF7'),
        entry('0xE09A',1,'Remaining refreshes in demo pair','$DEF7-$DF02'),
        entry('0xE0A0',1,'Current player lives','$03DF-$03EE,$06B6-$06BD'),
        entry('0xE0A1',1,'Difficulty/table level; initially 1 easy or 3 hard; progression wraps after 16','$03D3-$03DC,$05B3-$05C1'),
        entry('0xE0A4',1,'Lives lost since current round start, also demo-script selector','$06A8-$06AC,$99B4'),
        entry('0xE0A5',1,'EXTRA TIME bar units; starts at 56','$05DB-$05DD,$0DAE-$0DBC'),
        entry('0xE0A6',1,'EXTRA TIME divider, reload 128 refreshes','$05E0-$05E2,$0DA3-$0DB5'),
        entry('0xE0A7',1,'Next bonus-life threshold index','$0D0A-$0D2B'),
        entry('0xE0A8',1,'Elapsed-time divider, reload 61 after initial 60','$0403,$94A8-$94BD'),
        entry('0xE0A9',2,'Elapsed play-time counter used in BEST SCORE TIME column','$94B9,$BDD6'),
        entry('0xE0AB',1,'Collected EXTRA letter count, 0 through 5','$5822-$5838,$C23D-$C26D'),
        entry('0xE0AC',1,'Displayed round, selected 1/3/6 then incremented','$C815-$C828,$05C4-$05D4'),
        entry('0xE0AD',1,'Difficulty progression wrap counter','$05A2-$05C1'),
        entry('0xE0B0',1,'Door count, 12','$1009-$100B'),
        entry('0xE0CC',1,'Count of doors with at least one deposit','$04D3,$5604-$5619'),
        entry('0xE0CD',1,'Deposit total; increments even on repeat deposits','$55F9-$55FD'),
        entry('0xE0CE',12,'Per-door deposit counts','$04BA-$04E5,$55DA-$55E1'),
        entry('0xE0DA',48,'Twelve 4-byte door event-script pointer records','$1039-$1067'),
        entry('0xE170',208,'Other player state swapped with current E0A0-E16F','$0730-$074F'),
        entry('0xE240',153,'Three chip contexts, each three 17-byte tone voice states','$DAC3,$DB6B-$DB94'),
        entry('0xE2E0',288,'Twelve 24-byte door/visitor state records; reused as scratch on other screens','$0497-$04AB'),
        entry('0xE460',96,'Three visible visitor/animation records, 32 bytes each; left/center/right slots','$84F9-$8595,$19B6'),
        entry('0xE590',160,'Ten BEST SCORE records, 16 bytes each','$BD67-$BDCC,$BFD3'),
        entry('0xE7B0',24,'Six 4-byte task parameter blocks','$018C-$01A2'),
        entry('0xE7D0',48,'Six 8-byte cooperative task descriptors','$007B-$0094,$01D3-$01E5'),
    ]
    thresholds=[]
    for name,base in [('default',0x0d3b),('alternate',0x0d47)]:
        vals=[]
        for i in range(6):
            p=int.from_bytes(rom[base+i*2:base+i*2+2],'little')
            digits=list(rom[p:p+7]); vals.append({'data_start':f'0x{p:04X}','decimal_digits':digits,'points':int(''.join(map(str,digits)))})
        thresholds.append({'DIP_bit4':name,'thresholds':vals})
    unresolved=[
        'Exhaustive visitor taxonomy, including which requested color/armored/boss labels actually exist in this ROM.',
        'Exact per-visitor animation tile sequences, reaction timers, unfair-draw windows and complete point tables.',
        'Bomb state addresses, bomb timer rules, bomb/disarm reference screen and every ambush variant.',
        'Exact visitor conditions for granting an EXTRA letter; count, five-letter completion and award screens are decoded.',
        'Exact natural round bonus formula beyond the observed injected 12-deposit 600-point base and native tally.',
        'Every distinct transition frame and visual variant. The screen manifest is a verified representative inventory, not exhaustive coverage.',
    ]
    write_json(target/'mechanics-reference.json',{
        'schema':'bankp-mechanics-reference-v1','status':'partial evidence-backed reverse engineering',
        'provenance':{'driver':'bankp','title':'Bank Panic','mame':'0.220','frame_rate_hz':HZ,
                      'main_program_data_sha256':digest(rom),'source':'https://github.com/mamedev/mame/blob/mame0220/src/mame/drivers/bankp.cpp',
                      'runs':runs,'disassembly':'build/bankp-re/maincpu.asm',
                      'ROM_note':'315-5073.pal16l4 is NO_DUMP in MAME; code/data share ROM, so linear disassembly includes data interpreted as instructions.'},
        'ram_map':ram,
        'hardware':{'cpu':'Z80 at 15468480/6 Hz','work_ram':['0xE000','0xEFFF'],
                    'video_planes':{'videoram':'F000-F3FF','colorram':'F400-F7FF','videoram2':'F800-FBFF','colorram2':'FC00-FFFF'},
                    'ports':{'00-02':'SN76489 writes / input reads','04':'DIP read','05':'horizontal scroll','07':'priority bits0-1, NMI bit4, flip bit5'}},
        'controls':{'movement':{'right':'IN0 0x02','left':'IN0 0x08'},
                    'shoot':{'left':'IN0 0x10','center':'IN0 0x80','right':'IN2 0x01'},
                    'credit':'IN0 0x20','start1':'IN1 0x20','source':'MAME input map and $9458-$9480 normalization'},
        'hallway':{'doors':12,'visible_doors':3,'topology':'circular modulo 12',
                   'scroll_step_pixels':2,'nominal_active_scroll_pixels_per_second':2*HZ,
                   'door_spacing_pixels':72,'derivation':'$95B0-$95D7 advances 2 pixels/refresh; four steps per tile, nine tiles per door; $9602 wraps index at 12.',
                   'limit':'Speed applies while scroll routine is active; pauses and reversal logic are not fully decoded.'},
        'rounds':{'initial_choices':[1,3,6],'selection':'Shoot left/center/right during 5-second countdown selects round 1/3/6 ($C807-$C828).',
                  'selection_bonus_display':[0,20000,60000],
                  'deposit_completion':'Each previously empty door increments E0CC; compare against 12 at $560C, then call $17B8.',
                  'repeat_deposits':'E0CD increments for every qualifying deposit; E0CC increments only for first deposit at that door.',
                  'extra_time':'56 units, one unit per 128 refreshes; below 14 starts warning branch; zero dispatches $0652.',
                  'extra_time_initial_seconds':56*128/HZ,
                  'EXTRA':'E0AB increments for a qualifying visitor outcome at $5822; count 5 sets E02D bit0 and plays completion sequence. $0535 adds one life, clears E0AB and advances round; native animation counts 20000 points.',
                  'difficulty':'E0A1 starts 1 easy, 3 hard for credited game; increases after clears; table selector helper $113A clamps level-1 to B.',
                  'progression':'E0AC increments after round clear; E0A4 resets; difficulty level wraps after 16 ($057E-$05E2).'},
        'scoring':{'format':'Seven unpacked decimal digits, most significant first; arithmetic $0C0E-$0C37.',
                   'extra_life_thresholds':thresholds,'threshold_evidence':'$0CF9-$0D38; DIP mask 0x10 selects pointer table.',
                   'observed_screen_points':{'customer_deposit':200,'hat_bonus':400},
                   'observation_limit':'These values describe selected screenshots, not all visitor variants.'},
        'high_scores':{'rows':10,'record_base':'0xE590','record_stride':16,
                       'fields':{'0-6':'seven score digits','7-9':'three initials tile codes','10-11':'elapsed time counter','12-13':'round value'},
                       'unresolved_record_fields':['14','15'],
                       'qualification':'Compare score against ten entries at $BD67-$BD90; shift lower entries by 16 bytes and insert.',
                       'entry':'Left/right cycles character; any shoot button confirms; three characters; countdown starts at 30.',
                       'character_codes':'A-Z 0x41-0x5A plus 0x3D and 0x3F; wrap code $C12A-$C14F.',
                       'timing':'Countdown decrements every 60 refreshes ($C03C,$C076), approximately 29.49 real seconds for 30 ticks.',
                       'repeat_delay_refreshes':{'first':32,'held':8},
                       'evidence':'$C02D-$C1EC; natural idle capture 9390'},
        'round_clear_injection':{'run':'clear','frame':1800,'native_entry':'0x0553',
                                 'method':'Set deposit counters and schedule task0 as type4 with entry0553 via E7D0-E7D4; see probe script.',
                                 'result':'Native door celebration, DOLLARS 600PTS, bonus count and GAME START round02 observed.'},
        'unresolved':unresolved})


def build_audio(target,rom,events):
    labels={0:('hallway music','context-inferred'),1:('round-start music','context-inferred'),
            2:('round-clear music','context-inferred'),3:('game-over music','context-inferred'),
            0x0a:('bonus-tally tick','context-inferred'),0x14:('extra life','code-confirmed'),
            0x15:('deposit event','context-inferred')}
    cues=[]
    for cue in range(23):
        a=0xd128+cue*4
        chip,port=rom[a:a+2]
        ptr=int.from_bytes(rom[a+2:a+4],'little')
        channels=[]
        for k in range(9):
            b=ptr+k*7
            descriptor=rom[b:b+7]
            if len(descriptor)!=7:break
            channels.append({'tone_slot':descriptor[0]&15,'end_of_descriptor_list':bool(descriptor[0]&128),
                             'loop_flag':bool(descriptor[0]&64),'transpose':descriptor[1],
                             'tempo':descriptor[2],'sequence_start':f'0x{int.from_bytes(descriptor[3:5],"little"):04X}',
                             'initial_sequence_pointer':f'0x{int.from_bytes(descriptor[5:7],"little"):04X}'})
            if descriptor[0]&128:break
        occurrences={}
        for run,ev in events.items():
            fs=[f for f,k,d in ev if k=='CUE' and d[0]==cue]
            if fs: occurrences[run]={'count':len(fs),'first_frame':fs[0],'frames':fs}
        name,status=labels.get(cue,(f'cue-{cue:02x}','semantic-name-unresolved'))
        cues.append({'id':cue,'hex':f'0x{cue:02X}','name':name,'name_status':status,
                     'descriptor_address':f'0x{a:04X}','chip_context':chip,'output_port':port,
                     'voice_descriptors_address':f'0x{ptr:04X}','voices':channels,'observed':occurrences})
    write_json(target/'audio/cue-catalog.json',{
        'schema':'bankp-cue-catalog-v1','status':'Driver architecture and 23 table entries decoded; semantic cue names incomplete.',
        'hardware':{'chips':3,'type':'SN76489','clock_hz':15468480/6,'write_ports':[0,1,2]},
        'architecture':{'cpu':'Same Z80 as gameplay; no separate sound CPU.',
                        'update_entry':'0xDB6B, called once per NMI via $94C0',
                        'start_command':'0xDA04, A=cue id; DE adds transpose/tempo; C modifies voice parameter',
                        'stop_command':'0xDA73','stop_all':'0xDAF3','cue_table':'0xD128, 4 bytes per cue',
                        'voice_descriptor':'7 bytes per participating tone voice; bit7 of first byte terminates list.',
                        'voice_RAM':'0xE240 + chip*0x33 + tone*0x11; three chips, three tone contexts per chip',
                        'queue':'No sound command queue identified. DA04 directly initializes voice RAM, with NMI protected by the game RST mechanism.',
                        'allocation':'Cue table entries choose chip0 for primary music, chips1/2 for event effects; no universal hard BGM/SFX partition proved.',
                        'output':'DDF3 checks E001 bit4 then OUT (C),A; DDE9 composes tone-channel latch bits.',
                        'noise':'SN noise supported through register commands; per-cue noise usage not fully decoded.'},
        'cues':cues,'unresolved':['Audible identification of all unnamed cues','Complete sequence bytecode grammar and noise-channel allocation',
                               'Whether the apparent table entry23 at D184 is intentionally addressable; its pointer is DA04 (code), so omitted from valid cue inventory.']})


if __name__=='__main__':
    main()
