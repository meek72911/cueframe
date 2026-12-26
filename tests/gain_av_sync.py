#!/usr/bin/env python3
"""Actual offline Blood sample-clock+ramp PCM and synthetic video local A/V sync."""
import hashlib,json,os,pathlib,struct,subprocess,sys,time,wave
B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve()
wav=D/"clock-48k-synthetic.wav"
f=wave.open(str(wav),"rb");assert f.getnchannels()==2 and f.getframerate()==48000 and f.getsampwidth()==2 and f.getnframes()==48000
data=struct.unpack("<96000h",f.readframes(48000));f.close()
def trunc(n,d):return (-1 if n<0 else 1)*(abs(n)//d)
p=subprocess.Popen([B,"ramp-pcm16-stream"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
def send(raw):p.stdin.write(raw+"\n");p.stdin.flush();return json.loads(p.stdout.readline())
def rpc(d):return send(json.dumps(d,separators=(",",":")))
start=target=current=32768;elapsed=duration=0;mute=False;out=[];blocks=0;muted_frames=0
events={0:(8192,480,False),12000:(32768,480,True),18000:(32768,960,False),24000:(65536,480,False),24128:(16384,480,False),36000:(32768,480,False)}
try:
    i=0
    while i<48000:
        if i in events:
            gain,d,m=events[i]
            if m:start=current=0;duration=elapsed=0;target=gain;mute=True
            else:start=current;target=gain;elapsed=0;duration=d;mute=False
            response=rpc(dict(gain_q15=gain,ramp_frames=d,muted=m))
            assert response==dict(ok=True,scope="offline_pcm16_gain_ramp",samples=[],current_q15=current,target_q15=target,remaining_frames=duration-elapsed,muted=mute)
            for bad in [dict(gain_q15=65537,ramp_frames=1,muted=False),dict(gain_q15=1,ramp_frames=0,muted=False),dict(gain_q15=1,ramp_frames=48001,muted=False),dict(samples=[1]),dict(samples=[1,2],device="bad")]:assert rpc(bad)==dict(ok=False)
        end=min([48000,i+128]+[k for k in events if k>i]);src=data[2*i:2*end];want=[]
        for j in range(0,len(src),2):
            if not mute and elapsed<duration:
                elapsed+=1;current=start+trunc((target-start)*elapsed,duration)
            if mute:muted_frames+=1
            for v in src[j:j+2]:want.append(max(-32768,min(32767,0 if mute else trunc(v*current,32768))))
        actual=rpc(dict(samples=src))
        assert actual==dict(ok=True,scope="offline_pcm16_gain_ramp",samples=want,current_q15=current,target_q15=target,remaining_frames=duration-elapsed,muted=mute)
        out.extend(want);blocks+=1;i=end
finally:
    p.stdin.close();assert p.wait(timeout=15)==0
assert len(out)==96000 and muted_frames==6000 and not any(out[24000:36000])
audio=D/"ramped-48k-synthetic.wav";video=D/"clock-av-720p30.mkv";assert not audio.exists() and not video.exists()
raw=struct.pack("<96000h",*out)
with wave.open(str(audio),"wb") as f:f.setnchannels(2);f.setsampwidth(2);f.setframerate(48000);f.writeframes(raw)
ffmpeg=os.environ.get("FFMPEG_EXECUTABLE","ffmpeg");ffprobe=os.environ.get("FFPROBE_EXECUTABLE","ffprobe")
producer=subprocess.Popen([B,"compose-hd-fixture-binary","720","30"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
try:
    command=[ffmpeg,"-nostdin","-v","error","-n","-f","rawvideo","-pixel_format","rgba","-video_size","1280x720","-framerate","30","-i","pipe:0","-i",audio,"-map","0:v:0","-map","1:a:0","-c:v","ffv1","-level","3","-pix_fmt","bgra","-threads","4","-c:a","pcm_s16le",video]
    begin=time.perf_counter();result=subprocess.run(command,stdin=producer.stdout,check=True,timeout=30);producer.stdout.close()
    assert producer.wait(timeout=10)==0
finally:
    if producer.poll() is None:producer.kill();producer.wait(timeout=5)
assert video.stat().st_size<32*1024*1024
audio_decoded=subprocess.check_output([ffmpeg,"-v","error","-i",video,"-map","0:a","-f","s16le","-acodec","pcm_s16le","-"],timeout=15);assert audio_decoded==raw
probe=json.loads(subprocess.check_output([ffprobe,"-v","error","-show_frames","-show_entries","frame=media_type,best_effort_timestamp_time,nb_samples,pkt_duration_time","-of","json",video],timeout=15))
vf=[x for x in probe["frames"] if x["media_type"]=="video"];af=[x for x in probe["frames"] if x["media_type"]=="audio"]
assert len(vf)==30
ve=max(abs(float(f["best_effort_timestamp_time"])-i/30)*1000 for i,f in enumerate(vf))
count=0;ae=0
for f in af:
    ae=max(ae,abs(float(f["best_effort_timestamp_time"])-count/48000)*1000);count+=int(f["nb_samples"])
assert count==48000 and ve<=1.0 and ae<=1.0
# Verify all decoded video bytes against independent original synthetic chart.
W,H=1280,720;OW,OH=W//5,H//5;stride=W*H*4
proc=subprocess.Popen([ffmpeg,"-v","error","-i",video,"-map","0:v","-f","rawvideo","-pix_fmt","rgba","-"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
video_hash=hashlib.sha256()
try:
    for k in range(30):
        bg=bytes([24+k%40,32,70,255]);fg=bytes([210,80+k%100,120,255]);x=(k*31)%(W-OW+1);y=(k*17)%(H-OH+1)
        ordinary=bg*W;stripe=bg*x+fg*OW+bg*(W-x-OW)
        expected=ordinary*y+stripe*OH+ordinary*(H-y-OH)
        frame=proc.stdout.read(stride)
        assert frame==expected;video_hash.update(frame)
    assert proc.stdout.read(1)==b"" and proc.wait(timeout=15)==0
finally:
    if proc.poll() is None:proc.kill();proc.wait(timeout=5)
report=dict(gain_blocks=blocks,gain_exact_samples=len(out),immediate_mute_frames=muted_frames,retarget_events=len(events),guard_refusals=len(events)*5,video_frames=30,audio_frames=count,video_max_pts_error_ms=ve,audio_max_pts_error_ms=ae,audio_duration_ms=count*1000/48000,video_duration_ms=len(vf)*1000/30,nominal_endpoint_diff_ms=0,decoded_pcm_sha256=hashlib.sha256(audio_decoded).hexdigest(),decoded_rgba_sha256=video_hash.hexdigest(),video_file_sha256=hashlib.sha256(video.read_bytes()).hexdigest(),bytes=video.stat().st_size,elapsed_ms=(time.perf_counter()-begin)*1000,scope="actual local synthetic lossless A/V file generated from native Blood video+44.1k->48k exact clock and ramped PCM, matched one-second endpoints; no physical driver drift, playback or live device")
(D/"gain-av-sync.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
