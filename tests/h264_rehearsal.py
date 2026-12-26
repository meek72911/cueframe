#!/usr/bin/env python3
"""Actual local H.264/AAC software encoding, lossy quality and PTS proof."""
import hashlib,json,math,os,pathlib,statistics,subprocess,sys,time
import numpy as np,psutil
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True,mode=0o700)
H=pathlib.Path(os.environ.get("CUEFRAME_BIN",R/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
FF=pathlib.Path(os.environ.get("FFMPEG_EXECUTABLE","/usr/bin/ffmpeg")).resolve();FP=os.environ.get("FFPROBE_EXECUTABLE","ffprobe")
checks=[]
def gate(n,x):assert x,n;checks.append(n)
def invoke(out,profile,n,flags=(),data=None,source=B,encoder=FF):
    return subprocess.run([H,"blood-encode-h264-rehearsal",source,encoder,out,profile,str(n),*flags],input=data,capture_output=True,timeout=120)
def capture(path,profile,n):
    proc=subprocess.Popen([H,"blood-encode-h264-rehearsal",B,FF,path,profile,str(n)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    root=psutil.Process(proc.pid);peak=0;cpu={};samples=0;started=time.monotonic()
    while proc.poll() is None:
        try:children=[root]+root.children(recursive=True)
        except psutil.Error:children=[]
        rss=0
        for x in children:
            try:r=x.memory_info().rss;t=x.cpu_times();rss+=r;cpu[x.pid]=max(cpu.get(x.pid,0),t.user+t.system)
            except psutil.Error:pass
        peak=max(peak,rss);samples+=1
        if time.monotonic()-started>120:proc.kill();proc.wait();raise RuntimeError("codec timeout")
        time.sleep(.02)
    out,err=proc.communicate();assert proc.returncode==0,err
    return json.loads(out),dict(elapsed_seconds=time.monotonic()-started,peak_sampled_tree_rss_bytes=peak,sampled_cpu_seconds_lower_bound=sum(cpu.values()),sample_count=samples,scope="sum sampled RSS may double count; CPU lower bound; shared cloud offline software, not live")
def independently_decode(path,w,h,n):
    info=json.loads(subprocess.check_output([FP,"-v","error","-show_streams","-show_frames","-show_packets","-show_entries","stream=codec_type,codec_name,width,height,pix_fmt,has_b_frames,sample_rate,channels,avg_frame_rate,profile:frame=media_type,best_effort_timestamp_time,key_frame,nb_samples,pict_type:packet=codec_type,pts_time,dts_time,size,flags","-of","json",path],timeout=30))
    streams=info["streams"];video=next(s for s in streams if s["codec_type"]=="video");audio=next(s for s in streams if s["codec_type"]=="audio")
    # Combined show_frames/show_packets output is explicit typed interleave.
    rows=info.get("packets_and_frames",[]);vf=[r for r in rows if r.get("type")=="frame" and r.get("media_type")=="video"];af=[r for r in rows if r.get("type")=="frame" and r.get("media_type")=="audio"];vp=[r for r in rows if r.get("type")=="packet" and r.get("codec_type")=="video"];ap=[r for r in rows if r.get("type")=="packet" and r.get("codec_type")=="audio"]
    assert video["codec_name"]=="h264" and video["width"]==w and video["height"]==h and video["pix_fmt"]=="yuv420p" and video["has_b_frames"]==0 and audio["codec_name"]=="aac" and audio["sample_rate"]=="48000" and audio["channels"]==2
    assert len(vf)==n and len(vp)==n and all(r["pict_type"]!="B" for r in vf)
    keys=[i for i,r in enumerate(vf) if r["key_frame"]==1];assert keys==list(range(0,n,60)),keys
    first=float(vf[0]["best_effort_timestamp_time"]);ve=max(abs(float(f["best_effort_timestamp_time"])-first-i/30)*1000 for i,f in enumerate(vf));assert ve<=1
    audio_first=float(af[0]["best_effort_timestamp_time"]);count=0;ae=0
    for f in af:
        ae=max(ae,abs(float(f["best_effort_timestamp_time"])-audio_first-count/48000)*1000);count+=int(f["nb_samples"])
    assert ae<=1.1 and n*1600<=count<=n*1600+4096 and abs(first-audio_first)<=.05
    p=subprocess.Popen([FF,"-v","error","-i",path,"-map","0:v","-f","rawvideo","-pix_fmt","rgba","-threads","2","-fps_mode","passthrough","-"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    sse=0;min_psnr=100.;worst=0;ow=w//5;oh=h//5
    try:
        for i in range(n):
            raw=p.stdout.read(w*h*4);assert len(raw)==w*h*4
            actual=np.frombuffer(raw,dtype=np.uint8).reshape(h,w,4)
            expected=np.empty((h,w,3),dtype=np.uint8);expected[:]=[24+i%40,32,70]
            x=(i*31)%(w-ow+1);y=(i*17)%(h-oh+1);expected[y:y+oh,x:x+ow]=[210,80+i%100,120]
            delta=actual[:,:,:3].astype(np.int16)-expected.astype(np.int16);err=int(np.sum(delta.astype(np.int32)**2,dtype=np.int64));sse+=err;worst=max(worst,int(np.max(np.abs(delta))))
            psnr=100 if err==0 else 10*math.log10(65025/(err/(w*h*3)));min_psnr=min(min_psnr,psnr)
        assert p.stdout.read(1)==b"" and p.wait(timeout=10)==0
    finally:
        if p.poll() is None:p.kill();p.wait(timeout=5)
    aggregate=100 if sse==0 else 10*math.log10(65025/(sse/(w*h*3*n)))
    assert min_psnr>=30
    aud=subprocess.check_output([FF,"-v","error","-i",path,"-map","0:a","-f","s16le","-acodec","pcm_s16le","-"],timeout=15)
    actual=np.frombuffer(aud,dtype="<i2").reshape(-1,2).astype(np.float64)
    sample=np.arange(n*1600,dtype=np.int64)
    expected=np.zeros((len(sample),2),dtype=np.int64)
    for src in range(4):
        v=np.column_stack(((sample*83+src*701)%12000-6000,(sample*151+src*913)%16000-8000))
        if src==1:v[24000:48000]=0;v[48000:]=(np.sign(v[48000:])* (np.abs(v[48000:])//2))
        expected+=v
    expected=np.sign(expected)*(np.abs(expected)//2);target=expected[:4096].astype(np.float64)
    scores=[]
    for lag in range(0,min(2048,len(actual)-len(target))+1):
        a=actual[lag:lag+len(target)];scores.append(float(np.sum(a*target)/(np.linalg.norm(a)*np.linalg.norm(target)+1e-12)))
    lag=int(np.argmax(scores));corr=scores[lag]
    assert corr>=.7 and len(actual)==count
    aligned=min(len(expected),len(actual)-lag);a=actual[lag:lag+aligned];b=expected[:aligned].astype(np.float64)
    full_corr=float(np.sum(a*b)/(np.linalg.norm(a)*np.linalg.norm(b)+1e-12))
    snr=float(10*np.log10(np.sum(b*b)/np.sum((a-b)**2)))
    assert aligned>=len(expected)-1024 and full_corr>=.7
    video_rate=sum(int(r["size"]) for r in vp)*8/(n/30)/1000
    audio_rate=sum(int(r["size"]) for r in ap)*8/(n/30)/1000
    return dict(codec_video=video["codec_name"],codec_audio=audio["codec_name"],no_b_frames=True,keyframes=keys,frames=len(vf),decoded_audio_frames=count,nominal_audio_frames=n*1600,relative_video_pts_max_ms=ve,relative_audio_pts_max_ms=ae,container_video_start_ms=first*1000,container_audio_start_ms=audio_first*1000,estimated_signal_lag_samples=lag,initial_signal_correlation=corr,full_signal_correlation=full_corr,audio_snr_db=snr,aligned_audio_frames=aligned,video_psnr_db=aggregate,minimum_frame_psnr_db=min_psnr,max_rgb_abs_error=worst,actual_video_payload_kbps=video_rate,actual_audio_payload_kbps=audio_rate,scope="independent lossy codec analysis; timestamps relative to stream start, codec priming preserved rather than hidden; no pixel/audio byte equality")
records=[];n=90
for profile,w,h in [("720",1280,720),("1080",1920,1080)]:
    out=D/f"h264-aac-{profile}-90-frames.mkv";assert not out.exists()
    rec,resource=capture(out,profile,n)
    gate(profile+" actual host complete local codec receipt",rec["complete"] and rec["frames"]==n and rec["bytes"]==out.stat().st_size)
    decoded=independently_decode(out,w,h,n)
    gate(profile+" independent H264 AAC profile/keyframe/count/PTS/quality",decoded["frames"]==n and abs(decoded["video_psnr_db"]-rec["video_psnr_db"])<.0001 and abs(decoded["initial_signal_correlation"]-rec["measured_initial_audio_correlation"])<.0001 and abs(decoded["full_signal_correlation"]-rec["measured_full_audio_correlation"])<.0001 and abs(decoded["audio_snr_db"]-rec["measured_audio_snr_db"])<.0001)
    gate(profile+" scratch cleaned",not list(D.glob("*.scratch")))
    records.append(dict(preset=profile,receipt=rec,resource=resource,independent_decode=decoded,sha256=hashlib.sha256(out.read_bytes()).hexdigest()))
    gate(profile+" existing output preserved",invoke(out,profile,30).returncode!=0 and hashlib.sha256(out.read_bytes()).hexdigest()==records[-1]["sha256"])
bad=D/"invalid.mkv";gate("invalid preset/count refuse before output",invoke(bad,"4k",30).returncode!=0 and invoke(bad,"720",29).returncode!=0 and not bad.exists())
cancel=D/"cancel.mkv";r=invoke(cancel,"720",120,("--cancel-stdin",),b"cancel\n");gate("cancel leaves no final/scratch",r.returncode==0 and json.loads(r.stdout)["cancelled"] and not cancel.exists() and not list(D.glob("*.scratch")))
if os.name!="nt":
    def clean_scratch():
        until=time.monotonic()+2
        while list(D.glob("*.scratch")) and time.monotonic()<until:time.sleep(.01)
        return not list(D.glob("*.scratch"))
    short=D/"short-core";short.write_text("#!/bin/sh\nprintf x\n");short.chmod(0o700)
    failed=D/"short.mkv";gate("short native codec packet no final and scratch cleaned",invoke(failed,"720",30,source=short).returncode!=0 and not failed.exists() and clean_scratch())
    failing=D/"failed-encoder";failing.write_text("#!/bin/sh\nexit 2\n");failing.chmod(0o700)
    failed=D/"encoder-fail.mkv";gate("codec encoder failure no final and scratch cleaned",invoke(failed,"720",30,encoder=failing).returncode!=0 and not failed.exists() and clean_scratch())
    decoder=D/"decoder-fail";decoder.write_text("#!/bin/sh\nfor x in \"$@\"; do [ \"$x\" = 0:a:0 ] && exit 9; done\nexec "+str(FF)+" \"$@\"\n");decoder.chmod(0o700)
    failed=D/"decoder-fail.mkv";gate("AAC verifier failure no final and scratch cleaned",invoke(failed,"720",30,encoder=decoder).returncode!=0 and not failed.exists() and clean_scratch())
    race=D/"race.mkv";p=subprocess.Popen([H,"blood-encode-h264-rehearsal",B,FF,race,"720","60"],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    until=time.monotonic()+5
    while not list(D.glob("*.scratch")) and p.poll() is None and time.monotonic()<until:time.sleep(.002)
    with race.open("xb") as f:f.write(b"do not replace")
    p.communicate(timeout=30)
    gate("create-only H264 final race preserves sentinel",p.returncode!=0 and race.read_bytes()==b"do not replace" and clean_scratch())
report=dict(passed=len(checks),checks=checks,records=records,scope="actual local 720p/1080p synthetic source same-snapshot native A/V to software H.264/AAC; lossy and offline; no external stream, real capture, provider compatibility or Windows claim")
(D/"h264-rehearsal.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
