#!/usr/bin/env python3
"""Native local crop inspector: independently mask exact baseline raster, not CSS."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from playwright.sync_api import sync_playwright,expect
ROOT=pathlib.Path(__file__).resolve().parents[1];CORE=pathlib.Path(sys.argv[1]).resolve();OUT=pathlib.Path(sys.argv[2]).resolve();OUT.mkdir(parents=True,exist_ok=True)
HOST=ROOT/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe')
p=subprocess.Popen([str(HOST),'blood-preview',str(CORE),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True)
checks=[]
def gate(label,condition):assert condition,label;checks.append(label)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=15).strip();assert url.startswith('http://127.0.0.1:')
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=b.new_page(viewport={'width':1440,'height':1000});errors=[];req=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:req.append(r.url));page.goto(url);page.locator("#viewAll").click()
  def ready():expect(page.locator('#status')).to_have_text(re.compile(r'Scene 1.*Blood'),timeout=15000)
  def pix(id):return bytes(page.locator('#'+id).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
  def render():page.locator('#render').click();ready()
  def vals():return next(x['rect'] for x in json.loads(page.locator('#project').input_value())['layers'] if x['id']==21)
  ready();full=pix('frame');page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'))
  page.locator('#visible').uncheck();render();under=pix('frame');gate('distinct opaque camera baseline and underlying native raster',full!=under);page.locator('#visible').check();render();gate('visibility roundtrip exact',pix('frame')==full)
  for k,v in [('left',5),('top',4),('right',6),('bottom',3)]:page.locator('#crop_'+k).fill(str(v))
  gate('crop controls mark draft and keep Program',pix('program')==full and page.locator('#take').is_disabled());gate('typed crop serialized',[vals()['crop_'+k] for k in ('left','top','right','bottom')]==[5,4,6,3]);expect(page.locator('#cropSummary')).to_have_text('Visible 15 × 13 px');render()
  expected=bytearray(under)
  for y in range(46,59):
   offset=(y*128+87)*4;expected[offset:offset+15*4]=full[offset:offset+15*4]
  gate('native crop clips only, all 36864 bytes exact',pix('frame')==expected);gate('Program unchanged until explicit take',pix('program')==full)
  page.locator('#crop_right').fill('26');gate('invalid crop refuses Render and Take',page.locator('#render').is_disabled() and page.locator('#take').is_disabled());gate('invalid leaves native preview and typed project retained',pix('frame')==expected and vals()['crop_right']==6);page.locator('#crop_right').fill('6');render();gate('corrected crop retains exact native pixels',pix('frame')==expected)
  page.locator('#width').fill('11');gate('resize refuses zero visible width',page.locator('#render').is_disabled() and vals()['width']==26);page.locator('#width').fill('26');render();page.screenshot(path=OUT/'crop-desktop.png',full_page=True)
  page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 2.*Blood'));gate('explicit take commits exact cropped pixels',pix('program')==expected);page.locator('#resetCrop').click();render();gate('clear crop restores baseline without Program mutation',pix('frame')==full and pix('program')==expected)
  page.set_viewport_size({'width':390,'height':844});gate('mobile no overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=OUT/'crop-mobile.png',full_page=True);gate('only own loopback and no script errors',not errors and all(x.startswith(url) for x in req));b.close()
 (OUT/'crop-workspace.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'expected_crop_sha256':hashlib.sha256(expected).hexdigest(),'scope':'native local generated fixture crop and exact mask; no external capture or GPU'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
