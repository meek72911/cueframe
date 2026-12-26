#!/usr/bin/env python3
"""Explicit owned-local-only RTMP rehearsal of an existing immutable native clip Program.

No arbitrary media input, endpoint, credential, provider or live app control.
STDIN contains one bounded explicit confirmation for a literal loopback Cueframe process.
Only the actual host-owned opaque clip RGBA is encoded. The two RTMP peers are ours.
"""
import hashlib,http.client,json,math,os,pathlib,queue,re,socket,subprocess,sys,threading,time
import psutil
N=128*72*4;FRAMES=30;MAX_FILE=32*1024*1024;READRATE='0.1'
class Refusal(Exception):pass
def require(ok,message):
    if not ok:raise Refusal(message)
def sha(data):return hashlib.sha256(data).hexdigest()
def strict_json(data):
    def fields(pairs):
        d={}
        for k,v in pairs:
            require(k not in d,'Duplicate request field');d[k]=v
        return d
    return json.loads(data,object_pairs_hook=fields,parse_constant=lambda x:(_ for _ in ()).throw(Refusal('Invalid JSON number')))
def confirmation(data):
    require(0<len(data)<=8192,'Confirmation input exceeds bound')
    v=strict_json(data);require(type(v) is dict and set(v)=={'session_url','host_pid','generation','sha256','confirm_local'},'Invalid confirmation fields')
    require(v['confirm_local'] is True,'Explicit local-only confirmation required')
    require(type(v['host_pid']) is int and 0<v['host_pid']<=2**31-1 and type(v['generation']) is int and 0<v['generation']<=2**53-1,'Invalid host or Program identity')
    require(type(v['sha256']) is str and re.fullmatch(r'[0-9a-f]{64}',v['sha256']) is not None,'Invalid immutable Program digest')
    require(type(v['session_url']) is str,'Invalid local session identity');m=re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})/([0-9a-f]{40})/',v['session_url']);require(m is not None,'Only literal owned Cueframe loopback session allowed')
    port=int(m.group(1));require(port<=65535,'Invalid local port');return port,'/'+m.group(2)+'/',v['host_pid'],v['generation'],v['sha256']
def owned_listener(pid,port,exe=None,created=None):
    try:
        p=psutil.Process(pid)
        if exe is not None:require(pathlib.Path(p.exe()).resolve()==exe,'Cueframe process executable does not match trusted host')
        if created is not None:require(p.create_time()==created,'Cueframe process identity changed')
        rows=[x for x in p.net_connections(kind='tcp') if x.status==psutil.CONN_LISTEN]
        require(not any(x.laddr.ip!='127.0.0.1' or x.laddr.port!=port for x in rows),'Unexpected non-loopback or additional listener')
        return any(x.laddr.ip=='127.0.0.1' and x.laddr.port==port for x in rows)
    except (psutil.AccessDenied,psutil.NoSuchProcess) as e:raise Refusal('Cannot verify owned local listener process') from e

def get(port,prefix,route,cap):
    require(route=='clip-program-state' or re.fullmatch(r'clip-program-frames/[1-9][0-9]*',route) is not None,'Invalid read-only host route')
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=8)
    try:
        c.request('GET',prefix+route,headers={'X-Cueframe':'1'});r=c.getresponse();require(r.status==200,'Local immutable Program read refused')
        declared=r.getheader('Content-Length');require(declared is None or (declared.isdigit() and int(declared)<=cap),'Host response exceeds bound')
        data=r.read(cap+1);require(len(data)<=cap and (declared is None or len(data)==int(declared)),'Incomplete or oversized host response');return data
    finally:c.close()
def snapshot(port,prefix,generation,digest):
    def state():
        v=strict_json(get(port,prefix,'clip-program-state',65536));a=v.get('active') if type(v) is dict else None
        require(v.get('scope')=='local_clip_program_state' and v.get('generation')==generation and type(a) is dict and a.get('generation')==generation and a.get('sha256')==digest and a.get('frames')==FRAMES and (a.get('width'),a.get('height'),a.get('fps'),a.get('audio'))==(128,72,30,False),'Current immutable 30-frame silent Program does not match confirmation')
        require(type(a.get('scene')) is int and a['scene']>0 and a.get('state') in ('playing','ended'),'Invalid host clip state');return a['scene']
    scene=state();raw=get(port,prefix,'clip-program-frames/'+str(generation),N*FRAMES);require(len(raw)==N*FRAMES and sha(raw)==digest and state()==scene,'Immutable Program changed during read')
    require(raw[3::4]==bytes([255])*(len(raw)//4),'Only opaque silent clip Program supported by H264 rehearsal');return raw,scene

def local_executable(value):
    p=pathlib.Path(value).resolve();require(p.is_file() and os.access(p,os.X_OK),'Trusted local executable unavailable');return p

def probe(fp,file,count):
    r=subprocess.run([fp,'-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_frames','-show_entries','stream=codec_type,codec_name,width,height:frame=best_effort_timestamp_time','-of','json',file],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15);require(r.returncode==0 and len(r.stdout)<=65536,'H264 stream probe failed')
    v=strict_json(r.stdout);streams=v.get('streams',[]);require(len(streams)==1 and streams[0].get('codec_type')=='video' and streams[0].get('codec_name')=='h264' and (streams[0].get('width'),streams[0].get('height'))==(128,72),'Unexpected receiver codec, shape or audio')
    pts=[float(f['best_effort_timestamp_time']) for f in v.get('frames',[])];require(len(pts)==count and all(math.isfinite(x) for x in pts) and all(b>a for a,b in zip(pts,pts[1:])),'Unexpected receiver frame count/timestamps')
    error=max(abs((t-pts[0])-i/30)*1000 for i,t in enumerate(pts));require(error<=1.1,'Receiver nominal timestamp drift exceeds 1.1 ms');return pts,error

def decode(ff,file,count):
    require(file.is_file() and 0<file.stat().st_size<=MAX_FILE,'Receiver file outside bounded size')
    r=subprocess.run([ff,'-v','error','-nostdin','-protocol_whitelist','file,pipe','-i',file,'-map','0:v:0','-an','-sn','-dn','-fps_mode','passthrough','-frames:v',str(count+1),'-pix_fmt','rgba','-threads','2','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20)
    require(r.returncode==0 and len(r.stdout)==count*N,'Decoded H264 frame count differs');return r.stdout

def quality(raw,encoded):
    require(len(raw)==len(encoded),'Lossy quality input length differs');values=[];total=0;channels=128*72*3
    for i in range(0,len(raw),N):
        a,b=raw[i:i+N],encoded[i:i+N];s=sum((x-y)**2 for c in range(3) for x,y in zip(a[c::4],b[c::4]));total+=s
        values.append(99.0 if s==0 else 10*math.log10(255**2/(s/channels)))
    mean=99.0 if total==0 else 10*math.log10(255**2/(total/(len(values)*channels)))
    require(mean>=25 and min(values)>=24,'Lossy H264 rehearsal quality below fixture gate');return mean,min(values),values

class OwnedPeers:
    def __init__(self,ff):self.ff=ff;self.children=[]
    def start(self,args,**kw):
        p=subprocess.Popen(args,stdin=kw.get('stdin',subprocess.DEVNULL),stdout=kw.get('stdout',subprocess.DEVNULL),stderr=subprocess.DEVNULL);self.children.append(p);return p
    def kill(self,p):
        if p.poll() is None:p.kill()
        return p.wait(timeout=10)
    def close(self):
        for p in reversed(self.children):
            if p.poll() is None:self.kill(p)
    def listener(self,out):
        require(not out.exists(),'Output already exists')
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
        url=f'rtmp://127.0.0.1:{port}/live/cueframe-clip-fixture';p=self.start([self.ff,'-hide_banner','-loglevel','error','-nostdin','-nostats','-stats_period','0.1','-progress','pipe:1','-protocol_whitelist','file,tcp,rtmp,pipe','-listen','1','-timeout','5','-analyzeduration','100000','-probesize','32768','-i',url,'-map','0:v:0','-an','-sn','-dn','-c:v','copy','-flush_packets','1','-f','matroska','-n',out],stdout=subprocess.PIPE)
        p.owned_created=psutil.Process(p.pid).create_time();p.received_frames=0;p.received_event=threading.Event()
        def progress():
            while True:
                line=p.stdout.readline(2048)
                if not line:return
                if line.startswith(b'frame='):
                    try:n=int(line.split(b'=',1)[1].strip())
                    except ValueError:continue
                    p.received_frames=max(p.received_frames,n)
                    if n>0:p.received_event.set()
        threading.Thread(target=progress,daemon=True).start()
        until=time.monotonic()+5
        while time.monotonic()<until:
            require(p.poll() is None,'Owned RTMP receiver exited before bind')
            if owned_listener(p.pid,port,self.ff,p.owned_created):return p,url,port
            time.sleep(.02)
        raise Refusal('Owned RTMP listener bind not verified')
    def sender(self,source,url,server,port):
        require(owned_listener(server.pid,port,self.ff,server.owned_created),'Receiver ownership changed before publishing')
        require(re.fullmatch(r'rtmp://127\.0\.0\.1:[1-9][0-9]{0,4}/live/cueframe-clip-fixture',url) is not None,'Invalid internal fixed RTMP target')
        p=self.start([self.ff,'-hide_banner','-loglevel','error','-nostdin','-readrate',READRATE,'-readrate_initial_burst','0','-protocol_whitelist','file,pipe,tcp,rtmp','-i',source,'-map','0:v:0','-an','-sn','-dn','-c:v','copy','-flvflags','no_duration_filesize','-f','flv',url]);p.owned_created=psutil.Process(p.pid).create_time();return p
    def established(self,server,publisher,port):
        until=time.monotonic()+5
        while time.monotonic()<until:
            require(server.poll() is None and publisher.poll() is None,'Owned RTMP connection exited early')
            try:
                sp=psutil.Process(server.pid);pp=psutil.Process(publisher.pid);require(sp.create_time()==server.owned_created and pp.create_time()==publisher.owned_created and pathlib.Path(sp.exe()).resolve()==self.ff and pathlib.Path(pp.exe()).resolve()==self.ff,'Owned FFmpeg process identity changed');sr=sp.net_connections(kind='tcp');pr=pp.net_connections(kind='tcp')
                def matches(rows,is_server):
                    live=[x for x in rows if x.status==psutil.CONN_ESTABLISHED];require(all(x.laddr.ip=='127.0.0.1' and x.raddr and x.raddr.ip=='127.0.0.1' and (x.laddr.port if is_server else x.raddr.port)==port for x in live),'Unexpected established non-owned/non-loopback connection');return bool(live)
                if matches(sr,True) and matches(pr,False):return True
            except (psutil.AccessDenied,psutil.NoSuchProcess) as e:raise Refusal('Cannot verify both owned RTMP sockets') from e
            time.sleep(.02)
        raise Refusal('Owned RTMP connection not verified')

class Policy:
    def __init__(self,peers,core):
        self.p=peers.start([core,'simulate-rtmp-packets'],stdin=subprocess.PIPE,stdout=subprocess.PIPE);self.q=queue.Queue(maxsize=32)
        def reader():
            while True:
                line=self.p.stdout.readline(65537)
                if not line:return
                try:self.q.put(line,timeout=2)
                except queue.Full:return
        threading.Thread(target=reader,daemon=True).start()
    def event(self,id,op,code,**fields):
        self.p.stdin.write(json.dumps(dict(id=id,event=dict(op=op,**fields)),separators=(',',':')).encode()+b'\n');self.p.stdin.flush();line=self.q.get(timeout=5);require(len(line)<=65536 and line.endswith(b'\n'),'Native policy reply exceeds bound');v=strict_json(line);require(v.get('ok') is True and v.get('simulation') is True and v.get('external_effects') is False and v.get('result',{}).get('code')==code,'Native typed destination lifecycle refused');return v
    def finish(self):self.p.stdin.close();require(self.p.wait(timeout=10)==0,'Native policy did not finish cleanly')

def rehearse(core,host,ff,fp,d,approved):
    port,prefix,pid,generation,digest=approved;created=psutil.Process(pid).create_time();require(owned_listener(pid,port,host,created),'Owned Cueframe host listener not verified');raw,scene=snapshot(port,prefix,generation,digest)
    require(not d.exists() and d.parent.is_dir() and not d.is_symlink(),'Choose a new private proof directory')
    if os.name=='posix':require(d.parent.stat().st_mode&0o022==0,'Choose a non-shared private parent directory')
    d.mkdir(mode=0o700);checks=[]
    def gate(name,ok):require(ok,name);checks.append(name)
    gate('explicit immutable 30-frame native Program digest and owned local host verified',True)
    source=d/'encoded-immutable-program-h264.mkv'
    completed=subprocess.run([ff,'-hide_banner','-loglevel','error','-nostdin','-protocol_whitelist','pipe,file','-f','rawvideo','-pixel_format','rgba','-video_size','128x72','-framerate','30','-i','pipe:0','-an','-sn','-dn','-c:v','libx264','-preset','veryfast','-tune','zerolatency','-crf','12','-pix_fmt','yuv420p','-g','15','-bf','0','-threads','2','-f','matroska','-n',source],input=raw,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
    gate('actual H264 encoding of selected host-only native RGBA',completed.returncode==0 and source.is_file() and 0<source.stat().st_size<=MAX_FILE);source_pts,source_error=probe(fp,source,FRAMES);encoded=decode(ff,source,FRAMES);psnr,min_psnr,per_frame=quality(raw,encoded);gate('actual lossy H264 quality measured and within declared fixture gate',True);gate('selected Program still exact before transport',snapshot(port,prefix,generation,digest)[0]==raw)
    peers=OwnedPeers(ff)
    try:
        policy=Policy(peers,core)
        for id in (1,2):policy.event(id,'start','confirmation_required',session=1,confirmed=False);policy.event(id,'start','applied',session=1,confirmed=True)
        fast_file=d/'fast-owner-received.mkv';slow_partial=d/'interrupted-unverified-owned.mkv';fast_srv,fast_url,fast_port=peers.listener(fast_file);slow_srv,slow_url,slow_port=peers.listener(slow_partial);require(fast_port!=slow_port,'Receiver ports collide')
        start=time.monotonic();fast_pub=peers.sender(source,fast_url,fast_srv,fast_port);slow_pub=peers.sender(source,slow_url,slow_srv,slow_port);gate('two actual distinct owned literal RTMP sockets established',peers.established(fast_srv,fast_pub,fast_port) and peers.established(slow_srv,slow_pub,slow_port));policy.event(1,'connected','applied',session=1,generation=1);v=policy.event(2,'connected','applied',session=1,generation=1);gate('two native typed destination states independently live in local simulation',all(x['phase']=='live' for x in v['destinations']))
        gate('second owned RTMP receiver actually copied at least one video frame before interruption',slow_srv.received_event.wait(timeout=5) and slow_srv.received_frames>0 and slow_srv.poll() is None and fast_pub.poll() is None);slow_frames_before_kill=slow_srv.received_frames;peers.kill(slow_srv);gate('only failed receiver terminated, original fast publisher and listener remain active',fast_pub.poll() is None and fast_srv.poll() is None);slow_exit=slow_pub.wait(timeout=8);gate('actual slow publisher observed RTMP transport failure',slow_exit!=0)
        interrupted=time.monotonic();v=policy.event(2,'disconnect','applied',session=1,generation=1,now_ms=0);gate('fast remains native generation1 live while second enters backoff',v['destinations'][0]['phase']=='live' and v['destinations'][0]['generation']==1 and v['destinations'][1]['phase']=='backoff' and v['destinations'][1]['retry_after_ms']==250);policy.event(2,'retry','wrong_phase',session=1,generation=1,now_ms=249)
        while time.monotonic()-interrupted<.25:time.sleep(.01)
        policy.event(2,'retry','applied',session=1,generation=1,now_ms=max(250,int((time.monotonic()-interrupted)*1000)))
        restart_file=d/'reconnected-owner-received.mkv';restart_srv,restart_url,restart_port=peers.listener(restart_file);start2=time.monotonic();restart_pub=peers.sender(source,restart_url,restart_srv,restart_port);gate('new owned receiver reconnects while fast original publisher remains active',peers.established(restart_srv,restart_pub,restart_port) and fast_pub.poll() is None);policy.event(2,'connected','stale',session=1,generation=1);policy.event(2,'connected','applied',session=1,generation=2)
        fast_exit=fast_pub.wait(timeout=25);fast_srv_exit=fast_srv.wait(timeout=10);fast_elapsed=time.monotonic()-start;gate('fast original publisher and receiver complete without restart',fast_exit==0 and fast_srv_exit==0);policy.event(1,'stop','applied',session=1);v=policy.event(1,'stopped','applied',session=1,generation=1);gate('fast terminal idle generation1, second still native live generation2',v['destinations'][0]['phase']=='idle' and v['destinations'][0]['generation']==1 and v['destinations'][1]['phase']=='live' and v['destinations'][1]['generation']==2)
        restart_exit=restart_pub.wait(timeout=25);restart_srv_exit=restart_srv.wait(timeout=10);restart_elapsed=time.monotonic()-start2;gate('reconnected owned publisher and receiver complete',restart_exit==0 and restart_srv_exit==0);policy.event(2,'stop','applied',session=1);policy.event(2,'stopped','applied',session=1,generation=2);policy.finish()
        results=[]
        for label,file,elapsed,gen in [('fast',fast_file,fast_elapsed,1),('reconnected',restart_file,restart_elapsed,2)]:
            pts,nominal=probe(fp,file,FRAMES);pixels=decode(ff,file,FRAMES);delta=max(abs((a-source_pts[0])-(b-pts[0]))*1000 for a,b in zip(source_pts,pts));gate(label+' every receiver decoded pixel equal to encoded H264 source and every relative PTS within gate',pixels==encoded and delta<=1.1);results.append(dict(id=label,generation=gen,frames=FRAMES,decoded_rgba_sha256=sha(pixels),relative_pts_max_difference_ms=delta,nominal_pts_error_ms=nominal,elapsed_seconds=elapsed,output_sha256=sha(file.read_bytes()),output_bytes=file.stat().st_size))
        gate('both owned outputs exact to same encoded source and each other',results[0]['decoded_rgba_sha256']==results[1]['decoded_rgba_sha256']==sha(encoded));gate('host Program generation, scene and all immutable native RGBA unchanged after actual RTMP',owned_listener(pid,port,host,created) and snapshot(port,prefix,generation,digest)==(raw,scene))
        report={'ok':True,'passed':len(checks),'checks':checks,'program_generation':generation,'program_scene':scene,'native_rgba_sha256':digest,'native_frames':FRAMES,'opaque_only':True,'audio':False,'encoded_sha256':sha(source.read_bytes()),'encoded_decoded_rgba_sha256':sha(encoded),'encoded_nominal_pts_error_ms':source_error,'h264_config':{'codec':'libx264','crf':12,'pix_fmt':'yuv420p','fps':30,'keyframe_max':15,'bframes':0},'rgb_psnr_db':psnr,'minimum_frame_rgb_psnr_db':min_psnr,'per_frame_rgb_psnr_db':per_frame,'controlled_transport_readrate':float(READRATE),'slow_receiver_frames_before_failure':slow_frames_before_kill,'slow_sender_failure_exit':slow_exit,'results':results,'scope':'Actual immutable host Program -> opaque silent H264 128x72 -> two owned literal IPv4 RTMP receivers; interrupted target restarts at frame0, not seamless continuation. Native lifecycle simulation attached to observed transport events, not per-wire packet ownership. Controlled slow transport pacing, not realtime or external provider.'}
        with (d/'clip-rtmp-rehearsal.json').open('x') as f:json.dump(report,f,indent=2)
        return report
    finally:peers.close()

def main():
    try:
        require(len(sys.argv)==6,'Usage: local_clip_rtmp.py CORE HOST FFMPEG FFPROBE NEW_PRIVATE_DIR; confirmed JSON on stdin')
        approved=confirmation(sys.stdin.buffer.read(8193));core,host,ff,fp=map(local_executable,sys.argv[1:5]);d=pathlib.Path(sys.argv[5]).absolute();result=rehearse(core,host,ff,fp,d,approved);print(json.dumps(result));return 0
    except Refusal as e:print(json.dumps({'ok':False,'error':str(e)}));return 2
    except Exception:print(json.dumps({'ok':False,'error':'Local rehearsal dependency, process, or codec verification failed'}));return 2
if __name__=='__main__':sys.exit(main())
