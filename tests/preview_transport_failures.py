#!/usr/bin/env python3
"""Linux-only controlled subprocess failure tests; no real capture or other processes."""
import json,os,pathlib,queue,re,subprocess,sys,tempfile,threading,time,http.client
from urllib.parse import urlsplit
assert os.name=='posix','This fixture uses local executable scripts; Windows native path has separate acceptance.'
R=pathlib.Path(__file__).resolve().parents[1]; HOST=pathlib.Path(os.environ.get('CUEFRAME_BIN', R/'target/release/cueframe')).resolve()
project={'schema_version':1,'scenes':[1,2],'sources':[dict(id=10,source_kind='display',gain_centidb=0,muted=False),dict(id=11,source_kind='camera',gain_centidb=0,muted=False),dict(id=12,source_kind='image',gain_centidb=0,muted=False)],'layers':[],'preview':1}
raw=json.dumps(project).encode();checks=[]
fixtures={'nonreader':'import time;time.sleep(60)','early_exit':'raise SystemExit(2)','empty_output':'import sys;sys.stdin.buffer.read()','oversize_output':'import sys;sys.stdin.buffer.read();sys.stdout.write("1"*196609)','bad_json':'import sys;sys.stdin.buffer.read();print("not JSON")'}
with tempfile.TemporaryDirectory(prefix='cueframe-transport-') as d:
 for name,body in fixtures.items():
  fixture=pathlib.Path(d)/name; fixture.write_text('#!'+sys.executable+'\n'+body+'\n');fixture.chmod(0o700)
  p=subprocess.Popen([str(HOST),'blood-preview',str(fixture),'--headless'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
  try:
   q=queue.Queue(1);threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=20).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1' and re.fullmatch(r'/[0-9a-f]{40}/',u.path)
   c=http.client.HTTPConnection(u.hostname,u.port,timeout=9);start=time.perf_counter();c.request('POST',u.path+'render',raw,{'Content-Type':'application/json','Origin':'http://'+u.netloc,'X-Cueframe':'1'});r=c.getresponse();response=json.loads(r.read());elapsed=(time.perf_counter()-start)*1000;c.close();assert r.status==400 and 'error' in response
   if name=='nonreader':assert 'timed out' in response['error'] and 4500<elapsed<8000,(response,elapsed)
   else:assert elapsed<5000,(name,response,elapsed)
   checks.append({'case':name,'elapsed_ms':elapsed,'response':response['error']})
  finally:
   if p.poll() is None:p.terminate()
   try:p.wait(timeout=10)
   except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
print(json.dumps({'passed':len(checks),'checks':checks,'scope':'controlled local test children; no external processes or services'}))
