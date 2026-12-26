#!/usr/bin/env python3
"""Actual raw native Blood HD Program frames, exact synthetic independent oracle."""
import hashlib,json,os,pathlib,queue,statistics,subprocess,threading,time
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();results=[]
def oracle(w,h,i):
 bg=bytes([24+i%40,32,70,255]);fg=bytes([210,80+i%100,120,255]);ow=w//5;oh=h//5;x=(i*31)%(w-ow+1);y=(i*17)%(h-oh+1);base=bg*w;patch=bg*x+fg*ow+bg*(w-x-ow);return base*y+patch*oh+base*(h-y-oh)
for preset,w,h in [('720',1280,720),('1080',1920,1080)]:
 n=30;size=w*h*4;p=subprocess.Popen([str(B),'compose-hd-fixture-binary',preset,str(n)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);q=queue.Queue(1);dig=hashlib.sha256();shas=set();samples=[];start=time.perf_counter()
 def reader():
  try:
   for i in range(n):
    t=time.perf_counter();chunk=p.stdout.read(size);q.put((chunk,(time.perf_counter()-t)*1000));
   q.put((p.stdout.read(1),0))
  except Exception: q.put((b'',0))
 th=threading.Thread(target=reader,daemon=True);th.start()
 try:
  for i in range(n):
   pixels,elapsed=q.get(timeout=15);assert len(pixels)==size and pixels==oracle(w,h,i),(preset,i,len(pixels));samples.append(elapsed);dig.update(pixels);shas.add(hashlib.sha256(pixels).digest())
  extra,_=q.get(timeout=5);assert extra==b'' and p.wait(timeout=5)==0;assert len(shas)==n;th.join(timeout=2);assert not th.is_alive()
 finally:
  if p.poll() is None:p.kill();p.wait()
 results.append(dict(preset=preset,width=w,height=h,frames=n,rgba_bytes=n*size,distinct_frames=len(shas),sha256=dig.hexdigest(),read_p50_ms=statistics.median(samples),read_p95_ms=sorted(samples)[28],total_ms=(time.perf_counter()-start)*1000,scope='native raw Program fixture including pipe reads and scheduler; not GPU/display FPS'))
for args in [('invalid','1'),('720','0'),('1080','121'),('720','-1'),('720','abc')]:
 r=subprocess.run([str(B),'compose-hd-fixture-binary',*args],capture_output=True,timeout=5);assert r.returncode!=0 and not r.stdout,args
print(json.dumps({'presets':results,'invalid_refused':5,'scope':'actual native Blood binary 720p/1080p generated RGBA frames, no camera/desktop/live'}))
