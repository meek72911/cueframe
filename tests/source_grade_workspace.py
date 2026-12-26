#!/usr/bin/env python3
"""Actual native source color before composition, v1/v2 draft and frozen Program."""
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
  def ready():expect(page.locator('#status')).to_have_text(re.compile(r'Scene [12].*Blood'),timeout=15000)
  def pix(id):return bytes(page.locator('#'+id).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
  def render():page.locator('#render').click();ready()
  def project():return json.loads(page.locator('#project').input_value())
  ready();full=pix('frame');v1=project();gate('original project remains v1 neutral',v1['schema_version']==1 and all('grade' not in x for x in v1['sources']));page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'))
  page.locator('#saturation').fill('0');gate('source-grade draft disables take and preserves Program',page.locator('#take').is_disabled() and pix('program')==full);v2=project();gate('upgrade typed v2 assigns explicit neutral values to other sources',v2['schema_version']==2 and [x['grade']['saturation'] for x in v2['sources']]==[1000,0,1000]);render();expected=bytearray(full)
  for y in range(42,62):
   for x in range(82,108):
    i=(y*128+x)*4;l=(2126*full[i]+7152*full[i+1]+722*full[i+2]+5000)//10000;expected[i:i+3]=bytes([l]*3)
  gate('native grayscale source exact every pixel, other layers unchanged',pix('frame')==expected);gate('grade cannot mutate existing Program',pix('program')==full);page.screenshot(path=OUT/'source-color-desktop.png',full_page=True)
  # Native duplicate field/refusal, raw paste not parsed/reencoded.
  bad=json.dumps(v2).replace('"saturation": 0','"saturation": 0, "saturation": 1',1);page.locator('#project').fill(bad);page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('duplicate nested grade rejected atomically',pix('frame')==expected and pix('program')==full and page.locator('#take').is_disabled());bad=json.loads(json.dumps(v2));bad['sources'][1]['grade']['contrast']=2001;page.locator('#project').fill(json.dumps(bad));page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('out of range grade refused',pix('frame')==expected and pix('program')==full)
  page.locator('#project').fill(json.dumps(v2));page.locator('#renderProject').click();ready();gate('typed v2 roundtrip exact',pix('frame')==expected and project()==v2);page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 2.*Blood'));gate('explicit local take commits actual native grade',pix('program')==expected)
  page.locator('#resetGrade').click();render();gate('neutral restores exact baseline while Program stays graded',pix('frame')==full and pix('program')==expected)
  page.locator('#project').fill(json.dumps(v1));page.locator('#renderProject').click();ready();gate('legacy v1 import remains exact',project()==v1 and pix('frame')==full)
  page.locator('#scene2').click();ready();gate('separate source controls neutral',page.locator('#saturation').input_value()=='1000');page.set_viewport_size({'width':390,'height':844});gate('mobile no overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=OUT/'source-color-mobile.png',full_page=True);gate('only own loopback and no script errors',not errors and all(x.startswith(url) for x in req));b.close()
 (OUT/'source-grade-workspace.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'expected_gray_sha256':hashlib.sha256(expected).hexdigest(),'scope':'actual Blood source color applied before scene composition, exact local fixture only; no external capture, HDR or GPU'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
