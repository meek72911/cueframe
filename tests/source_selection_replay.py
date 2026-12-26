#!/usr/bin/env python3
"""Actual native reversible source chooser offline transcript + capability guards."""
import json,os,pathlib,subprocess
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();checks=[]
def gate(k,v):assert v,k;checks.append(k)
def spec(i,k='window'):return dict(source_id=i,kind=k,width=1280,height=720,format='bgra8',storage='gpu')
def refresh(rev,*items):return dict(op='refresh',expected_revision=rev,catalog=list(items))
def propose(rev,i):return dict(op='propose',expected_revision=rev,source_id=i)
def confirm(rev,t,yes):return dict(op='confirm',expected_revision=rev,ticket=t,consented=yes)
def cancel(rev,t):return dict(op='cancel',expected_revision=rev,ticket=t)
def raw(events):return json.dumps(dict(events=events),separators=(',',':')).encode()
def run(data):return subprocess.run([str(B),'simulate-source-selection-stdin'],input=data,capture_output=True,timeout=10)
a=spec(1);b=spec(2,'camera');changed=spec(1,'monitor')
events=[refresh(0,a,b),propose(1,1),confirm(1,1,True),propose(1,2),confirm(1,1,True),confirm(1,2,False),propose(1,2),cancel(1,3),propose(1,2),refresh(0,b),refresh(1,a,b),confirm(1,4,True),refresh(2,changed,b),propose(3,1),confirm(3,5,False),propose(3,2),confirm(3,6,True),dict(op='revoke')]
wanted=['applied','proposed','selected','proposed','stale','denied','proposed','cancelled','proposed','stale','applied','stale','applied','proposed','denied','proposed','selected','revoked']
r=run(raw(events));assert r.returncode==0,r.stderr;d=json.loads(r.stdout);gate('18 exact reversible outcomes',[x['code'] for x in d['outcomes']]==wanted and d['outcomes'][2]['source_id']==1 and d['outcomes'][16]['source_id']==2);gate('final selected revoked no effects',d['selected'] is None and d['pending'] is None and d['revision']==3 and not d['external_effects'] and d['simulation'])
# Confirmed window remains selected when a new camera is denied. Changed same
# opaque identity from Window→Monitor is not silently selected.
r=run(raw(events[:6]));v=json.loads(r.stdout);gate('denied camera keeps previous window',r.returncode==0 and v['selected']==1 and v['pending'] is None)
r=run(raw(events[:13]));v=json.loads(r.stdout);gate('same opaque id changed kind invalidates old selection',r.returncode==0 and v['selected'] is None and v['pending'] is None)
for data in [raw([dict(op='launch_capture')]),raw([dict(propose(1,1),hwnd=123)]),raw([dict(confirm(1,1,True),path='not permitted')]),raw([refresh(0,dict(a,width=2**32))]),raw([refresh(0,a)]).replace(b'"source_id":1',b'"source_id":1,"source_id":2'),raw([refresh(0,a)]).ljust(16385,b' '),b'\xff',raw([])]:
 r=run(data);gate('invalid/capability field refused',r.returncode!=0 and not r.stdout)
print(json.dumps({'passed':len(checks),'events_compared':len(events),'checks':checks,'scope':'native pure source selection event replay, no actual capture, device selection prompt or external effect'}))
