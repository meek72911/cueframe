#!/usr/bin/env python3
"""Actual generated 720p/1080p native Blood Program -> software FFV1 recording.
Independent verify uses bounded frame-by-frame raw decode and chart oracle.
"""
import hashlib,json,os,pathlib,queue,re,shutil,subprocess,sys,tempfile,threading,time
import psutil
R=pathlib.Path(__file__).resolve().parents[1];HOST=pathlib.Path(os.environ.get('CUEFRAME_BIN',R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe'))).resolve();CORE=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();FFMPEG=pathlib.Path(os.environ.get('FFMPEG_EXECUTABLE') or shutil.which('ffmpeg')).resolve();probe_name=os.environ.get('FFPROBE_EXECUTABLE') or shutil.which('ffprobe');FFPROBE=pathlib.Path(probe_name).resolve() if probe_name and probe_name!='off' else None;OUT=pathlib.Path(sys.argv[1]).resolve();assert OUT.is_dir() and all(x.is_file() for x in [HOST,CORE,FFMPEG]);assert FFPROBE is None or FFPROBE.is_file();checks=[];results=[]
def gate(label,result):assert result,label;checks.append(label)
def command(*args):return [str(HOST),'blood-record-hd-fixture',str(CORE),str(FFMPEG),*map(str,args)]
def measured(args):
 start=time.perf_counter();p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE);stop=threading.Event();peak=[0];samples=[0];cpu={}
 def sample():
  try:root=psutil.Process(p.pid)
  except psutil.Error:return
  while not stop.is_set():
   try:tree=[root]+root.children(recursive=True)
   except psutil.Error:break
   rss=0
   for proc in tree:
    try:
     rss+=proc.memory_info().rss;t=proc.cpu_times();key=(proc.pid,proc.create_time());cpu[key]=max(cpu.get(key,0),t.user+t.system)
    except psutil.Error:pass
   peak[0]=max(peak[0],rss);samples[0]+=1;stop.wait(.02)
 th=threading.Thread(target=sample,daemon=True);th.start()
 try:stdout,stderr=p.communicate(timeout=120)
 finally:
  stop.set();th.join(timeout=2)
  if p.poll() is None:p.kill();p.wait()
 elapsed=time.perf_counter()-start;total=sum(cpu.values());result=subprocess.CompletedProcess(args,p.returncode,stdout,stderr)
 return result,dict(sample_interval_ms=20,samples=samples[0],peak_sampled_process_tree_rss_bytes=peak[0],sampled_cpu_seconds_lower_bound=total,elapsed_seconds=elapsed,approx_sampled_cpu_cores=total/elapsed,scope='sum RSS across owned host and observed descendants, shared pages may be double-counted; sampled CPU is a lower bound, not profiler or hardware FPS')

def oracle(w,h,i):
 bg=bytes([24+i%40,32,70,255]);fg=bytes([210,80+i%100,120,255]);ow=w//5;oh=h//5;x=(i*31)%(w-ow+1);y=(i*17)%(h-oh+1);base=bg*w;patch=bg*x+fg*ow+bg*(w-x-ow);return base*y+patch*oh+base*(h-y-oh)
def inspect(path,w,h,n):
 if FFPROBE is not None:
  p=json.loads(subprocess.run([str(FFPROBE),'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_name,codec_type,width,height:frame=pts_time','-of','json',str(path)],capture_output=True,check=True,timeout=45).stdout);s=p['streams'];f=p['frames'];assert len(s)==1 and s[0]['codec_type']=='video' and s[0]['codec_name']=='ffv1' and (s[0]['width'],s[0]['height'])==(w,h) and len(f)==n;pts=[float(x['pts_time']) for x in f];probe='ffprobe'
 else:
  p=subprocess.run([str(FFMPEG),'-v','info','-xerror','-nostdin','-i',str(path),'-map','0:v:0','-vf','showinfo','-an','-f','null','-'],capture_output=True,check=True,timeout=45,text=True);log=p.stderr;assert re.findall(r'Stream #0:\d+[^\n]*?: (Video|Audio|Subtitle|Data): ([^\s,]+)',log.split('Stream mapping:',1)[0])==[('Video','ffv1')];rows=re.findall(r'\bn:\s*(\d+)\s+pts:\s*-?\d+\s+pts_time:\s*([0-9.eE+-]+)[^\n]*?\bs:(\d+)x(\d+)',log);assert len(rows)==n and all(int(k)==i and (int(a),int(b))==(w,h) for i,(k,t,a,b) in enumerate(rows));pts=[float(t) for k,t,a,b in rows];probe='ffmpeg showinfo'
 assert all(abs(t-i/30)<.0011 for i,t in enumerate(pts)) and all(x<y for x,y in zip(pts,pts[1:]))
 size=w*h*4;p=subprocess.Popen([str(FFMPEG),'-v','error','-xerror','-nostdin','-i',str(path),'-map','0:v:0','-pix_fmt','rgba','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);q=queue.Queue(1);dig=hashlib.sha256();shas=set()
 def reader():
  for _ in range(n):q.put(p.stdout.read(size))
  q.put(p.stdout.read(1))
 th=threading.Thread(target=reader,daemon=True);th.start()
 try:
  for i in range(n):
   frame=q.get(timeout=15);assert len(frame)==size and frame==oracle(w,h,i);dig.update(frame);shas.add(hashlib.sha256(frame).digest())
  assert q.get(timeout=10)==b'' and p.wait(timeout=5)==0 and len(shas)==n;th.join(timeout=2);assert not th.is_alive()
 finally:
  if p.poll() is None:p.kill();p.wait()
 return dict(probe_backend=probe,decoded_frames=n,rgba_bytes=n*size,distinct_frames=len(shas),rgba_sha256=dig.hexdigest(),file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size,max_pts_error_ms=max(abs(t-i/30)*1000 for i,t in enumerate(pts)))
with tempfile.TemporaryDirectory(prefix='native-hd-proof-',dir=OUT) as tmp:
 d=pathlib.Path(tmp)
 for preset,w,h in [('720',1280,720),('1080',1920,1080)]:
  path=d/f'program-{preset}.mkv';r,resource=measured(command(path,preset,30));assert r.returncode==0,r.stderr;receipt=json.loads(r.stdout);gate(preset+' native actual recording',receipt['complete'] and receipt['verified_decoded_pixels'] and receipt['frames']==30 and receipt['software_profile']=='throughput' and receipt['encoder_threads']==4 and receipt['decoder_threads']==2 and (receipt['width'],receipt['height'])==(w,h) and not receipt['audio']);proof=inspect(path,w,h,30);gate(preset+' exact independent decoded frames and PTS',proof['decoded_frames']==30 and proof['distinct_frames']==30);old=path.read_bytes();bad=subprocess.run(command(path,preset,30),capture_output=True,timeout=10);gate(preset+' refuses existing file unchanged',bad.returncode!=0 and path.read_bytes()==old);results.append({'preset':preset,'receipt':receipt,'independent_decode':proof,'resource_measurement':resource});
  final=OUT/f'program-{preset}-30-frames.mkv'
  with path.open('rb') as src,final.open('xb') as dst:shutil.copyfileobj(src,dst)
 for preset,n in [('invalid',1),('720',0),('1080',121)]:
  path=d/'invalid.mkv';bad=subprocess.run(command(path,preset,n),capture_output=True,timeout=10);gate('invalid HD preset/count no output',bad.returncode!=0 and not path.exists())
 for flags in [('--software=arbitrary',),('--software=baseline','--software=throughput'),('--cancel-stdin','--cancel-stdin')]:
  dest=d/'bad-profile.mkv';bad=subprocess.run(command(dest,'720',1,*flags),capture_output=True,timeout=10);gate('invalid/duplicate profile option no file',bad.returncode!=0 and not dest.exists() and not list(d.glob('*.partial.mkv')))
 p=subprocess.Popen(command(d/'cancel-hd.mkv','720',120,'--cancel-stdin'),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE);time.sleep(.3);stdout,err=p.communicate(b'cancel\n',timeout=120);assert p.returncode==0,(stdout,err);cancel=json.loads(stdout);gate('HD cancel no final output',cancel['cancelled'] and not cancel['complete'] and not (d/'cancel-hd.mkv').exists() and 0<=cancel['frames']<120);partials=list(d.glob('*.partial.mkv'))
 if cancel['frames']>0:gate('HD partial exact finalized frames',len(partials)==1 and cancel['verified_decoded_pixels'] and inspect(partials[0],1280,720,cancel['frames'])['decoded_frames']==cancel['frames'])
 else:gate('HD zero-frame cancellation not verified',not cancel['verified_decoded_pixels'])
 if os.name=='posix':
  shared=d/'shared';shared.mkdir(mode=0o777);shared.chmod(0o777);p=subprocess.run(command(shared/'bad.mkv','720',1),capture_output=True,timeout=10);gate('group/world writable output directory refused',p.returncode!=0 and not (shared/'bad.mkv').exists())
 print(json.dumps({'passed':len(checks),'checks':checks,'presets':results,'cancelled_frames':cancel['frames'],'scope':'synthetic native Blood 720p/1080p raw Program to local software FFV1, independent exact full pixel and PTS validation; no real device/GPU/OBS performance claim'}))
