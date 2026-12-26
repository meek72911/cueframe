#!/usr/bin/env python3
"""Actual native EQ controls, measured clipping, independent PCM and no Program mutation."""
import json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from audio_eq_native import Oracle,config
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);H=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');p=subprocess.Popen([str(H),'blood-preview',str(B),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1'
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000});errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url);expect(page.locator('#status')).to_have_text(re.compile('Scene 1.*Blood'))
  def pix(id):return bytes(page.locator('#'+id).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
  old=pix('frame');page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));gate('EQ not exposed in Studio default',not page.locator('#eqMeasure').is_visible());page.locator('#viewAudio').click();gate('actual EQ controls accessible in Audio',page.locator('#eqMeasure').is_visible());samples=[]
  for f in range(512):
   lo=(1 if f//64%2==0 else -1)*10000;mid=(1 if f//8%2==0 else -1)*7000;hi=(1 if f%2==0 else -1)*4000;samples.extend([lo+mid+hi,lo-mid-hi])
  def measure():
   with page.expect_response(lambda r:r.url==url+'eq',timeout=10000) as out:page.locator('#eqMeasure').click()
   data=out.value.json();expect(page.locator('#eqStatus')).to_have_text(re.compile('512 frames · input'));return data
  flat=measure();gate('actual flat EQ exact unity and independent PCM',flat==Oracle(config()).run(samples) and flat['samples']==samples and flat['clipped_samples']==0)
  page.locator('#eqBass').fill('150');page.locator('#eqMid').fill('50');expect(page.locator('#eqStatus')).to_have_text('Controls changed · measure generated EQ');gate('edited EQ clears stale measurement graph',not page.locator('#eqChart').evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,512,120).data).some(x=>x!==0)"));changed=measure();gate('measured EQ actual independent PCM and differs from unity',changed==Oracle(config(49152,16384,32768)).run(samples) and changed['samples']!=samples);gate('actual input/output waveform rendered',page.locator('#eqChart').evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,512,120).data).some(x=>x!==0)"));page.get_by_label('Native three band equalizer diagnostic').screenshot(path=D/'native-eq-panel.png');page.screenshot(path=D/'native-eq-desktop.png',full_page=True)
  for k in ['Bass','Mid','Treble']:page.locator('#eq'+k).fill('200')
  boosted=measure();gate('actual doubled-band clips counted exactly',boosted==Oracle(config(65536,65536,65536)).run(samples) and boosted['clipped_samples']>0 and boosted['samples']==[max(-32768,min(32767,x*2)) for x in samples]);page.locator('#eqFlat').click();again=measure();gate('Flat reset restores exact PCM baseline',again==flat)
  headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'};body=json.dumps({'config':config(),'samples':samples});dup=body.replace('"bass_q15": 32768','"bass_q15": 32768, "bass_q15": 65536');gate('raw duplicate native EQ refusal',page.request.post(url+'eq',data=dup,headers=headers).status==400);gate('origin guard explicit local',page.request.post(url+'eq',data=body,headers={**headers,'Origin':'http://invalid.local'}).status==404);gate('actual offline EQ never changes native visual preview or Program',pix('frame')==old and pix('program')==old)
  page.set_viewport_size({'width':390,'height':844});gate('mobile no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.get_by_label('Native three band equalizer diagnostic').screenshot(path=D/'native-eq-mobile-panel.png');gate('own loopback only, no script errors',not errors and all(x.startswith(url) for x in requests));br.close()
 (D/'audio-eq-workspace.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'boost_clipped_samples':boosted['clipped_samples'],'actual_changed':{k:v for k,v in changed.items() if k!='samples'},'scope':'actual native three-band complementary EQ and actual generated PCM waveform; no playback, device or live'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
