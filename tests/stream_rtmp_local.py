#!/usr/bin/env python3
"""Own-disposable literal-loopback FFmpeg RTMP protocol rehearsal. Generated only."""
import hashlib,json,os,pathlib,psutil,socket,subprocess,sys,time
CORE=pathlib.Path(sys.argv[1]).resolve();HOST=pathlib.Path(sys.argv[2]).resolve();D=pathlib.Path(sys.argv[3]).resolve();D.mkdir(parents=True,exist_ok=True,mode=0o700)
FF=pathlib.Path(os.environ.get("FFMPEG_EXECUTABLE","/usr/bin/ffmpeg")).resolve();FP=os.environ.get("FFPROBE_EXECUTABLE","ffprobe")
children=[];checks=[]
def gate(name,v):assert v,name;checks.append(name)
def start(args):
    p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    children.append(p);return p
def kill(p):
    if p.poll() is None:p.kill()
    p.wait(timeout=10)
def listener(out):
    assert not out.exists()
    # Allocate a literal loopback port; after release, never send until actual
    # owned FFmpeg PID has been observed listening on the exact address+port.
    reserve=socket.socket(socket.AF_INET,socket.SOCK_STREAM);reserve.bind(("127.0.0.1",0));port=reserve.getsockname()[1];reserve.close()
    url=f"rtmp://127.0.0.1:{port}/live/cueframe-fixture"
    p=start([FF,"-hide_banner","-loglevel","error","-nostdin","-protocol_whitelist","file,tcp,rtmp,pipe","-listen","1","-timeout","5","-analyzeduration","100000","-probesize","32768","-i",url,"-map","0:v:0","-map","0:a:0","-c","copy","-f","matroska","-n",out])
    until=time.monotonic()+5
    while time.monotonic()<until:
        if p.poll() is not None:raise RuntimeError("owned RTMP listener exited before bind: "+p.stderr.read().decode(errors="replace"))
        try:rows=psutil.Process(p.pid).net_connections(kind="tcp")
        except (psutil.AccessDenied,psutil.NoSuchProcess):kill(p);raise RuntimeError("cannot verify owned loopback listener")
        if any(x.status==psutil.CONN_LISTEN and (x.laddr.ip!="127.0.0.1" or x.laddr.port!=port) for x in rows):
            kill(p);raise RuntimeError("listener unexpectedly bound non-loopback or other port")
        if any(x.status==psutil.CONN_LISTEN and x.laddr.ip=="127.0.0.1" and x.laddr.port==port for x in rows):return p,url,port
        time.sleep(.02)
    kill(p);raise RuntimeError("owned loopback bind not observed")
def sender(source,url):
    # url comes only from verified owned listener above. No arbitrary URL input.
    assert url.startswith("rtmp://127.0.0.1:")
    return start([FF,"-hide_banner","-loglevel","error","-nostdin","-re","-i",source,"-map","0:v:0","-map","0:a:0","-c","copy","-flvflags","no_duration_filesize","-f","flv",url])
def established(p,q,port):
    until=time.monotonic()+4
    while time.monotonic()<until:
        if p.poll() is not None or q.poll() is not None:return False
        try:
            a=psutil.Process(p.pid).net_connections(kind="tcp");b=psutil.Process(q.pid).net_connections(kind="tcp")
            def found(rows,server):
                return any(x.status==psutil.CONN_ESTABLISHED and x.laddr.ip=="127.0.0.1" and x.raddr and x.raddr.ip=="127.0.0.1" and (x.laddr.port==port if server else x.raddr.port==port) for x in rows)
            if found(a,True) and found(b,False):return True
        except (psutil.AccessDenied,psutil.NoSuchProcess):return False
        time.sleep(.02)
    return False
def decode_hash(file,kind):
    opts=["-map","0:v:0","-f","rawvideo","-pix_fmt","rgba","-threads","2","-fps_mode","passthrough"] if kind=="video" else ["-map","0:a:0","-f","s16le","-acodec","pcm_s16le"]
    p=subprocess.Popen([FF,"-v","error","-nostdin","-i",file,*opts,"-"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);children.append(p)
    digest=hashlib.sha256();total=0
    try:
        while True:
            b=p.stdout.read(65536)
            if not b:break
            digest.update(b);total+=len(b)
            assert total<=500*1024*1024
        assert p.wait(timeout=20)==0
        return digest.hexdigest(),total
    finally:
        if p.poll() is None:kill(p)
def probe(file):
    d=json.loads(subprocess.check_output([FP,"-v","error","-show_frames","-show_entries","frame=media_type,best_effort_timestamp_time,nb_samples","-of","json",file],timeout=15))
    vf=[x for x in d["frames"] if x["media_type"]=="video"];af=[x for x in d["frames"] if x["media_type"]=="audio"]
    vp=[float(x["best_effort_timestamp_time"]) for x in vf];ap=[float(x["best_effort_timestamp_time"]) for x in af]
    return vp,ap,sum(int(x["nb_samples"]) for x in af)
policy=subprocess.Popen([CORE,"simulate-rtmp-packets"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
success=False
def event(op,code,**fields):
    policy.stdin.write(json.dumps(dict(id=1,event=dict(op=op,**fields)),separators=(",",":"))+"\n");policy.stdin.flush()
    d=json.loads(policy.stdout.readline());assert d["ok"] and d["simulation"] and not d["external_effects"] and d["result"]["code"]==code,(op,d)
    return d
try:
    source=D/"owned-720-h264-aac.mkv";assert not source.exists()
    native=subprocess.run([HOST,"blood-encode-h264-rehearsal",CORE,FF,source,"720","90"],capture_output=True,timeout=60)
    assert native.returncode==0,native.stderr
    receipt=json.loads(native.stdout);assert receipt["complete"] and receipt["frames"]==90 and source.stat().st_size<=32*1024*1024
    gate("fresh actual owned synthetic source",receipt["scope"]=="synthetic_local_h264_aac")
    event("start","confirmation_required",session=1,confirmed=False)
    event("start","applied",session=1,confirmed=True)
    partial=D/"interrupted-owned-rtmp.mkv"
    srv,url,port=listener(partial);pub=sender(source,url)
    gate("owned literal RTMP endpoint established",established(srv,pub,port))
    event("connected","applied",session=1,generation=1)
    time.sleep(.25);kill(srv)
    try:sender_status=pub.wait(timeout=8)
    except subprocess.TimeoutExpired:kill(pub);raise RuntimeError("sender did not observe interrupted RTMP")
    gate("actual RTMP transport interruption observed",sender_status!=0)
    clock=time.monotonic()
    state=event("disconnect","applied",session=1,generation=1,now_ms=0)
    gate("native retry deadline 250 ms",state["destinations"][0]["retry_after_ms"]==250)
    event("retry","wrong_phase",session=1,generation=1,now_ms=249)
    while time.monotonic()-clock<.25:time.sleep(max(0,min(.01,.25-(time.monotonic()-clock))))
    event("retry","applied",session=1,generation=1,now_ms=max(250,int((time.monotonic()-clock)*1000)))
    out=D/"received-owned-rtmp.mkv";srv2,url2,port2=listener(out);t=time.monotonic();pub2=sender(source,url2)
    gate("fresh owned listener reconnect",established(srv2,pub2,port2))
    event("connected","stale",session=1,generation=1);event("connected","applied",session=1,generation=2)
    sender_exit=pub2.wait(timeout=15)
    receiver_exit=srv2.wait(timeout=15);elapsed=time.monotonic()-t
    gate("actual publisher exits normally",sender_exit==0)
    gate("received bounded actual local file",out.is_file() and 0<out.stat().st_size<=32*1024*1024)
    # FFmpeg's RTMP listen implementation may report EOF as I/O after stream
    # disconnect. Preserve exit status and independently validate result.
    before_v,before_a,before_count=probe(source);after_v,after_a,after_count=probe(out)
    gate("all video frames and decoded audio samples preserved",len(before_v)==len(after_v)==90 and before_count==after_count==145408)
    v0=decode_hash(source,"video");v1=decode_hash(out,"video");a0=decode_hash(source,"audio");a1=decode_hash(out,"audio")
    gate("actual received decoded video/audio exact to encoded source",v0==v1 and a0==a1)
    v_err=max(abs((x-before_v[0])-(y-after_v[0]))*1000 for x,y in zip(before_v,after_v))
    a_err=max(abs((x-before_a[0])-(y-after_a[0]))*1000 for x,y in zip(before_a,after_a))
    av_offset_change=abs((before_v[0]-before_a[0])-(after_v[0]-after_a[0]))*1000
    gate("relative timestamp fidelity after RTMP remux",v_err<=1.1 and a_err<=1.1 and av_offset_change<=1.1)
    event("stop","applied",session=1);event("stopped","applied",session=1,generation=2)
    success=True
    report=dict(passed=len(checks),checks=checks,sender_interruption_exit=sender_status,publisher_exit=sender_exit,listener_exit=receiver_exit,reconnect_elapsed_seconds=elapsed,generation=2,video_frames=90,audio_frames=after_count,decoded_video_sha256=v1[0],decoded_audio_sha256=a1[0],video_relative_pts_max_difference_ms=v_err,audio_relative_pts_max_difference_ms=a_err,av_offset_change_ms=av_offset_change,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),received_sha256=hashlib.sha256(out.read_bytes()).hexdigest(),received_bytes=out.stat().st_size,scope="actual local RTMP H264/AAC protocol with fresh generated native fixture, interrupted owned peer and fresh reconnect, actual decode equality to lossy encoded source. Native metadata controls session lifecycle only; no per-RTMP-packet leases, external destinations, RTMPS auth or live service.")
    (D/"rtmp-rehearsal.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
finally:
    for p in reversed(children):
        if p.poll() is None:kill(p)
    policy.stdin.close()
    if not success:policy.terminate()
    status=policy.wait(timeout=10)
    if success:assert status==0
