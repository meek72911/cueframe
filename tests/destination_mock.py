#!/usr/bin/env python3
"""Actual local OS socketpair sinks; no TCP listener or RTMP/SRT implementation.
Host owns two bounded queues and records exact policy events. Native Blood
replays event trace once (not per packet process, not live stream control).
"""
import collections,json,os,pathlib,socket,subprocess,sys
binary=pathlib.Path(sys.argv[1]).resolve()
events=[]
expected=[]
def event(i,op,code="applied",now=0,confirmed=False,session=None,generation=1):
    events.append(dict(id=i,op=op,session=session or i*10,generation=generation,now_ms=now,confirmed=confirmed))
    expected.append(code)
def simulated():
    request=dict(a_transport="rtmps",b_transport="srt",events=events)
    return json.loads(subprocess.check_output([binary,"simulate-destinations",json.dumps(request,separators=(",",":"))],timeout=8))
def sink():
    a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
    return a,b
fast,fast_recv=sink(); slow,slow_recv=sink()
try:
    event(1,"start","confirmation_required")
    event(2,"start","confirmation_required")
    event(1,"start",confirmed=True)
    event(2,"start",confirmed=True)
    event(1,"connected");event(2,"connected")
    queue=collections.deque(maxlen=8)
    sent_fast=0;dropped=0
    for n in range(120):
        packet=n.to_bytes(8,"little")
        event(1,"enqueue")
        fast.sendall(packet)
        assert fast_recv.recv(8)==packet
        sent_fast+=1
        event(1,"sent")
        # Slow destination is deliberately backpressured by the fixture
        # receiver, never letting its queue stall the fast target.
        if len(queue)==8:
            dropped+=1
            event(2,"enqueue","dropped_oldest")
        else:
            event(2,"enqueue")
        queue.append(packet)
    assert sent_fast==120 and dropped==112
    assert list(queue)==[n.to_bytes(8,"little") for n in range(112,120)]
    event(2,"disconnect",now=100)
    queue.clear()
    event(2,"retry","wrong_phase",now=349)
    event(2,"retry",now=350);event(2,"connected","stale");event(2,"connected",generation=2)
    fresh=b"next____"
    event(2,"enqueue",generation=2)
    event(2,"sent","stale")
    slow.sendall(fresh)
    assert slow_recv.recv(8)==fresh
    event(2,"sent",generation=2)
    # Stopped operator session can never resume from delayed notification.
    event(2,"stop");event(2,"stopped","stale");event(2,"stopped",generation=2)
    event(2,"connected","wrong_phase",generation=2)
    answer=simulated()
    assert answer["simulation"] and not answer["external_effects"]
    assert answer["outcomes"]==expected
    a,b=answer["destinations"]
    assert a["sent"]==120 and a["queued"]==0 and a["dropped"]==0
    assert b["sent"]==1 and b["dropped"]==120 and b["phase"]=="idle"
    malformed=dict(a_transport="rtmps",b_transport="srt",events=[],url="synthetic.invalid")
    assert subprocess.run([binary,"simulate-destinations",json.dumps(malformed)],capture_output=True).returncode!=0
    print(json.dumps(dict(event_count=len(events),fast=a,slow=b,scope="local socketpair sink + simulated native policy replay"),sort_keys=True))
finally:
    for sock in (fast,fast_recv,slow,slow_recv):sock.close()
