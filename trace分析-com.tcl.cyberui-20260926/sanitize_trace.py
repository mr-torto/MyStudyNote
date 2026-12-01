"""Make an analysis copy; remove only cpu_idle records with cpu_id >= 4096.
Preserve all other protobuf fields byte-for-byte, except enclosing lengths.
Never modify the source trace. Timestamps are not changed.
"""
from pathlib import Path
import hashlib,json,sys
src=Path('/Users/yiyanggui/Downloads/trace.pftrace');out=Path(__file__).resolve().parent
b=src.read_bytes()
def vi(b,p):
 n=0;s=0
 while True:
  v=b[p];p+=1;n|=(v&127)<<s
  if v<128:return n,p
  s+=7
  if s>70:raise ValueError('invalid varint')
def fields(start,end):
 p=start
 while p<end:
  a=p;k,p=vi(b,p);n=k>>3;w=k&7
  if w==0:v,p=vi(b,p)
  elif w==2:
   size,p=vi(b,p);v=(p,p+size);p+=size
  elif w in (1,5):v=(p,p+(8 if w==1 else 4));p=v[1]
  else:raise ValueError((p,n,w))
  assert p<=end
  yield n,w,v,a,p
def enc(v):
 r=bytearray()
 while v>=128:r.append((v&127)|128);v>>=7
 r.append(v);return bytes(r)
def msg(n,data):return enc((n<<3)|2)+enc(len(data))+data
removed=[];packets=[];changed_packets=0
for n,w,v,a,z in fields(0,len(b)):
 if n!=1 or w!=2:packets.append(b[a:z]);continue
 # Only this packet contains an invalid CPU, as shown by the read-only scan.
 if a!=4758746:packets.append(b[a:z]);continue
 pfields=[];changed=False
 for f,fw,fv,fa,fz in fields(*v):
  if f!=1 or fw!=2:pfields.append(b[fa:fz]);continue
  bf=[];bc=False
  for q,qw,qv,qa,qz in fields(*fv):
   if q!=2 or qw!=2:bf.append(b[qa:qz]);continue
   ev=list(fields(*qv));bad=[]
   for e,ew,evv,ea,ez in ev:
    if e==13 and ew==2:
     payload={k:vv for k,ww,vv,_,_ in fields(*evv) if ww==0}
     if payload.get(2,0)>=4096:bad.append(payload)
   if bad:
    ts=next((vv for k,ww,vv,_,_ in ev if k==1 and ww==0),None)
    removed.append({'event':'cpu_idle','packet_offset':a,'event_offset':qa,'ts_ns':ts,'payload':bad,'raw_hex':b[qa:qz].hex()});bc=True
   else:bf.append(b[qa:qz])
  pfields.append(msg(f,b''.join(bf)) if bc else b[fa:fz]);changed|=bc
 packets.append(msg(n,b''.join(pfields)) if changed else b[a:z]);changed_packets+=changed
assert len(removed)==1
content=b''.join(packets);dest=out/'trace.sanitized.pftrace';dest.write_bytes(content)
receipt={'source':str(src),'source_sha256':hashlib.sha256(b).hexdigest(),'derived':str(dest),'derived_sha256':hashlib.sha256(content).hexdigest(),'source_size':len(b),'derived_size':len(content),'changed_packets':changed_packets,'removed':removed,'limitations':['One invalid cpu_idle event removed; CPU idle-state completeness at this timestamp is unavailable. Other malformed event payloads may exist; parsing success is not complete trace integrity proof.'],'timestamps_changed':False}
(out/'sanitization.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt,indent=2))
