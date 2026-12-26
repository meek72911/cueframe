#!/usr/bin/env python3
"""Two simultaneous own-loopback FFmpeg RTMP peers with independent lifecycle. Synthetic only."""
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
def event(id,op,code,**fields):
    policy.stdin.write(json.dumps(dict(id=id,event=dict(op=op,**fields)),separators=(",",":"))+"\n");policy.stdin.flush()
    d=json.loads(policy.stdout.readline());assert d["ok"] and d["simulation"] and not d["external_effects"] and d["result"]["code"]==code,(op,d)
    return d
try:
    source=D/"owned-dual-720-h264-aac.mkv";assert not source.exists()
    native=subprocess.run([HOST,"blood-encode-h264-rehearsal",CORE,FF,source,"720","90"],capture_output=True,timeout=60)
    assert native.returncode==0,native.stderr
    receipt=json.loads(native.stdout);gate("one freshly generated shared native H264/AAC fixture",receipt["scope"]=="synthetic_local_h264_aac" and receipt["complete"] and receipt["frames"]==90 and source.stat().st_size<=32*1024*1024)
    for id in [1,2]:
        event(id,"start","confirmation_required",session=1,confirmed=False)
        event(id,"start","applied",session=1,confirmed=True)
    fast_out=D/"fast-owned-rtmp.mkv";slow_partial=D/"slow-interrupted-owned-rtmp.mkv"
    fast_srv,fast_url,fast_port=listener(fast_out);slow_srv,slow_url,slow_port=listener(slow_partial)
    assert fast_port!=slow_port
    started=time.monotonic();fast_pub=sender(source,fast_url);slow_pub=sender(source,slow_url)
    gate("two distinct owned loopback RTMP sockets established simultaneously",established(fast_srv,fast_pub,fast_port) and established(slow_srv,slow_pub,slow_port))
    event(1,"connected","applied",session=1,generation=1);d=event(2,"connected","applied",session=1,generation=1)
    gate("two independent native lifecycle states",all(x["phase"]=="live" for x in d["destinations"]))
    time.sleep(.25);kill(slow_srv)
    gate("fast sender still active after only slow receiver killed",fast_pub.poll() is None and fast_srv.poll() is None)
    try:slow_exit=slow_pub.wait(timeout=8)
    except subprocess.TimeoutExpired:kill(slow_pub);raise RuntimeError("slow sender did not observe killed RTMP receiver")
    gate("slow publisher observed actual transport failure",slow_exit!=0)
    interrupted=time.monotonic()
    d=event(2,"disconnect","applied",session=1,generation=1,now_ms=0)
    gate("fast remains live while slow backoff",d["destinations"][0]["phase"]=="live" and d["destinations"][0]["generation"]==1 and d["destinations"][1]["phase"]=="backoff" and d["destinations"][1]["retry_after_ms"]==250)
    event(2,"retry","wrong_phase",session=1,generation=1,now_ms=249)
    while time.monotonic()-interrupted<.25:time.sleep(max(0,min(.01,.25-(time.monotonic()-interrupted))))
    d=event(2,"retry","applied",session=1,generation=1,now_ms=max(250,int((time.monotonic()-interrupted)*1000)))
    assert d["destinations"][0]["generation"]==1
    slow_out=D/"slow-reconnected-owned-rtmp.mkv"
    slow_srv2,slow_url2,slow_port2=listener(slow_out);slow_started=time.monotonic();slow_pub2=sender(source,slow_url2)
    gate("fresh slow receiver reconnects while fast publisher remains active",established(slow_srv2,slow_pub2,slow_port2) and fast_pub.poll() is None)
    event(2,"connected","stale",session=1,generation=1);event(2,"connected","applied",session=1,generation=2)
    fast_exit=fast_pub.wait(timeout=15);fast_listener_exit=fast_srv.wait(timeout=15);fast_elapsed=time.monotonic()-started
    gate("fast publisher/listener complete without restart",fast_exit==0 and fast_listener_exit==0)
    event(1,"stop","applied",session=1)
    d=event(1,"stopped","applied",session=1,generation=1)
    gate("fast finishes in original generation while slow second generation live",d["destinations"][0]["phase"]=="idle" and d["destinations"][0]["generation"]==1 and d["destinations"][1]["phase"]=="live" and d["destinations"][1]["generation"]==2)
    slow_exit2=slow_pub2.wait(timeout=15);slow_listener_exit2=slow_srv2.wait(timeout=15);slow_elapsed=time.monotonic()-slow_started
    gate("fresh slow publisher/listener complete",slow_exit2==0 and slow_listener_exit2==0)
    event(2,"stop","applied",session=1);event(2,"stopped","applied",session=1,generation=2)
    before_v,before_a,before_count=probe(source);src_v=decode_hash(source,"video");src_a=decode_hash(source,"audio")
    results=[]
    for label,output,elapsed,generation in [("fast",fast_out,fast_elapsed,1),("slow_reconnected",slow_out,slow_elapsed,2)]:
        gate(label+" has actual bounded output",output.is_file() and 0<output.stat().st_size<=32*1024*1024)
        av,aa,ac=probe(output)
        gate(label+" every video and audio frame",len(before_v)==len(av)==90 and before_count==ac==145408)
        vv=decode_hash(output,"video");au=decode_hash(output,"audio")
        gate(label+" decoded pixels and samples equal to same encoded source",vv==src_v and au==src_a)
        ve=max(abs((x-before_v[0])-(y-av[0]))*1000 for x,y in zip(before_v,av))
        ae=max(abs((x-before_a[0])-(y-aa[0]))*1000 for x,y in zip(before_a,aa))
        offset=abs((before_v[0]-before_a[0])-(av[0]-aa[0]))*1000
        gate(label+" relative timestamps and A/V offset unchanged",ve<=1.1 and ae<=1.1 and offset<=1.1)
        results.append(dict(id=label,generation=generation,elapsed_seconds=elapsed,frames=len(av),audio_frames=ac,decoded_video_sha256=vv[0],decoded_audio_sha256=au[0],relative_video_pts_max_difference_ms=ve,relative_audio_pts_max_difference_ms=ae,av_offset_change_ms=offset,output_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),output_bytes=output.stat().st_size))
    gate("two simultaneous delivery outputs match decoded source and each other",results[0]["decoded_video_sha256"]==results[1]["decoded_video_sha256"] and results[0]["decoded_audio_sha256"]==results[1]["decoded_audio_sha256"])
    success=True
    report=dict(passed=len(checks),checks=checks,slow_interrupted_sender_exit=slow_exit,fast_publisher_exit=fast_exit,fast_listener_exit=fast_listener_exit,slow_reconnected_publisher_exit=slow_exit2,slow_reconnected_listener_exit=slow_listener_exit2,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),results=results,scope="actual dual simultaneous owned literal IPv4 RTMP H264/AAC streamcopy from same freshly generated Blood synthetic source, one interrupted/reconnected, other unchanged; native session lifecycle RTMP mode without per-wire packet ownership, external service, auth or TLS")
    (D/"rtmp-dual.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
finally:
    for p in reversed(children):
        if p.poll() is None:kill(p)
    policy.stdin.close()
    if not success:policy.terminate()
    status=policy.wait(timeout=10)
    if success:assert status==0
