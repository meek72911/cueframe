#!/usr/bin/env python3
"""Fresh actual local host reopens exact exported collections; no prior Program."""
import hashlib,json,os,pathlib,queue,subprocess,sys,threading
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
from urllib.error import HTTPError
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();H=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');p=subprocess.Popen([str(H),'blood-preview',str(B),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 def req(route,body=None,extra=None):
  request=Request(url+route,data=body,headers={**headers,**(extra or {})},method='POST' if body is not None else 'GET')
  try:
   with urlopen(request,timeout=15) as r:return r.status,r.read()
  except HTTPError as e:return e.code,e.read()
 payload=(D/'named-collections.json').read_bytes();saved=json.loads(payload);proof=json.loads((D/'collection-browser.json').read_bytes());status,raw=req('collections');gate('fresh process starts revision zero and empty list',status==200 and json.loads(raw)['revision']==0 and not json.loads(raw)['capsule']['entries'])
 gate('fresh process has no Program',(req('program-hd/1')[0]==404))
 status,raw=req('collections-commit',payload,{'X-Cueframe-Collection-Revision':'0'});gate('fresh actual native full-member admission of exported file',status==200 and json.loads(raw)['revision']==1 and json.loads(raw)['capsule']==saved)
 expected=[proof['first_program_sha256'],proof['second_program_sha256'],proof['second_program_sha256'],proof['media_preview_sha256']]
 for entry,h in zip(saved['entries'],expected):
  status,member=req('collection-entry/1/'+str(entry['id']));gate('fresh exact stored raw '+entry['name'],status==200 and member==entry['workspace_raw'].encode());status,pixels=req('render-hd',member);gate('fresh actual native high frame '+entry['name'],status==200 and len(pixels)==921618 and sha(pixels[18:])==h)
 gate('all explicit Preview renders never created Program',req('program-hd/1')[0]==404)
 member=saved['entries'][3]['workspace_raw'].encode();status,r=req('take',member);gate('only explicit fresh Take creates Program1',status==200 and json.loads(r)['studio_program_generation']==1);status,r=req('program-hd/1');gate('fresh native Program media exact after explicit Take',status==200 and sha(r[18:])==expected[3])
 out={'passed':len(checks),'checks':checks,'bundle_sha256':sha(payload),'scope':'actual fresh private host, exact exported raw collection reopens, no previous Program or actual capture'}
 print(json.dumps(out,indent=2))
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
