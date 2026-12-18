"""Compile authored CoCo cards and validate the recorded demo against Tiled."""
import json
from io import BytesIO
from PIL import Image
from compile_phase1_assets import pack
from hashlib import sha256
from xml.etree import ElementTree as ET
from compile_phase3_assets import Design, ROOT, load_lifecycle, properties, require

CARDS = ('attract-title','options','keybinds','credits','attract-level-select',
         'attract-highscore','highscore-entry')
ACTIONS = ('difficulty lives bonus-life start-level demo-sounds gmc-audio-mix '
           'controls scroll-speed easy-mode back').split()


def validate_frame(art,name,frame):
    # Independently exported 225-line indexed preview includes the guard line.
    source=art.read(ROOT/f'assets/coco/screens/coco-{name}.png')
    with Image.open(BytesIO(source)) as preview:
        require(preview.size==(256,225),name+' preview geometry')
        oracle=pack(bytes(art.rgb[rgb] for rgb in preview.convert('RGB').getdata()))
    require(frame+bytes(128)==oracle,name+' mismatch against exported Tiled preview')


def compile_cards(work):
    art = Design().art
    audit = json.loads(art.read(ROOT/'assets/arcade/attract-audit.json'))
    demo = audit['demo']
    frames = {}
    maps = []
    tiles = {}
    for name in CARDS + ('attract-player-ready','attract-game-start','game-over'):
        frame = load_lifecycle(art,name)
        validate_frame(art,name,frame)
        frames[name] = sha256(frame).hexdigest()
        if name not in CARDS:
            continue
        ids = []
        for y in range(0,224,8):
            for x in range(0,128,4):
                tile = b''.join(frame[i*128+x:i*128+x+4] for i in range(y,y+8))
                ids.append(tiles.setdefault(tile,len(tiles)))
        maps.append(ids)
    root = ET.fromstring(art.read(ROOT/'tiled/screens/coco-attract-demo.tmx'))
    # The demo snapshot has a 33-tile layer shifted left by four pixels.
    # Its actors are live during playback. Verify the authored reference pose.
    pixels=bytearray(256*224)
    require([layer.get('name') for layer in root.findall('layer')]==[
        'Cabinet Border','gfx1 opaque','gfx2 transparent','Cabinet Border Mask'],'demo layers')
    for layer in root.findall('layer'):
        width = int(layer.get('width'))
        gids = list(map(int,layer.findtext('data').split(',')))
        require(len(gids)==28*width and (width,int(layer.get('offsetx',0))) in
                ((32,0),(33,-4)), 'invalid demo layer')
        for i,gid in enumerate(gids):
            x=i%width*8+int(layer.get('offsetx',0))
            y=i//width*8
            for index,color in enumerate(art.tile(gid,art.maps['gameplay'][1])):
                column=x+index%8
                if color is not None and 0<=column<256:
                    pixels[(y+index//8)*256+column]=color
    validate_frame(art,'attract-demo',pack(pixels))
    def objects(root, group):
        return root.findall(f'objectgroup[@name="{group}"]/object')
    for name in ('game-over','attract-game-start','attract-player-ready',
                 'attract-highscore','attract-level-select','highscore-entry','attract-demo'):
        doc=root if name=='attract-demo' else art.maps[name][0]
        viewport,=objects(doc,'Viewport Window')
        require([int(viewport.get(k)) for k in ('x','y','width','height')]==[16,0,224,224],
                name+' invalid viewport')
    selector,=objects(art.maps['highscore-entry'][0],'Initials Selector')
    timer,=objects(art.maps['highscore-entry'][0],'Events')
    require([int(selector.get(k)) for k in ('x','y','width','height')]==[96,144,24,8]
            and properties(selector)['alphabet']=='ABCDEFGHIJKLMNOPQRSTUVWXYZ'
            and properties(selector)['length']=='3' and properties(timer)['remaining_seconds']=='30',
            'initials layout or timeout differs')
    bindings=objects(art.maps['keybinds'][0],'Key Bindings')
    require([properties(n)['value'] for n in bindings]==['LEFT','RIGHT','A','S','D','ENTER','ESC','']
            and all(int(properties(n)['selection_index'])==i for i,n in enumerate(bindings)),
            'keybindings changed')
    pairs = [dict(p,life_loss_index=s['life_loss_index']) for s in demo['rom_scripts'] for p in s['pairs']]
    for group,records in [('Demo Script',pairs),('Events',demo['runtime_input_transitions'])]:
        nodes = [properties(n) for n in objects(root,group)]
        if group=='Events':
            nodes = [n for n in nodes if n['event_type']=='input']
        require(len(nodes)==len(records),group+' length differs')
        for n,r in zip(nodes,records):
            require(all(n[k]==str(v) for k,v in r.items()),group+' mismatch '+str(r))
    lines = []
    def emit(name,data):
        lines.append(name+'\n        fcb '+','.join(map(str,data)))
    for name,group,actions in [('attract-title','Menu Items','start-game options keybinds credits'.split()),
                               ('options','Menu Options',ACTIONS)]:
        nodes = objects(art.maps[name][0],group)
        require([n.get('name') for n in nodes]==actions,'menu order')
        for i,n in enumerate(nodes):
            p = properties(n)
            require(p['action']==actions[i] and int(p['selection_index'])==i and
                    int(n.get('y'))==(136 if name=='attract-title' else 48)+16*i,'menu geometry')
    options = [properties(n) for n in nodes[:-1]]
    values = [json.loads(p['allowed_values']) for p in options]
    emit('defaults',[v.index(p['value']) for v,p in zip(values,options)])
    emit('counts',list(map(len,values)))
    emit('offsets',[sum(map(len,values[:i])) for i in range(len(values))])
    emit('strings',[ord(c) for v in values for s in v for c in s.rjust(8)])
    # Normalize the trace to 60 Hz. The first pair in each life is
    # already partially consumed at dispatch, so use its observed latch.
    origin = audit['scene_markers'][2]['first_frame']
    def tick(frame):
        return round((frame-origin)*60/audit['refresh_hz'])
    for i,marker in enumerate(audit['scene_markers'][3:10]):
        lines.append(f"P6_EVENT{i} equ {tick(marker['first_frame'])}")
    transitions = []
    for r in demo['runtime_input_transitions']:
        if origin <= r['frame'] < audit['title_entry_frames'][1]:
            index = (int(r['pair_address'],16)-int(pairs[0]['address'],16))//2
            require(0<=index<len(pairs),'demo pointer outside script')
            token=index if pairs[index]['input']==r['input'] else 255
            require(token!=255 or not r['input'],'unexpected latch')
            transitions.extend([*tick(r['frame']).to_bytes(2,'big'),token])
    emit('transitions',transitions+[255,255])
    emit('scripts',[x for p in pairs for x in (p['input'],p['duration'])])
    for k,r in zip(('TITLE','LEVEL'),audit['scene_markers']):
        lines.append(f"P6_{k}_TIME equ {round(r['seconds']*60)}")
    emit('card0_cursor',[maps[0][17*32+8]])
    (work/'card_blit.inc').write_text(''.join(
        f'        ldd ,u++\n        std {i*256+j},x\n'
        for i in range(8) for j in (0,2)))
    rows = {}
    for i,ids in enumerate(maps):
        emit('card'+str(i),[rows.setdefault(bytes(ids[j:j+32]),len(rows)) for j in range(0,896,32)])
    require(len(rows)<=256 and len(tiles)<=256,'card table overflow')
    packed=b''.join(tiles)
    row_data=b''.join(rows)
    for name,ids in zip(CARDS,maps):
        decoded=bytearray()
        for j in range(0,896,32):
            offset=32*rows[bytes(ids[j:j+32])]
            for line in range(0,32,4):
                for k in row_data[offset:offset+32]:
                    start=k*32+line
                    decoded.extend(packed[start:start+4])
        require(sha256(decoded).hexdigest()==frames[name],name+' tile round trip')
    (work/'cards.bin').write_bytes(row_data)
    (work/'cards.inc').write_text('\n'.join(lines)+'\n')
    print('Phase 6',len(tiles),'tiles',len(rows),'rows')
    return packed.ljust(8192,b'\0'),frames
