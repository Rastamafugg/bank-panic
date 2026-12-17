#!/usr/bin/env python3
"""Deterministic Phase 3 visual-design/mechanics compiler. WSL; --check is read-only.

Sprite records retain Phase 2's eight-byte ABI. PHASE3_SPRITE_BASE_IDS adds a
big-endian word per ID ($FFFF means no base). Render the base recursively, then
the bounded XOR patch (flag $10). Flag $08 instead mirrors a row band with no pixel
payload: x_off_bytes is a symmetric inset, w_bytes is zero. Shutter flags
retain the existing Phase 2 contract.
Lifecycle dictionary tiles and maps are addressed by page/window records;
maps contain 28 page/u16 row pointers. Shared rows contain 32 u16 tile indices.
"""
import argparse
import zlib
import json
import re
import validate_animations
import xml.etree.ElementTree as ET

import compile_phase1_assets as p1
from compile_phase1_assets import ROOT, PAGE, sha, require, integer, properties
from compile_phase2_assets import Design, asset_bytes, allocate, descriptor_include, symbol
from gmc_zx0 import compress_zx0, decompress_zx0

OUT=ROOT/'build/phase3-assets'
SOURCE=ROOT/'assets/arcade/phase3-assets.json'
MECHANICS=ROOT/'assets/arcade/mechanics-reference.json'
SCREENS=['game-start','round-clear','extra-bonus','player-hit','game-over','player-hit-whoo','player-hit-bomb','player-hit-impact','player-hit-belt']


def encode_json(d):
    return (json.dumps(d,indent=2,sort_keys=True)+'\n').encode()


def mirror_row(row):
    """Reverse 4bpp pixels, including the two pixels within each byte."""
    return bytes((v>>4)|((v&15)<<4) for v in reversed(row))


def bounded_sprites(assets):
    """Preserve IDs, exact duplicate aliases, and lossless baseline patches."""
    storage=[];packed={};bases=[];bounds=[]
    full=[asset_bytes(a) for a in assets]
    mirrors={}
    for i,data in enumerate(full):
        for j in range(i):
            changed=[y for y in range(112) if data[y*24:(y+1)*24]!=full[j][y*24:(y+1)*24]]
            if not changed:continue
            lo,hi=changed[0],changed[-1]+1
            for inset in range(12):
                rebuilt=bytearray(full[j])
                for y in range(lo,hi):
                    start,end=y*24+inset,(y+1)*24-inset
                    rebuilt[start:end]=mirror_row(rebuilt[start:end])
                if rebuilt==data:
                    mirrors[i]=(j,lo,hi,inset)
                    break
            if i in mirrors:
                break
    # A minimum spanning tree minimizes the same lossless rectangular patches
    # without tying physical packing or base selection to public sprite IDs.
    # Prim's tree is acyclic; startup already follows arbitrary base IDs.
    def patch(data,base):
        changed=[k for k in range(2688) if data[k]!=base[k]]
        lo,hi=(min(changed)//24,max(changed)//24+1) if changed else (0,1)
        left,right=(min(k%24 for k in changed),max(k%24 for k in changed)+1) if changed else (0,1)
        return lo,hi,left,right,b''.join(data[y*24+left:y*24+right] for y in range(lo,hi))
    edges={};weights={}
    def weight(data,base):
        lo,hi,left,right,raw=patch(data,base)
        delta=bytes(v^base[y*24+left+x] for y in range(lo,hi) for x,v in enumerate(raw[(y-lo)*(right-left):(y-lo+1)*(right-left)]))
        return len(raw)+3*len(zlib.compress(delta,9))
    for i in range(len(full)):
        for j in range(i):
            edges[i,j]=patch(full[i],full[j]);weights[i,j]=weight(full[i],full[j])
    # Mirror leaves cannot become MST parents: this keeps their earlier-ID
    # dependencies acyclic and preserves packing when a mirror pose is appended.
    parents={};remaining=set(range(min(63,len(full))))-mirrors.keys()
    zero=bytes(2688)
    costs={i:(weight(full[i],zero),65535) for i in remaining}
    while remaining:
        i=min(remaining,key=lambda n:(costs[n],n))
        parents[i]=costs[i][1];remaining.remove(i)
        for j in remaining:
            cost=(weights[max(i,j),min(i,j)],i)
            if cost<costs[j]:costs[j]=cost
    for i,(a,data) in enumerate(zip(assets,full)):
        if i in mirrors:
            base,lo,hi,left=mirrors[i];right=left;data=b''
        elif i>=90:
            base={90:42,91:90,92:42,93:90,94:91,95:42,96:95,97:96,98:95,99:96,100:97}[i]
            lo,hi,left,right,data=patch(data,full[base])
        elif i>=63:
            base=min(range(i),key=lambda j:(weight(data,full[j]),j))
            lo,hi,left,right,data=patch(data,full[base])
        else:
            base=parents[i]
            lo,hi,left,right,data=patch(data,full[base] if base!=65535 else zero)
        if i not in mirrors:
            origin=full[base] if base!=65535 else bytes(2688)
            data=bytes(v^origin[y*24+left+x] for y in range(lo,hi) for x,v in enumerate(data[(y-lo)*(right-left):(y-lo+1)*(right-left)]))
        storage.append(dict(id=a['id'],width=(right-left)*2,height=hi-lo))
        packed[a['id']]=data;bases.append(base);bounds.append((lo,hi,left))
        rebuilt=bytearray(full[base] if base!=65535 else bytes(2688))
        for y in range(lo,hi):
            if i in mirrors:
                start,end=y*24+left,(y+1)*24-left
                rebuilt[start:end]=mirror_row(rebuilt[start:end])
            else:rebuilt[y*24+left:y*24+right]=bytes(v^(full[base][y*24+left+x] if base!=65535 else 0) for x,v in enumerate(data[(y-lo)*(right-left):(y-lo+1)*(right-left)]))
        require(bytes(rebuilt)==full[i],a['id']+': bounded patch differs')
    # Traverse related animation/color patches in base-tree order for pass one.
    # Pass two fills the surviving tails with largest patches first.
    # Restore public descriptor order after physical allocation.
    # Each patch stays within one page; public IDs and the two passes never move.
    children={i:[] for i in range(len(storage))}
    roots=[]
    for i,base in enumerate(bases):
        if base==65535:roots.append(i)
        else:children[base].append(i)
    traversal=[]
    def visit(i):
        traversal.append(i)
        for j in sorted(children[i]):visit(j)
    for i in roots:visit(i)
    ordered=[storage[i] for i in traversal if i<63]
    pages=[];used=[];physical=[];dedup={}
    for a in ordered:
        data=packed[a['id']]
        if data not in dedup:
            candidates=[i for i,n in enumerate(used) if n+len(data)<=PAGE]
            page=min(candidates,key=lambda i:PAGE-used[i]-len(data)) if candidates else len(pages)
            if page==len(pages):pages.append(bytearray(PAGE));used.append(0)
            require(len(pages)<=9,'graphics exceed nine packed sprite pages')
            offset=used[page];pages[page][offset:offset+len(data)]=data
            used[page]+=len(data);dedup[data]=(page,offset)
        page,offset=dedup[data]
        physical.append(dict(id=a['id'],page=0x14+page if page<8 else 0x30,offset=0xa000+offset,
                             x_off_bytes=0,y_off=0,w_bytes=a['width']//2,h_rows=a['height'],flags=1))
    # Pass-two patches use $30, then verified unused HUD/chrome/lifecycle tails.
    while len(pages)<9:pages.append(bytearray(PAGE));used.append(0)
    pages.extend(bytearray(PAGE) for _ in range(8));used.extend((0x1c00,0x1000,0x1760,0,0,0,0,0))
    for a in sorted(storage[63:],key=lambda a:(-len(packed[a['id']]),a['id'])):
        data=packed[a['id']]
        candidates=[n for n in (8,9,10,11,12,13,14,15,16) if used[n]+len(data)<=PAGE and (n!=8 or storage.index(a)<92)]
        require(candidates,'pass-two patches exceed boot-safe tails')
        page=candidates[0]
        offset=used[page];pages[page][offset:offset+len(data)]=data;used[page]+=len(data)
        physical.append(dict(id=a['id'],page={8:0x30,9:0x1d,10:0x27,11:0x2f,12:0x01,13:0x02,14:0x03,15:0x07,16:0x04}[page],offset=0xa000+offset,
                             x_off_bytes=0,y_off=0,w_bytes=a['width']//2,h_rows=a['height'],flags=1))
    by_id={r['id']:r for r in physical}
    desc=[by_id[a['id']] for a in storage]
    for r in desc:
        r['flags']=5 if r['id'] in ('closed','shutter-closing-5') else 2 if r['id'].startswith('shutter-') else 1
    for i,r in enumerate(desc):
        r['y_off']=bounds[i][0]
        r['x_off_bytes']=bounds[i][2]
        if i>=24:r['flags']=1
        if i in mirrors:r['flags']|=8
        if i not in mirrors:r['flags']|=16
        r['base_id']=bases[i]
        r['pixel_bytes']=r['w_bytes']*r['h_rows']
    decoded={}
    def decode(i):
        if i in decoded:return decoded[i]
        r=desc[i]
        pixels=bytearray(decode(bases[i]) if bases[i]!=65535 else bytes(2688))
        length=r['w_bytes']*r['h_rows'];offset=r['offset']-0xa000
        data=pages[r['page']-0x14 if 0x14<=r['page']<0x1c else {0x1d:9,0x27:10,0x2f:11,0x30:8,0x01:12,0x02:13,0x03:14,0x07:15,0x04:16}[r['page']]][offset:offset+length]
        for y in range(r['h_rows']):
            start=(r['y_off']+y)*24+r['x_off_bytes']
            if r['flags']&8:
                end=(r['y_off']+y+1)*24-r['x_off_bytes']
                pixels[start:end]=mirror_row(pixels[start:end])
            else:pixels[start:start+r['w_bytes']]=bytes(v^(pixels[start+x] if r['flags']&16 else 0) for x,v in enumerate(data[y*r['w_bytes']:(y+1)*r['w_bytes']]))
        decoded[i]=bytes(pixels)
        return decoded[i]
    for i,r in enumerate(desc):
        length=r['w_bytes']*r['h_rows'];offset=r['offset']-0xa000
        require(offset+length<=PAGE,'bounded sprite crosses physical page')
        require(decode(i)==full[i],'stored sprite reconstruction differs: '+r['id'])
        chain=[];j=i
        while j!=65535:
            require(j not in chain and len(chain)<48,'invalid/oversized sprite base chain')
            chain.append(j);j=bases[j]
    return pages,used,desc,bases


def load_lifecycle(art,name):
    path=ROOT/f'tiled/screens/coco-{name}.tmx'
    root=ET.fromstring(art.read(path))
    require(properties(root).get('schema_version')==p1.SCHEMA,'invalid lifecycle schema')
    require(all(root.get(k)==v for k,v in dict(width='32',height='28',tilewidth='8',tileheight='8',orientation='orthogonal',infinite='0').items()),'invalid lifecycle geometry')
    # These maps contain explicitly hidden alternate animation keyframes.
    # Validate their tiles too, but render only the authored visible layers.
    sets=art.maps['gameplay'][1]
    refs=root.findall('tileset')
    require(len(refs)==len(sets),'lifecycle tilesets differ')
    for node,tileset in zip(refs,sets):
        tsx=(path.parent/node.get('source','')).resolve()
        require(tsx in art.tilesets and integer(node,'firstgid')==tileset.first,'lifecycle tileset reference differs')
    cells={};visible=[]
    for layer in root.findall('layer'):
        require(layer.get('visible','1') in ('0','1'),'invalid visibility')
        is_visible=layer.get('visible','1')=='1'
        layer.attrib.pop('visible',None);p1.unshifted(layer)
        require(integer(layer,'width')==32 and integer(layer,'height')==28,'invalid layer dimensions')
        data=layer.find('data');require(data is not None and data.get('encoding')=='csv' and data.get('compression') is None,'expected CSV')
        gids=[int(s.strip()) for s in data.text.strip().split(',')]
        require(len(gids)==896,'invalid tilemap length')
        for gid in set(gids):art.tile(gid,sets)
        require(layer.get('name') not in cells,'duplicate lifecycle layer')
        cells[layer.get('name')]=gids
        if is_visible:visible.append(layer.get('name'))
    art.maps[name]=(root,sets,cells)
    return art.render(name,visible)


def lifecycle(art):
    dictionary=[];index={};maps=[];frames=[]
    for name in SCREENS:
        if name in ('player-hit','player-hit-whoo','player-hit-bomb','player-hit-impact','player-hit-belt','hero-ready','hero-twirl','hero-holster','hero-banner'):
            a=next(a for a in json.loads(art.read(SOURCE))['lifecycle_screens'] if a['id']==name)
            # Arcade playfield is centered inside the 256-pixel CoCo screen.
            pixels=bytes.fromhex(a['pixels'])
            if name.startswith('hero-'):
                # Captures differ in score/HUD counters. Only the sheriff and
                # red banner belong to the intro, on the shared office base.
                base=next(a for a in json.loads(art.read(SOURCE))['lifecycle_screens'] if a['id']=='player-hit-whoo')
                normalized=bytearray.fromhex(base['pixels'])
                for y in range(48,192):normalized[y*224+64:y*224+160]=pixels[y*224+64:y*224+160]
                pixels=bytes(normalized)
            frame=p1.pack(b''.join(bytes(16)+pixels[y*224:(y+1)*224]+bytes(16) for y in range(224)))
        else:
            frame=load_lifecycle(art,name)
        frames.append(frame)
        ids=[]
        for ty in range(28):
            for tx in range(32):
                tile=b''.join(frame[(ty*8+y)*128+tx*4:(ty*8+y)*128+tx*4+4] for y in range(8))
                if tile not in index:index[tile]=len(dictionary);dictionary.append(tile)
                ids.append(index[tile])
        maps.append(ids)
    # Group equal prefixes in the shared dictionary for improved ZX0 locality.
    from collections import Counter
    frequency=Counter(i for ids in maps for i in ids)
    ordered=sorted(dictionary,key=lambda tile:(-frequency[index[tile]],tile));remap={tile:i for i,tile in enumerate(ordered)}
    maps=[[remap[dictionary[i]] for i in ids] for ids in maps];dictionary=ordered
    pages=[bytearray(PAGE)];used=[0];records=[]
    def put(name,data):
        require(len(data)<=PAGE,'lifecycle item exceeds page')
        if used[-1]+len(data)>PAGE:pages.append(bytearray(PAGE));used.append(0)
        require(len(pages)<=4,'lifecycle exceeds $2C-$2F')
        off=used[-1];pages[-1][off:off+len(data)]=data;used[-1]+=len(data)
        records.append(dict(id=name,page=0x2c+len(pages)-1,address=0xa000+off,bytes=len(data)))
    for i,tile in enumerate(dictionary):put(f'tile-{i}',tile)
    def row_data(ids):
        return b''.join(bytes([i]) if i<128 else bytes([0x80|(i>>8),i&255]) for i in ids)
    rows={}
    for ids in maps:
        for y in range(28):
            data=row_data(ids[y*32:(y+1)*32])
            if data not in rows:
                put('row-'+str(len(rows)),data)
                rows[data]=records[-1]
    map_records=[]
    for name,ids,frame in zip(SCREENS,maps,frames):
        refs=[]
        for y in range(28):
            data=row_data(ids[y*32:(y+1)*32])
            r=rows[data]
            refs.append(bytes([r['page']])+r['address'].to_bytes(2,'big'))
        put(name,b''.join(refs));map_records.append(records[-1])
        oracle=bytearray(28672)
        for i,k in enumerate(ids):
            ty,tx=divmod(i,32)
            for y in range(8):
                off=(ty*8+y)*128+tx*4;oracle[off:off+4]=dictionary[k][y*4:y*4+4]
        require(oracle==frame,name+': tile dictionary round-trip differs')
    inc=f'; Shared 4bpp dictionary; maps: 28 page/u16 row pointers; rows: 32 u16 tile indices\nPHASE3_SCREEN_COUNT equ {len(SCREENS)}\nPHASE3_SCREEN_TILE_COUNT equ {len(dictionary)}\n'
    inc+='PHASE3_SCREEN_TILE_TABLE:\n'
    for r in records[:len(dictionary)]:inc+=f"        fcb ${r['page']:02X}\n        fdb ${r['address']:04X}\n"
    inc+='PHASE3_SCREEN_MAP_TABLE:\n'
    for i,r in enumerate(map_records):
        inc+=f"PHASE3_SCREEN_{symbol(r['id'])} equ {i}\n        fcb ${r['page']:02X}\n        fdb ${r['address']:04X}\n"
    # Sparse sequential HERO patches: one shared WHOO office, no extra maps.
    extracted=json.loads(art.read(SOURCE))['lifecycle_screens']
    def full_frame(name):
        a=next(a for a in extracted if a['id']==name)
        pixels=bytes.fromhex(a['pixels'])
        return p1.pack(b''.join(bytes(16)+pixels[y*224:(y+1)*224]+bytes(16) for y in range(224)))
    baseline=full_frame('player-hit-whoo')
    hero_records=[]
    effect_data=bytearray(PAGE)
    effect_used=0
    for stage,name in enumerate(('hero-ready','hero-twirl','hero-holster','hero-ready','hero-banner')):
        target=bytearray(baseline)
        source=full_frame(name)
        for y in range(48,192):target[y*128+40:y*128+88]=source[y*128+40:y*128+88]
        patch=bytearray()
        for y in range(48,192):
            changed=[x for x in range(40,88) if target[y*128+x]!=baseline[y*128+x]]
            if changed:
                spans=[]
                for x in changed:
                    if spans and x-spans[-1][1]<=3:spans[-1][1]=x+1
                    else:spans.append([x,x+1])
                for left,right in spans:patch+=bytes([y,left,right-left])+target[y*128+left:y*128+right]
        patch+=bytes([255])
        require(effect_used+len(patch)<=PAGE,'HERO effects exceed staging page')
        effect_data[effect_used:effect_used+len(patch)]=patch
        record=dict(id='hero-patch-'+str(stage),page=0x16,address=0xa000+effect_used,bytes=len(patch),storage_file='phase3_effects.bin')
        records.append(record);hero_records.append(record)
        effect_used+=len(patch)
        baseline=target
    inc+='PHASE3_HERO_PATCH_TABLE:\n'
    for r in hero_records:inc+=f'        fcb ${r["page"]:02X}\n        fdb ${r["address"]:04X}\n'
    # The 16-row ribbon body fits the final screen page. The eight-row tail
    # uses spare HUD space, preserving all 21 expanded-sprite cache owners.
    frame=frames[SCREENS.index('game-over')]
    put('game-over-banner',b''.join(frame[y*128+36:y*128+84] for y in range(80,96)))
    record=records[-1]
    inc+=f'PHASE3_GAMEOVER_BANNER_PAGE equ {record["page"]}\nPHASE3_GAMEOVER_BANNER_ADDR equ {record["address"]}\n'
    return pages,used,inc,dict(effect_data=effect_data.hex(),effect_used=effect_used,unique_tiles=len(dictionary),records=records,map_geometry=[32,28],index_bytes=2,
                              map_encoding='compact-row-pointers',round_trip_mismatched_bytes=0,frame_sha256=dict(zip(SCREENS,map(sha,frames))))


def tables(m,extracted,animations):
    """Lower structured reference values; parse textual constants explicitly.

    Source paths are emitted beside every table, so native consumers can audit
    semantics and distinguish byte delays from refresh durations.
    """
    lines=['; Generated from mechanics-reference.json. Native 6809 big-endian.\n']
    def emit(name,values,source,kind='fcb'):
        lines.append('; '+source+'\n'+name+':\n')
        for start in range(0,len(values),16):lines.append('        '+kind+' '+','.join(map(str,values[start:start+16]))+'\n')
    def constant(name,value,source):lines.append('; '+source+'\n'+name+' equ '+str(value)+'\n')
    def number(pattern,text):
        match=re.search(pattern,text);require(match is not None,'unsupported mechanics expression: '+text)
        return int(match.group(1))
    robbers=m['visitor_taxonomy']['robbers'];require([r['id'] for r in robbers]==list(range(8)),'expected eight robber IDs')
    animation_index={a['id']:a for a in animations['animations']}
    def robber_animation(behavior):
        name='robber-beh4-two-gun-phase1' if behavior==4 else f'robber-beh{behavior}-'+('red' if behavior in (1,3) else 'blue')
        return animation_index[name]
    emit('PHASE3_ROBBER_DRAW_STAGE',[robber_animation(r['id'])['draw_start_stage'] for r in robbers],'phase3-animations.json draw_start_stage')
    emit('PHASE3_ROBBER_TERMINAL_STAGE',[robber_animation(r['id'])['terminal_stage'] for r in robbers],'phase3-animations.json terminal_stage')
    lines.append('PHASE3_ROBBER_DELAY_TABLES:\n        fdb '+','.join('PHASE3_ROBBER_DELAYS_'+str(r['id']) for r in robbers)+'\n')
    for r in robbers:
        rows=r['timers_by_difficulty'];require([row['difficulty'] for row in rows]==list(range(1,17)),'difficulty rows differ')
        require(all(len(row['preterminal_stage_delay_bytes'])==r['terminal_animation_stage'] for row in rows),'stage stride differs')
        behavior=r['id']
        name='robber-beh4-two-gun-phase1' if behavior==4 else f'robber-beh{behavior}-'+('red' if behavior in (1,3) else 'blue')
        frames=animation_index[name]['frames']
        emit('PHASE3_ROBBER_DELAYS_'+str(behavior),[f['rom_delay_bytes'][difficulty] for difficulty in range(16) for f in frames],
             'phase3-animations.json '+name+'; '+r['timer_table']+'; 16 rows, terminal-stage stride, ROM delay bytes')
    # $147A contains sixteen little-endian pointers into epr-6175.7e.
    from bankp_video import BankPVideo
    rom=BankPVideo().members['epr-6175.7e']
    expected={3:[8,7,17,5,200,0],5:[3,5,9,7,15,6,200,0],6:[9,5,16,6,200,0],
              8:[3,7,10,5,200,0],9:[7,6,14,7,200,0],12:[5,5,11,7,200,0],
              14:[2,6,8,5,13,7,18,5,200,0],16:[0,6,6,7,10,6,15,5,20,7,200,0]}
    lines.append('PHASE3_PEEK_GATING_TABLES:\n        fdb '+','.join('PHASE3_PEEK_GATING_'+str(i) for i in range(1,17))+'\n')
    for difficulty in range(1,17):
        at=int.from_bytes(rom[0x147a+(difficulty-1)*2:0x147c+(difficulty-1)*2],'little')
        values=[];cursor=at
        while True:
            threshold=rom[cursor]
            if threshold==200:
                values.extend((200,0));break
            behavior=rom[cursor+1]+5
            values.extend((threshold,behavior));cursor+=2
        require(values==expected.get(difficulty,[200,0]),'arcade peek gating ROM differs')
        emit('PHASE3_PEEK_GATING_'+str(difficulty),values,f'ROM $147A / $E15A; selector +5, single-byte 200 guard; row ${at:04X}')
    score=m['scoring']['robber_shot_table'];zero=score['zero_elapsed']
    emit('PHASE3_ROBBER_ZERO_POINTS',[zero['variant'+str(i)] for i in range(3)],'scoring.robber_shot_table.zero_elapsed','fdb')
    emit('PHASE3_ROBBER_REACTION_BANDS',[v for b in score['elapsed_hundredths_bands'] for v in [b['min'],b['max']]],'scoring.robber_shot_table.elapsed_hundredths_bands')
    emit('PHASE3_ROBBER_REACTION_POINTS',[b['points'] for b in score['elapsed_hundredths_bands']],'scoring.robber_shot_table.elapsed_hundredths_bands','fdb')
    constant('PHASE3_ROBBER_TWO_HIT_POINTS',zero['special_two_hit_with_bit4'],'scoring.robber_shot_table.zero_elapsed')
    constant('PHASE3_ROBBER_UNTIMED_POINTS',score['not_timed'],'scoring.robber_shot_table.not_timed')
    rules=m['visitor_taxonomy']['visual_variant_rules']
    emit('PHASE3_ROBBER_EXTRA_ELIGIBLE',[int(rules['robber_variants'][str(i)]['extra_eligible']) for i in range(3)],'visitor_taxonomy.visual_variant_rules.robber_variants')
    trans=rules['transition_rules']
    constant('PHASE3_FORCED_ROBBER_VARIANT',number(r'= (\d+)',trans['special_scheduled_forced_red']['rule']),'$5364, special_scheduled_forced_red.rule')
    text=trans['chained_followup_alternation']['rule']
    old=number(r'previous variant == (\d+)',text);then=number(r'next variant = (\d+)',text);other=number(r'otherwise next variant = (\d+)',text)
    emit('PHASE3_ROBBER_FOLLOWUP',[then if i==old else other for i in range(3)],'$546B, chained_followup_alternation.rule')
    for key in ('table_bit3_clear_58D5','table_bit3_set_58D8'):emit('PHASE3_'+key.upper(),trans['robber_to_customer_remap'][key],'visitor_taxonomy.visual_variant_rules.transition_rules.robber_to_customer_remap.'+key)
    dep=m['scoring']['deposit_table'];emit('PHASE3_DEPOSIT_POINTS',dep['previous_deposits_0_1_2_3plus'],'scoring.deposit_table','fdb')
    constant('PHASE3_CUSTOMER_FORCED_POINTS',number(r'forced_(\d+)',next(k for k in dep if k.startswith('forced_'))),'scoring.deposit_table forced key')
    constant('PHASE3_CUSTOMER_FORCED_SUBTYPE',number(r'subtype(\d+)',dep['forced_1000']),'scoring.deposit_table.forced_1000')
    units=m['visitor_taxonomy']['customers']['deposit_units']
    constant('PHASE3_CUSTOMER_DOUBLE_SUBTYPE',number(r'family0 subtype(\d+)',units),'visitor_taxonomy.customers.deposit_units')
    constant('PHASE3_CUSTOMER_DOUBLE_UNITS',number(r'deposits (\d+)',units),'visitor_taxonomy.customers.deposit_units')
    hazard=m['door_approach_and_hazards'];div=hazard['script_divider_table_32F0']
    emit('PHASE3_SCRIPT_DIVIDERS',div['raw_bytes'],'door_approach_and_hazards.script_divider_table_32F0')
    descent=hazard['five_box_warning_descent']
    emit('PHASE3_APPROACH_DELAYS',[f['duration_vblanks'] for f in animation_index['warning-descent']['frames']],'phase3-animations.json warning-descent')
    bomb=m['bomb']
    lines.append('PHASE3_BOMB_THRESHOLD_TABLES:\n        fdb '+','.join('PHASE3_BOMB_THRESHOLD_'+str(r['difficulty']) for r in bomb['spawn_thresholds_by_difficulty'])+'\n')
    for row in bomb['spawn_thresholds_by_difficulty']:emit('PHASE3_BOMB_THRESHOLD_'+str(row['difficulty']),row['threshold_bytes_including_200_guard'],'bomb.spawn_thresholds_by_difficulty '+row['address'])
    constant('PHASE3_BOMB_FUSE_INITIAL',bomb['initial_decimal'],'bomb.initial_decimal')
    constant('PHASE3_BOMB_FUSE_UPDATES',bomb['nominal_fuse_updates'],'bomb.nominal_fuse_updates')
    constant('PHASE3_BOMB_FUSE_DIVIDER',number(r'starts(\d+)',bomb['divider'])+1,'bomb.divider; native zero-inclusive divider')
    constant('PHASE3_BOMB_DEFUSE_POINTS',number(r'awards(\d+)',bomb['defuse']),'bomb.defuse')
    for row in extracted['theft_thresholds']:emit('PHASE3_THEFT_THRESHOLD_'+str(row['difficulty_index']),row['bytes'],'ROM $1472 pointer table, row $'+format(row['address'],'04X'))
    lines.append('PHASE3_THEFT_THRESHOLD_TABLES:\n        fdb PHASE3_THEFT_THRESHOLD_0,PHASE3_THEFT_THRESHOLD_1\n')
    natural=m['natural_round_bonus']
    emit('PHASE3_ROUND_DEPOSIT_TIERS',natural['deposit_tiers'],'natural_round_bonus.deposit_tiers','fdb')
    constant('PHASE3_ROUND_MAX_DEPOSITS',natural['maximum_counted_deposits'],'natural_round_bonus.maximum_counted_deposits')
    constant('PHASE3_REACTION_ROUNDING_REMAINDER',number(r'remainder>=(\d+)',natural['average_reaction_bonus']),'natural_round_bonus.average_reaction_bonus; fixed remainder threshold')
    constant('PHASE3_REACTION_BONUS_LIMIT',number(r'q<(\d+)',natural['average_reaction_bonus']),'natural_round_bonus.average_reaction_bonus')
    constant('PHASE3_REACTION_BONUS_SCALE',number(r'\*([0-9]+)',natural['average_reaction_bonus']),'natural_round_bonus.average_reaction_bonus')
    constant('PHASE3_TIME_UNIT_POINTS',number(r'^(\d+)',natural['time_bonus']),'natural_round_bonus.time_bonus')
    extra=m['extra_letters'];emit('PHASE3_EXTRA_ORDER',[ord(c) for c in extra['order']],'extra_letters.order')
    constant('PHASE3_EXTRA_COUNT',len(extra['order']),'extra_letters.order length')
    constant('PHASE3_EXTRA_POINTS',number(r'tallies(\d+)',extra['completion']),'extra_letters.completion')
    require('increments lives' in extra['completion'],'EXTRA life rule differs')
    constant('PHASE3_EXTRA_LIVES',1,'extra_letters.completion increments lives')
    for option in m['scoring']['extra_life_thresholds']:
        emit('PHASE3_LIFE_THRESHOLDS_'+option['DIP_bit4'].upper(),[d for t in option['thresholds'] for d in t['decimal_digits']],
             'scoring.extra_life_thresholds; six 7-digit decimal records; DIP bit4 '+option['DIP_bit4'])
    emit('PHASE3_INITIAL_HIGH_SCORES',extracted['high_score_initial_records'],'phase3-assets.high_score_initial_evidence; 10x16 bytes')
    return ''.join(lines)


def compile_assets(check=False):
    animations, _ = validate_animations.validate()
    design=Design();art=design.art
    art.read(validate_animations.SOURCE)
    d=json.loads(art.read(SOURCE));m=json.loads(art.read(MECHANICS))
    require(d['schema']=='bankp-phase3-assets-v1','unexpected Phase 3 schema')
    assets=design.catalog['sprites']+d['sprites']
    overrides=[r['asset'] for r in d.get('pose_overrides',[])]
    for r in d.get('pose_overrides',[]):
        require(assets[r['sprite_id']]['id']==r['asset']['id'],'pose override changes sprite ID')
        assets[r['sprite_id']]=r['asset']
    require(len({a['id'] for a in assets})==len(assets),'duplicate sprite ID')
    effects=[a for a in d['sprites'] if 'overlay' in a]
    design.validate_tile_pixels([a for a in d['sprites'] if a not in effects]+overrides+d['glyphs']+[a for a in d['hud'] if a['id']!='wanted-poster-back']+d['lifecycle_screens']+[a['overlay'] for a in effects])
    for a in effects:
        base=bytearray.fromhex(assets[0]['pixels']);patch=bytes.fromhex(a['overlay']['pixels'])
        for y in range(16):base[(40+y)*48+16:(40+y)*48+32]=patch[y*16:y*16+16]
        require(base==bytes.fromhex(a['pixels']),a['id']+': effect rectangle differs')
    require(69<=len(assets)<=101,'runtime cache must contain 69..101 logical poses')
    for i,name in ((30,'robber-red-disarmed'),(41,'robber-red-steam-reach'),(60,'robber-red-steam-draw')):
        require(assets[i]['id']==name,'two-gun pose ID differs')
    require(len(d['muzzle_overlays'])==2 and all(a['width']==48 and a['height']==16 for a in d['muzzle_overlays']),
            'muzzle bursts must remain two 48x16 HUD rectangles')
    sprite_pages,sprite_used,sprite_desc,bases=bounded_sprites(assets)
    # Small vertical effects use the reclaimed lifecycle dictionary tails;
    # the two HUD pages retain their boot-time sprite patch reservations.
    effects=[a for a in d['hud'] if a['id'].startswith('burning-fuse-')]
    numbers=[dict(a,height=8,pixels=a['pixels'][:a['width']*8*2]) for a in design.hud['numbers']]
    hud=numbers+design.hud['boxes']+design.hud['warnings']+d['glyphs']+d['hud']+d['muzzle_overlays']
    hud_pages,hud_used,hud_desc=allocate(hud,{a['id']:asset_bytes(a) for a in hud},0x1c,2)
    # Number captures include eight trailing chrome rows. Those rows belong
    # to the reaction slots, and must not be repainted by highlight changes.
    for record in hud_desc[:len(design.hud['numbers'])]:record['h_rows']=8
    require(hud_used[1]<=0x1c00,'HUD overlaps pass-two patch tail')
    hud_pages[1][0x1c00:]=sprite_pages[9][0x1c00:]
    hud_used[1]=max(hud_used[1],sprite_used[9])
    require(all(r['base_id']<i and r['page'] not in (0x14,0x15) for i,r in enumerate(sprite_desc) if i>=63),
            'pass-two dependency/storage must survive reclaimed pages')
    require(all(r['page']!=0x30 or r['offset']-0xa000 >= (i-91)*2688
                for i,r in enumerate(sprite_desc) if i>=92),
            'late pass-two source overlaps the reclaimed $30 cache slots')
    screen_pages,screen_used,screen_inc,screen_meta=lifecycle(art)
    effect_data=bytearray.fromhex(screen_meta.pop('effect_data'))
    effect_used=screen_meta.pop('effect_used')
    hud_table_data=bytes(v for r in hud_desc for v in (r['page'],r['offset']>>8,r['offset']&255,r['x_off_bytes'],r['y_off'],r['w_bytes'],r['h_rows'],r['flags']))
    hud_table_offset=PAGE-len(hud_table_data)
    require(effect_used<=hud_table_offset,'HUD table would overwrite live effects')
    hud_stage_offset=sprite_used[-1]
    require(hud_stage_offset+len(hud_table_data)<=PAGE,'HUD table exceeds final staging tail')
    sprite_pages[-1][hud_stage_offset:hud_stage_offset+len(hud_table_data)]=hud_table_data
    sprite_used[-1]+=len(hud_table_data)
    # Startup metadata lives in boot page $00, mapped at $2000 through PAR1.
    # PAR5 remains free to select packed sources and expanded destinations.
    table_offset=effect_used
    for r in sprite_desc:
        effect_data[effect_used:effect_used+8]=bytes([r['page'],r['offset']>>8,r['offset']&255,
            r['x_off_bytes'],r['y_off'],r['w_bytes'],r['h_rows'],r['flags']])
        effect_used+=8
    base_offset=effect_used
    base_data=b''.join(i.to_bytes(2,'big') for i in bases)
    effect_data[effect_used:effect_used+len(base_data)]=base_data;effect_used+=len(base_data)
    require(effect_used<=PAGE,'startup sprite metadata exceeds effects page')
    require(screen_used[3]<=0x1760,'lifecycle data overlaps pass-two tail')
    screen_pages[3][0x1760:]=sprite_pages[11][0x1760:]
    screen_used[3]=max(screen_used[3],sprite_used[11])
    chrome=bytearray(art.read(ROOT/'build/phase1-assets/gameplay_chrome_p3.bin'))
    require(not any(chrome[0x1000:]),'chrome boot-safe tail is not unused')
    chrome[0x1000:]=sprite_pages[10][0x1000:]
    startup_patches=[(bytes(p),n) for p,n in zip(sprite_pages[12:],sprite_used[12:]) if n]
    sprite_pages=sprite_pages[:9];sprite_used=sprite_used[:9]
    chrome_zx0=compress_zx0(bytes(chrome),use_cache=not check)
    outputs={'phase3_chrome_p3.bin':bytes(chrome),'phase3_chrome_p3.bin.zx0':chrome_zx0};pages=[dict(file='phase3_chrome_p3.bin',physical_page=0x27,
        raw_bytes=PAGE,occupied_bytes=PAGE,sha256=sha(chrome),zx0_bytes=len(chrome_zx0),zx0_sha256=sha(chrome_zx0))]
    effect_zx0=compress_zx0(bytes(effect_data),use_cache=not check)
    outputs['phase3_effects.bin']=bytes(effect_data);outputs['phase3_effects.bin.zx0']=effect_zx0
    pages.append(dict(file='phase3_effects.bin',physical_page=0,raw_bytes=PAGE,occupied_bytes=effect_used,sha256=sha(effect_data),zx0_bytes=len(effect_zx0),zx0_sha256=sha(effect_zx0),runtime_page=0x16))
    # Framebuffer pages $01..$03 are unused until video_init, after expansion.
    for i,(data,used) in enumerate(startup_patches):
        name=f'phase3_startup_patches_p{i}.bin';compressed=compress_zx0(data,use_cache=not check)
        outputs[name]=data;outputs[name+'.zx0']=compressed
        pages.append(dict(file=name,physical_page=(1,2,3,7,4)[i],raw_bytes=PAGE,occupied_bytes=used,
            sha256=sha(data),zx0_bytes=len(compressed),zx0_sha256=sha(compressed)))
    for stem,pp,used,first in [('phase3_sprites',sprite_pages,sprite_used,0x14),('phase3_hud',hud_pages,hud_used,0x1c),('phase3_screens',screen_pages,screen_used,0x2c)]:
        for i,page in enumerate(pp):
            data=bytes(page);compressed=compress_zx0(data,use_cache=not check)
            require(decompress_zx0(compressed,PAGE)==data,'ZX0 round-trip differs')
            name=f'{stem}_p{i}.bin';outputs[name]=data;outputs[name+'.zx0']=compressed
            pages.append(dict(file=name,physical_page=0x30 if stem=='phase3_sprites' and i==8 else first+i,raw_bytes=PAGE,occupied_bytes=used[i],zx0_bytes=len(compressed),sha256=sha(data),zx0_sha256=sha(compressed)))
            print(f'{name}: page=${pages[-1]["physical_page"]:02X} raw={PAGE} ZX0={len(compressed)} round-trip=OK',flush=True)
    inc=descriptor_include('PHASE3_SPRITE',sprite_desc).split('PHASE3_SPRITE_TABLE:')[0]
    inc+=f'PHASE3_SPRITE_TABLE equ ${0x2000+table_offset:04X}\n'
    inc+=f'PHASE3_SPRITE_BASE_IDS equ ${0x2000+base_offset:04X}\n'
    by_id={a['id']:i for i,a in enumerate(assets)}
    for direction,ids in design.catalog['shutter_sequences'].items():
        inc+='PHASE3_SHUTTER_'+direction.upper()+'_IDS:\n        fcb '+','.join(str(by_id[k]) for k in ids)+'\n'
        inc+='PHASE3_SHUTTER_'+direction.upper()+'_DURATIONS:\n        fcb '+','.join(str(design.sprites[k]['provenance']['duration_update_calls']) for k in ids)+'\n'
    outputs['phase3_sprites.inc']=inc.encode()
    inc=descriptor_include('PHASE3_HUD',hud_desc).split('PHASE3_HUD_TABLE:')[0]
    inc+=f'PHASE3_HUD_TABLE equ ${0x8000+hud_table_offset:04X}\nPHASE3_HUD_BOOT_PAGE equ $04\nPHASE3_HUD_BOOT_ADDR equ ${0xA000+hud_stage_offset:04X}\nPHASE3_HUD_TABLE_BYTES equ {len(hud_table_data)}\n'

    regions={o.get('name'):{k:integer(o,k) for k in ('x','y','width','height')} for o in art.group('gameplay','UI Regions').findall('object')}
    for name,region in regions.items():
        require(region['x']%2==0,'HUD byte alignment differs')
        for k,value in region.items():inc+=f'PHASE3_UI_{symbol(name)}_{k.upper()} equ {value//2 if k in ("x","width") else value}\n'
    inc+='PHASE3_HUD_DOOR_X_BYTES:\n        fcb '+','.join(map(str,design.hud['x_bytes']))+'\n'
    for key in ('number_y','box_y','warning_y'):inc+=f'PHASE3_HUD_{key.upper()} equ {design.hud[key]}\n'
    hud_id={a['id']:i for i,a in enumerate(hud)}
    inc+='; Muzzle sources biased by 40 rows for the shared sprite row reader.\nPHASE3_MUZZLE_TABLE:\n'
    for a in d['muzzle_overlays']:
        r=hud_desc[hud_id[a['id']]]
        inc+=f'        fcb ${r["page"]:02X}\n        fdb ${r["offset"]-40*24:04X}\n'
    # Fuse glyphs are calculated in hud3_fuse_add; EXTRA uses contiguous IDs.
    # Neither path needs the former 420-byte duplicate lookup tables.
    for key,value in zip(('X_BYTES','Y','W_BYTES','H_ROWS'),d['time_bar']['coco_rectangle']):
        inc+='PHASE3_TIME_BAR_'+key+' equ '+str(value//2 if key.endswith('BYTES') else value)+'\n'
    inc+='PHASE3_TIME_BAR_UNITS equ '+str(d['time_bar']['initial_units'])+'\n'
    for i,color in enumerate((9,11,8)):inc+=f'PHASE3_GAMEOVER_COLOR_{color} equ ${0xe40+i*256:04X}\n'
    outputs['phase3_hud.inc']=inc.encode();outputs['phase3_screens.inc']=screen_inc.encode()
    # Game-over colour maps are derived once at boot, rather than duplicated
    # as 768 literal bytes in the scoped gameplay code page.
    outputs['phase3_tables.inc']=tables(m,d,animations).encode()
    outputs['phase3_animations.inc']=validate_animations.compile_tables(animations)
    fuse=next(a for a in animations['animations'] if a['id']=='bomb-burning-fuse')
    outputs['phase3_fuse_sequence.inc']=('phase3_fuse_sequence\n        fcb '+','.join(
        f['overlay_strip_id'].rsplit('-',1)[1] for f in fuse['frames'])+'\n').encode()
    # Conservative archival budget: count every Phase 1/2 ZX0 output, including
    # duplicate reference streams. Also report actual replacement-page budget.
    previous={}
    for phase in (1,2):
        manifest_path=ROOT/f'build/phase{phase}-assets/compile-manifest.json'
        prior=json.loads(art.read(manifest_path));folder=manifest_path.parent
        files=sorted(n for n in prior['outputs'] if n.endswith('.zx0'))
        previous[str(phase)]=sum(len(art.read(folder/n)) for n in files)
    current=sum(p['zx0_bytes'] for p in pages)
    archival=sum(previous.values())+current
    require(archival<=63488,'ALL Phase 1/2/3 compressed streams exceed cartridge readable capacity')
    budget=dict(readable_bytes=63488,physical_rom_bytes=65536,previous_all_zx0_bytes=previous,
                phase3_zx0_bytes=current,all_phases_zx0_bytes=archival,remaining_readable_bytes=63488-archival,
                scope='Conservative sum of all generated ZX0 files; includes duplicate Phase1 reference streams and replaced Phase2 pages; excludes native executable/descriptors and future audio/attract assets.')
    manifest=dict(schema='bankp-phase3-compiled-v1',inputs=dict(sorted(art.inputs.items())),pages=pages,
                  sprite_count=len(assets),phase3_additional_pose_count=len(d['sprites']),font_glyph_count=len(d['glyphs']),
                  hud_asset_count=len(hud),sprites=sprite_desc,hud=hud_desc,ui_regions=regions,lifecycle=screen_meta,
                  allocation=dict(sprites=dict(first=0x14,count=len(sprite_pages),limit=9,overflow_page=0x30),hud=dict(first=0x1c,count=len(hud_pages),limit=2),screens=dict(first=0x2c,count=len(screen_pages),limit=4)),
                  budget=budget,verification=dict(sprite_reconstruction_mismatched_bytes=0,lifecycle_reconstruction_mismatched_bytes=0,
                                                  source_tile_pixel_mismatches=0,zx0_round_trips=len(pages),errors=0),
                  outputs={n:dict(bytes=len(b),sha256=sha(b)) for n,b in sorted(outputs.items())})
    outputs['compile-manifest.json']=encode_json(manifest)
    if check:
        require(OUT.exists(),'Phase 3 output missing')
        require({p.name for p in OUT.iterdir()}==set(outputs),'unexpected/missing Phase 3 output')
        for name,data in outputs.items():require((OUT/name).read_bytes()==data,'stale: '+name)
    else:
        OUT.mkdir(parents=True,exist_ok=True)
        for path in OUT.iterdir():
            if path.name not in outputs and re.fullmatch(r'phase3_(sprites|hud|screens|startup_patches)_p\d+\.bin(?:\.zx0)?',path.name):
                path.unlink()
        for name,data in outputs.items():(OUT/name).write_bytes(data)
    print(f'Phase 3 {"check" if check else "compile"}: {len(assets)} sprites; {len(d["glyphs"])} glyphs; '+
          f'{len(sprite_pages)}/{len(hud_pages)}/{len(screen_pages)} sprite/HUD/screen pages; ALL ZX0 {archival}/63488 bytes; 0 errors')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',action='store_true');args=p.parse_args()
    compile_assets(args.check)


if __name__=='__main__':main()

