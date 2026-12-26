#!/usr/bin/env python3
"""Real Blood local immutable Program renderer parity, strict guard/refusal only."""
import json,os,pathlib,subprocess,hashlib
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();r=dict(x=0,y=0,width=2,height=2,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=1000)
project=dict(schema_version=1,scenes=[1,2],sources=[dict(id=10,source_kind='image',gain_centidb=0,muted=False),dict(id=11,source_kind='image',gain_centidb=0,muted=False)],layers=[dict(id=20,scene=1,source=10,order=0,rect=r,visible=True),dict(id=21,scene=1,source=11,order=1,rect=dict(r,opacity_permille=500),visible=True),dict(id=22,scene=2,source=11,order=0,rect=r,visible=True)],preview=1)
red=[255,0,0,255];blue=[0,0,255,255]; req={'canvas':dict(width=2,height=2),'bindings':[dict(id=10,size=dict(width=1,height=1),rgba=blue),dict(id=11,size=dict(width=1,height=1),rgba=red)],'import':dict(expected_revision=0,project=project)}
def run(cmd,buf):return subprocess.run([str(B),cmd],input=buf,capture_output=True,timeout=10)
def raw():return json.dumps(req,separators=(',',':')).encode()
shas=[]
for scene,pixel in [(1,[128,0,127,255]),(2,red)]:
 project['preview']=scene;buf=raw();p=run('compose-project-reference-stdin',buf);q=run('compose-program-reference-stdin',buf);assert p.returncode==q.returncode==0; x=json.loads(p.stdout);y=json.loads(q.stdout);assert x['scope']=='cpu_reference_only' and y.pop('scope')=='cpu_program_reference_only';x.pop('scope');assert x==y and x['rgba']==pixel*4;shas.append(hashlib.sha256(bytes(x['rgba'])).hexdigest())
for bad in [raw().replace(b'"schema_version":1',b'"schema_version":1,"schema_version":1'),raw().ljust(65537,b' '),b'\xff',raw().replace(b'"preview":2',b'"preview":0')]:
 p=run('compose-program-reference-stdin',bad); assert p.returncode!=0 and not p.stdout
print(json.dumps({'exact_program_preview_pairs':2,'invalid_refused':4,'rgba_sha256':shas,'scope':'actual immutable native Blood program fixture render, no encoder/output'}))
