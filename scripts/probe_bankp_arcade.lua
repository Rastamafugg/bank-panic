-- MAME 0.220. Run from build/bankp-re; all raw evidence remains there.
local m=manager:machine()
local cpu=m.devices[':maincpu']
local p=cpu.spaces.program
local dbg=m:debugger()
local screen=m.screens[':screen']
local mode=os.getenv('BANKP_MODE') or 'attract'
local limit=tonumber(os.getenv('BANKP_FRAMES') or '24000')
local step=tonumber(os.getenv('BANKP_SNAP_STEP') or '120')
local snapshot_root=os.getenv('BANKP_OUT') or os.getenv('PWD') or '.'
local out=assert(io.open(mode..'.bin','wb'))
local events=assert(io.open(mode..'-ports.tsv','w'))
local n,cursor=0,0
local function block(a,len)
 local t={} for i=0,len-1 do t[#t+1]=string.char(p:read_u8(a+i)) end return table.concat(t)
end
dbg:command('dasm maincpu.asm,0,e000')
local rom=assert(io.open('maincpu.bin','wb'));rom:write(block(0,0xe000));rom:close()
for _,a in ipairs({0,1,2,5,7}) do
 cpu:debug():wpset(cpu.spaces.io,'w',a,1,nil,'printf "PORT %02X %02X %04X", wpaddr, wpdata, pc; g')
end
for _,a in ipairs({0x0242,0x0372,0x039e,0x040b,0x0431,0x045f,0x0535,0x0553,0x0604,0x0615,0x0632,0x0652,0x06c0,0x8613,0xbd67,0xc5ff,0xcae2}) do
 cpu:debug():bpset(a,nil,'printf "SCENE %04X", pc; g')
end
cpu:debug():bpset(0xda04,nil,'printf "CUE %02X %04X %04X", a, bc, de; g')
local function field(tag,mask)
 for _,f in pairs(m:ioport().ports[tag].fields) do if f.mask==mask then return f end end
end
local coin=field(':IN0',0x20);local start=field(':IN1',0x20)
local left=field(':IN0',8);local right=field(':IN0',2)
local buttons={field(':IN0',0x10),field(':IN0',0x80),field(':IN2',1)}
-- DIP switches use user_value, not the transient digital-input set_value API.
field(':DSW1',0x40).user_value=(mode=='silent' and 0 or 0x40)
emu.register_frame_done(function()
 n=n+1
 local log=dbg.consolelog
 for i=cursor+1,#log do
  local line=log[i]
  if line and (line:match('PORT ') or line:match('SCENE ') or line:match('CUE ')) then events:write(n..'\t'..line..'\n') end
 end
 cursor=#log
 out:write(block(0xe000,8192))
 if mode~='attract' and mode~='silent' then
  if n==180 then coin:set_value(1) elseif n==183 then coin:set_value(0) end
  if mode~='credit' then
   if n==210 then start:set_value(1) elseif n==215 then start:set_value(0) end
  end
 end
 if mode=='level6' then
  if n==300 then buttons[3]:set_value(1) elseif n==303 then buttons[3]:set_value(0) end
 end
 if mode=='play' and n>400 then
  right:set_value((n%1200)<600 and 1 or 0)
  left:set_value((n%1200)>=600 and 1 or 0)
  for i,b in ipairs(buttons) do b:set_value(n%30==i*3 and 1 or 0) end
 end
 if mode=='clear' and n==1800 then
  -- Deposit-completion injection: $5604-$5619 compares E0CC to E0B0;
  -- $17B8 sets E002 bit 4, then $5447-$5459 dispatches round clear.
  for i=0,11 do p:write_u8(0xe0ce+i,1) end
  p:write_u8(0xe0cc,12);p:write_u8(0xe0cd,12)
  p:write_u8(0xe002,p:read_u8(0xe002)|0x10)
  p:write_u8(0xe02d,p:read_u8(0xe02d)&0xfe)
  -- Schedule task 0 at the game's round-clear entry, using the native
  -- scheduler descriptor format ($0117-$0123), rather than altering ROM.
  p:write_u8(0xe7d0,4);p:write_u8(0xe7d1,0);p:write_u8(0xe7d2,0)
  p:write_u8(0xe7d3,0x53);p:write_u8(0xe7d4,0x05)
 end
 if mode=='extra' and n==1800 then
  -- $5822-$5864 reaches EXTRA completion at five collected letters.
  p:write_u8(0xe0ab,5)
  p:write_u8(0xe02d,p:read_u8(0xe02d)|1)
  p:write_u8(0xe7d0,4);p:write_u8(0xe7d1,0);p:write_u8(0xe7d2,0)
  p:write_u8(0xe7d3,0x35);p:write_u8(0xe7d4,0x05)
 end
 if mode=='rare' then
  if n==1200 then
   -- Highest regular difficulty-table level, for visitor coverage.
   p:write_u8(0xe0a0,9);p:write_u8(0xe0a1,16);p:write_u8(0xe0ac,16)
   p:write_u8(0xe7d0,4);p:write_u8(0xe7d1,0);p:write_u8(0xe7d2,0)
   p:write_u8(0xe7d3,0x5f);p:write_u8(0xe7d4,0x04)
  end
  if n>1600 then
   right:set_value(n%600<36 and 1 or 0)
   for i,b in ipairs(buttons) do b:set_value(n%61==i*7 and 1 or 0) end
  end
 end
 if n%step==0 then screen:snapshot(snapshot_root..'/'..mode..'-'..string.format('%05d',n)..'.png') end
 if n==limit then out:close();events:close();m:exit() end
end)
