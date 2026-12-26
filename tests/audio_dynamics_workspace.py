#!/usr/bin/env python3
"""Actual native gate/compressor UI measured receipt and independent PCM exactness."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from audio_dynamics_native import Oracle,cfg
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);H=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');p=subprocess.Popen([str(H),'blood-preview',str(B),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1'
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000});errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url);expect(page.locator('#status')).to_have_text(re.compile('Scene 1.*Blood'))
  def pixels(id):return bytes(page.locator('#'+id).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
  old=pixels('frame');page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));page.locator('#viewAudio').click();gate('actual dynamics available only in Audio view',page.locator('#dynMeasure').is_visible());samples=[]
  for f in range(512):
   peak=300 if f<64 else 24000 if f<192 else 6000 if f<256 else 250;sign=1 if f//8%2==0 else -1;samples.extend([peak*sign,-(peak//2)*sign])
  def measure():
   with page.expect_response(lambda r:r.url==url+'dynamics',timeout=10000) as response:page.locator('#dynMeasure').click()
   v=response.value.json();expect(page.locator('#dynStatus')).to_have_text(re.compile('512 frames · input'));return v
  a=measure();gate('actual complete native DSP response matches independent oracle',a==Oracle(cfg()).run(samples));gate('actual measured gate closes quiet frames and compressor reduces peaks',a['closed_frames']>0 and a['min_compressor_q15']<32768 and a['peak_out']<a['peak_in']);gate('waveform actually drawn from returned pixels',page.locator('#dynChart').evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,512,120).data).some(x=>x!==0)"));page.screenshot(path=D/'audio-dynamics-desktop.png',full_page=True)
  page.locator('#dynGate').uncheck();page.locator('#dynCompress').uncheck();expect(page.locator('#dynStatus')).to_have_text('Controls changed · measure the generated signal');gate('new control settings invalidate previous measurement',not page.locator('#dynChart').evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,512,120).data).some(x=>x!==0)"));b=measure();gate('actual bypass bit-exact',b==Oracle(cfg(False,False)).run(samples) and b['samples']==samples);page.locator('#dynCompress').check();page.locator('#dynRatio').select_option('2048');c=measure();expected=cfg(False,True);expected['ratio_q8']=2048;gate('typed ratio changes actual measured native PCM and matches oracle',c==Oracle(expected).run(samples) and c['samples']!=samples)
  headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'};body=json.dumps({'config':expected,'samples':samples});dup=body.replace('"ratio_q8": 2048','"ratio_q8": 2048, "ratio_q8": 1024');r=page.request.post(url+'dynamics',data=dup,headers=headers);gate('raw duplicate settings refused',r.status==400);r=page.request.post(url+'dynamics',data=body,headers={'Content-Type':'application/json','X-Cueframe':'1','Origin':'http://invalid.local'});gate('local host origin guard',r.status==404);gate('offline audio measurement never changes native Preview or Program',pixels('frame')==old and pixels('program')==old);page.set_viewport_size({'width':390,'height':844});gate('mobile no overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=D/'audio-dynamics-mobile.png',full_page=True);gate('own loopback only and no script errors',not errors and all(r.startswith(url) for r in requests));br.close()
 (D/'audio-dynamics-workspace.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'actual_default':{k:v for k,v in a.items() if k!='samples'},'scope':'actual native generated PCM gate/compressor waveform, no device audio/playback/live'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
