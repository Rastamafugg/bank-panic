"""Capture actual XRoar video on consecutive moving HVEN frames."""
import os
import re
import socket
import subprocess
import shutil
from pathlib import Path

import verify_phase1 as platform


def verify(manifest):
    from PIL import Image
    root,work=platform.ROOT,platform.WORK
    symbols=manifest['symbols']['resident']
    with socket.socket() as unused:
        unused.bind(('127.0.0.1',0));port=unused.getsockname()[1]
    paths=[work/f'phase3-xroar-mid-scroll{suffix}.png' for suffix in ('','-2','-3')]
    script=work/'phase3-capture.gdb'
    script.write_text(f'''set pagination off
set confirm off
set print thread-events off
handle SIG32 nostop noprint pass
handle SIG33 nostop noprint pass
break handle_timeout_event if ((struct xroar_timeout*)sptr)->seconds==2
run
call screenshot_write_png("{paths[0]}", xroar.vo_interface)
printf "CAPTURE 1\\n"
disable 1
break tcc1014.c:1008
commands
silent
printf "BEAM %u %u %u %u %u\\n",gime->scanline,gime->vertical.lcount,gime->vertical.active_area,gime->registers[15],event_current_tick
continue
end
break tcc1014.c:1026 if gime->scanline==240
continue
call screenshot_write_png("{paths[1]}", xroar.vo_interface)
printf "CAPTURE 2\\n"
continue
call screenshot_write_png("{paths[2]}", xroar.vo_interface)
printf "CAPTURE 3\\n"
disable 2
disable 3
continue
''')
    log=work/'xroar-phase3-capture.log'
    # Debug the host XRoar process, not the CoCo CPU. A 6809 cross-GDB on
    # PATH cannot load the x86-64 emulator executable.
    host_gdb=shutil.which('gdb',path=os.defpath)
    platform.require(host_gdb is not None,'native host GDB is missing')
    args=[host_gdb,'-batch','-x',str(script),'--args',str(Path.home()/'.local/libexec/xroar'),
          '-ui','gtk3','-ao','null','-machine','coco3','-ram','512','-cart-type','gmc',
          '-cart-rom',str(platform.ROM),'-cart-autorun','-tv-input','rgb',
          '-vo-brightness','49',  # Clamp RGB palette $00 to black, not default (2,2,2).
          '-vo-picture','underscan','-no-vo-scale-60hz','-no-ratelimit','-timeout','60',
          '-gdb','-gdb-ip','127.0.0.1','-gdb-port',str(port),'-trace-timing',
          '-trap',f'pc={symbols["p3_timer_top_write"]:#x}',
          '-trap-range','1-','-trap-trace-n','1']
    with log.open('wb') as output:
        process=subprocess.Popen(args,stdout=output,stderr=subprocess.STDOUT,cwd=root,
                                 env=dict(os.environ,GDK_BACKEND='x11',SDL_VIDEODRIVER='x11'))
    remote=platform.GdbRemote(port,process,retry_interval=.001)
    def byte(name):return remote.read(symbols[name],1)[0]
    def put(name,value):remote.write(symbols[name],bytes([value]))
    try:
        remote.command('?');remote.command('s')
        remote.point(symbols['main_ready']);remote.stop_at(symbols['main_ready'])
        remote.point(symbols['main_ready'],False)
        remote.point(symbols['slice_begin']);remote.point(symbols['slice_end'])
        remote.stop_at(symbols['slice_begin'])
        for _ in range(320):
            if byte('GAME_STATE')==byte('LIFECYCLE_PAINT')==0 and byte('P3_HUD_READY'):break
            remote.stop_at(symbols['slice_end']);remote.stop_at(symbols['slice_begin'])
        put('ANIMATION_FREEZE',1);put('INPUT_OVERRIDE_EN',1);put('INPUT_OVERRIDE_VAL',2)
        put('SCROLL_SPEED_OPT',1)
        for _ in range(12):
            remote.stop_at(symbols['slice_end']);remote.stop_at(symbols['slice_begin'])
        platform.require(byte('ACTIVE_HOFF')!=0,'XRoar capture did not start hardware movement')
        remote.point(symbols['slice_begin'],False);remote.point(symbols['slice_end'],False)
        remote.connection.sendall(b'$c#63')
        process.wait(timeout=45)
    finally:
        remote.close()
        if process.poll() is None:process.terminate();process.wait(timeout=5)
    platform.require(process.returncode==0 and all(p.is_file() for p in paths),
                     'XRoar screenshot capture failed: '+log.read_text()[-2000:])
    captures=[];last=None
    for line in log.read_text().splitlines():
        match=re.search(r'^([0-9a-f]{4})\|.*\ba=([0-9a-f]{2})',line)
        if match and int(match[1],16)==symbols['p3_timer_top_write']:last=int(match[2],16)&127
        if line.startswith('CAPTURE '):captures.append(last)
    platform.require(len(captures)==3 and all(v not in (None,0) for v in captures),
                     f'capture offsets missing or stationary: {captures}')
    def active(path):
        image=Image.open(path).convert('RGB')
        return [[image.getpixel((112+x*2,44+y*2)) for x in range(256)] for y in range(225)]
    frames=[active(p) for p in paths]
    platform.require(all(f[y][x]==(0,0,0) for f in frames for y in range(56,216) for x in (*range(16),*range(240,256))), 'XRoar side borders are not pure black on every hallway row')
    hud=[*range(56),*range(216,225)]
    platform.require(all(frames[0][y]==f[y] for f in frames[1:] for y in hud),
                     'XRoar moving screenshot shifted the HUD')
    changed=[sum(frames[0][y]!=f[y] for y in range(58,208)) for f in frames[1:]]
    platform.require(any(changed),'XRoar screenshots did not show hallway movement')
    beams=[list(map(int,m)) for m in re.findall(r'^BEAM (\d+) (\d+) (\d+) (\d+) (\d+)',log.read_text(),re.M)]
    top=sorted({b[1]+1 for b in beams if b[2] and b[3]>128})
    bottom=sorted({b[1]+1 for b in beams if b[2] and b[3]==128})
    platform.require(top==[58] and bottom==[214],f'XRoar raster split lines differ: {top}/{bottom}')
    return dict(status='pass',screenshot=str(paths[0].relative_to(root)),
                comparison_screenshots=[str(p.relative_to(root)) for p in paths[1:]],
                active_hoff=captures,changed_hallway_rows=changed,changed_hud_rows=0,
                top_split_y=top[0],bottom_split_y=bottom[0],raster_beam=beams)
