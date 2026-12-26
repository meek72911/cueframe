#!/usr/bin/env python3
"""Unified same-snapshot Blood A/V recorder, independently decoded; synthetic only."""
import hashlib,json,os,pathlib,struct,subprocess,sys,time
R=pathlib.Path(__file__).resolve().parents[1];core=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True,mode=0o700)
host=pathlib.Path(os.environ.get("CUEFRAME_BIN",R/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
ffmpeg=pathlib.Path(os.environ.get("FFMPEG_EXECUTABLE","/usr/bin/ffmpeg")).resolve()
ffprobe=os.environ.get("FFPROBE_EXECUTABLE","ffprobe")
checks=[]
def gate(n,ok):assert ok,n;checks.append(n)
def trunc(n,d=2):return (-1 if n<0 else 1)*(abs(n)//d)
def video_oracle(i):
    bg=bytes([24+i%40,32,70,255]);fg=bytes([210,80+i%100,120,255]);x=i*3%(128-24+1);y=i*2%(72-16+1)
    row=bg*128;stripe=bg*x+fg*24+bg*(128-x-24)
    return row*y+stripe*16+row*(72-y-16)
def audio_oracle(i,neutral=False):
    a=[]
    for j in range(1600):
        n=i*1600+j
        for side in range(2):
            total=0
            for src in range(4):
                if not neutral and src==1 and 15<=i<30:continue
                v=((n*83+src*701)%12000)-6000 if side==0 else ((n*151+src*913)%16000)-8000
                total+=trunc(v) if not neutral and src==1 and i>=30 else v
            a.append(trunc(total))
    return struct.pack("<"+"h"*len(a),*a)
def invoke(out,frames,source=core,encoder=ffmpeg,flags=(),input=None):
    return subprocess.run([host,"blood-record-av-fixture",source,encoder,out,str(frames),*flags],input=input,capture_output=True,timeout=35)
def no_scratch():return not list(D.glob("*.scratch"))
frames=60
raw=subprocess.check_output([core,"compose-av-fixture-binary",str(frames)],timeout=15)
vg=b"".join(video_oracle(i) for i in range(frames));ag=b"".join(audio_oracle(i) for i in range(frames));stride=43264
gate("native paired binary size and every Program pixel/PCM sample",len(raw)==frames*stride and all(raw[i*stride:i*stride+36864]==video_oracle(i) and raw[i*stride+36864:(i+1)*stride]==audio_oracle(i) for i in range(frames)))
gate("source mute and retake gain create genuine differing PCM",audio_oracle(15)!=audio_oracle(15,neutral=True) and audio_oracle(30)!=audio_oracle(30,neutral=True) and audio_oracle(14)==audio_oracle(14,neutral=True))
out=D/"program-av-60-frames.mkv";assert not out.exists()
started=time.monotonic();result=invoke(out,frames);assert result.returncode==0,result.stderr
receipt=json.loads(result.stdout)
gate("real local host exact video/audio receipt",receipt["complete"] and receipt["verified_decoded_pixels"] and receipt["verified_decoded_audio"] and receipt["frames"]==frames and receipt["audio_frames"]==frames*1600 and out.stat().st_size==receipt["bytes"])
elapsed=time.monotonic()-started
v=subprocess.check_output([ffmpeg,"-v","error","-i",out,"-map","0:v:0","-f","rawvideo","-pix_fmt","rgba","-"],timeout=15)
a=subprocess.check_output([ffmpeg,"-v","error","-i",out,"-map","0:a:0","-f","s16le","-acodec","pcm_s16le","-"],timeout=15)
gate("independent decoder every RGBA and stereo sample exact",v==vg and a==ag)
probe=json.loads(subprocess.check_output([ffprobe,"-v","error","-show_frames","-show_entries","frame=media_type,best_effort_timestamp_time,nb_samples","-of","json",out],timeout=15))
vf=[f for f in probe["frames"] if f["media_type"]=="video"];af=[f for f in probe["frames"] if f["media_type"]=="audio"]
ve=max(abs(float(f["best_effort_timestamp_time"])-i/30)*1000 for i,f in enumerate(vf));audio_count=0;ae=0
for f in af:
    ae=max(ae,abs(float(f["best_effort_timestamp_time"])-audio_count/48000)*1000);audio_count+=int(f["nb_samples"])
gate("all PTS within 1ms, matching endpoints",len(vf)==frames and audio_count==frames*1600 and ve<=1 and ae<=1)
sha=hashlib.sha256(out.read_bytes()).hexdigest()
gate("owned scratch deleted on success",no_scratch())
gate("no overwrite existing final",invoke(out,1).returncode!=0 and hashlib.sha256(out.read_bytes()).hexdigest()==sha)
bad=D/"invalid.mkv";gate("invalid frame count refused before output",invoke(bad,121).returncode!=0 and not bad.exists() and invoke(bad,0).returncode!=0)
cancel=D/"cancelled.mkv";r=invoke(cancel,120,flags=("--cancel-stdin",),input=b"cancel\n")
gate("cancel creates no final and removes scratch",r.returncode==0 and json.loads(r.stdout)["cancelled"] and not cancel.exists() and no_scratch())
if os.name!="nt":
    # Local synthetic fault wrappers only; no device or external service.
    short=D/"short-core";short.write_text("#!/bin/sh\nprintf x\n");short.chmod(0o700)
    failed=D/"short.mkv";gate("short native packet fails and scratch removed",invoke(failed,1,source=short).returncode!=0 and not failed.exists() and no_scratch())
    failing=D/"failing-ffmpeg";failing.write_text("#!/bin/sh\nexit 2\n");failing.chmod(0o700)
    failed2=D/"encoder-fail.mkv";gate("encoder failure no final and scratch removed",invoke(failed2,1,encoder=failing).returncode!=0 and not failed2.exists() and no_scratch())
    decoder=D/"decoder-fail";decoder.write_text("#!/bin/sh\nfor x in \"$@\"; do [ \"$x\" = 0:a:0 ] && exit 9; done\nexec "+str(ffmpeg)+" \"$@\"\n");decoder.chmod(0o700)
    failed3=D/"decoder-fail.mkv";gate("audio verification failure no final and scratch removed",invoke(failed3,1,encoder=decoder).returncode!=0 and not failed3.exists() and no_scratch())
    # Same-folder existing destination race: create sentinel after native
    # scratch appears. The final hardlink must not replace it.
    race=D/"race.mkv";p=subprocess.Popen([host,"blood-record-av-fixture",core,ffmpeg,race,"120"],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    until=time.monotonic()+5
    while not list(D.glob("*.scratch")) and p.poll() is None and time.monotonic()<until:time.sleep(.002)
    with race.open("xb") as f:f.write(b"do not replace")
    p.communicate(timeout=20)
    gate("final file race preserves create-only sentinel",p.returncode!=0 and race.read_bytes()==b"do not replace" and no_scratch())
report=dict(passed=len(checks),checks=checks,receipt=receipt,video_max_pts_error_ms=ve,audio_max_pts_error_ms=ae,video_frames=len(vf),audio_frames=audio_count,video_decoded_sha256=hashlib.sha256(v).hexdigest(),pcm_decoded_sha256=hashlib.sha256(a).hexdigest(),mkv_sha256=sha,actual_record_seconds=elapsed,scope="single native Blood immutable synthetic scene snapshot drives both generated video and exact four-source bus PCM; actual local FFV1/PCM mux and independent decode; no arbitrary user project/device/live capture or external network")
(D/"av-recording.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
