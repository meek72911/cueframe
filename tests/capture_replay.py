#!/usr/bin/env python3
"""Actual pure Blood replay of synthetic source, epoch, frame leases and invalid events."""
import json,os,pathlib,subprocess
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();checks=[]
def gate(k,v):assert v,k;checks.append(k)
def op_open(consent=True,source=42,kind='window'):return dict(op='open',source_id=source,kind=kind,width=1280,height=720,format='bgra8',storage='gpu',consented=consent)
def submit(i,epoch=1,source=42,pts=None):return dict(op='submit',epoch=epoch,source_id=source,lease=i,pts_ns=i*100000 if pts is None else pts,width=1280,height=720,stride=0,byte_len=0,format='bgra8',storage='gpu')
def claim():return dict(op='claim')
def complete(i,e=1):return dict(op='complete',epoch=e,lease=i)
def stop():return dict(op='stop')
def raw(events):return json.dumps(dict(events=events),separators=(',',':')).encode()
def call(data):return subprocess.run([str(B),'simulate-capture-leases-stdin'],input=data,capture_output=True,timeout=10)
events=[op_open(False),op_open(),op_open(True,99,'monitor'),submit(1),submit(2),claim(),submit(2),submit(3),submit(4),complete(2,9),complete(2),claim(),stop(),op_open(),submit(5),complete(4),complete(4),op_open(),submit(4,2),submit(5,1),submit(5,2,pts=0),claim(),complete(5,2),stop()]
expected=[dict(code='consent_required'),dict(code='opened',epoch=1),dict(code='busy'),dict(code='queued'),dict(code='replaced',retired=1),dict(code='frame',lease=2,epoch=1,pts_ns=200000),dict(code='duplicate_owned'),dict(code='queued'),dict(code='replaced',retired=3),dict(code='not_owned'),dict(code='released',lease=2,may_publish=True),dict(code='frame',lease=4,epoch=1,pts_ns=400000),dict(code='stopped',retired=None,draining=True),dict(code='busy'),dict(code='refused_caller_owned'),dict(code='released',lease=4,may_publish=False),dict(code='not_owned'),dict(code='opened',epoch=2),dict(code='refused_caller_owned'),dict(code='refused_caller_owned'),dict(code='queued'),dict(code='frame',lease=5,epoch=2,pts_ns=0),dict(code='released',lease=5,may_publish=True),dict(code='stopped',retired=None,draining=False)]
r=call(raw(events));assert r.returncode==0,r.stderr;v=json.loads(r.stdout);gate('every exact event outcome',v['outcomes']==expected);gate('explicit offline simulation',v['simulation'] and not v['external_effects']);gate('terminal epoch2 counters exact',v['epoch']==2 and v['phase']=='idle' and (v['accepted'],v['dropped_pending'],v['refused'],v['completed'])==(1,0,2,1))
for data in [raw([dict(op='open',source_id=1,path='forbidden')]),raw([dict(op='capture_desktop')]),raw([]),raw([claim()]*129),raw([op_open()]).replace(b'"source_id":42',b'"source_id":42,"source_id":99'),raw([op_open()]).ljust(16385,b' '),b'\xff',raw([dict(submit(1),width=2**32)])]:
 q=call(data);gate('malformed/unknown/magnitude guard',q.returncode!=0 and not q.stdout)
# A full 12-frame synthetic future WGC-style event trace with exact PTS.
e=[op_open()];
for i in range(1,13):e += [submit(i,pts=(i-1)*33333300),claim(),complete(i)]
e += [stop()];q=call(raw(e));assert q.returncode==0;v=json.loads(q.stdout);gate('12 opaque frames queued/claimed/released',v['accepted']==12 and v['completed']==12 and v['dropped_pending']==0 and v['phase']=='idle');gate('capture replay does not expose real device fields',all('window' not in json.dumps(x).lower() for x in v['outcomes']))
print(json.dumps({'passed':len(checks),'checks':checks,'typed_events_compared':len(events),'synthetic_frame_events':len(e),'scope':'actual Blood offline lease replay, synthetic metadata only, no file/device/capture/live capability'}))
