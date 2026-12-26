#!/usr/bin/env python3
"""Live event coupling to owned IPv4 loopback synthetic transport. Not RTMP/SRT."""
import hashlib,json,pathlib,queue,socket,statistics,struct,subprocess,sys,threading,time
CORE=pathlib.Path(sys.argv[1]).resolve()
# No hostname, URL, port argument, external endpoint, credential or captured input.
HEADER=struct.Struct("!4sQQI")
ACK=struct.Struct("!4sQQ32s")
def make_packet(generation,lease,payload_size):
    payload=bytes((lease*17+i)%251 for i in range(251))
    payload=(payload*((payload_size+250)//251))[:payload_size]
    return HEADER.pack(b"CUE0",generation,lease,len(payload))+payload
def read_exact(sock,n):
    chunks=bytearray()
    while len(chunks)<n:
        b=sock.recv(n-len(chunks))
        if not b:raise EOFError("socket closed")
        chunks.extend(b)
    return bytes(chunks)
def pair(stalled=False):
    # Own ephemeral listener; exact literal 127.0.0.1 on both ends.
    server=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    try:
        server.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4096 if stalled else 65536)
        server.bind(("127.0.0.1",0));server.listen(1);server.settimeout(2)
        client=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            client.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,4096 if stalled else 65536)
            client.settimeout(.75 if stalled else 2)
            client.connect(server.getsockname());sink,peer=server.accept()
            assert peer[0]=="127.0.0.1" and client.getpeername()[0]=="127.0.0.1"
            sink.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4096 if stalled else 65536)
            sink.settimeout(2);return client,sink
        except Exception:client.close();raise
    finally:server.close()
def consumer(sock,count,results):
    try:
        for _ in range(count):
            magic,generation,lease,size=HEADER.unpack(read_exact(sock,HEADER.size))
            assert magic==b"CUE0" and 1<=size<=1048576-HEADER.size
            payload=read_exact(sock,size);expected=make_packet(generation,lease,size)[HEADER.size:]
            assert payload==expected
            digest=hashlib.sha256(payload).digest();sock.sendall(ACK.pack(b"ACK0",generation,lease,digest))
            results.put((generation,lease,len(payload),digest.hex()))
    except Exception as e:results.put(e)
    finally:sock.close()
def send_and_ack(sock,packet):
    magic,g,lease,size=HEADER.unpack(packet[:HEADER.size]);assert magic==b"CUE0"
    sock.sendall(packet);ack,ag,al,digest=ACK.unpack(read_exact(sock,ACK.size))
    assert ack==b"ACK0" and ag==g and al==lease and digest==hashlib.sha256(packet[HEADER.size:]).digest()
    return size,digest.hex()
class Policy:
    def __init__(self):
        self.p=subprocess.Popen([CORE,"simulate-stream-packets"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
        self.owned=[{},{}];self.released=[set(),set()];self.accepted=[set(),set()];self.max_bytes=[0,0];self.events=0
    def call(self,index,op,expected=None,packet=None,**fields):
        self.p.stdin.write(json.dumps(dict(id=index,event=dict(op=op,**fields)),separators=(",",":"))+"\n");self.p.stdin.flush()
        v=json.loads(self.p.stdout.readline());assert v["ok"] and v["simulation"] and not v["external_effects"];self.events+=1
        d=v["result"];i=index-1
        if expected:assert d["code"]==expected,(op,d,expected)
        for lease in d.get("retired",[]):
            assert lease in self.owned[i] and lease not in self.released[i]
            self.owned[i].pop(lease);self.released[i].add(lease)
        if d["code"]=="released":
            lease=d["lease"];assert lease in self.owned[i] and lease not in self.released[i]
            self.owned[i].pop(lease);self.released[i].add(lease)
        if d["code"] in ["queued","resynced"]:
            lease=fields["lease"];assert packet and lease not in self.accepted[i]
            self.accepted[i].add(lease);self.owned[i][lease]=packet
        for j,state in enumerate(v["destinations"]):
            # This is actual owned local bytes, not invented metadata counters.
            actual=sum(map(len,self.owned[j].values()))
            assert state["bytes"]==actual<=4*1024*1024
            assert state["pending"]+int(state["claimed"])==len(self.owned[j])<=8
            self.max_bytes[j]=max(self.max_bytes[j],actual)
        return v
    def submit(self,index,g,lease,packet,key):
        return self.call(index,"submit",packet=packet,session=1,generation=g,lease=lease,bytes=len(packet),pts_ns=lease,keyframe=key)
    def close(self,success):
        self.p.stdin.close()
        if not success:
            self.p.terminate()
        try:r=self.p.wait(timeout=5)
        except subprocess.TimeoutExpired:self.p.kill();self.p.wait(timeout=5);raise
        if success:assert r==0 and all(self.accepted[j]==self.released[j] and not self.owned[j] for j in range(2))
policy=Policy();sockets=[];passed=False
try:
    for i in [1,2]:
        policy.call(i,"start","confirmation_required",session=1,confirmed=False)
        policy.call(i,"start","applied",session=1,confirmed=True)
        policy.call(i,"connected","applied",session=1,generation=1)
    fast,sink=pair();sockets.extend([fast,sink]);received=queue.Queue()
    fast_worker=threading.Thread(target=consumer,args=(sink,80,received),daemon=True);fast_worker.start()
    slow,slow_sink=pair(True);sockets.extend([slow,slow_sink])
    big=make_packet(1,1,1048576-HEADER.size)
    policy.submit(2,1,1,big,True)
    assert policy.call(2,"claim","claimed")["result"]["lease"]==1
    blocked=threading.Event();slow_result=queue.Queue()
    def blocked_send():
        blocked.set();t=time.monotonic()
        try:slow.sendall(big);slow_result.put(("unexpected_complete",time.monotonic()-t))
        except (TimeoutError,socket.timeout):slow_result.put(("actual_socket_timeout",time.monotonic()-t))
        except OSError as ex:slow_result.put(("unexpected_oserror",type(ex).__name__))
    slow_worker=threading.Thread(target=blocked_send,daemon=True);slow_worker.start();assert blocked.wait(1)
    times=[];fast_bytes=0
    started=time.monotonic()
    for n in range(1,81):
        packet=make_packet(1,n,32768)
        policy.submit(1,1,n,packet,n%15==1);assert policy.call(1,"claim","claimed")["result"]["lease"]==n
        t=time.monotonic();size,digest=send_and_ack(fast,packet);times.append((time.monotonic()-t)*1000);fast_bytes+=len(packet)
        assert policy.call(1,"complete","released",session=1,generation=1,lease=n,transport_ok=True)["result"]["count_as_sent"]
        if n>1:
            # The real stalled transport retains one in-flight packet, while
            # application queues independent owned test packets with GOP resets.
            buffered=make_packet(1,n,393216)
            policy.submit(2,1,n,buffered,n%15==1)
    fast_elapsed=time.monotonic()-started
    fast_worker.join(5);assert not fast_worker.is_alive()
    observed=[received.get_nowait() for _ in range(80)]
    assert not any(isinstance(x,Exception) for x in observed) and [x[1] for x in observed]==list(range(1,81))
    status,timeout=slow_result.get(timeout=3);assert status=="actual_socket_timeout",(status,timeout)
    slow_worker.join(2);assert not slow_worker.is_alive()
    # A real timeout happened, but no complete slow receiver ACK exists. Use
    # disconnect to discard exact queued leases before claimed failure release.
    now=int((time.monotonic()-started)*1000)
    d=policy.call(2,"disconnect","applied",session=1,generation=1,now_ms=now)
    deadline=d["destinations"][1]["retry_after_ms"]
    policy.call(2,"retry","wrong_phase",session=1,generation=1,now_ms=deadline)
    assert not policy.call(2,"complete","released",session=1,generation=1,lease=1,transport_ok=False)["result"]["count_as_sent"]
    slow.close();slow_sink.close()
    policy.call(2,"retry","wrong_phase",session=1,generation=1,now_ms=deadline-1)
    # Wait an actual bounded reconnect delay; the synthetic clock is relative.
    until=started+deadline/1000
    while time.monotonic()<until:time.sleep(max(0,min(.01,until-time.monotonic())))
    policy.call(2,"retry","applied",session=1,generation=1,now_ms=max(deadline,int((time.monotonic()-started)*1000)))
    policy.call(2,"connected","stale",session=1,generation=1);policy.call(2,"connected","applied",session=1,generation=2)
    reconnected,new_sink=pair();sockets.extend([reconnected,new_sink]);fresh=queue.Queue()
    t=threading.Thread(target=consumer,args=(new_sink,1,fresh),daemon=True);t.start()
    delta=make_packet(2,81,16384);assert policy.submit(2,2,81,delta,False)["result"]["code"]=="need_keyframe_caller_owned"
    key=make_packet(2,81,16384);policy.submit(2,2,81,key,True)
    assert policy.call(2,"claim","claimed")["result"]["lease"]==81
    size,digest=send_and_ack(reconnected,key)
    policy.call(2,"complete","not_released",session=1,generation=1,lease=81,transport_ok=True)
    assert policy.call(2,"complete","released",session=1,generation=2,lease=81,transport_ok=True)["result"]["count_as_sent"]
    t.join(3);assert fresh.get_nowait()==(2,81,size,digest)
    policy.call(2,"stop","applied",session=1);policy.call(2,"stopped","applied",session=1,generation=2)
    policy.call(1,"stop","applied",session=1);final=policy.call(1,"stopped","applied",session=1,generation=1)
    assert [x["sent"] for x in final["destinations"]]==[80,1]
    passed=True
    print(json.dumps(dict(events=policy.events,fast_verified_receiver_packets=80,fast_wire_bytes=fast_bytes,slow_initial_actual_socket_timeout_seconds=timeout,slow_reconnected_verified_packets=1,receiver_sha256_ack_exact=True,accepted_leases=[len(x) for x in policy.accepted],released_leases=[len(x) for x in policy.released],max_actual_owned_bytes=policy.max_bytes,sent=[x["sent"] for x in final["destinations"]],dropped=[x["dropped"] for x in final["destinations"]],fast_delivery_p50_ms=statistics.median(times),fast_delivery_p95_ms=sorted(times)[int(.95*(len(times)-1))],fast_total_seconds=fast_elapsed,scope="actual owned loopback custom synthetic packet+ACK transport coupled directly to native Blood lifecycle; no RTMP/SRT wire protocol, no external connection or real media")))
finally:
    for s in sockets:
        try:s.close()
        except OSError:pass
    policy.close(passed)
