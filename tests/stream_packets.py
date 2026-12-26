#!/usr/bin/env python3
"""Actual native dual-destination packet ownership replay; no sockets or payload."""
import json,pathlib,statistics,subprocess,sys,time
B=pathlib.Path(sys.argv[1]).resolve();p=subprocess.Popen([B,"simulate-stream-packets"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
owned=[set(),set()];accepted=[set(),set()];released=[set(),set()];events=0;times=[];max_bytes=[0,0];max_slots=[0,0]
def raw(s):
    global events
    p.stdin.write(s+"\n");p.stdin.flush();events+=1
    return json.loads(p.stdout.readline())
def e(id,op,code=None,**fields):
    start=time.perf_counter();v=raw(json.dumps(dict(id=id,event=dict(op=op,**fields)),separators=(",",":")));times.append((time.perf_counter()-start)*1000)
    assert v["ok"] and v["simulation"] and not v["external_effects"]
    result=v["result"]
    if code:assert result["code"]==code,(op,result,code)
    ix=id-1
    for lease in result.get("retired",[]):
        assert lease in owned[ix] and lease not in released[ix];owned[ix].remove(lease);released[ix].add(lease)
    if result["code"]=="released":
        lease=result["lease"];assert lease in owned[ix] and lease not in released[ix];owned[ix].remove(lease);released[ix].add(lease)
    if op=="submit" and result["code"] in ["queued","resynced"]:
        lease=fields["lease"];assert lease not in accepted[ix];owned[ix].add(lease);accepted[ix].add(lease)
    for j,d in enumerate(v["destinations"]):
        slots=d["pending"]+int(d["claimed"]);max_slots[j]=max(max_slots[j],slots);max_bytes[j]=max(max_bytes[j],d["bytes"])
        assert slots<=8 and d["bytes"]<=4*1024*1024 and slots==len(owned[j]),(j,d,owned[j])
    return v
def submit(id,lease,key,g=1,size=65536):
    return e(id,"submit",session=1,generation=g,lease=lease,bytes=size,pts_ns=lease,keyframe=key)
def claim(id):return e(id,"claim","claimed")["result"]["lease"]
def complete(id,lease,g=1,ok=True,code="released"):return e(id,"complete",code,session=1,generation=g,lease=lease,transport_ok=ok)
try:
    before=e(1,"status","status")
    for bad in [dict(id=1,event=dict(op="start",session=1,confirmed=True,url="https://bad.invalid")),dict(id=3,event=dict(op="status")),dict(id=1,event=dict(op="configure",key="bad")),dict(id=1,event=dict(op="submit",session=1,generation=1,lease=1,bytes=1,pts_ns=1,keyframe=True,payload="x"))]:assert raw(json.dumps(bad))==dict(ok=False)
    assert raw('{"id":1,"id":2,"event":{"op":"status"}}')==dict(ok=False)
    assert raw('x'*16385)==dict(ok=False)
    assert e(1,"status","status")==before
    for id in [1,2]:
        e(id,"start","confirmation_required",session=1,confirmed=False)
        e(id,"start","applied",session=1,confirmed=True)
        e(id,"connected","applied",session=1,generation=1)
        assert submit(id,1,False)["result"]["code"]=="need_keyframe_caller_owned"
    held=None
    for n in range(1,501):
        # Fast sink claims and acknowledges immediately, same input timeline.
        result=submit(1,n,n%30==1);assert result["result"]["code"]=="queued"
        assert claim(1)==n and complete(1,n)["result"]["count_as_sent"]
        # Slow sink holds one packet across all congestion; never drop it
        # behind the host's back. Pending overflow resets GOP admission.
        slow=submit(2,n,n%30==1)
        assert slow["result"]["code"] in ("queued","resynced","need_keyframe_caller_owned")
        if n==1:held=claim(2);assert held==1
    snapshot=e(1,"status","status")
    assert snapshot["destinations"][0]["sent"]==500 and snapshot["destinations"][0]["dropped"]==0
    slow=e(2,"disconnect","applied",session=1,generation=1,now_ms=100)
    assert slow["destinations"][1]["phase"]=="backoff"
    e(2,"retry","wrong_phase",session=1,generation=1,now_ms=350)
    assert not complete(2,held)["result"]["count_as_sent"]
    e(2,"retry","invalid",session=1,generation=1,now_ms=99)
    e(2,"retry","wrong_phase",session=1,generation=1,now_ms=349)
    e(2,"retry","applied",session=1,generation=1,now_ms=350)
    e(2,"connected","stale",session=1,generation=1)
    e(2,"connected","applied",session=1,generation=2)
    assert submit(2,501,False,2)["result"]["code"]=="need_keyframe_caller_owned"
    assert submit(2,501,True,2,size=1048577)["result"]["code"]=="refused_caller_owned"
    assert submit(2,501,True,2)["result"]["code"]=="queued"
    assert claim(2)==501
    complete(2,501,g=1,code="not_released")
    complete(2,501,g=2,ok=False,code="not_released")
    assert complete(2,501,g=2)["result"]["count_as_sent"]
    # Exhaust bounded backoff on slow dest while fast remains independent.
    generation=2;now=400
    for delay in [500,1000,2000,4000]:
        e(2,"disconnect","applied",session=1,generation=generation,now_ms=now)
        e(2,"retry","wrong_phase",session=1,generation=generation,now_ms=now+delay-1)
        e(2,"retry","applied",session=1,generation=generation,now_ms=now+delay)
        generation+=1;now+=delay;e(2,"connected","applied",session=1,generation=generation)
    e(2,"disconnect","invalid",session=1,generation=generation,now_ms=2**64-1)
    e(2,"disconnect","retry_limit",session=1,generation=generation,now_ms=now)
    e(2,"stop","applied",session=1);e(2,"stopped","applied",session=1,generation=generation)
    e(1,"stop","applied",session=1);final=e(1,"stopped","applied",session=1,generation=1)
    for i in range(2):assert not owned[i] and accepted[i]==released[i]
    assert final["destinations"][0]["sent"]==500 and final["destinations"][1]["sent"]==1
finally:
    p.stdin.close();assert p.wait(timeout=15)==0
incomplete=subprocess.run([B,"simulate-stream-packets"],input=b'{"id":1,"event":{"op":"start","session":1,"confirmed":true}}\n',capture_output=True)
assert incomplete.returncode==2
print(json.dumps(dict(events=events,accepted=[len(x) for x in accepted],released=[len(x) for x in released],sent=[x["sent"] for x in final["destinations"]],dropped=[x["dropped"] for x in final["destinations"]],max_owned_bytes=max_bytes,max_owned_slots=max_slots,p50_ms=statistics.median(times),p95_ms=sorted(times)[int(.95*(len(times)-1))],scope="actual native synthetic packet metadata two-destination lifecycle with keyframe recovery and exact lease accounting; no encoded payload, sockets, endpoints, credentials or broadcast")))
