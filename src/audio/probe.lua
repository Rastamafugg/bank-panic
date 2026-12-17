local m=manager:machine()
local cpu=m.devices[':maincpu']
local p=cpu.spaces['program']
local dbg=m:debugger()
assert(m:ioport().ports[':beckerport']:read()==0)
cpu:debug():wpset(p,'w',0xffdf,1,'pc >= 0x300 && pc < 0x500','printf "HANDOFF"; g')
cpu:debug():wpset(p,'w',0xff40,1,'1','printf "BANK %02x",wpdata; g')
cpu:debug():wpset(p,'w',0xff41,1,'1','printf "PSG %02x %d",wpdata,totalcycles; g')
local function key(row,mask,value)
 for _,field in pairs(m:ioport().ports[':row'..row].fields) do
  if field.mask==mask then field:set_value(value); return end
 end
 error('missing key')
end
local cursor,frame=0,0
emu.register_frame_done(function()
 local c=dbg.consolelog
 while cursor<#c do
  cursor=cursor+1
  print(c[cursor])
 end
 if negative then
  if cpu.state['PC'].value==halt and p:read_u8(1)==17 and frame==0 then
   print('NEGATIVE 17')
   frame=1
  end
  return
 end
 if p:read_u8(0x2d)~=165 or p:read_u8(0)~=165 then return end
 frame=frame+1
 assert(p:read_u8(71)==0)
 if frame==1 then
  local proof=''
  for a=0,10 do proof=proof..string.format('%02x',p:read_u8(a)) end
  print('BOOT '..proof)
  key(0,16,1)
 elseif frame==6 then
  assert(p:read_u8(73)==1)
  key(0,16,0)
 elseif frame==10 then key(2,1,1)
 elseif frame==15 then
  assert(p:read_u8(80)>0)
  print('KEY PLAY')
  key(2,1,0)
 elseif frame==60 then key(4,2,1)
 elseif frame==65 then
  assert(p:read_u8(80)>0 and p:read_u8(96)>0)
  print('KEY OVERLAP')
  key(4,2,0)
 elseif frame==180 then key(2,8,1)
 elseif frame==185 then
  key(2,8,0)
  assert(p:read_u8(80)==0 and p:read_u8(96)==0)
  print('KEY STOP')
 end
end,'phase4')
