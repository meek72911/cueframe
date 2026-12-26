#!/usr/bin/env python3
"""Future explicit disposable Windows CI owned-WGC fixture acceptance only.
Never run on a user's ordinary desktop. No arbitrary window/source or raw pixels.
"""
import json,os,pathlib,subprocess,sys
if not (sys.platform=='win32' and os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('CUEFRAME_OWNED_WGC_TEST')=='1'):
 raise SystemExit('Explicit disposable Windows fixture guard required')
fixture=pathlib.Path(os.environ['CUEFRAME_WGC_FIXTURE_BIN']).resolve();core=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();assert fixture.is_file() and core.is_file()
r=subprocess.run([str(fixture),'--owned-fixture'],capture_output=True,timeout=25);assert len(r.stdout)<32768
receipt=json.loads(r.stdout);assert r.returncode==0 and receipt.get('ok') is True,(receipt.get('reason','unknown'),r.returncode)
assert set(receipt)=={'ok','scope','source_owned','width','height','device_route','source_closed','ignored','frames'} and receipt['scope']=='owned_synthetic_wgc_only' and receipt['source_owned'] and receipt['source_closed'];assert receipt['device_route'] in ('warp','hardware_device_requested')
w,h=receipt['width'],receipt['height'];assert 320<=w<=1920 and 240<=h<=1080;frames=receipt['frames'];assert len(frames)==12 and all(set(f)=={'pts_ns','colors'} for f in frames);pts=[f['pts_ns'] for f in frames];assert all(isinstance(p,int) and p>=0 for p in pts) and all(a<b for a,b in zip(pts,pts[1:]));pixel_count=w*h
assert all(len(f['colors'])==6 and all(isinstance(n,int)and 0<=n<=pixel_count for n in f['colors']) and sum(f['colors'])<=pixel_count and sum(f['colors'][:4])>=pixel_count//2 and min(f['colors'][:4])>=pixel_count//20 for f in frames);assert max(f['colors'][4] for f in frames)>100 and max(f['colors'][5] for f in frames)>100
# Actual capture metadata feeds a separate offline native Blood replay; this
# is not live frame-lease authority and does not expose WGC device controls.
events=[dict(op='open',source_id=1,kind='window',width=w,height=h,format='bgra8',storage='gpu',consented=True)]
for i,f in enumerate(frames,1):
 events += [dict(op='submit',epoch=1,source_id=1,lease=i,pts_ns=f['pts_ns'],width=w,height=h,stride=0,byte_len=0,format='bgra8',storage='gpu'),dict(op='claim'),dict(op='complete',epoch=1,lease=i)]
events += [dict(op='stop')];p=subprocess.run([str(core),'simulate-capture-leases-stdin'],input=json.dumps(dict(events=events),separators=(',',':')).encode(),capture_output=True,timeout=10);assert p.returncode==0;replay=json.loads(p.stdout);assert replay['simulation'] and not replay['external_effects'] and replay['accepted']==12 and replay['completed']==12 and replay['dropped_pending']==0 and replay['phase']=='idle'
print(json.dumps({'scope':'actual owned synthetic Windows WGC capture and separate offline Blood metadata replay','capture':receipt,'replay':replay,'raw_pixels_exported':False,'not_verified':'live queue integration, arbitrary user sources, GPU throughput, true streaming'}))
