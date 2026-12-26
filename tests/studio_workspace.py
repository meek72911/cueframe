#!/usr/bin/env python3
"""Actual Linux/Windows native preview server + genuine Blood pixels. No live/capture."""
import hashlib,http.client,json,os,pathlib,queue,re,subprocess,sys,threading,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1]; CORE=pathlib.Path(sys.argv[1]).resolve(); OUT=pathlib.Path(sys.argv[2]).resolve()
BROWSER=os.environ['CHROMIUM_EXECUTABLE']; HOST=pathlib.Path(os.environ.get('CUEFRAME_BIN',R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe'))).resolve()
p=subprocess.Popen([str(HOST),'blood-preview',str(CORE),'--headless'],stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True)
checks=[]
def gate(label,condition):assert condition,label;checks.append(label)
try:
 q=queue.Queue(1);threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=20).strip();u=urlsplit(url);gate('loopback endpoint',u.hostname=='127.0.0.1' and re.fullmatch(r'/[0-9a-f]{40}/',u.path))
 for hdr in ({},{'Origin':'http://invalid.local','X-Cueframe':'1','Content-Type':'application/json'}):
  connection=http.client.HTTPConnection('127.0.0.1',u.port,timeout=2);connection.request('POST',u.path+'take','{}',hdr);gate('local take origin guard',connection.getresponse().status==404);connection.close()
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=BROWSER,headless=True,args=[] if os.name=='nt' else ['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1440,'height':960},device_scale_factor=1)
  errors=[];requests=[];taken_responses=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.on('response',lambda r:taken_responses.append(r) if r.url==url+'take' else None)
  page.goto(url);page.locator("#viewAll").click();status=page.locator('#status');expect(status).to_have_text(re.compile('Scene 1.*Blood'),timeout=15000)
  def image(id):return page.evaluate('(id)=>Array.from(document.getElementById(id).getContext("2d").getImageData(0,0,128,72).data)',id)
  def digest(id):return hashlib.sha256(bytes(image(id))).hexdigest()
  def project():return json.loads(page.locator('#project').input_value())
  def layer():return next(x for x in project()['layers'] if x['id']==21)
  row=page.get_by_role('button',name='Camera pattern layer 21 visible');row.focus();page.keyboard.press('Enter');gate('layer keyboard focus retained',row.evaluate('(el)=>el===document.activeElement'))
  def take():
   before=page.locator('#programStatus').inner_text(); page.locator('#take').click(); expect(page.locator('#programStatus')).not_to_have_text(before); expect(page.locator('#programStatus')).to_have_text(re.compile('Take [0-9]+.*Blood local still'),timeout=15000)
  first=digest('frame');gate('program empty initially',page.locator('#emptyProgram').is_visible());take();gate('program copied exact pixels',digest('program')==first)
  page.locator('#x').fill('10');page.locator('#y').fill('10');gate('dirty draft cannot take',page.locator('#take').is_disabled());gate('program stable before render',digest('program')==first)
  page.locator('#render').click();expect(status).to_have_text(re.compile('Scene 1.*Blood'));gate('preview actually changed',digest('frame')!=first);gate('program stable after render',digest('program')==first)
  take();second=digest('frame');gate('explicit take updates program',digest('program')==second)
  box=page.locator('#viewport').bounding_box();x=box['x']+(layer()['rect']['x']+8)/128*box['width'];y=box['y']+(layer()['rect']['y']+7)/72*box['height']
  page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+box['width']*8/128,y+box['height']*5/72,steps=4);page.mouse.up();expect(status).to_have_text(re.compile('Scene 1.*Blood'));gate('pointer drag typed coordinates',layer()['rect']['x']==18 and layer()['rect']['y']==15);gate('drag native render changed',digest('frame')!=second and digest('program')==second)
  draghash=digest('frame');h=page.locator('#resizeHandle').bounding_box();hx=h['x']+h['width']/2;hy=h['y']+h['height']/2;page.mouse.move(hx,hy);page.mouse.down();page.mouse.move(hx+box['width']*8/128,hy+box['height']*4/72,steps=4);page.mouse.up();expect(status).to_have_text(re.compile('Scene 1.*Blood'));gate('resize typed geometry',layer()['rect']['width']==34 and layer()['rect']['height']==24);gate('resize actual native pixels',digest('frame')!=draghash and digest('program')==second)
  page.locator('#gain10').fill('-1500');page.locator('#mute11').check();p10=next(s for s in project()['sources'] if s['id']==10);p11=next(s for s in project()['sources'] if s['id']==11);gate('mixer edits typed metadata',p10['gain_centidb']==-1500 and p11['muted']);page.locator('#render').click();expect(status).to_have_text(re.compile('Scene 1.*Blood'));gate('gain metadata accepted',page.locator('#take').is_enabled());p1=digest('frame');take();gate('take same pixels while metadata edit',digest('program')==p1)
  page.locator('#scene2').click();expect(status).to_have_text(re.compile('Scene 2.*Blood'));gate('alternate preview differs and program stable',digest('frame')!=p1 and digest('program')==p1)
  take();alt=digest('frame');gate('alternate locally taken',digest('program')==alt)
  q=project();q['preview']=1;q['layers'][1]['rect']['x']=40;page.locator('#project').fill(json.dumps(q));gate('dirty JSON cannot take',page.locator('#take').is_disabled());page.locator('#renderProject').click();expect(status).to_have_text(re.compile('Scene 1.*Blood'));gate('import updates typed layer state',layer()['rect']['x']==40);gate('program stable after import',digest('program')==alt)
  good=digest('frame');duplicate=json.dumps(q).replace('\"schema_version\": 1','\"schema_version\": 1, \"schema_version\": 1',1);page.locator('#project').fill(duplicate);page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('pasted duplicate fields refused retaining preview and program',digest('frame')==good and digest('program')==alt and page.locator('#take').is_disabled());q['layers'][1]['source']=999;page.locator('#project').fill(json.dumps(q));page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('invalid import retains accepted pixels',digest('frame')==good and digest('program')==alt and page.locator('#take').is_disabled())
  page.locator('#reset').click();expect(status).to_have_text(re.compile('Scene 1.*Blood'));gate('reset exact original preview without changing program',digest('frame')==first and digest('program')==alt)
  take();page.locator('#scene2').click();expect(status).to_have_text(re.compile('Scene 2.*Blood'));gate('desktop no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
  saved_program=digest('program')
  page.locator('#addScene').click();expect(status).to_have_text(re.compile('Scene 3.*Blood'));gate('new empty scene native pixels transparent',project()['preview']==3 and image('frame')==[0]*(128*72*4));gate('program retained during new scene',digest('program')==saved_program)
  page.locator('#sourceChoice').select_option('10');page.locator('#addLayer').click();expect(status).to_have_text(re.compile('Scene 3.*Blood'));first_added=digest('frame');gate('new fixture layer rendered',first_added!=hashlib.sha256(bytes(128*72*4)).hexdigest());gate('occupied scene cannot be removed',page.locator('#removeScene').is_disabled())
  page.locator('#sourceChoice').select_option('11');page.locator('#addLayer').click();expect(status).to_have_text(re.compile('Scene 3.*Blood'));top=digest('frame');gate('second layer changes actual pixels',top!=first_added)
  page.locator('#downLayer').click();expect(status).to_have_text(re.compile('Scene 3.*Blood'));gate('layer painter swap actual pixels',digest('frame')==first_added);page.locator('#upLayer').click();expect(status).to_have_text(re.compile('Scene 3.*Blood'));gate('swap back exact pixels',digest('frame')==top)
  page.locator('#removeLayer').click();expect(status).to_have_text(re.compile('Scene 3.*Blood'));gate('explicit layer remove exact first output',digest('frame')==first_added);page.locator('#removeLayer').click();expect(status).to_have_text(re.compile('Scene 3.*Blood'));gate('all layer removal leaves empty native scene',image('frame')==[0]*(128*72*4));page.locator('#removeScene').click();expect(status).to_have_text(re.compile('Scene 1.*Blood'));gate('empty scene removed safely',project()['scenes']==[1,2] and digest('program')==saved_program)
  unsafe=project();unsafe['scenes'].append(9007199254740993);page.locator('#project').fill(json.dumps(unsafe));page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('unsafe numeric ID'));gate('unsafe browser numeric ID refused',digest('program')==saved_program and page.locator('#take').is_disabled());page.locator('#reset').click();expect(status).to_have_text(re.compile('Scene 1.*Blood'));page.locator('#scene2').click();expect(status).to_have_text(re.compile('Scene 2.*Blood'))
  page.screenshot(path=OUT,full_page=True)
  page.set_viewport_size({'width':390,'height':844});gate('mobile no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=OUT.with_name('studio-workspace-mobile.png'),full_page=True)
  gate('actual native local Program responses',len(taken_responses)>=5 and all(r.ok and r.json()['scope']=='cpu_program_reference_only' for r in taken_responses));gate('zero script errors',not errors);gate('only exact loopback requests',all(r.startswith(url) for r in requests));b.close()
 print(json.dumps({'passed':len(checks),'failed':0,'checks':checks,'desktop_sha256':hashlib.sha256(OUT.read_bytes()).hexdigest(),'mobile_sha256':hashlib.sha256(OUT.with_name('studio-workspace-mobile.png').read_bytes()).hexdigest(),'scope':'actual native Blood fixture pixels and local frozen Program, no capture/streaming/audio'}))
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
