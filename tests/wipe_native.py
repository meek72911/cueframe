#!/usr/bin/env python3
"""Independent exact directional native wipe oracle including arbitrary RGBA."""
import hashlib,json,pathlib,statistics,subprocess,sys,time
DIRECTIONS=['wipe-left-to-right','wipe-right-to-left','wipe-top-to-bottom','wipe-bottom-to-top']
def frame(a,b,w,h,direction,step,steps):
 t=step*1000//steps;out=bytearray()
 n=w*t//1000;m=h*t//1000
 for y in range(h):
  start=y*w*4;end=start+w*4
  if direction==DIRECTIONS[0]:out+=b[start:start+n*4]+a[start+n*4:end]
  elif direction==DIRECTIONS[1]:out+=a[start:start+(w-n)*4]+b[start+(w-n)*4:end]
  elif direction==DIRECTIONS[2]:out+=(b if y<m else a)[start:end]
  elif direction==DIRECTIONS[3]:out+=(b if y>=h-m else a)[start:end]
  else:raise ValueError(direction)
 return bytes(out)
if __name__=='__main__':
 B=str(pathlib.Path(sys.argv[1]).resolve());checks=[];records=[];counts=0
 for w,h in [(128,72),(640,360)]:
  n=w*h*4;a=bytes((i*11+i//19)%256 for i in range(n));b=bytes((i*13+91+i//23)%256 for i in range(n));cmd='transition-scaled-wipe-rgba8-binary' if w==640 else 'transition-wipe-rgba8-binary'
  for direction in DIRECTIONS:
   for steps in [1,6,15,30]:
    t=time.perf_counter();r=subprocess.run([B,cmd,str(steps),direction],input=a+b,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10);ms=(time.perf_counter()-t)*1000;assert r.returncode==0 and len(r.stdout)==n*(steps+1);hashes=[]
    for i in range(steps+1):
     expected=frame(a,b,w,h,direction,i,steps);assert r.stdout[i*n:(i+1)*n]==expected,(w,direction,steps,i);hashes.append(hashlib.sha256(expected).hexdigest());counts+=1
    checks.append(f'exact {w} {direction} {steps}');records.append({'w':w,'direction':direction,'steps':steps,'ms':ms,'hashes':hashes})
  for args,inp in [(['6','unknown'],a+b),(['0',DIRECTIONS[0]],a+b),(['31',DIRECTIONS[0]],a+b),(['6',DIRECTIONS[0]],a+b+b'x'),(['6',DIRECTIONS[0]],a+b[:-1])]:
   r=subprocess.run([B,cmd,*args],input=inp,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10);assert r.returncode!=0 and not r.stdout;checks.append('atomic invalid '+str((w,args,len(inp))))
 print(json.dumps({'passed':len(checks),'frames_verified':counts,'checks':checks,'records':records,'scope':'actual binary bounded four-direction complete RGBA hard edge wipe, no GPU/FPS/live'},indent=2))
