#!/usr/bin/env python3
"""Read-only exact native fixed motion plan, no encoder/capture/permission."""
import json,pathlib,subprocess,sys
B=pathlib.Path(sys.argv[1]).resolve();checks=[];base={'expected_job':0,'expected_program':2,'steps':15,'confirm_local':True}
def call(d):
 r=subprocess.run([B,'validate-transition-clip-stdin'],input=(json.dumps(d) if isinstance(d,dict) else d).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5);return r.returncode,json.loads(r.stdout) if r.stdout else None
for steps in (1,6,15,30):
 for confirm in (False,True):
  obj={**base,'steps':steps,'confirm_local':confirm};code,r=call(obj);assert code==0 and r==dict(ok=True,scope='frozen_native_transition_plan_only',expected_job=0,expected_program=2,steps=steps,frames=steps+1,width=640,height=360,fps=30,audio=False,explicit_local_confirmation=confirm,external_effects=False,max_output_bytes=33554432);checks.append(f'fixed plan {steps}/{confirm}')
for bad in [{**base,'steps':0},{**base,'steps':31},{**base,'expected_job':5},{**base,'expected_program':0},{**base,'confirm_local':1},{**base,'steps':1.5},{**base,'path':'x'},{**base,'device':'x'},json.dumps(base).replace('"steps": 15','"steps": 15, "steps": 6'),'x'*513]:assert call(bad)[0]!=0;checks.append('invalid input refused')
for mode in ('mcp','mcp-draft','mcp-local-studio'):
 p=subprocess.Popen([B,mode],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True);i=0
 def rpc(method,params=None):
  global i
  i+=1;msg={'jsonrpc':'2.0','id':i,'method':method};msg.update({'params':params} if params is not None else {});p.stdin.write(json.dumps(msg)+'\n');p.stdin.flush();return json.loads(p.stdout.readline())
 try:
  rpc('initialize',{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'test','version':'1'}});tools={t['name']:t for t in rpc('tools/list')['result']['tools']};r=rpc('tools/call',{'name':'local_transition_clip_plan','arguments':base})['result']
  if mode=='mcp-local-studio':assert not r['isError'] and tools['local_transition_clip_plan']['annotations']['readOnlyHint'] and json.loads(r['content'][0]['text'])['frames']==16;assert rpc('tools/call',{'name':'local_transition_clip_plan','arguments':{**base,'path':'bad'}})['result']['isError']
  else:assert 'local_transition_clip_plan' not in tools and r['isError']
  checks.append(mode+' scoped')
 finally:p.stdin.close();assert p.wait(timeout=5)==0
print(json.dumps({'passed':len(checks),'checks':checks,'scope':'actual read-only native typed local motion plan, no encode or external effects'},indent=2))
