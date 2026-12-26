#!/usr/bin/env python3
"""Independent rational oracle and actual chunk-invariant stereo sample PTS."""
import hashlib,json,os,pathlib,random,statistics,struct,subprocess,sys,time,wave
B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]);D.mkdir(parents=True,exist_ok=True)
def trunc(n,d=48000):return (-1 if n<0 else 1)*(abs(n)//d)
def oracle(input,rate):
    n=len(input)//2;count=(n*48000+rate-1)//rate;out=[]
    for i in range(count):
        left,frac=divmod(i*rate,48000);right=min(n-1,left+1)
        for j in range(2):out.append(trunc(input[left*2+j]*(48000-frac)+input[right*2+j]*frac))
    return out
def actual(input,rate,sizes,guards=False):
    p=subprocess.Popen([str(B),"resample-pcm16-stream",str(rate)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1);out=[];times=[];i=0;k=0
    def send(text):
        p.stdin.write(text+"\n");p.stdin.flush()
        return json.loads(p.stdout.readline())
    def rpc(v):return send(json.dumps(v,separators=(",",":")))
    def accept(v,consumed):
        assert v["ok"] and v["scope"]=="offline_rational_pcm16_clock" and v["input_frames"]==consumed
        assert v["first_pts_ns"]==(len(out)//2)*1000000000//48000
        out.extend(v["samples"])
        assert v["output_frames"]==len(out)//2 and v["next_pts_ns"]==v["output_frames"]*1000000000//48000
    try:
        while i<len(input)//2:
            length=min(sizes[k%len(sizes)],len(input)//2-i);k+=1
            if guards and k==2:
                for bad in [dict(samples=[32768,0]),dict(samples=[1]),dict(samples=[]),dict(samples=[1,2],path="x"),dict(finish=False),dict(finish=True,samples=[1,2]),dict(samples=[1]*1026)]:assert rpc(bad)==dict(ok=False)
                assert send('{"samples":[1,2],"samples":[3,4]}')==dict(ok=False)
                assert send('x'*16385)==dict(ok=False)
            start=time.perf_counter();v=rpc(dict(samples=input[2*i:2*(i+length)]));times.append((time.perf_counter()-start)*1000)
            i+=length;assert not v["ended"];accept(v,i)
        v=rpc(dict(finish=True));accept(v,i);assert v["ended"]
        if guards:
            assert rpc(dict(finish=True))==dict(ok=False) and rpc(dict(samples=[1,2]))==dict(ok=False)
    finally:
        p.stdin.close();assert p.wait(timeout=15)==0
    return out,times,k
rng=random.Random(4410048);input=[rng.randint(-32768,32767) for _ in range(44100*2)]
a,ta,ca=actual(input,44100,[1,7,128,511,17],True)
b,tb,cb=actual(input,44100,[512,333,56])
expected=oracle(input,44100);assert a==b==expected and len(a)==96000
ident=[rng.randint(-32768,32767) for _ in range(48000*2)]
same,tc,cc=actual(ident,48000,[511,29,1,128]);assert same==ident
# All short lengths around rational endpoint boundaries, incl hold-two tail.
short=0
for n in range(1,18):
    src=input[:n*2]
    got,_,_=actual(src,44100,[1,2,7]);assert got==oracle(src,44100);short+=1
assert subprocess.run([B,"resample-pcm16-stream","96000"],capture_output=True).returncode==2
incomplete=subprocess.run([B,"resample-pcm16-stream","44100"],input=b'{"samples":[1,2]}\n',capture_output=True)
assert incomplete.returncode==2
raw=struct.pack("<"+"h"*len(a),*a)
wav=D/"clock-48k-synthetic.wav";assert not wav.exists()
with wave.open(str(wav),"wb") as f:f.setnchannels(2);f.setsampwidth(2);f.setframerate(48000);f.writeframes(raw)
ffmpeg=os.environ.get("FFMPEG_EXECUTABLE","ffmpeg")
decoded=subprocess.check_output([ffmpeg,"-v","error","-i",wav,"-f","s16le","-acodec","pcm_s16le","-"],timeout=10);assert decoded==raw
report=dict(input_rate=44100,output_rate=48000,input_frames=44100,output_frames=48000,exact_sample_comparisons=len(a)*2+len(same),packet_counts=[ca,cb,cc],short_streams=short,guard_refusals=13,final_pts_ns=1000000000,chunk_invariant=True,pcm_sha256=hashlib.sha256(raw).hexdigest(),wav_sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),p50_ms=statistics.median(ta),p95_ms=sorted(ta)[int(.95*(len(ta)-1))],scope="offline synthetic linear 44.1->48k and identity48k, exact rational clock, no live playback, device timing or anti-alias quality claim")
(D/"audio-clock.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
