#!/usr/bin/env python3
"""Four-source native offline synthetic PCM, exact independent sample/peak oracle."""
import hashlib,json,os,pathlib,random,statistics,struct,subprocess,sys,time,wave
core=pathlib.Path(sys.argv[1]).resolve();outdir=pathlib.Path(sys.argv[2]);outdir.mkdir(parents=True,exist_ok=True)
wav=outdir/"four-source-synthetic.wav"
assert not wav.exists()
def cfg(gain=32768,balance=0,mute=False,solo=False):
    return dict(gain_q15=gain,balance_q15=balance,muted=mute,solo=solo)
def trunc(n,d):return (abs(n)//d)*(-1 if n<0 else 1)
def oracle(d):
    x=d["samples"];channels=d["channels"];master=d["master"];peaks=[0]*8;op=[0,0];out=[];clips=0
    for i in range(0,len(x),8):
        for side in range(2):
            total=0
            for j,c in enumerate(channels):
                if c["muted"] or any(k["solo"] for k in channels) and not c["solo"]:continue
                factor=32768-max(0,c["balance_q15"] if side==0 else -c["balance_q15"])
                v=trunc(x[i+j*2+side]*c["gain_q15"]*factor,1073741824)
                peaks[j*2+side]=max(peaks[j*2+side],abs(v));total+=v
            v=0 if master["muted"] else trunc(total*master["gain_q15"],32768)
            y=max(-32768,min(32767,v));clips+=int(y!=v);op[side]=max(op[side],abs(y));out.append(y)
    return dict(ok=True,scope="offline_four_source_pcm16",pcm16le_interleaved=out,frames=len(out)//2,source_peaks=peaks,peak_out_left=op[0],peak_out_right=op[1],clipped_samples=clips)
profiles=[
    ([cfg() for _ in range(4)], dict(gain_q15=16384,muted=False)),
    ([cfg(16384,-32768),cfg(32768,32768),cfg(24576),cfg(32768,mute=True)],dict(gain_q15=32768,muted=False)),
    ([cfg(solo=True),cfg(mute=True,solo=True),cfg(65536),cfg(16384,solo=True)],dict(gain_q15=32768,muted=False)),
    ([cfg(65536) for _ in range(4)],dict(gain_q15=65536,muted=False)),
    ([cfg() for _ in range(4)],dict(gain_q15=32768,muted=True)),
]
p=subprocess.Popen([core,"mix-four-pcm16-stream"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
rng=random.Random(914)
def send(raw):
    p.stdin.write(raw+"\n");p.stdin.flush()
    return json.loads(p.stdout.readline())
def rpc(v):return send(json.dumps(v,separators=(",",":")))
result=[];times=[];clips=0;silent=0;frames=48000;blocks=0
try:
    for i in range(0,frames,128):
        c,m=profiles[(i//128)%len(profiles)]
        # Non-musical independent seeded stress signal, no recordings/devices.
        d=dict(samples=[rng.randint(-32768,32767) for _ in range(min(128,frames-i)*8)],channels=c,master=m)
        expected=oracle(d)
        start=time.perf_counter();actual=rpc(d);times.append((time.perf_counter()-start)*1000)
        assert actual==expected
        clips+=actual["clipped_samples"];result.extend(actual["pcm16le_interleaved"]);blocks+=1
        if m["muted"]:
            assert not any(actual["pcm16le_interleaved"]);silent+=actual["frames"]
    good=dict(samples=[32767,-32768]*4,channels=[cfg() for _ in range(4)],master=dict(gain_q15=32768,muted=False))
    invalid=[dict(good,samples=[1,2]),dict(good,samples=[32768,0]*4),dict(good,channels=[cfg()]*3),dict(good,channels=[cfg()]*5),dict(good,channels=[cfg(65537)]+[cfg()]*3),dict(good,channels=[cfg(balance=-32769)]+[cfg()]*3),dict(good,master=dict(gain_q15=65537,muted=False)),dict(good,device="synthetic"),dict(good,samples=[1]*1032)]
    for bad in invalid:
        assert rpc(bad)==dict(ok=False)
        assert rpc(good)==oracle(good)
    assert send('{"samples":[],"samples":[], "channels":[],"master":{}}')==dict(ok=False)
    assert rpc(good)==oracle(good)
    assert send("x"*16385)==dict(ok=False)
    assert rpc(good)==oracle(good)
    assert send('{"samples": [')==dict(ok=False)
    assert rpc(good)==oracle(good)
finally:
    if p.stdin:p.stdin.close()
    assert p.wait(timeout=15)==0
assert len(result)==96000 and clips>0 and silent>0
raw=struct.pack("<"+"h"*len(result),*result)
with wave.open(str(wav),"wb") as f:
    f.setnchannels(2);f.setsampwidth(2);f.setframerate(48000);f.writeframes(raw)
decoded=subprocess.check_output([os.environ.get("FFMPEG_EXECUTABLE","ffmpeg"),"-v","error","-i",wav,"-f","s16le","-acodec","pcm_s16le","-"],timeout=10)
assert decoded==raw
report=dict(passed=blocks+12,blocks=blocks,stereo_frames=frames,exact_samples=len(result),profiles=len(profiles),source_meters_exact=True,master_mute_silent_frames=silent,clipped_samples=clips,invalid_and_recovery=12,p50_ms=statistics.median(times),p95_ms=sorted(times)[int(.95*(len(times)-1))],block_duration_ms=128/48,wav_sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),decoded_sha256=hashlib.sha256(decoded).hexdigest(),scope="native Blood 4-source synthetic PCM offline, actual IPC and FFmpeg decoded WAV byte parity; no device, audio playback, driver or real-time scheduling claim")
(outdir/"mixer-bus.json").write_text(json.dumps(report,indent=2))
print(json.dumps(report))
