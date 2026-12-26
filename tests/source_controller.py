#!/usr/bin/env python3
"""Persistent native source selector+capture lease owner, no real devices."""
import json,os,pathlib,statistics,subprocess,sys,time
core=pathlib.Path(sys.argv[1]).resolve()
p=subprocess.Popen([str(core),"simulate-source-controller-stream"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
def spec(id,kind="window"):return dict(source_id=id,kind=kind,width=32,height=24,format="bgra8",storage="cpu")
def frame(epoch,id,lease):return dict(op="submit",epoch=epoch,source_id=id,lease=lease,pts_ns=lease,width=32,height=24,stride=128,byte_len=3072,format="bgra8",storage="cpu")
times=[];checks=0
def raw(s):
    global checks
    p.stdin.write(s+"\n");p.stdin.flush();v=json.loads(p.stdout.readline());checks+=1;return v
def cmd(channel,event,code):
    start=time.perf_counter();d=raw(json.dumps(dict(channel=channel,event=event),separators=(",",":")));times.append((time.perf_counter()-start)*1000)
    assert d["ok"] and d["simulation"] and not d["external_effects"] and d["result"]["code"]==code,(d,event,code)
    return d
def status():return cmd("status",dict(op="status"),"status")
def select(rev,id,consented=True):
    ticket=cmd("selector",dict(op="propose",expected_revision=rev,source_id=id),"proposed")["result"]["ticket"]
    return cmd("selector",dict(op="confirm",expected_revision=rev,ticket=ticket,consented=consented),"selected" if consented else "denied")
def opening(rev,id,c,code):return cmd("capture",dict(op="open_selected",expected_revision=rev,source_id=id,consented=c),code)
release=set();accepted=set();lease=0
def retired(id):assert id in accepted and id not in release;release.add(id)
try:
    opening(0,1,True,"missing_selection")
    cmd("selector",dict(op="refresh",expected_revision=0,catalog=[spec(1),spec(2,"camera")]),"applied")
    select(1,1)
    denied=select(1,2,False);assert denied["selected"]==1
    opening(0,1,True,"stale_selection");opening(1,2,True,"stale_selection");opening(1,1,False,"consent_required")
    old=status()
    invalid=[dict(channel="capture",event=dict(op="open",consented=True,**spec(2,"camera"))),dict(channel="unknown",event=dict(op="status")),dict(channel="selector",event=dict(op="revoke",device="x")),dict(channel="capture",event=dict(op="open_selected",expected_revision=1,source_id=1,consented=True,handle="x"))]
    for v in invalid:assert raw(json.dumps(v))==dict(ok=False);assert status()==old
    assert raw('{"channel":"selector","channel":"capture","event":{"op":"stop"}}')==dict(ok=False)
    assert raw("x"*16385)==dict(ok=False);assert status()==old
    revision=1;selected=1
    # 200 open/drain epochs with exactly 5 accepted opaque leases each.
    for epoch in range(1,201):
        d=opening(revision,selected,True,"opened");assert d["epoch"]==epoch
        for j in range(5):
            lease+=1;accepted.add(lease)
            d=cmd("capture",frame(epoch,selected,lease),"queued" if j in (0,1) else "replaced")
            if j==0:
                claim=cmd("capture",dict(op="claim"),"frame");assert claim["result"]["lease"]==lease
                claimed=lease
            if j>=2:retired(d["result"]["retired"])
        d=cmd("capture",frame(epoch,selected,claimed),"duplicate_owned");assert d["phase"]=="active"
        if epoch%2==0:
            # Refresh invalidates current selection and atomically drains.
            selected=2 if selected==1 else 1
            d=cmd("selector",dict(op="refresh",expected_revision=revision,catalog=[spec(selected,"camera" if selected==2 else "window")]),"applied")
            revision+=1;assert d["selected"] is None and d["phase"]=="draining" and d["auto_stop"]["draining"]
            retired(d["auto_stop"]["retired"])
            assert select(revision,selected)["auto_stop"] is None
        else:
            d=cmd("capture",dict(op="stop"),"stopped");retired(d["result"]["retired"])
        opening(revision,selected,True,"busy")
        d=cmd("capture",dict(op="complete",epoch=epoch,lease=claimed),"released")
        assert not d["result"]["may_publish"] and d["phase"]=="idle";retired(d["result"]["lease"])
        cmd("capture",dict(op="complete",epoch=epoch,lease=claimed),"not_owned")
    assert accepted==release and len(accepted)==1000
    cmd("selector",dict(op="revoke"),"revoked")
    assert status()["selected"] is None
finally:
    p.stdin.close();assert p.wait(timeout=10)==0
# Explicit EOF before drain must be non-green.
events=[dict(channel="selector",event=dict(op="refresh",expected_revision=0,catalog=[spec(1)])),dict(channel="selector",event=dict(op="propose",expected_revision=1,source_id=1)),dict(channel="selector",event=dict(op="confirm",expected_revision=1,ticket=1,consented=True)),dict(channel="capture",event=dict(op="open_selected",expected_revision=1,source_id=1,consented=True))]
incomplete=subprocess.run([core,"simulate-source-controller-stream"],input=("".join(json.dumps(x)+"\n" for x in events)).encode(),capture_output=True)
assert incomplete.returncode==2
print(json.dumps(dict(passed_events=checks,epochs=200,accepted_unique_leases=len(accepted),released_unique_leases=len(release),no_stale_publish=True,scope="persistent native selector + capture leases offline source metadata, host consent is synthetic bool, no actual OS effects",p50_ms=statistics.median(times),p95_ms=sorted(times)[int(.95*(len(times)-1))])))
