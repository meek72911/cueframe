#!/usr/bin/env python3
"""Actual local PNG file selection, bounded asset workspace and native frozen Program."""
import hashlib,json,os,pathlib,queue,re,struct,subprocess,sys,threading,zlib
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);H=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe')
# Original synthetic owned 4x3 opaque geometric pixels, no real user file.
def png(raw,w=4,h=3):
 def chunk(n,data):return struct.pack('>I',len(data))+n+data+struct.pack('>I',zlib.crc32(n+data)&0xffffffff)
 return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(b'\0'+raw[y*w*4:(y+1)*w*4] for y in range(h))))+chunk(b'IEND',b'')
first=bytes(v for y in range(3) for x in range(4) for v in (x*55,y*80,80+x*10,255));second=bytes(v for i in range(12) for v in (230,30+i*2,90,255))
temp=D/'owned-record-temp';temp.mkdir(exist_ok=True);assert not list(temp.iterdir());env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp))
p=subprocess.Popen([str(H),'blood-preview',str(B),'--headless','--fixture-ffmpeg','/usr/bin/ffmpeg'],env=env,stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True);checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();assert url.startswith('http://127.0.0.1:')
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url);page.locator("#viewAll").click()
  def ready(n):expect(page.locator('#status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=15000)
  def pix(id):return bytes(page.locator('#'+id).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
  def capsule():return json.loads(page.locator('#project').input_value())
  ready(1);page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));old=pix('program');page.locator('#addScene').click();ready(3)
  page.locator('#assetQuality').select_option('legacy');page.locator('#assetInput').set_input_files({'name':'synthetic-owned-original.png','mimeType':'image/png','buffer':png(first)});expect(page.locator('#assetInfo')).to_have_text(re.compile('Local image · 4 × 3'));ready(3);w=capsule();gate('portable private workspace actual RGBA and no filename',w['workspace_version']==1 and w['assets'][0]['rgba']==list(first) and 'synthetic-owned-original' not in json.dumps(w));gate('import does not change previous Program',pix('program')==old);page.locator('#sourceChoice').select_option('100');page.locator('#addLayer').click();ready(3)
  expected=bytearray(128*72*4)
  for y in range(14,50):
   for x in range(24,72):
    i=(y*128+x)*4;j=(((y-14)*3//36)*4+(x-24)*4//48)*4;expected[i:i+4]=first[j:j+4]
  gate('exact nearest-neighbor native pixels from actual selected PNG',pix('frame')==expected);gate('referenced asset cannot be removed',page.locator('#removeAsset').is_disabled());saved=capsule();page.screenshot(path=D/'workspace-image-desktop.png',full_page=True)
  page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 2.*Blood'));gate('explicit take exact imported image',pix('program')==expected)
  page.locator('#assetInput').set_input_files({'name':'replacement.png','mimeType':'image/png','buffer':png(second)});expect(page.locator('#assetInfo')).to_have_text(re.compile('Local image · 4 × 3'))
  # Status and source data asynchronous; await actual new accepted frame.
  expect(page.locator('#project')).to_have_value(re.compile(r'230,30,90,255'));ready(3);gate('replacement native preview differs and frozen Program remains',pix('frame')!=expected and pix('program')==expected)
  page.locator('#fixtureProfile').select_option('program_still');page.locator('#fixtureConfirm').check();page.locator('#fixtureSeconds').select_option('1');page.locator('#fixtureStart').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=20000)
  with page.expect_download(timeout=10000) as d:page.locator('#fixtureDownload').click()
  clip=D/'workspace-image-still.mkv';d.value.save_as(clip);decoded=subprocess.check_output(['/usr/bin/ffmpeg','-v','error','-i',str(clip),'-f','rawvideo','-pix_fmt','rgba','-'],timeout=20);gate('actual 30 recorded native still frames preserve original imported Program pixels',decoded==bytes(expected)*30);page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('explicit recording close cleans only owned temp, keeps downloaded copy',not list(temp.iterdir()) and clip.is_file())
  page.locator('#assetInput').set_input_files({'name':'not-image.png','mimeType':'image/png','buffer':b'x'*50});expect(page.locator('#error')).to_have_text('Choose a PNG image');gate('bad PNG does not mutate accepted workspace',capsule()['assets'][0]['rgba']==list(second) and pix('program')==expected)
  page.locator('#project').fill(json.dumps(saved));page.locator('#renderProject').click();ready(3);gate('saved workspace reload exact original imported image',pix('frame')==expected and capsule()==saved);page.locator('#removeLayer').click();ready(3);page.locator('#removeAsset').click();ready(3);gate('unused asset removal restores legacy capsule',capsule()['schema_version']==1 and all(s['id']!=100 for s in capsule()['sources']) and pix('program')==expected)
  page.locator('#assetInput').set_input_files({'name':'large-synthetic.png','mimeType':'image/png','buffer':png(bytes([19,123,205,255])*6400,80,80)});expect(page.locator('#assetInfo')).to_have_text(re.compile('Local image · 40 × 40'));ready(3);gate('actual larger PNG bounded thumbnail max40x40 accepted',capsule()['assets'][0]['rgba']==[19,123,205,255]*1600 and pix('program')==expected)
  page.set_viewport_size({'width':390,'height':844});gate('mobile no overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=D/'workspace-image-mobile.png',full_page=True);gate('only own loopback requests, no JS errors',not errors and all(r.startswith(url) for r in requests));br.close()
 (D/'workspace-image-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'expected_import_sha256':hashlib.sha256(expected).hexdigest(),'actual_recording_sha256':hashlib.sha256(clip.read_bytes()).hexdigest(),'decoded_recording_frames':30,'scope':'actual local selected synthetic PNG, browser bounded decode + native Blood exact thumbnail composition; no external upload/device/live'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
