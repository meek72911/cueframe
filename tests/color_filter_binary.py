#!/usr/bin/env python3
"""Independent signed integer oracle for actual native source-color grade."""
import hashlib,json,pathlib,random,subprocess,sys,time
B=pathlib.Path(sys.argv[1]).resolve();rng=random.Random(591302);size=128*72*4
# Exhaustive single-channel sweeps, transparent edges, retained hidden colors,
# deterministic arbitrary mixed channels with nontrivial alpha.
raw=bytes([v for i in range(256) for v in (i,255-i,i*13%256,i)]+[rng.randrange(256) for _ in range(size-1024)])
def sr(v,d):return (-1 if v<0 else 1)*((abs(v)+d//2)//d)
def oracle(sat,contrast,lift):
 out=bytearray(len(raw));offset=sr((lift-1000)*255,1000)
 for i in range(0,len(raw),4):
  y=(2126*raw[i]+7152*raw[i+1]+722*raw[i+2]+5000)//10000
  for c in range(3):
   s=y+sr((raw[i+c]-y)*sat,1000);t=sr((2*s-255)*contrast+255000,2000);out[i+c]=max(0,min(255,t+offset))
  out[i+3]=raw[i+3]
 return bytes(out)
trials=[]
for case in [(1000,1000,1000),(0,1000,1000),(1000,0,1000),(2000,2000,2000),(2000,2000,0),(1000,1000,0),(1000,1000,2000),(1300,800,1050),(650,1400,950),(1,1999,999),(1999,1,1001)]+[tuple(rng.randrange(2001) for _ in range(3)) for _ in range(20)]:
 t=time.perf_counter();p=subprocess.run([B,'color-grade-rgba8-binary',*map(str,case)],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5);ms=(time.perf_counter()-t)*1000
 assert p.returncode==0 and p.stdout==oracle(*case),case
 assert p.stdout[3::4]==raw[3::4]
 trials.append({'settings':case,'sha256':hashlib.sha256(p.stdout).hexdigest(),'elapsed_ms':ms})
for args,body in [(['2001','1000','1000'],raw),(['1000','2001','1000'],raw),(['1000','1000','2001'],raw),(['-1','1000','1000'],raw),(['1000','1000','1000'],raw[:-1]),(['1000','1000','1000'],raw+b'x')]:
 p=subprocess.run([B,'color-grade-rgba8-binary',*args],input=body,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5);assert p.returncode!=0 and p.stdout==b'',args
print(json.dumps({'trials':trials,'exact_bytes':len(trials)*len(raw),'exact_frames':len(trials),'refusal_cases':6,'scope':'native standalone fixed source RGBA grade, no live/HDR/color managed/GPU claim'},indent=2))
