#!/usr/bin/env python3
"""Controlled exact same-workload offline HD FFV1 software profile comparison."""
import hashlib,json,os,pathlib,shutil,statistics,subprocess,tempfile,threading,time
import psutil
R=pathlib.Path(__file__).resolve().parents[1];HOST=pathlib.Path(os.environ.get('CUEFRAME_BIN',R/'target/release/cueframe')).resolve();CORE=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();FFMPEG=pathlib.Path(os.environ.get('FFMPEG_EXECUTABLE') or shutil.which('ffmpeg')).resolve();FFPROBE=pathlib.Path(os.environ.get('FFPROBE_EXECUTABLE') or shutil.which('ffprobe')).resolve();assert all(x.is_file() for x in (HOST,CORE,FFMPEG,FFPROBE))
FOCUSED=os.environ.get('CUEFRAME_PROFILE_COMPARE')=='focused'
PROFILES=['baseline','throughput'] if FOCUSED else ['baseline','balanced','memory','throughput'];TRIALS=5 if FOCUSED else 3
CASES={'720':(1280,720,'f488313ee034a3beca042a99b61b316b6dba170813b3a9e584ccac31461e4ffe'),'1080':(1920,1080,'0293ac82cc3880367b90be1639b2748ca249badf31f8bff7bbc7dfb735316c09')}
def measure(args):
 start=time.perf_counter();p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE);stop=threading.Event();peak=[0];count=[0];cpu={}
 def sample():
  try:root=psutil.Process(p.pid)
  except psutil.Error:return
  while not stop.is_set():
   try:tree=[root]+root.children(recursive=True)
   except psutil.Error:break
   rss=0
   for proc in tree:
    try:rss+=proc.memory_info().rss;t=proc.cpu_times();key=(proc.pid,proc.create_time());cpu[key]=max(cpu.get(key,0),t.user+t.system)
    except psutil.Error:pass
   peak[0]=max(peak[0],rss);count[0]+=1;stop.wait(.02)
 th=threading.Thread(target=sample,daemon=True);th.start()
 try:out,err=p.communicate(timeout=120)
 finally:
  stop.set();th.join(timeout=5)
  if p.poll() is None:p.kill();p.wait()
 assert p.returncode==0,err
 r=json.loads(out);assert r['complete'] and r['verified_decoded_pixels'] and r['frames']==30
 return dict(receipt=r,wall_ms=(time.perf_counter()-start)*1000,peak_sampled_tree_rss_bytes=peak[0],sampled_cpu_seconds_lower_bound=sum(cpu.values()),samples=count[0])
def decode(path,case):
 w,h,expected=CASES[case];info=json.loads(subprocess.run([str(FFPROBE),'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_name,codec_type,width,height:frame=pts_time','-of','json',str(path)],capture_output=True,check=True,timeout=45).stdout);s=info['streams'];pts=[float(x['pts_time']) for x in info['frames']];assert len(s)==1 and s[0]['codec_type']=='video' and s[0]['codec_name']=='ffv1' and (s[0]['width'],s[0]['height'])==(w,h) and len(pts)==30 and all(abs(t-i/30)<.0011 for i,t in enumerate(pts));
 p=subprocess.Popen([str(FFMPEG),'-v','error','-xerror','-nostdin','-threads','2','-i',str(path),'-map','0:v:0','-pix_fmt','rgba','-threads','2','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);sha=hashlib.sha256();length=0
 try:
  while chunk:=p.stdout.read(1024*1024):sha.update(chunk);length+=len(chunk);assert length<=w*h*4*30
  assert p.wait(timeout=45)==0
 finally:
  if p.poll() is None:p.kill();p.wait()
 assert length==w*h*4*30 and sha.hexdigest()==expected
 return dict(rgba_bytes=length,rgba_sha256=expected,pts_max_error_ms=max(abs(t-i/30)*1000 for i,t in enumerate(pts)))
def args(path,preset,profile):return [str(HOST),'blood-record-hd-fixture',str(CORE),str(FFMPEG),str(path),preset,'30','--software='+profile]
rows=[]
with tempfile.TemporaryDirectory(prefix='hd-profile-') as d:
 d=pathlib.Path(d)
 for preset in CASES:
  # One baseline warmup per resolution, no timing in comparison.
  path=d/f'{preset}-warm.mkv';measure(args(path,preset,'baseline'));decode(path,preset)
  for t in range(TRIALS):
   # Rotate order; same resolution and same fixture for every paired block.
   offset=t%len(PROFILES);order=PROFILES[offset:]+PROFILES[:offset]
   for profile in order:
    path=d/f'{preset}-{t}-{profile}.mkv';r=measure(args(path,preset,profile));assert r['receipt']['software_profile']==profile;proof=decode(path,preset);rows.append(dict(preset=preset,trial=t,profile=profile,**r,independent_decode=proof));print(f'{preset} {t} {profile} wall={r["wall_ms"]:.1f}ms rss={r["peak_sampled_tree_rss_bytes"]}',file=__import__('sys').stderr,flush=True)
summary={}
for preset in CASES:
 summary[preset]={}
 for profile in PROFILES:
  a=[x for x in rows if x['preset']==preset and x['profile']==profile];med=lambda v:statistics.median(v);summary[preset][profile]={'n':len(a),'wall_p50_ms':med([x['wall_ms'] for x in a]),'wall_range_ms':[min(x['wall_ms']for x in a),max(x['wall_ms']for x in a)],'rss_p50_bytes':med([x['peak_sampled_tree_rss_bytes']for x in a]),'cpu_p50_seconds_lower_bound':med([x['sampled_cpu_seconds_lower_bound']for x in a]),'pipe_p95_p50_ms':med([x['receipt']['pipe_p95_ms']for x in a]),'verify_p50_ms':med([x['receipt']['verify_ms']for x in a]),'independent_exact':all(x['independent_decode']['rgba_sha256']==CASES[preset][2]for x in a)}
print(json.dumps({'trials_per_profile_preset':TRIALS,'tests':len(rows),'summary':summary,'raw':rows,'scope':'same native generated 30 frames, exact FFV1 software output, rotated order; summed sampled owned process tree RSS may double-count shared pages, CPU times lower bounds; shared cloud, no hardware/real-time/OBS claims'}))
