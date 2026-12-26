#!/usr/bin/env python3
"""Native persistent Program frame stream exact parity and bounded recovery."""
import hashlib,json,os,pathlib,statistics,subprocess,time
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();rect=dict(x=0,y=0,width=2,height=2,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=1000)
p={'schema_version':1,'scenes':[1],'sources':[dict(id=10,source_kind='image',gain_centidb=0,muted=False)],'layers':[dict(id=20,scene=1,source=10,order=0,rect=rect,visible=True)],'preview':1}
def frame(i):return {'canvas':{'width':2,'height':2},'bindings':[{'id':10,'size':{'width':1,'height':1},'rgba':[i%256,26,45,255]}],'import':{'expected_revision':0,'project':p}}
def data(i):return json.dumps(frame(i),separators=(',',':')).encode()
def oracle(i):return bytes([i%256,26,45,255]*4)
def response(buf,i):
 v=json.loads(buf);assert v['scope']=='cpu_program_reference_only' and bytes(v['rgba'])==oracle(i);return buf
# Interleaved paired one-request process and persistent frame roundtrip timings.
child=subprocess.Popen([str(B),'compose-program-stream'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
a=[];b=[];allbytes=bytearray()
try:
 def request(raw):child.stdin.write(raw+b'\n');child.stdin.flush();return child.stdout.readline(196609)
 for i in range(62):
  raw=data(i);sam=[]
  for label in ([0,1] if i%2==0 else [1,0]):
   t=time.perf_counter()
   if label==0:
    r=subprocess.run([str(B),'compose-program-reference-stdin'],input=raw,capture_output=True,timeout=10);assert r.returncode==0;one=response(r.stdout,i)
   else:stream=response(request(raw),i)
   elapsed=(time.perf_counter()-t)*1000
   if i>=2:(a if label==0 else b).append(elapsed)
  assert one==stream;allbytes.extend(oracle(i))
 for bad in [b'',b'\xff',data(0).ljust(65537,b' '),data(0).replace(b'"schema_version":1',b'"schema_version":1,"schema_version":1'),data(0)+b'{}']:
  assert json.loads(request(bad))=={'ok':False};assert response(request(data(2)),2)
 assert response(request(data(3).ljust(65536,b' ')),3)
 child.stdin.write(data(3));child.stdin.close();assert json.loads(child.stdout.readline(196609))=={'ok':False};assert child.wait(timeout=10)==0
finally:
 if child.poll() is None:child.kill();child.wait()
def stat(s):return dict(n=len(s),p50_ms=statistics.median(s),p95_ms=sorted(s)[int(len(s)*.95)-1])
# Actual recorder-shaped 128x72 fixture and full response, same input each pair.
W,H=128,72
child=subprocess.Popen([str(B),'compose-program-stream'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
full_a=[];full_b=[];dig=hashlib.sha256()
try:
 for i in range(62):
  project=frame(i);project['canvas']=dict(width=W,height=H);project['import']['project']['layers'][0]['rect']=dict(rect,width=W,height=H)
  raw=json.dumps(project,separators=(',',':')).encode();expected=bytes([i%256,26,45,255])*(W*H)
  for label in ([0,1] if i%2==0 else [1,0]):
   t=time.perf_counter()
   if label==0:
    r=subprocess.run([str(B),'compose-program-reference-stdin'],input=raw,capture_output=True,timeout=10);assert r.returncode==0;one=r.stdout;buf=one
   else:
    child.stdin.write(raw+b'\n');child.stdin.flush();stream=child.stdout.readline(196609);buf=stream
   dt=(time.perf_counter()-t)*1000
   assert bytes(json.loads(buf)['rgba'])==expected
   if i>=2:(full_a if label==0 else full_b).append(dt)
  assert one==stream;dig.update(expected)
 child.stdin.close();assert child.wait(timeout=10)==0
finally:
 if child.poll() is None:child.kill();child.wait()
print(json.dumps({'valid_pairs':62,'recovered_invalid_requests':5,'exact_limit_bytes':65536,'unterminated_refused':True,'one_shot':stat(a),'persistent':stat(b),'rgba_sha256':hashlib.sha256(allbytes).hexdigest(),'full_128x72':{'valid_pairs':62,'one_shot':stat(full_a),'persistent':stat(full_b),'rgba_sha256':dig.hexdigest()},'scope':'native synthetic 2x2 and 128x72 fixture process roundtrip only, not stream FPS'}))
