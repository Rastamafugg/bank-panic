#!/usr/bin/env python3
"""Export editable 256x225/192 CoCo 3 designs using only Bank Panic ROM tiles."""
import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from PIL import Image, ImageChops
from export_screens import (ROOT, H, MASK, capture, capture_layers, new_map, layer,
                            group, obj, props, tileset, xml, png, json_bytes,
                            render, hallway, materialize)

OUT='assets/coco/screens'
PALETTE_RGB=[(0,0,0),(170,170,0),(170,85,0),(85,85,0),(255,85,0),
             (85,85,170),(170,0,0),(255,170,0),(0,0,255),(0,255,0),
             (0,85,0),(255,0,0),(255,255,0),(255,85,170),(85,0,0),(255,255,255)]
ROLES=['black','golden wood','warm wood','dark wood','orange','blue gray','dark red',
       'amber','blue','bright green','dark green','red','yellow','salmon','deep red brown','cream white']


def gime(rgb):
    r,g,b=(v//85 for v in rgb)
    return ((r>>1)<<5)|((g>>1)<<4)|((b>>1)<<3)|((r&1)<<2)|((g&1)<<1)|(b&1)


def blank(h=28):
    return [[0]*32 for _ in range(h)]


def text(cells, message, y, x=None, color=3):
    if x is None:
        x=(32-len(message))//2
    assert 0<=x and x+len(message)<=32 and 0<=y<len(cells), message
    for i,c in enumerate(message.upper()):
        # ROM gfx2 $730..$75F is the arcade's single-cell text font.
        code=0x73f if c==' ' else 0x700+ord(c)
        assert c==' ' or 0x721<=code<=0x75f, c
        cells[y][x+i]=65537+color*2048+code


def base(role,loading=False):
    n=new_map(32,24 if loading else 28,True,role)
    props(n,{'display_mode':'256x192x16 RGB' if loading else '256x225x16 RGB',
             'bits_per_pixel':4,'bytes_per_scanline':128,'framebuffer_bytes':24576 if loading else 28800,
             'framebuffer_mmu_pages':3 if loading else 4,'content_width':256,'content_height':192 if loading else 224,
             'black_bottom_scanlines':0 if loading else 1,'gime_palette':','.join(f'{gime(rgb):02X}' for rgb in PALETTE_RGB),
             'palette_source':'assets/coco/palettes/bankp-gime-palette.json','design_source':'Bank Panic extracted ROM tiles',
             'design_status':'authored port layout; runtime implementation separate'})
    return n


def border(h=28):
    cells=blank(h)
    for y in range(h):
        for x in (0,1,30,31):
            # Architectural timber from gfx1, opaque group 15.
            cells[y][x]=32769+15*1024+(7 if x in (0,31) else 4)
    return cells


def centered(source,role=None):
    s=capture(source)
    n=base(role or s['screen_role'])
    props(n,{'source_capture':f'assets/arcade/screens/{source}.json','capture_frame':s['frame'],
             'scroll_x':s['scroll_port_05'],'priority_reg':s['priority_flip_port_07'],
             'arcade_viewport_x':16,'arcade_viewport_y':0,'arcade_viewport_width':224,'arcade_viewport_height':224,
             'crop_left':0,'crop_right':0,'crop_top':0,'crop_bottom':0})
    layer(n,'Cabinet Border',border())
    for title,rows,offset in capture_layers(s):
        # Preserve 29th source column when scrolling by a non-multiple of 8.
        # Offset positions the plane in the centered viewport; clipping is
        # explicitly applied by the viewport group and by the preview renderer.
        l=layer(n,title,[[0,0]+row+[0,0] for row in rows],offset)
        props(l,{'clip_x':16,'clip_y':0,'clip_width':224,'clip_height':224})
    view=group(n,'Viewport Window')
    obj(view,'arcade_viewport',16,0,224,224,columns='2..29',rows='0..27',crop_pixels=0)
    return n


def menu(title,rows,group_name='Menu Items',loading=False):
    n=base(title,loading)
    height=24 if loading else 28
    layer(n,'Cabinet Border',border(height))
    labels=blank(height)
    text(labels,title,2,color=0)
    for y,label,value,allowed in rows:
        text(labels,label,y,3)
    layer(n,'Labels',labels)
    values=blank(height)
    for y,label,value,allowed in rows:
        if value:
            text(values,value,y,32-3-len(value),color=0)
    layer(n,'Values',values)
    select=blank(height)
    if rows:
        text(select,'>',rows[0][0],1,color=0)
    layer(n,'Selection',select)
    items=group(n,group_name)
    for i,(y,label,value,allowed) in enumerate(rows):
        obj(items,label.lower().replace(' ','-'),24,y*8,208,8,label=label,value=value,allowed_values=json.dumps(allowed),selection_index=i,action=label.lower().replace(' ','-'))
    actors=group(n,'Initial Actors')
    obj(actors,'selection-cursor',8,rows[0][0]*8 if rows else 0,8,8,actor_type='menu-cursor',selected_index=0,blink_period_frames=30)
    return n


def timing(n):
    events=group(n,'Events')
    obj(events,'enter',event='scene-enter',frame=0)
    obj(events,'idle-attract',event='begin-attract',after_frames=600,condition='no-input')


def gameplay():
    n=centered('hallway','Active gameplay')
    # Split the actual capture tiles into semantic regions without changing
    # their order or introducing duplicated raster art.
    original=list(n.findall('layer'))[1:]
    for l in original:
        n.remove(l)
    bottom,top=original
    bottom.set('name','Hallway Viewport')
    n.append(bottom)
    top_values=list(map(int,top.find('data').text.replace('\n','').split(',')))
    width=int(top.get('width'))
    top_rows=[top_values[i:i+width] for i in range(0,len(top_values),width)]
    hud=[[v if y<7 or y>=26 else 0 for v in row] for y,row in enumerate(top_rows)]
    actors=[[v if 7<=y<26 else 0 for v in row] for y,row in enumerate(top_rows)]
    # gfx1 architectural content may be above or below gfx2 depending on priority.
    for name,cells in [('HUD & Door Bar',hud),('Door Overlays',actors)]:
        l=layer(n,name,cells,int(top.get('offsetx')))
        props(l,{'clip_x':16,'clip_y':0,'clip_width':224,'clip_height':224})
    props(n,{'hallway_map':'tiled/hallway/coco-bank-hallway-loop.tmx','visible_doors':3,'door_pitch_px':72,'scroll_step_px':2})
    slots=group(n,'Door Slots')
    # Capture scroll 216: visible architectural frames begin at x16,88,160.
    for i,label in enumerate(('left','center','right')):
        obj(slots,label,32+i*72,64,48,112,door_id=4+i,slot_x=32+i*72,slot_y=64,slot_w=48,slot_h=112,indicator_index=3+i)
    a=group(n,'Initial Actors')
    s=capture('hallway')
    for i,record in enumerate(s['ram_state']['visible_visitor_records_x3']):
        obj(a,f'visitor-slot-{i}',32+i*72,64,48,112,actor_type='visitor',raw_record=json.dumps(record),state='inactive' if not any(record) else 'captured')
    regions=group(n,'UI Regions')
    for title,x,y,w,h in [('score',16,0,224,24),('door-bar',16,24,224,28),('extra-time',16,208,224,16)]:
        obj(regions,title,x,y,w,h,role=title)
    return n


def demo():
    n=centered('attract-hallway','Recorded attract demonstration')
    audit=json.loads((ROOT/'assets/arcade/attract-audit.json').read_text())
    props(n,{'audit_source':'assets/arcade/attract-audit.json','refresh_hz':audit['refresh_hz'],
             'audit_sha256':hashlib.sha256((ROOT/'assets/arcade/attract-audit.json').read_bytes()).hexdigest(),
             'event_semantics_limit':audit['demo']['door_phase_limit']})
    script=group(n,'Demo Script')
    for life in audit['demo']['rom_scripts']:
        for pair in life['pairs']:
            obj(script,f'life-{life["life_loss_index"]}-{pair["address"]}',life_loss_index=life['life_loss_index'],**pair)
    events=group(n,'Events')
    for i,event in enumerate(audit['state_transitions']):
        obj(events,f'transition-{i:03}',event_type='scene-transition',**event)
    for key,kind in [('runtime_input_transitions','input'),('door_phase_transitions','raw-door-phase')]:
        for i,event in enumerate(audit['demo'][key]):
            obj(events,f'{kind}-{i:03}',event_type=kind,**event)
    for i,marker in enumerate(audit['scene_markers']):
        obj(events,f'keyframe-{i:02}',event_type='scene-keyframe',**marker)
    actors=group(n,'Initial Actors')
    for i,record in enumerate(capture('attract-hallway')['ram_state']['door_records_x12']):
        obj(actors,f'door-state-{i+1:02}',door_id=i+1,raw_record=json.dumps(record),phase=record[6])
    return n


def generate(check=False, force=False):
    out={}
    source=json.loads((ROOT/'assets/arcade/gfx/palette.json').read_text())['master_rgb'][:16]
    codes=[gime(rgb) for rgb in PALETTE_RGB]
    assert len(set(codes))==16
    palette={'schema_version':'retro-design-v1','source':'assets/arcade/gfx/palette.json',
             'bit_order':'bit5=R1, bit4=G1, bit3=B1, bit2=R0, bit1=G0, bit0=B0',
             'verified_against':['../pengo/scripts/build_coco_screens.py:gime_code','../bump-n-jump/scripts/build_phase2_assets.py:gime'],
             'quantization':'Authored collision-free 2-bit/channel RGB approximation. Nearest independent rounding would collapse brown/red shades. Wood and red shades are separated while preserving hue families; preview levels are 0,85,170,255.',
             'colors':[{'index':i,'arcade_rgb':rgb,'gime_byte':codes[i],'gime_hex':f'${codes[i]:02X}','coco_rgb':PALETTE_RGB[i],'role':ROLES[i]} for i,rgb in enumerate(source)]}
    out['assets/coco/palettes/bankp-gime-palette.json']=json_bytes(palette)
    for name in ('gfx1','gfx1-opaque','gfx2','gfx2-opaque'):
        sheet_name=name if name.endswith('opaque') else name+'-sheet'
        im=Image.open(ROOT/f'assets/arcade/gfx/{sheet_name}.png').convert('RGBA')
        mapping={tuple(rgb):PALETTE_RGB[i] for i,rgb in enumerate(source)}
        pixels=[mapping[p[:3]]+(p[3],) for p in im.getdata()]
        im.putdata(pixels)
        out[f'assets/coco/gfx/coco-{sheet_name}.png']=png(im)
        out[f'tiled/tilesets/coco-{name}.tsx']=xml(tileset('coco-'+name))
    # External images/TSX are inputs to preview composition. Check validates
    # existing bytes before reading, and never repairs a missing prerequisite.
    for path,data in out.items():
        target=ROOT/path
        if check:
            assert target.is_file() and target.read_bytes()==data,f'{path}: regeneration differs'
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(data)
    maps={
        'coco-attract-level-select':centered('attract-level-select'),
        'coco-attract-player-ready':centered('attract-player-ready'),
        'coco-attract-game-start':centered('attract-game-start'),
        'coco-attract-demo':demo(),
        'coco-attract-highscore':centered('high-score-table'),
        'coco-gameplay':gameplay(),
        'coco-player-ready':centered('player-ready'),
        'coco-game-start':centered('game-start'),
        'coco-round-clear':centered('round-clear-bonus-tally'),
        'coco-extra-bonus':centered('extra-completion'),
        'coco-player-hit':centered('player-hit'),
        'coco-game-over':centered('game-over'),
        'coco-highscore-entry':centered('initials-entry'),
    }
    title=base('Bank Panic title and main menu')
    labels=blank()
    c=capture('attract-title')
    for y in range(3,15):
        for x in range(28):
            from export_screens import gid
            labels[y][x+2]=gid(c,2,x+3,y+2,True)
    layer(title,'Bank Panic Logo',labels)
    items=blank()
    for y,label in zip((17,19,21,23),('START GAME','OPTIONS','KEYBINDS','CREDITS')):
        text(items,label,y)
    layer(title,'Main Menu',items)
    selection=blank();text(selection,'>',17,8,color=0);layer(title,'Selection',selection)
    g=group(title,'Menu Items')
    for i,label in enumerate(('start-game','options','keybinds','credits')):
        obj(g,label,80,(17+i*2)*8,104,8,selection_index=i,action=label)
    a=group(title,'Initial Actors');obj(a,'selection-cursor',64,136,8,8,selected_index=0,blink_period_frames=30)
    timing(title)
    maps['coco-attract-title']=title
    options=[(6,'DIFFICULTY','EASY',['EASY','HARD']),(8,'LIVES','3',['3','4']),
             (10,'BONUS LIFE','70K',['70K','100K']),(12,'START LEVEL','1',['1','3','6']),
             (14,'DEMO SOUNDS','ON',['ON','OFF']),(16,'GMC AUDIO MIX','100',['0','25','50','75','100']),
             (18,'CONTROLS','KEYBOARD',['KEYBOARD','JOYSTICK']),
             (20,'SCROLL SPEED','ARCADE',['LOW','ARCADE','HIGH']),
             (22,'EASY MODE','OFF',['OFF','ON']),(24,'BACK','',[])]
    maps['coco-options']=menu('OPTIONS',options,'Menu Options')
    easy=maps['coco-options'].find("objectgroup[@name='Menu Options']/object[@name='easy-mode']")
    props(easy,{'values':'OFF,ON','default':'OFF'})
    bindings=[(6,'LEFT SCROLL','LEFT',['LEFT']),(8,'RIGHT SCROLL','RIGHT',['RIGHT']),
              (10,'SHOOT LEFT DOOR','A',['A']),(12,'SHOOT CENTER','S',['S']),
              (14,'SHOOT RIGHT DOOR','D',['D']),(16,'START','ENTER',['ENTER']),
              (18,'PAUSE/MENU','ESC',['ESC']),(22,'BACK','',[])]
    maps['coco-keybinds']=menu('KEYBINDS',bindings,'Key Bindings')
    n=base('Credits');credits=blank()
    for y,t in [(3,'BANK PANIC'),(7,'ORIGINAL ARCADE 1984'),(9,'SANRITSU / SEGA'),(13,'COCO 3 / GMC PORT'),(15,'PORT TEAM'),(20,'ORIGINAL ROM GRAPHICS'),(24,'BACK')]:
        text(credits,t,y,color=0 if y in (3,13) else 3)
    layer(n,'Credits',credits)
    g=group(n,'Credits');obj(g,'port-team',credit='CoCo 3 / GMC port team',status='attribution pending project owner')
    maps['coco-credits']=n
    n=base('Loading and ZX0 unpack',True);loading=blank(24)
    for y,t in [(3,'BANK PANIC'),(7,'COCO 3  RGB 16 COLORS'),(11,'LOADING'),(14,'ZX0 UNPACK'),(21,'PLEASE WAIT')]:text(loading,t,y,color=0 if y==3 else 3)
    layer(n,'Loading Labels',loading)
    progress=blank(24)
    for i in range(20):text(progress,'0' if i<6 else '-',17,6+i,color=0)
    # Use the ROM's high-score horizontal rule for the unfilled track;
    # ASCII '-' does not correspond to a punctuation glyph in this ROM font.
    for i in range(6,20):progress[17][6+i]=65537+3*2048+0x49f
    layer(n,'Progress Indicator',progress)
    g=group(n,'Progress Animation')
    for i in range(20):obj(g,f'progress-{i:02}',48+i*8,136,8,8,progress_threshold=(i+1)*5,animation_period_frames=8,empty_gid=65537+11*2048+0x73f,filled_gid=65537+0*2048+0x730)
    maps['coco-loading-screen']=n
    entry=maps['coco-highscore-entry'];g=group(entry,'Initials Selector')
    obj(g,'initials',96,144,24,8,alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZ',length=3,selected_index=0)
    g=group(entry,'Events');obj(g,'entry-timer',remaining_seconds=30,event='commit-score-on-timeout')
    # Celebration/tally snapshots are separate objects so an editor can replace
    # the snapshot with a state timeline without reverse engineering raster art.
    for name,alternate in [('coco-round-clear','round-clear-doors'),('coco-extra-bonus','extra-bonus-tally')]:
        g=group(maps[name],'Events');obj(g,'alternate-capture',event='celebration-keyframe',source_capture=f'assets/arcade/screens/{alternate}.json',capture_frame=capture(alternate)['frame'])
        names=[]
        alt=capture(alternate)
        for label,cells,offset in capture_layers(alt):
            title=f'Celebration Keyframe / {label}'
            l=layer(maps[name],title,[[0,0]+row+[0,0] for row in cells],offset)
            l.set('visible','0');names.append(title)
            props(l,{'source_capture':f'assets/arcade/screens/{alternate}.json','capture_frame':alt['frame'],
                     'clip_x':16,'clip_y':0,'clip_width':224,'clip_height':224,'semantic_role':'animation-keyframe'})
        obj(g,'activate-celebration',event='activate-keyframe-layers',layers=json.dumps(names),capture_frame=alt['frame'])
    reward=blank()
    text(reward,'20000 POINTS',21,color=0)
    text(reward,'1UP BONUS',23)
    l=layer(maps['coco-extra-bonus'],'Extra Reward',reward)
    props(l,{'semantic_role':'authored-port-overlay'})
    g=group(maps['coco-extra-bonus'],'Initial Actors')
    obj(g,'extra-reward',points=20000,extra_lives=1,tally_step=100,event_on_complete='resume-next-round')
    loop=hallway(True)
    props(loop,{'gime_palette':','.join(f'{v:02X}' for v in codes),'display_mode':'256x225x16 RGB','bytes_per_scanline':128,'framebuffer_bytes':28800,'framebuffer_mmu_pages':4,'black_bottom_scanlines':1})
    maps['coco-bank-hallway-loop']=loop
    manifest=[]
    for name,n in sorted(maps.items()):
        folder='hallway' if 'hallway-loop' in name else 'screens'
        map_path=f'tiled/{folder}/{name}.tmx'
        existing=ROOT/map_path
        if existing.is_file() and not force:
            data=existing.read_bytes()
            n=ET.fromstring(data)
            out[map_path]=data
            image=render(n)
            if n.find("layer[@name='Cabinet Border']") is not None and n.find("layer[@name='Cabinet Border Mask']") is None:
                frame=base('border')
                layer(frame,'Cabinet Border',border(int(n.get('height'))))
                edge=render(frame)
                image.paste(edge.crop((0,0,16,image.height)),(0,0))
                image.paste(edge.crop((240,0,256,image.height)),(240,0))
        else:
            data=xml(n)
            out[map_path]=data
            image=render(n)
            # A scrolling plane is clipped to the exact original viewport. Tiled
            # masks are represented by the overlaid cabinet border, not image art.
            if n.find("layer[@name='Cabinet Border']") is not None:
                frame=base('border')
                layer(frame,'Cabinet Border',border(int(n.get('height'))))
                # Composite only the two side strips; the middle stays untouched.
                edge=render(frame)
                image.paste(edge.crop((0,0,16,image.height)),(0,0))
                image.paste(edge.crop((240,0,256,image.height)),(240,0))
                # Add a final explicit top border layer so Tiled matches previews.
                layer(n,'Cabinet Border Mask',border(int(n.get('height'))))
                data=xml(n);out[map_path]=data
        if folder!='hallway' and int(n.get('height'))==28:
            padded=Image.new('RGB',(256,225));padded.paste(image,(0,0));image=padded
        source_prop=n.find("properties/property[@name='source_capture']")
        if source_prop is not None:
            source_path=ROOT/source_prop.get('value').replace('.json','-mame.png')
            reference=Image.open(source_path).convert('RGB')
            mapping={tuple(rgb):PALETTE_RGB[i] for i,rgb in enumerate(source)}
            reference.putdata([mapping[p] for p in reference.getdata()])
            overlays=[l for l in n.findall('layer') if l.find("properties/property[@name='semantic_role'][@value='authored-port-overlay']") is not None]
            for l in overlays:l.set('visible','0')
            baseline=render(n).crop((16,0,240,224)) if overlays else image.crop((16,0,240,224))
            for l in overlays:l.attrib.pop('visible')
            assert ImageChops.difference(baseline,reference).getbbox() is None,f'{name}: centered source viewport differs from quantized MAME capture'
        preview=f'{OUT}/{name}.png'
        out[preview]=png(image)
        manifest.append({'name':name,'tmx':map_path,'preview':preview,'tile_width':int(n.get('width')),
                         'tile_height':int(n.get('height')),'preview_width':image.width,'preview_height':image.height,
                         'tmx_sha256':hashlib.sha256(data).hexdigest(),'png_sha256':hashlib.sha256(out[preview]).hexdigest()})
    out[f'{OUT}/coco-screens-manifest.json']=json_bytes({'schema_version':'retro-design-v1','display_mode':'256x225x16 RGB',
        'loading_mode':'256x192x16 RGB','game_content_grid':[32,28],'loading_content_grid':[32,24],
        'active_arcade_viewport':[16,0,224,224],'quantized_mame_comparisons':13,'quantized_mame_different_pixels':0,'screens':manifest})
    return out


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--force',action='store_true',help='Regenerate existing authored CoCo TMX maps')
    args=parser.parse_args();materialize(generate(args.check,args.force),args.check)
