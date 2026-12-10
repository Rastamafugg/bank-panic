#!/usr/bin/env python3
"""Deterministic Bank Panic Tiled export; --check never writes generated assets."""
import argparse
import hashlib
import io
import json
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
SCREENS = ROOT / 'assets/arcade/screens'
H, V, MASK = 0x80000000, 0x40000000, 0x0fffffff
NAMES = ('attract-title attract-level-select attract-player-ready attract-game-start attract-hallway attract-unfair attract-life-lost attract-customer-and-robber attract-game-over credit-push-start player-ready game-start gameplay customer-deposit red-robber green-robber hat-boy player-hit round-clear-doors round-clear-bonus-tally extra-completion extra-bonus-tally game-over initials-entry high-score-table').split()


def capture(name):
    return json.loads((SCREENS / f'{name}.json').read_text())


def props(node, values):
    p = node.find('properties')
    if p is None:
        p = ET.SubElement(node, 'properties')
    for key, value in values.items():
        kind = 'bool' if isinstance(value, bool) else 'int' if isinstance(value, int) else 'float' if isinstance(value, float) else 'string'
        ET.SubElement(p, 'property', name=key, type=kind, value=str(value).lower() if isinstance(value, bool) else str(value))


def xml(node):
    if node.tag=='map':
        object_id=1
        for layer_id,n in enumerate((n for n in node if n.tag in ('layer','objectgroup','imagelayer','group')),1):
            n.set('id',str(layer_id))
            for o in n.findall('object'):
                o.set('id',str(object_id));object_id+=1
        node.set('nextlayerid',str(layer_id+1))
        node.set('nextobjectid',str(object_id))
    def indent(n, level=0):
        if len(n):
            if not n.text or not n.text.strip():
                n.text='\n'+'  '*(level+1)
            for child in n:
                indent(child,level+1)
            child.tail='\n'+'  '*level
        if level:
            n.tail='\n'+'  '*level
    indent(node)
    return ET.tostring(node, encoding='utf-8', xml_declaration=True) + b'\n'


def png(image):
    stream = io.BytesIO()
    image.save(stream, format='PNG')
    return stream.getvalue()


def json_bytes(value):
    return (json.dumps(value, indent=2) + '\n').encode()


def tileset(name):
    coco = name.startswith('coco-')
    node = ET.Element('tileset', version='1.10', tiledversion='1.11.2', name=name, tilewidth='8', tileheight='8', tilecount='32768', columns='256')
    props(node, {'schema_version': 'retro-design-v1', 'tile_id_formula': 'color_group * source_tile_count + code', 'source_tile_count': 1024 if 'gfx1' in name else 2048})
    image_name = name if name.endswith('opaque') else name + '-sheet'
    ET.SubElement(node, 'image', source=f'../../assets/{"coco" if coco else "arcade"}/gfx/{image_name}.png', width='2048', height='1024')
    return node


def new_map(width=28, height=28, coco=False, role=''):
    node = ET.Element('map', version='1.10', tiledversion='1.11.2', orientation='orthogonal', renderorder='right-down', width=str(width), height=str(height), tilewidth='8', tileheight='8', infinite='0', backgroundcolor='#000000')
    props(node, {'schema_version': 'retro-design-v1', 'screen-role': role, 'hardware_width': 256 if coco else 224, 'hardware_height': (192 if height == 24 else 225) if coco else 224})
    for i, name in enumerate(('gfx1', 'gfx1-opaque', 'gfx2', 'gfx2-opaque')):
        ET.SubElement(node, 'tileset', firstgid=str(1 + i * 32768), source=f'../tilesets/{"coco-" if coco else ""}{name}.tsx')
    return node


def layer(node, name, cells, offsetx=0):
    height, width = len(cells), len(cells[0])
    n = ET.SubElement(node, 'layer', id=str(len(node)), name=name, width=str(width), height=str(height), offsetx=str(offsetx))
    ET.SubElement(n, 'data', encoding='csv').text = '\n' + ',\n'.join(','.join(map(str, row)) for row in cells) + '\n'
    return n


def group(node, name):
    return ET.SubElement(node, 'objectgroup', id=str(len(node)), name=name)


def obj(g, name, x=0, y=0, w=0, h=0, **values):
    # IDs are unique across the complete map, independent of group membership.
    count = len(g.findall('object')) + 1
    n = ET.SubElement(g, 'object', id=str(int(g.get('id')) * 10000 + count), name=name, x=str(x), y=str(y), width=str(w), height=str(h))
    props(n, values)
    return n


def gid(s, which, x, y, opaque=False):
    fg = which == 1
    suffix = '' if fg else '2'
    a = s['colorram' + suffix][y * 32 + x]
    code = s['videoram' + suffix][y * 32 + x] + 256 * (a & (3 if fg else 7))
    tile = (a >> (3 if fg else 4)) * (1024 if fg else 2048) + code
    return (1 + (0 if fg else 2) * 32768 + (32768 if opaque else 0) + tile) | (H if a & (4 if fg else 8) else 0)


def capture_layers(s):
    bottom, top = (2, 1) if s['priority_flip_port_07'] & 3 < 2 else (1, 2)
    result = []
    for which in (bottom, top):
        scroll = s['scroll_port_05'] if which == 1 else 0
        flipped = bool(s['priority_flip_port_07'] & 32)
        remainder = scroll % 8
        rows = []
        for y in range(28):
            row = []
            for x in range(29 if remainder else 28):
                sx = (24 + x * 8 + scroll) % 256
                sy = 16 + y * 8
                if flipped:
                    sx, sy = (255 - sx) % 256, 255 - sy
                value = gid(s, which, sx // 8, sy // 8, which == bottom)
                row.append(value ^ (H | V) if flipped else value)
            rows.append(row)
        result.append((f'gfx{which} {"opaque" if which == bottom else "transparent"}', rows, remainder if flipped else -remainder))
    return result


@lru_cache(maxsize=8)
def atlas(path):
    return Image.open(path).convert('RGBA')


def render(node):
    canvas = Image.new('RGBA', (int(node.get('width')) * 8, int(node.get('height')) * 8), (0, 0, 0, 255))
    sources = []
    for ts in node.findall('tileset'):
        path = ROOT / 'tiled/screens' / ts.get('source')
        tsroot = ET.parse(path).getroot()
        sources.append((int(ts.get('firstgid')), atlas((path.parent / tsroot.find('image').get('source')).resolve())))
    for n in node.findall('layer'):
        if n.get('visible') == '0':
            continue
        width = int(n.get('width'))
        values = list(map(int, n.find('data').text.replace('\n', '').split(',')))
        for i, value in enumerate(values):
            if not value:
                continue
            base = value & MASK
            first, sheet = next((f, a) for f, a in reversed(sources) if base >= f)
            index = base - first
            tile = sheet.crop(((index % 256)*8, (index//256)*8, (index%256)*8+8, (index//256)*8+8))
            if value & H:
                tile = tile.transpose(Image.FLIP_LEFT_RIGHT)
            if value & V:
                tile = tile.transpose(Image.FLIP_TOP_BOTTOM)
            canvas.paste(tile, ((i%width)*8+int(n.get('offsetx','0')), (i//width)*8), tile)
    return canvas.convert('RGB')


def hallway(coco=False):
    node = new_map(108, 28, coco, 'Twelve-door circular bank hallway')
    props(node, {'loop_horizontal': True, 'door_count': 12, 'visible_doors': 3, 'door_pitch_px': 72, 'door_pitch_tiles': 9, 'loop_width_px': 864, 'door_frame_width_px': 48, 'scroll_step_px': 2, 'geometry_source': 'ROM $95B0-$95D7 (9 tiles per door), $9602 (modulo 12); gfx1 capture row 9 number pairs and rows 10..27 frames', 'viewport_border_px': 16 if coco else 0})
    s = capture('hallway')
    from bankp_video import load_rom_archive
    _, members = load_rom_archive()
    rom=b''.join(members[name] for name in ('epr-6175.7e','epr-6174.7f','epr-6173.7h','epr-6176.7d'))
    # Twelve drawing records: destination $F167, 2 columns, 3 rows,
    # then six tile bytes. $E2xx attributes select gfx1 tile bank 2.
    number_records=[]
    for i in range(12):
        record=rom[0x8e59+i*10:0x8e59+(i+1)*10]
        assert record[:4]==bytes((0x67,0xf1,2,3))
        number_records.append(record[4:])
    props(node,{'door_number_art_source':'maincpu ROM $8E59-$8ED0: twelve 2x3 drawing records; gfx1 bank 2',
                'closed_panel_source':'hallway.json gfx1 columns 0..8, architectural rows 9..29; dynamic lower figures excluded'})
    # gfx1 is the architectural plane. gfx2 contains dynamic visitors and HUD.
    # All door numbers are ROM-authored paired tiles; closed panelling repeats.
    planes = {name: [[0]*108 for _ in range(28)] for name in ('Hallway Background','Door Frames','Door Numbers (01-12)','Door Shutters (Closed)')}
    for door in range(12):
        # One complete nine-tile architectural repeat is present at columns
        # 0..8. Copying arbitrary circular VRAM regions would splice stale
        # offscreen columns (32 is not a multiple of the nine-tile pitch).
        c, origin = s, 0
        for y in range(7,28):
            for x in range(9):
                value = gid(c,1,(origin+x)%32,y+2,True) if y+2 < 32 else 0
                if y == 7 and x in (2,3):
                    value = 32769 + 0x8d + door*2 + x-2
                if 9<=y<=11 and x in (2,3):
                    attr=c['colorram'][(y+2)*32+x]
                    value=32769+(attr>>3)*1024+512+number_records[door][(y-9)*2+x-2]
                target = 'Door Numbers (01-12)' if y == 7 and x in (2,3) else 'Door Frames' if x in (0,5) and y >= 8 else 'Door Shutters (Closed)' if 1<=x<=4 and y>=9 else 'Hallway Background'
                planes[target][y][door*9+x] = value
    for name, cells in planes.items():
        layer(node,name,cells)
    doors = group(node,'Door Slots')
    for i in range(12):
        obj(doors,f'door-{i+1:02}',i*72,64,48,144,door_id=i+1,slot_x=i*72,slot_y=64,slot_w=48,slot_h=144,indicator_index=i,state='closed',next_door=(i+1)%12+1)
    wrap = group(node,'Viewport & Wrap')
    obj(wrap,'loop_wrap_seam',864,0,0,224,wrap_to_x=0)
    obj(wrap,'visible_viewport_3doors',0,0,224,224,screen_x=16 if coco else 0,screen_y=0,display_width=256 if coco else 224)
    if coco:
        actors=group(node,'Initial Actors')
        obj(actors,'hallway-state',door_states=json.dumps(['closed']*12),visible_door_ids='1,2,3',scroll_x=0)
    return node


def bomb_door():
    """Export the compact bomb capture as a screenshot-backed state reference."""
    s = capture('bomb-door')
    state = s['state']
    node = new_map(role='Bomb scene at displayed door 11')
    props(node, {
        'source_capture': 'assets/arcade/screens/bomb-door.json',
        'capture_frame': s['frame'],
        'capture_run': s['run'],
        'capture_schema': s['schema'],
        'logical_door_index': s['logical_door_index'],
        'displayed_door_number': s['displayed_door_number'],
        'visible_door_indices': ','.join(map(str, state['visible_doors'])),
        'ram_state': json.dumps({k: v for k, v in state.items() if k not in ('visible_doors', 'bomb_record')}, sort_keys=True),
        'bomb_record': json.dumps(state['bomb_record']),
        'snapshot_limit': s['snapshot_limit'],
        'png_sha256': s['png_sha256'],
    })
    ref = ET.SubElement(node, 'imagelayer', id='5', name='MAME reference')
    ET.SubElement(ref, 'image', source='../../assets/arcade/screens/bomb-door-mame.png')
    return node


def validate(path, data):
    root = ET.fromstring(data)
    if root.tag == 'tileset':
        assert (path.parent/root.find('image').get('source')).is_file(), path
        assert root.get('tilecount')=='32768' and root.get('columns')=='256'
        assert Image.open(path.parent/root.find('image').get('source')).size==(2048,1024)
        return
    assert root.find("properties/property[@name='schema_version']").get('value') == 'retro-design-v1'
    for ts in root.findall('tileset'):
        assert (path.parent/ts.get('source')).is_file(), path
    for n in root.findall('layer'):
        values = list(map(int,n.find('data').text.replace('\n','').split(',')))
        assert len(values)==int(n.get('width'))*int(n.get('height')), path
        assert all(v==0 or 1 <= (v & MASK) <= 131072 for v in values), path
    assert len({n.get('name') for n in root.findall('layer')})==len(root.findall('layer')), path
    ids=[n.get('id') for n in root if n.tag in ('layer','objectgroup','imagelayer')]
    assert len(ids)==len(set(ids)),f'{path}: duplicate layer IDs'
    ids=[n.get('id') for n in root.findall('objectgroup/object')]
    assert len(ids)==len(set(ids)),f'{path}: duplicate object IDs'
    for n in root.findall('imagelayer/image'):
        assert (path.parent/n.get('source')).is_file(),path
    if path.stem.startswith('coco-') and 'hallway-loop' not in path.stem:
        assert (int(root.get('width')),int(root.get('height'))) == (32,24 if 'loading' in path.stem else 28),path
        assert all('coco-' in ts.get('source') for ts in root.findall('tileset'))
        required={
            'coco-gameplay':['Cabinet Border','Hallway Viewport','HUD & Door Bar','Door Overlays','Viewport Window','Door Slots','Initial Actors','UI Regions'],
            'coco-attract-title':['Bank Panic Logo','Main Menu','Selection','Menu Items','Initial Actors','Events'],
            'coco-attract-demo':['Initial Actors','Demo Script','Events'],
            'coco-options':['Labels','Values','Selection','Menu Options'],
            'coco-keybinds':['Labels','Values','Selection','Key Bindings'],
            'coco-loading-screen':['Loading Labels','Progress Indicator','Progress Animation'],
            'coco-highscore-entry':['Initials Selector','Events']}.get(path.stem,[])
        names={n.get('name') for n in root}
        assert set(required)<=names,f'{path}: missing semantic layers'
    if 'hallway-loop' in path.stem:
        assert len(root.findall("objectgroup[@name='Door Slots']/object"))==12
        assert all(root.find(f"layer[@name='{name}']") is not None for name in ('Hallway Background','Door Frames','Door Numbers (01-12)','Door Shutters (Closed)'))


def materialize(outputs, check=False):
    errors=[]
    for relative,data in outputs.items():
        path=ROOT/relative
        if check:
            if not path.is_file() or path.read_bytes()!=data:
                errors.append(f'{relative}: missing or regeneration differs')
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
    for relative,data in outputs.items():
        if relative.endswith(('.tmx','.tsx')):
            try:
                validate(ROOT/relative,data)
            except Exception as e:
                errors.append(f'{relative}: {e}')
    if errors:
        raise SystemExit('\n'.join(errors))
    print(f'{"CHECK" if check else "EXPORT"}: {len(outputs)} files; XML, paths, GIDs, dimensions, layer schema, deterministic bytes: 0 errors')


def generate(check=False):
    out={}
    for name in ('gfx1','gfx1-opaque','gfx2','gfx2-opaque'):
        out[f'tiled/tilesets/{name}.tsx']=xml(tileset(name))
    # Render needs external TSX available on first generation.
    for path,data in out.items():
        if check:
            assert (ROOT/path).is_file() and (ROOT/path).read_bytes()==data,f'{path}: regeneration differs'
        else:
            (ROOT/path).parent.mkdir(parents=True,exist_ok=True)
            (ROOT/path).write_bytes(data)
    comparisons=[]
    for name in NAMES:
        source='hallway' if name=='gameplay' else name
        s=capture(source)
        node=new_map(role=s['screen_role'])
        props(node,{'source_capture':f'assets/arcade/screens/{source}.json','capture_frame':s['frame'],'scroll_x':s['scroll_port_05'],'priority_reg':s['priority_flip_port_07']})
        for title,cells,offset in capture_layers(s):
            layer(node,title,cells,offset)
        ref=ET.SubElement(node,'imagelayer',id=str(len(node)),name='MAME reference',visible='0')
        ET.SubElement(ref,'image',source=f'../../assets/arcade/screens/{source}-mame.png')
        actual=render(node)
        expected=Image.open(SCREENS/f'{source}-mame.png').convert('RGB')
        assert actual.size==expected.size and ImageChops.difference(actual,expected).getbbox() is None, f'{name}: MAME pixel mismatch'
        comparisons.append({'screen':name,'different_pixels':0})
        out[f'tiled/screens/{name}.tmx']=xml(node)
    out['tiled/screens/bomb-door.tmx']=xml(bomb_door())
    out['tiled/hallway/bank-hallway-loop.tmx']=xml(hallway())
    out['tiled/arcade-verification.json']=json_bytes({'schema_version':'retro-design-v1','comparisons':comparisons})
    return out


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    materialize(generate(args.check),args.check)
    print('MAME reference comparison: 25/25 compositions pixel-identical; 1 state-only reference exported')
    print(f'Arcade reference TMXs: {len(NAMES) + 1}; hallway loop TMX: 1; arcade TSXs: 4')

