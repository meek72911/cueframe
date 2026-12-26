#!/usr/bin/env python3
"""Alternating paired actual native baseline/active-edge raster, exact full output."""
import hashlib,json,pathlib,os,re,statistics,subprocess,sys,time,threading
from workspace_sans_native import capsule
from scaled_preview_native import W,H
old,new=map(lambda p:str(pathlib.Path(p).resolve()),sys.argv[1:3]);assert old!=new
profiles=[('Live now',20,700,96,2),('Cueframe',20,400,116,1),('@W&gQ',24,700,120,0)]
results=[]
def measure(binary,command,raw):
 start=time.perf_counter();p=subprocess.Popen([binary,command],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE);result={};errors=[]
 def write():
  try:p.stdin.write(raw);p.stdin.close()
  except Exception as e:errors.append(str(e))
 def read(name,stream,cap):
  try:result[name]=stream.read(cap+1);stream.close()
  except Exception as e:errors.append(str(e))
 threads=[threading.Thread(target=write),threading.Thread(target=read,args=('out',p.stdout,921618)),threading.Thread(target=read,args=('err',p.stderr,65536))]
 for t in threads:t.start()
 sampled=[]
 while True:
  pid,status,usage=os.wait4(p.pid,os.WNOHANG)
  if pid:break
  try:
   # Only the just-launched owned native child. Linux VmHWM after exec;
   # wait4 RSS can include inherited pre-exec process high-water values.
   status_text=pathlib.Path(f'/proc/{p.pid}/status').read_text();name=re.search(r'^Name:\s+(.*)$',status_text,re.M);hwm=re.search(r'^VmHWM:\s+(\d+) kB$',status_text,re.M)
   if name and name[1]=='cueframe-core' and hwm:sampled.append(int(hwm[1]))
  except (FileNotFoundError,PermissionError,ProcessLookupError):pass
  if time.perf_counter()-start>10:p.kill();pid,status,usage=os.wait4(p.pid,0);break
  time.sleep(.0005)
 p.returncode=os.waitstatus_to_exitcode(status)
 for t in threads:t.join(timeout=2)
 ms=(time.perf_counter()-start)*1000;assert p.returncode==0 and not errors and not result['err'] and len(result['out'])<=921618,(p.returncode,result.get('err'),errors);return result['out'],{'wall_ms':ms,'rss_kib':usage.ru_maxrss,'user_s':usage.ru_utime,'system_s':usage.ru_stime,'sampled_exec_vm_hwm_kib':max(sampled) if sampled else None}
def stats(trials):
 samples=[t['sampled_exec_vm_hwm_kib'] for t in trials if t['sampled_exec_vm_hwm_kib'] is not None];return {'sampled_exec_vm_hwm_count':len(samples),'sampled_exec_vm_hwm_median_kib':statistics.median(samples) if samples else None,'sampled_exec_vm_hwm_max_kib':max(samples) if samples else None,'median_ms':statistics.median(t['wall_ms'] for t in trials),'p95_ms':sorted(t['wall_ms'] for t in trials)[-1],'median_rss_kib':statistics.median(t['rss_kib'] for t in trials),'max_rss_kib':max(t['rss_kib'] for t in trials),'total_cpu_ms':1000*sum(t['user_s']+t['system_s'] for t in trials)}
for text,size,weight,width,align in profiles:
 obj=capsule(text,size,weight,width,align,[240,199,91,255],4,4,128,72);raw=json.dumps(obj,separators=(',',':')).encode()
 for hd in [False,True]:
  command='compose-scaled-workspace-preview-stdin' if hd else 'compose-workspace-reference-stdin';a,_=measure(old,command,raw);b,_=measure(new,command,raw);assert a==b and (len(a)==921618 if hd else len(json.loads(a)['rgba'])==128*72*4);trials={'before':[],'after':[]}
  for i in range(12):
   order=[('before',old),('after',new)] if i%2==0 else [('after',new),('before',old)]
   for label,binary in order:
    out,metric=measure(binary,command,raw);assert out==a,(text,hd,i,label);trials[label].append(metric)
  m={k:stats(v) for k,v in trials.items()};results.append({'text':text,'size':size,'weight':weight,'width':width,'align':align,'hd':hd,'exact_sha256':hashlib.sha256(a).hexdigest(),'output_bytes':len(a),'before':m['before'],'after':m['after'],'median_speedup':m['before']['median_ms']/m['after']['median_ms'],'trials':trials})
report={'scope':'paired alternating separate Linux native processes, actual exact complete binary/legacy JSON output; time includes startup, import, raster/composition and IPC. Single shared machine, not realtime/GPU/FPS. Linux wait4 per-child CPU and RSS (may include pre-exec high-water); separately sampled owned child post-exec VmHWM, not guaranteed final peak. Bounded concurrent pipes.','baseline_sha256':hashlib.sha256(pathlib.Path(old).read_bytes()).hexdigest(),'candidate_sha256':hashlib.sha256(pathlib.Path(new).read_bytes()).hexdigest(),'pairs':len(results)*12,'exact_outputs':len(results)*24,'profiles':results};print(json.dumps(report,indent=2))
