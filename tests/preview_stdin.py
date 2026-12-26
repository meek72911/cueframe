#!/usr/bin/env python3
"""Exact native reference output parity plus EOF/UTF-8/size guards."""
import json, os, subprocess, pathlib, hashlib, statistics, time
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve()
rect=dict(x=0,y=0,width=2,height=2,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=1000)
source=dict(id=10,source_kind='image',gain_centidb=0,muted=False)
project=dict(schema_version=1,scenes=[1],sources=[source],layers=[dict(id=20,scene=1,source=10,order=0,rect=rect,visible=True)],preview=1)
request={'canvas':{'width':2,'height':2},'bindings':[{'id':10,'size':{'width':1,'height':1},'rgba':[17,26,45,255]}],'import':{'expected_revision':0,'project':project}}
raw=json.dumps(request,separators=(',',':')).encode()
def stdin(buf):return subprocess.run([str(B),'compose-project-reference-stdin'],input=buf,capture_output=True,timeout=10)
def argv(buf):return subprocess.run([str(B),'compose-project-reference',buf.decode()],capture_output=True,timeout=10)
baseline=argv(raw);assert baseline.returncode==0
assert json.loads(baseline.stdout)['rgba']==[17,26,45,255]*4
for value in [raw,raw+b'\n',json.dumps(request,indent=2).encode(),raw.ljust(40000,b' '),raw.ljust(65536,b' ')]:
 r=stdin(value); assert r.returncode==0 and r.stdout==baseline.stdout,(len(value),r.returncode,r.stderr)
for bad in [b'',b'\xff',raw+b'{}',raw[:-1],raw.ljust(65537,b' '),raw.replace(b'"schema_version":1',b'"schema_version":1,"schema_version":1'),raw.replace(b'"source":10',b'"source":99')]:
 r=stdin(bad);assert r.returncode!=0 and not r.stdout,(len(bad),r.returncode)
t={}
for label,fn in [('argv',argv),('stdin',stdin)]:
 timings=[]
 for _ in range(20):
  start=time.perf_counter();r=fn(raw);timings.append((time.perf_counter()-start)*1000);assert r.stdout==baseline.stdout and r.returncode==0
 t[label]={'n':len(timings),'median_ms':statistics.median(timings),'p95_ms':sorted(timings)[18]}
print(json.dumps({'valid_parity':5,'invalid_refused':7,'largest_accepted_bytes':65536,'output_sha256':hashlib.sha256(baseline.stdout).hexdigest(),'timings':t,'scope':'native synthetic local process roundtrip, not streaming latency'}))
