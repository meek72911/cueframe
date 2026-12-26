#!/usr/bin/env python3
"""Actual private native Blood Program recording via trusted FFmpeg; verify every decoded pixel and PTS."""
import json,hashlib,os,pathlib,re,subprocess,sys,tempfile,time,shutil
R=pathlib.Path(__file__).resolve().parents[1];HOST=pathlib.Path(os.environ.get('CUEFRAME_BIN',R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe'))).resolve();CORE=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();FFMPEG=pathlib.Path(os.environ.get('FFMPEG_EXECUTABLE') or shutil.which('ffmpeg')).resolve();probe_name=os.environ.get('FFPROBE_EXECUTABLE') or shutil.which('ffprobe'); FFPROBE=pathlib.Path(probe_name).resolve() if probe_name and probe_name!='off' else None;OUT=pathlib.Path(sys.argv[1]).resolve();assert all(x.is_file() for x in [HOST,CORE,FFMPEG]);assert FFPROBE is None or FFPROBE.is_file();assert OUT.is_dir(); W,H=128,72;checks=[]
def gate(label,result):assert result,label;checks.append(label)
def both(args,timeout=120,input=None):return subprocess.run([str(HOST),'blood-record-fixture',str(CORE),str(FFMPEG),*map(str,args)],input=input,capture_output=True,timeout=timeout)
def check_file(path,frames):
 if FFPROBE is not None:
  prob=subprocess.run([str(FFPROBE),'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_name,codec_type,width,height,avg_frame_rate:frame=pts_time','-of','json',str(path)],capture_output=True,check=True,timeout=30);p=json.loads(prob.stdout);streams=p['streams'];fr=p['frames'];assert len(streams)==1 and streams[0]['codec_type']=='video' and streams[0]['codec_name']=='ffv1' and (streams[0]['width'],streams[0]['height'])==(W,H) and len(fr)==frames;pts=[float(f['pts_time']) for f in fr];probe_backend='ffprobe'
 else:
  prob=subprocess.run([str(FFMPEG),'-v','info','-xerror','-nostdin','-i',str(path),'-map','0:v:0','-vf','showinfo','-an','-f','null','-'],capture_output=True,check=True,timeout=30,text=True);log=prob.stderr;input_info=log.split('Stream mapping:',1)[0];streams=re.findall(r'Stream #0:\d+[^\n]*?: (Video|Audio|Subtitle|Data): ([^\s,]+)',input_info);assert streams==[('Video','ffv1')],streams;rows=re.findall(r'\bn:\s*(\d+)\s+pts:\s*-?\d+\s+pts_time:\s*([0-9.eE+-]+)[^\n]*?\bs:(\d+)x(\d+)',log);assert len(rows)==frames and all(int(n)==i and (int(w),int(h))==(W,H) for i,(n,t,w,h) in enumerate(rows));pts=[float(t) for n,t,w,h in rows];probe_backend='ffmpeg showinfo'
 assert all(abs(t-i/30)<0.0011 for i,t in enumerate(pts)) and all(x<y for x,y in zip(pts,pts[1:]));
 decoded=subprocess.run([str(FFMPEG),'-v','error','-xerror','-nostdin','-i',str(path),'-map','0:v:0','-pix_fmt','rgba','-f','rawvideo','pipe:1'],capture_output=True,check=True,timeout=30).stdout;assert len(decoded)==frames*W*H*4; expected=bytearray()
 for i in range(frames):
  bg=bytes([24+i%40,32,70,255]);fg=bytes([210,80+i%100,120,255]);x=(i*3)%(W-24+1);y=(i*2)%(H-16+1)
  for row in range(H):expected.extend(bg*W if not y<=row<y+16 else bg*x+fg*24+bg*(W-x-24))
 assert decoded==expected
 return dict(probe_backend=probe_backend,decoded=frames,first_pts=pts[0],last_pts=pts[-1],max_pts_error_ms=max(abs(t-i/30)*1000 for i,t in enumerate(pts)),rgba_bytes=len(decoded),rgba_sha256=hashlib.sha256(decoded).hexdigest(),file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size)
with tempfile.TemporaryDirectory(prefix='record-proof-',dir=OUT) as tmp:
 d=pathlib.Path(tmp);target=d/'program-fixture.mkv';r=both([target,120]);assert r.returncode==0,r.stderr;receipt=json.loads(r.stdout);gate('actual complete native+lossless output',receipt['complete'] and receipt['verified_decoded_pixels'] and receipt['frames']==120 and receipt['audio']==False and target.is_file());exact=check_file(target,120);gate('independent full frame/PTS/RGBA verification',exact['decoded']==120 and exact['rgba_bytes']==120*W*H*4)
 # New explicit file is never overwritten.
 old=target.read_bytes();r=both([target,30]);gate('existing output refused unchanged',r.returncode!=0 and target.read_bytes()==old);gate('normal completion leaves no temporary output',not list(d.glob('*.partial.mkv')))
 for n in [0,301]:r=both([d/f'bad{n}.mkv',n]);gate('frame cap/exclusive output refusal',r.returncode!=0 and not (d/f'bad{n}.mkv').exists())
 r=both([d/'bad.mp4',12]);gate('wrong container refused without file',r.returncode!=0 and not (d/'bad.mp4').exists())
 # Explicit cancellation mid-take, after several synthetic frames if possible.
 p=subprocess.Popen([str(HOST),'blood-record-fixture',str(CORE),str(FFMPEG),str(d/'cancelled.mkv'),'300','--cancel-stdin'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE);time.sleep(.3);stdout,stderr=p.communicate(b'cancel\n',timeout=45);assert p.returncode==0,(stdout,stderr);cancel=json.loads(stdout);gate('cancel retains no final filename',cancel['cancelled'] and not cancel['complete'] and not (d/'cancelled.mkv').exists() and 0<=cancel['frames']<300);partials=list(d.glob('*.partial.mkv'))
 if cancel['frames']>0:
  gate('cancelled partial finalized and verified',len(partials)==1 and cancel['verified_decoded_pixels'] and check_file(partials[0],cancel['frames'])['decoded']==cancel['frames'])
 else:gate('zero-frame cancel not described as verified',not cancel['verified_decoded_pixels'])
 # Save only validated synthetic proof to a new filename.
 proof=OUT/'program-fixture-120-frames.mkv'
 with target.open('rb') as input_clip,proof.open('xb') as output_clip:shutil.copyfileobj(input_clip,output_clip)
 # Trusted fixture child failure (POSIX only) must not overwrite or make false final file.
 if os.name=='posix':
  fake=d/'failed-child';fake.write_text('#!'+sys.executable+'\nraise SystemExit(2)\n');fake.chmod(0o700);failed=d/'failed.mkv';q=subprocess.run([str(HOST),'blood-record-fixture',str(fake),str(FFMPEG),str(failed),'10'],capture_output=True,timeout=15);gate('failed native child never creates final',q.returncode!=0 and not failed.exists())
  bad_enc=d/'bad-encoder';bad_enc.write_text('#!'+sys.executable+'\nimport sys;sys.stdin.buffer.read();sys.stdout.buffer.write(b"bad")\n');bad_enc.chmod(0o700);bad=d/'bad-encoder.mkv';q=subprocess.run([str(HOST),'blood-record-fixture',str(CORE),str(bad_enc),str(bad),'10'],capture_output=True,timeout=15);gate('encoder output verification failure never publishes',q.returncode!=0 and not bad.exists())
  hang=d/'nonreading-core';hang.write_text('#!'+sys.executable+'\nimport time;time.sleep(60)\n');hang.chmod(0o700);hung=d/'timeout.mkv';start=time.monotonic();q=subprocess.run([str(HOST),'blood-record-fixture',str(hang),str(FFMPEG),str(hung),'10'],capture_output=True,timeout=15);gate('nonreading native child deadline and no final',q.returncode!=0 and not hung.exists() and 4.5<time.monotonic()-start<12)
 # Output race between initial absence check and final publication.
 race=d/'race.mkv';before=set(d.glob('*.partial.mkv'));p=subprocess.Popen([str(HOST),'blood-record-fixture',str(CORE),str(FFMPEG),str(race),'300'],stdout=subprocess.PIPE,stderr=subprocess.PIPE);deadline=time.monotonic()+5
 while not(set(d.glob('*.partial.mkv'))-before) and p.poll() is None and time.monotonic()<deadline:time.sleep(.005)
 assert p.poll() is None and (set(d.glob('*.partial.mkv'))-before)
 with race.open('xb') as fixture:fixture.write(b'PREEXISTING-RACE')
 out,err=p.communicate(timeout=45);gate('atomic no-overwrite publication race',p.returncode!=0 and race.read_bytes()==b'PREEXISTING-RACE')
 gate('race verified partial preserved',any(x.stat().st_size>0 for x in set(d.glob('*.partial.mkv'))-before));
 print(json.dumps({'passed':len(checks),'checks':checks,'receipt':receipt,'independent_decode':exact,'cancelled_frames':cancel['frames'],'scope':'offline synthetic 128x72 native Blood Program -> trusted local FFmpeg lossless MKV; not screen capture/live FPS/encoder benchmark'}))
