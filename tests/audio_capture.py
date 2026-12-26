#!/usr/bin/env python3
"""Native stereo audio sample position/QPC continuity and exact lease release."""
import json,pathlib,statistics,subprocess,sys,time
B=pathlib.Path(sys.argv[1]).resolve();p=subprocess.Popen([B,"simulate-audio-capture-stream"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
events=0;times=[];accepted=set();released=set();lease=0
def raw(s):
    global events
    p.stdin.write(s+"\n");p.stdin.flush();events+=1
    return json.loads(p.stdout.readline())
def add(op,code,**fields):
    start=time.monotonic();v=raw(json.dumps(dict(op=op,**fields),separators=(",",":")));times.append((time.monotonic()-start)*1000)
    assert v["ok"] and v["simulation"] and not v["external_effects"] and v["result"]["code"]==code,(op,v,code)
    for r in v["result"].get("retired",[]):
        assert r in accepted and r not in released;released.add(r)
    if code=="queued":
        assert fields["lease"] not in accepted;accepted.add(fields["lease"])
    if code=="released":
        r=v["result"]["lease"];assert r in accepted and r not in released;released.add(r)
    return v
def packet(epoch,rate,lease,index,**flags):
    step=rate//100;silent=(index%2==1)
    return dict(epoch=epoch,source_id=10,lease=lease,sample_position=1000+index*step,qpc_100ns=1000000+index*100000,frames=step,byte_len=0 if silent else step*4,silent=silent,discontinuity=index==0,timestamp_error=False)|flags
try:
    add("open","consent_required",source_id=10,kind="owned_process",rate=48000,consented=False)
    add("open","invalid",source_id=10,kind="owned_process",rate=96000,consented=True)
    initial=add("status","status")
    for x in [dict(op="open",source_id=10,kind="owned_process",rate=48000,consented=True,pid=12),dict(op="status",path="bad"),dict(op="open",source_id=10,kind="sneaky",rate=48000,consented=True)]:
        assert raw(json.dumps(x))==dict(ok=False)
    assert raw('{"op":"status","op":"stop"}')==dict(ok=False);assert raw("x"*16385)==dict(ok=False)
    assert add("status","status")==initial
    for epoch in range(1,201):
        rate=48000 if epoch%2 else 44100
        d=add("open","opened",source_id=10,kind="owned_process",rate=rate,consented=True);assert d["status"]["epoch"]==epoch
        for index in range(5):
            lease+=1;d=add("submit","queued",**packet(epoch,rate,lease,index))
            if index==0:
                claimed=lease;assert add("claim","claimed")["result"]["sample_position"]==1000
        add("submit","duplicate_owned",**packet(epoch,rate,claimed,0))
        if epoch%4==0:
            # Valid next sample position but >50ms QPC drift.
            bad=packet(epoch,rate,lease+1,5,qpc_100ns=2100000);code="discontinuity_caller_owned"
        elif epoch%4==1:
            bad=packet(epoch,rate,lease+1,5,sample_position=1001+5*(rate//100));code="discontinuity_caller_owned"
        elif epoch%4==2:
            bad=packet(epoch,rate,lease+1,5,timestamp_error=True);code="discontinuity_caller_owned"
        else:bad=packet(epoch,rate,lease+1,5);code="backpressure_caller_owned"
        lease+=1 # caller-owned refusal ID is never reused
        flushed=add("submit",code,**bad)
        assert len(flushed["result"]["retired"])==4 and flushed["status"]["phase"]=="draining" and flushed["status"]["gaps"]==1
        add("open","busy",source_id=10,kind="owned_process",rate=rate,consented=True)
        d=add("complete","released",epoch=epoch,lease=claimed);assert not d["result"]["may_publish"] and d["status"]["phase"]=="idle"
        add("complete","not_owned",epoch=epoch,lease=claimed)
    assert accepted==released and len(accepted)==1000
    # Fresh continuous clock epoch, both silent and non-silent packets preserve
    # exact device-frame position and normal publish accounting.
    add("open","opened",source_id=10,kind="microphone",rate=48000,consented=True)
    same=0
    for i in range(100):
        lease+=1;d=add("submit","queued",**packet(201,48000,lease,i));assert d["status"]["next_position"]==1000+(i+1)*480
        claim=add("claim","claimed")["result"];assert claim["silent"]==(i%2==1) and claim["frames"]==480
        d=add("complete","released",epoch=201,lease=lease);assert d["result"]["may_publish"];same+=1
    d=add("stop","stopped");assert d["status"]["phase"]=="idle" and accepted==released and len(accepted)==1100
finally:
    p.stdin.close();assert p.wait(timeout=10)==0
incomplete=subprocess.run([B,"simulate-audio-capture-stream"],input=b'{"op":"open","source_id":10,"kind":"owned_process","rate":48000,"consented":true}\n',capture_output=True)
assert incomplete.returncode==2
print(json.dumps(dict(events=events,epochs=201,accepted_leases=len(accepted),released_leases=len(released),no_stale_publish=True,normal_publish_packets=same,backpressure_or_clock_drains=200,p50_ms=statistics.median(times),p95_ms=sorted(times)[int(.95*(len(times)-1))],scope="native synthetic stereo PCM metadata audio clock/lease replay, no microphone/system/owned-process device actual access or PCM data")))
