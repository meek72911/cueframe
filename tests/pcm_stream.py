#!/usr/bin/env python3
"""Actual persistent Blood PCM block processor + synthetic stereo WAV/MP4.
No OS audio device, capture, microphones or streaming. FFmpeg host encodes.
"""
import hashlib,json,math,pathlib,statistics,struct,subprocess,sys,tempfile,time,wave
B=pathlib.Path(sys.argv[1]).resolve()
rate=48000
N=rate
a=[];b=[]
for i in range(N):
    t=i/rate
    a.extend([int(24000*math.sin(2*math.pi*440*t)),int(20000*math.sin(2*math.pi*330*t))])
    b.extend([int(24000*math.sin(2*math.pi*550*t)),int(22000*math.sin(2*math.pi*220*t))])
def clip(x):return max(-32768,min(32767,x))
def mix(x,y,g,h):return clip(int(x*g/32768)+int(y*h/32768))
block=1024
g=32768;h=24576
result=[];dur=[];clips=0
p=subprocess.Popen([B,"mix-pcm16-stream"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
assert p.stdin and p.stdout
def rpc(data):
    p.stdin.write(json.dumps(data,separators=(",",":"))+"\n");p.stdin.flush()
    return json.loads(p.stdout.readline())
def request(a,b,g=32768,h=24576):
    return dict(a=a,b=b,channel_a=dict(gain_q15=g,muted=False),channel_b=dict(gain_q15=h,muted=False))
try:
    for i in range(0,len(a),block):
        row=request(a[i:i+block],b[i:i+block])
        start=time.perf_counter()
        answer=rpc(row)
        dur.append((time.perf_counter()-start)*1000)
        expected=[mix(x,y,g,h) for x,y in zip(row["a"],row["b"])]
        assert answer["ok"] and answer["frames"]==len(expected)//2
        assert answer["pcm16le_interleaved"]==expected
        assert answer["peak_out"]==max(map(abs,expected))
        assert answer["peak_a"]==max(abs(int(x*g/32768)) for x in row["a"])
        assert answer["peak_b"]==max(abs(int(x*h/32768)) for x in row["b"])
        clips+=answer["clipped_samples"]
        result.extend(expected)
    for invalid in [request([1],[2]),request([32768,0],[1,0]),request([1,2],[3,4],65537),dict(request([1,2],[3,4]),path="x")]:
        assert rpc(invalid)==dict(ok=False)
    p.stdin.write("x"*16385+"\n");p.stdin.flush()
    assert json.loads(p.stdout.readline())==dict(ok=False)
    assert rpc(request([1,2],[3,4]))["ok"] is True
finally:
    p.stdin.close()
    assert p.wait(timeout=10)==0
assert len(result)==96000 and clips>0
samples=struct.pack("<"+"h"*len(result),*result)
with tempfile.TemporaryDirectory(prefix="cueframe-audio-") as d:
    path=pathlib.Path(d);wav=path/"mix.wav";clipfile=path/"mixed.mp4"
    with wave.open(str(wav),"wb") as w:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(rate);w.writeframes(samples)
    decoded=subprocess.check_output(["ffmpeg","-v","error","-i",wav,"-f","s16le","-acodec","pcm_s16le","-"],timeout=10)
    assert decoded==samples
    subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","color=c=blue:size=1280x720:rate=30:duration=1","-i",wav,"-c:v","libx264","-threads","2","-preset","ultrafast","-c:a","aac","-b:a","192k","-shortest",clipfile],check=True,timeout=15)
    stats=json.loads(subprocess.check_output(["ffprobe","-v","error","-count_frames","-show_streams","-of","json",clipfile],timeout=10))
    video=next(s for s in stats["streams"] if s["codec_type"]=="video")
    audio=next(s for s in stats["streams"] if s["codec_type"]=="audio")
    assert int(video["nb_read_frames"])==30 and int(audio["sample_rate"])==rate and audio["channels"]==2
    assert abs(float(video["duration"])-float(audio["duration"]))<0.03
    subprocess.run(["ffmpeg","-v","error","-xerror","-i",clipfile,"-map","0","-f","null","-"],check=True,timeout=10)
    print(json.dumps(dict(samples=len(result),stereo_frames=N,blocks=len(dur),p50_ms=statistics.median(dur),p95_ms=sorted(dur)[int(0.95*(len(dur)-1))],clipped_samples=clips,reference_byte_exact=True,wav_sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),mp4_sha256=hashlib.sha256(clipfile.read_bytes()).hexdigest(),video_frames=30,av_end_difference_ms=abs(float(video["duration"])-float(audio["duration"]))*1000)))
