#!/usr/bin/env python3
"""Actual bounded native 640 RGBA fade exact premultiplied oracle for every frame."""
import hashlib,json,pathlib,subprocess,sys,time,statistics
B=str(pathlib.Path(sys.argv[1]).resolve());N=640*360*4
A=[[255,0,25,0],[240,200,10,255],[20,80,240,100],[255,180,0,1],[10,20,30,128],[255,100,200,0]];Z=[[0,255,25,255],[0,10,200,0],[250,40,10,150],[120,10,40,0],[30,250,100,200],[10,10,10,0]];repeat=N//(4*len(A));assert repeat*4*len(A)==N
frombytes=bytes(v for p in A for v in p)*repeat;tobytes=bytes(v for p in Z for v in p)*repeat

def pixel(a,b,t):
 if t==0:return a
 if t==1000:return b
 aa=a[3]*(1000-t);bb=b[3]*t;alpha=aa+bb
 return [0,0,0,0] if alpha<500 else [(a[c]*aa+b[c]*bb+alpha//2)//alpha for c in range(3)]+[(alpha+500)//1000]
def expected(a,b,steps,i):return bytes(v for x,y in zip(a,b) for v in pixel(x,y,i*1000//steps))*repeat
if __name__=='__main__':
 checks=[];records=[]
 for steps in [6,15,30]:
  start=time.perf_counter();r=subprocess.run([B,'transition-scaled-rgba8-binary',str(steps)],input=frombytes+tobytes,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10);ms=(time.perf_counter()-start)*1000;assert r.returncode==0 and len(r.stdout)==(steps+1)*N,(r.returncode,len(r.stdout),r.stderr)
  for i in range(steps+1):assert r.stdout[i*N:(i+1)*N]==expected(A,Z,steps,i),(steps,i)
  checks.append(f'{steps+1} full native frames exact premultiplied rgba');records.append({'steps':steps,'frames':steps+1,'raw_bytes':len(r.stdout),'sha256':hashlib.sha256(r.stdout).hexdigest(),'process_ipc_ms':ms})
 for name,steps,raw in [('zero',0,frombytes+tobytes),('over',31,frombytes+tobytes),('truncated',6,frombytes),('extra',6,frombytes+tobytes+b'x')]:
  r=subprocess.run([B,'transition-scaled-rgba8-binary',str(steps)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10);assert r.returncode!=0 and not r.stdout,name;checks.append(name+' refuses before output')
 print(json.dumps({'passed':len(checks),'checks':checks,'exact_frames':54,'records':records,'scope':'actual native 640x360 premultiplied RGBA fade, shared Linux process+raw IPC; no display, capture or realtime claim'},indent=2))
