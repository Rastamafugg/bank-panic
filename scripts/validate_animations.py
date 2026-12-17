#!/usr/bin/env python3
"""Validate the Phase 3 animation/editor contract without modifying files."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'assets/arcade/phase3-animations.json'
CATEGORIES = {'shutter', 'warning', 'customer', 'hat_boy', 'robber', 'hazard', 'effect', 'lifecycle'}
REASONS = {'hostage_reveal', 'post_deposit_ambush', 'chained_followup',
           'hostage_rescue', 'unfair_overlay', 'hat_bonus_reward', 'closed_door_restore'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def positive(value):
    return type(value) is int and 0 < value <= 65535


def resolve(catalog, value):
    if not isinstance(value, dict):
        return value
    animation = next(a for a in catalog['animations'] if a['id'] == value['animation_id'])
    require(type(value['frame_index']) is int and 0 <= value['frame_index'] < len(animation['frames']),
            'assembly reference: invalid frame index')
    frame = animation['frames'][value['frame_index']]
    field = value['field']
    return int(frame['overlay_strip_id'].rsplit('-', 1)[1]) if field == 'overlay_index' else frame[field]


def validate(catalog=None):
    d = catalog if catalog is not None else json.loads(SOURCE.read_text())
    require(d['schema'] == 'bank-panic-animations-v1', 'unsupported animation schema')
    require(d['frame_rate_hz'] == 60, 'expected 60 VBLANKs per second')
    reveals=d['runtime_reveals']
    require(reveals['customer_back']['rows']==[8,16,32]
            and reveals['customer_back']['timer_upper_bounds']==[32,24,16], 'customer paper stages differ')
    require(reveals['downed_robber']['rows']==[8,16,24]
            and reveals['downed_robber']['timer_upper_bounds']==[18,8,4]
            and reveals['downed_robber']['pause_hold_during_body_redraw'] is True
            and reveals['downed_robber']['retain_full_for_sprite_ids']==[57,58,59], 'downed paper stages differ')
    require(reveals['game_over']['unroll_steps']==list(range(7))
            and reveals['game_over']['rescroll_steps']==list(range(6,-1,-1))
            and reveals['game_over']['step_vblanks']==4
            and reveals['game_over']['colors']==[9,11,8], 'ribbon reveal/retraction differs')
    require(d['sprite_sources'] == ['assets/arcade/phase2-sprites.json', 'assets/arcade/phase3-assets.json'], 'sprite sources differ')
    p2, p3 = [json.loads((ROOT / p).read_text()) for p in d['sprite_sources']]
    assets = p2['sprites'] + p3['sprites']
    for override in p3['pose_overrides']:
        assets[override['sprite_id']] = override['asset']
    require(len(assets) == len(d['sprites']) == 101, 'expected all 101 sprite summaries')
    for i, (summary, asset) in enumerate(zip(d['sprites'], assets)):
        require(type(summary['id']) is int and summary['id'] == i and summary['name'] == asset['id'], f'sprite {i}: ID/name differs')
        require(all(isinstance(summary.get(k), str) and summary[k] for k in ('character_family', 'color', 'kind')), f'sprite {i}: missing identity')
    animations = {a['id']: a for a in d['animations']}
    require(len(animations) == len(d['animations']), 'duplicate animation ID')
    required = {'shutter-opening', 'shutter-closing', 'warning-descent', 'customer-blue',
                'customer-female', 'customer-female-blue', 'customer-female-blue-ambush', 'customer-green', 'customer-blue-multi-deposit',
                'customer-blue-poster', 'customer-green-poster', 'customer-ambush',
                'hat-boy-subtype-0', 'robber-thief-red', 'robber-firing-muzzle', 'robber-unfair',
                'robber-beh4-two-gun-phase1', 'robber-beh4-two-gun-phase2', 'bomb-burning-fuse',
                'bomb-defuse', 'closed-door-impact', 'counter-bag-drop', 'round-clear-celebration',
                'hero-intro', 'player-hit', 'game-over-scroll'}
    required |= {f'hat-boy-subtype-{s}-{n}-{h}' for s,n in [(1,'jack'),(2,'money')] for h in (3,4,5)}
    required |= {f'robber-beh{b}-{c}' for b,cs in [(0,('blue','red','green')),(1,('red','green')),
                (2,('blue','green')),(3,('red','green')),(5,('blue','green')),
                (6,('blue','green')),(7,('blue','green'))] for c in cs}
    required |= {'robber-defeated-'+c for c in ('blue','red','green')}
    require(required <= animations.keys(), 'missing animations: '+str(sorted(required-animations.keys())))
    overlays = {a['id'] for a in p3['hud']+p3['muzzle_overlays']+p2['hud']['warnings']}
    screens = {a['id'] for a in p3['lifecycle_screens']} | {'game-over', 'game-start', 'round-clear', 'extra-bonus'}
    for aid, a in animations.items():
        require(a['category'] in CATEGORIES and a['description'] and a['provenance'], aid+': missing metadata')
        require(a['character_family'] and a['color'] and a['frames'], aid+': missing identity/frames')
        for key in ('on_fair_hit','next_animation_id','on_expiry'):
            if key in a:
                require(a[key] in animations, aid+': unknown animation transition '+a[key])
        previous = None
        if 'terminal_stage' in a:
            require(len(a['frames']) == a['terminal_stage'], aid+': native stage stride differs')
        for index, frame in enumerate(a['frames']):
            label = f'{aid} frame {index}'
            require(type(frame['index']) is int and frame['index'] == index, label+': noncontiguous frame indices')
            targets = [k for k in ('sprite_id', 'overlay_strip_id', 'screen_id') if k in frame]
            require(len(targets) == 1, label+': exactly one image target required')
            target = targets[0]
            if target == 'sprite_id':
                i = frame[target]
                require(type(i) is int and 0 <= i < len(assets), label+': invalid sprite ID')
                require(frame['sprite_name'] == assets[i]['id'], label+': sprite ID/name mismatch')
                summary = d['sprites'][i]
                identity = (summary['character_family'], summary['color'])
                if previous is None:
                    require(identity == (a['character_family'], a['color']), label+': animation identity disagrees with first frame')
                if previous is not None and identity != previous:
                    require('intentional_transition' in frame['flags'] and frame.get('reason') in REASONS,
                            label+': character/color changes without a documented intentional transition')
                previous = identity
            else:
                require(frame[target] in (overlays if target == 'overlay_strip_id' else screens), label+': unknown image target')
                require(frame['sprite_name'] == frame[target], label+': image name mismatch')
            require(type(frame.get('stage')) is int and frame['stage'] >= 0 and isinstance(frame.get('role'),str)
                    and frame['role'] and isinstance(frame['flags'], list)
                    and all(isinstance(flag,str) for flag in frame['flags']), label+': missing stage/role/flags')
            if 'intentional_transition' in frame['flags']:
                require(frame.get('reason') in REASONS, label+': invalid transition reason')
            if 'duration_by_difficulty' in frame:
                require('duration_vblanks' not in frame, label+': ambiguous duration')
                for key in ('duration_by_difficulty', 'easy_mode_duration_by_difficulty'):
                    require(len(frame.get(key, [])) == 16 and all(positive(v) for v in frame[key]), label+': '+key+' must have 16 positive values')
                require(frame.get('easy_mode_rule'), label+': missing easy-mode rule')
                raw=frame.get('rom_delay_bytes', [])
                require(len(raw)==16 and all(type(v) is int and 0 <= v <= 247 for v in raw), label+': invalid ROM delay bytes')
                fair=index >= a['draw_start_stage']
                require(frame['duration_by_difficulty'] == [v+(8 if fair else 0)+1 for v in raw], label+': normal duration/ROM lowering differs')
                require(frame['easy_mode_duration_by_difficulty'] == [min(240,v*(3 if fair else 2))+1 for v in raw], label+': easy duration/ROM lowering differs')
            else:
                require(positive(frame.get('duration_vblanks')), label+': invalid duration')
            if 'easy_mode_duration' in frame:
                require(positive(frame['easy_mode_duration']), label+': invalid easy duration')
        loop = a['loop']
        if loop is not None:
            require(type(loop['to_frame']) is int and 0 <= loop['to_frame'] < len(a['frames']), aid+': invalid loop target')
            require(loop['count'] == 'infinite' or positive(loop['count']), aid+': invalid loop count')
        ids = [f['sprite_id'] for f in a['frames'] if 'sprite_id' in f]
        if aid.startswith(('robber-beh1-', 'robber-beh3-')):
            require(not (70 in ids and any(i in ids for i in (19,53,54))), aid+': red reveal switches blue')
        if aid.startswith('robber-beh2-'):
            require(not (74 in ids and any(i in ids for i in (15,55,16))), aid+': blue reveal switches red')
        if aid.startswith('hat-boy-subtype-1-'):
            require(40 not in ids and 34 not in ids and not any('deposit' in f['flags'] for f in a['frames']), aid+': jack includes money reward')
        if aid.startswith('hat-boy-subtype-2-'):
            require(ids[-4:] == [39,34,40,35], aid+': incorrect money reward order')
        if aid.startswith('robber-beh') and a['provenance'].get('behavior') in (1,2,3):
            color=aid.rsplit('-',1)[1]
            robber_frames=[d['sprites'][i] for i in ids if d['sprites'][i]['character_family']=='robber']
            require(robber_frames and all(s['color']==color for s in robber_frames), aid+': revealed robber color differs from behavior variant')
    require([f['sprite_id'] for f in animations['customer-blue']['frames']] == [20,24,20,47,48], 'blue customer standing/deposit sequence differs')
    require([f['sprite_id'] for f in animations['customer-female-blue']['frames']]==[75,86,87,88,87,89]
            ==p3['blue_customer_evidence']['native_sprite_ids'],'blue-dress native six-stage continuity differs')
    # Compare all structural pixels with closed: outer frame, top/bottom,
    # doorknob and counter bars. Effects occupy only the interior x16..39/y8..87.
    baseline = bytes.fromhex(assets[0]['pixels'])
    structural = [y*48+x for y in range(112) for x in range(48)
                  if x < 16 or x >= 40 or y < 8 or y >= 88]
    alignment = {}
    for i in (32,44,45):
        pixels = bytes.fromhex(assets[i]['pixels'])
        mismatch = sum(pixels[k] != baseline[k] for k in structural)
        require(mismatch == 0, f'{assets[i]["id"]}: closed-door structural alignment/wall leakage ({mismatch} pixels)')
        alignment[str(i)] = {'structural_pixels':len(structural), 'mismatched_pixels':mismatch}
    # Native fuse column x16..23 occludes the left side of the knob; its
    # uncovered right side must remain identical to the canonical closed door.
    bomb_pixels=bytes.fromhex(assets[32]['pixels'])
    knob=[y*48+x for y in range(44,53) for x in range(24,29)]
    require(all(bomb_pixels[k]==baseline[k] for k in knob), 'bomb-active: doorknob shifted outside fuse column')
    bomb = animations['bomb-burning-fuse']
    require(bomb['base_sprite_id'] == 32 and bomb['overlay_position'] == [16,8], 'bomb cache/fuse origin differs')
    pixels = bytes.fromhex(assets[32]['pixels'])
    captured_strip = b''.join(pixels[(y+8)*48+16:(y+8)*48+24] for y in range(72))
    require(any(bytes.fromhex(a['pixels']) == captured_strip for a in p3['hud']
                if a['id'].startswith('burning-fuse-')), 'captured fuse strip differs from centered bomb')
    for name,ids in p3['customer_shot_sequences'].items():
        a=animations['customer-shot-'+name]
        require([f['sprite_id'] for f in a['frames']]==ids+[ids[1]] and 23 not in ids,'customer shot may never use UNFAIR')
        for i in ids:
            require(assets[i]['provenance'].get('renderer_mismatched_pixels')==0,'customer reaction lacks native renderer proof')
        require(len(set(assets[i]['pixels'] for i in ids))==3,'customer shot stages must differ')
    require(not any(a['id'].startswith('reaction-blank-') for a in p3['hud']),'obsolete Y48 glyphs remain')
    poster=next(a for a in p3['hud'] if a['id']=='wanted-poster-back')
    require(poster['width']==16 and poster['height']==32 and len(set(bytes.fromhex(poster['pixels'])[:384]))>=3,'wanted portrait missing')
    require({'teller-head-left','teller-head-right','teller-head-center'} <= {a['id'] for a in p3['hud']},'teller head poses missing')
    heads=[a for a in p3['hud'] if a['id'].startswith('teller-head-')]
    require(len(heads)==3 and len({a['pixels'] for a in heads})==3,'teller directions must be visibly distinct')
    hands=[a for a in p3['hud'] if a['id'].startswith('teller-hand-')]
    require(len(hands)==4 and len({a['pixels'] for a in hands})>=2,'native quill toggle missing')
    visitors = d['visitor_test_sequence']
    require(len(visitors) == 42, 'expected 42 visitor test entries')
    represented={v['animation_id'] for v in visitors}
    require({'customer-blue','customer-green','customer-female','customer-female-blue',
             'customer-blue-multi-deposit','customer-blue-poster','customer-green-poster',
             'customer-ambush','hat-boy-subtype-0','hat-boy-subtype-1-jack-3',
             'hat-boy-subtype-2-money-3','hat-boy-subtype-2-money-5',
             'robber-beh4-two-gun-phase1','robber-thief-red','bomb-burning-fuse',
             'closed-door-impact'} | {f'robber-beh{b}-{c}' for b in (0,1,2,3,5,6,7)
             for c in (('blue','red','green') if b==0 else ('red','green') if b in (1,3) else ('blue','green'))} <= represented,
            'visitor test omits a visitor/color/hostage combination')
    for behavior in (7,):
        rescues={(v['variant'],bool(v['flags']&8)) for v in visitors
                 if v['family']==2 and v['behavior']==behavior and v['flags']&4}
        require({(0,False),(0,True),(2,False)} <= rescues,
                f'behavior {behavior}: male/red-dress/blue-dress rescue coverage missing')
    require(any(v['flags']&16 for v in visitors),'defusable bomb test missing')
    covered={f['sprite_id'] for v in visitors for f in animations[v['animation_id']]['frames'] if 'sprite_id' in f}
    require(set(range(69,90))<=covered,'visitor test omits a native hostage/recovery/customer pose')
    for subtype in (1,2):
        for hats in (3,4,5):
            require(f'hat-boy-subtype-{subtype}-'+('jack' if subtype==1 else 'money')+f'-{hats}' in represented,
                    'visitor test omits a hat count/subtype')
    for i, entry in enumerate(visitors):
        require(all(type(entry[k]) is int for k in ('index','door','pass','family','variant','behavior','difficulty','flags'))
                and entry['index'] == i and entry['door'] == i%12+1 and entry['pass'] == i//12+1, f'visitor {i}: order/types differ')
        require(entry['animation_id'] in animations, f'visitor {i}: unknown animation')
        require(entry['family'] in range(3) and entry['variant'] in range(4 if entry['family']==0 else 3) and entry['behavior'] in range(8) and entry['difficulty'] in range(1,17) and type(entry['flags']) is int and 0 <= entry['flags'] <= 255, f'visitor {i}: invalid descriptor')
        if entry['family'] == 2 and entry['variant'] != 2:
            require(entry['variant'] == (1 if entry['behavior'] in (1,3,4) else 0) if entry['behavior'] in (1,2,3,4) else True, f'visitor {i}: inconsistent robber color')
        provenance=animations[entry['animation_id']]['provenance']
        for key in ('family','variant','behavior'):
            if key in provenance:
                require(entry[key]==provenance[key], f'visitor {i}: {key} disagrees with animation')
    labels = set()
    for table in d['assembly_tables']:
        require(re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',table['label']), 'invalid assembly label')
        require(table['label'] not in labels, 'duplicate table '+table['label'])
        labels.add(table['label'])
        require(table['directive'] in ('fcb','fdb') and table['values'], 'invalid assembly table')
        for value in table['values']:
            value = resolve(d, value)
            require((type(value) is int and 0 <= value < (256 if table['directive']=='fcb' else 65536)) or (table['directive']=='fdb' and isinstance(value,str) and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',value)), table['label']+': invalid table value')
    require({'PHASE3_OPEN_IDS','PHASE3_CLOSE_IDS','p3_warning_poses','p3_burning_sequence',
             'p3_customer_arrivals','p3_customer_poses','p3_customer_durations',
             'p3_robber_standing','p3_robber_reaching','p3_robber_drawing',
             'p3_defeated','p3_dropped','p3_hostage_poses','p3_peek5','p3_peek6','p3_peek7'} <= labels,
            'missing required runtime animation tables')
    return d, {'animations':len(animations), 'frames':sum(len(a['frames']) for a in animations.values()), 'sprites':len(assets), 'alignment':alignment}


def compile_tables(d):
    lines = ['; Generated from assets/arcade/phase3-animations.json. Do not edit.\n']
    index={a['id']:a for a in d['animations']}
    money=index['hat-boy-subtype-2-money-3']['frames']
    jack=index['hat-boy-subtype-1-jack-3']['frames']
    constants={'PHASE3_BOMB_ACTIVE_ID':index['bomb-burning-fuse']['base_sprite_id'],
               'PHASE3_HAT_BOX':money[-4]['sprite_id'], 'PHASE3_HAT_STAR':money[-3]['sprite_id'],
               'PHASE3_HAT_MONEY':money[-2]['sprite_id'], 'PHASE3_HAT_CLEARED':money[-1]['sprite_id'],
               'PHASE3_HAT_JACK0':jack[-2]['sprite_id'], 'PHASE3_HAT_JACK1':jack[-1]['sprite_id']}
    for name,value in constants.items():
        lines.append(f'{name} equ {value}\n')
    for table in d['assembly_tables']:
        lines.append(table['label']+'\n')
        values = [str(resolve(d,v)) for v in table['values']]
        for start in range(0,len(values),16):
            lines.append('        '+table['directive']+' '+','.join(values[start:start+16])+'\n')
    lines.append('p3_vtest_table\n')
    lines.append('PHASE3_VTEST_COUNT equ '+str(len(d['visitor_test_sequence']))+'\n')
    for entry in d['visitor_test_sequence']:
        lines.append('        fcb '+','.join(str(entry[k]) for k in ('family','variant','behavior','difficulty','flags'))+'\n')
    return ''.join(lines).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='validate without writing (also the default)')
    parser.parse_args()
    try:
        _, report = validate()
    except (ValueError, KeyError, TypeError, IndexError, StopIteration) as error:
        parser.exit(1, 'Animation validation failed: '+str(error)+'\n')
    print('Phase 3 animation validation: '+json.dumps(report,sort_keys=True)+'; 0 errors')


if __name__ == '__main__':
    main()


