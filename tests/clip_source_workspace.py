#!/usr/bin/env python3
"""Actual owned silent FFV1 fixture -> independent decode -> native clip composite preview -> explicit staged still."""
import base64,hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');PROBE=os.environ.get('FFPROBE_EXECUTABLE','/usr/bin/ffprobe');temp=D/'owned-temp';temp.mkdir(exist_ok=True);assert not list(temp.iterdir());env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env);checks=[];N=128*72*4
def gate(label,ok):assert ok,label;checks.append(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def background():
 out=bytearray()
 for y in range(72):
  for x in range(128):
   if 82<=x<108 and 42<=y<62:sx=(x-82)*16//26;sy=(y-42)*12//20;out.extend([18+sy*4%60,154+sx*2%60,161,255])
   else:sx=x*32//128;sy=y*24//72;out.extend([17+sx*2,26+sy*2,45+(sx+sy)//2,255])
 return bytes(out)
def pip(raw):
 out=bytearray(background())
 for y in range(40,67):
  for x in range(80,128):
   a=((y-40)*72//27*128+(x-80)*128//48)*4;b=(y*128+x)*4;out[b:b+4]=raw[a:a+4]
 return bytes(out)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1050},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  L=lambda name:page.locator('#'+name)
  def ready(n):expect(L('status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=15000)
  def count(route):return sum(x==url+route for x in requests)
  def pix(name):return bytes(L(name).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
  def cap():return json.loads(L('project').input_value())
  def render_clip():L('clipRender').click()
  def done(n):expect(L('clipCompositeStatus')).to_have_text(re.compile(f'{n} complete native composite frames.*'),timeout=40000);expect(L('clipResult')).to_be_visible()
  def seek(i):L('clipScrub').fill(str(i));expect(L('clipTiming')).to_have_text(re.compile(f'Native frame {i+1} / .*'))
  ready(1);before=cap();old=pix('frame');assert old==background();L('take').click();expect(L('programStatus')).to_have_text(re.compile('Take 1.*Blood'));L('viewOutput').click();gate('no completed review, no clip source access',L('reviewPanel').is_hidden() and L('clipResult').is_hidden())
  L('fixtureConfirm').check();L('fixtureProfile').select_option('lossless_720');L('fixtureSeconds').select_option('1');L('fixtureStart').click();expect(L('fixtureDownload')).to_be_visible(timeout=35000)
  with page.expect_download(timeout=10000) as d:L('fixtureDownload').click()
  clip=D/'actual-owned-silent-720.mkv';d.value.save_as(clip)
  meta=json.loads(subprocess.check_output([PROBE,'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_name,codec_type,width,height:frame=best_effort_timestamp_time','-of','json',str(clip)],timeout=30));streams=meta['streams'];pts=[float(f['best_effort_timestamp_time']) for f in meta['frames']];error=max(abs(t-i/30)*1000 for i,t in enumerate(pts));gate('actual source one silent FFV1 720p video, exactly30 increasing PTS and <=1.001ms nominal deviation',len(streams)==1 and streams[0]['codec_type']=='video' and streams[0]['codec_name']=='ffv1' and streams[0]['width']==1280 and streams[0]['height']==720 and len(pts)==30 and all(b>a for a,b in zip(pts,pts[1:])) and error<=1.001)
  raw=subprocess.check_output([FF,'-v','error','-i',str(clip),'-map','0:v:0','-an','-sn','-dn','-vf','scale=128:72:flags=neighbor','-pix_fmt','rgba','-f','rawvideo','-'],timeout=40);frames=[raw[i*N:(i+1)*N] for i in range(30)];assert len(raw)==30*N;gate('independently decoded all30 unique actual opaque review frames',len(set(frames))==30 and all(f[3::4]==bytes([255])*128*72 for f in frames));
  with page.expect_response(lambda r:r.url==url+'fixture-review/1',timeout=30000) as r:L('reviewLoad').click()
  review=r.value;expect(L('reviewPanel')).to_be_visible();gate('actual owned decoder reply byte exact to independent whole clip decode',review.ok and review.body()==raw and pix('reviewCanvas')==frames[0]);expect(L('clipRender')).to_be_enabled()
  # Native preparation cancellation and no publication before full completion. Hold only real native reply delivery.
  page.evaluate("""()=>{const original=window.fetch;window.__hold=false;window.__release=null;window.fetch=async(...args)=>{const r=await original(...args);if(window.__hold&&String(args[0])==='./render'){window.__hold=false;await new Promise(resolve=>window.__release=resolve)}return r}}""")
  page.evaluate('window.__hold=true');n=count('render');render_clip();page.wait_for_function('()=>window.__release!==null',timeout=20000);gate('first genuine native response held, no partial clip exposed',L('clipResult').is_hidden() and count('render')==n+1);L('clipCancel').click();page.evaluate('window.__release();window.__release=null');expect(L('clipCompositeStatus')).to_contain_text('cancelled or stale');gate('explicit cancel stops after current native frame and keeps draft/Program',L('clipResult').is_hidden() and count('render')==n+1 and cap()==before and pix('program')==old)
  page.evaluate('window.__hold=true');render_clip();page.wait_for_function('()=>window.__release!==null',timeout=20000);L('viewStudio').click();L('scene2').click();ready(2);page.evaluate('window.__release();window.__release=null');L('viewOutput').click();expect(L('clipCompositeStatus')).to_contain_text('cancelled or stale');gate('actual inflight render stale on new Preview scene discarded',L('clipResult').is_hidden() and cap()['preview']==2 and pix('program')==old);L('viewStudio').click();L('scene1').click();ready(1);L('viewOutput').click()
  L('reviewScrub').fill('29');expect(L('clipCount')).to_have_value('1');L('clipLayout').select_option('full');n=count('render');render_clip();done(1);gate('full frame layout exactly actual final decoded frame',count('render')==n+1 and pix('clipCanvas')==frames[29] and pix('frame')==old and pix('program')==old and cap()==before);L('clipClose').click();expect(L('clipResult')).to_be_hidden()
  L('reviewScrub').fill('0');L('clipCount').fill('31');gate('over30 clip frame bound refused',L('clipRender').is_disabled());L('clipCount').fill('30');L('clipLayout').select_option('pip');n=count('render');render_clip();done(30);preparation_ms=int(re.search(r'· (\d+) ms preparation',L('clipCompositeStatus').inner_text()).group(1));gate('actual exactly30 native composite requests, no mutation before explicit stage',count('render')==n+30 and cap()==before and pix('frame')==old and pix('program')==old)
  expected=[pip(f) for f in frames];gate('all 30 composed frame hashes unique',len(set(expected))==30)
  for i,f in enumerate(expected):seek(i);assert pix('clipCanvas')==f,('composite',i)
  gate('all 30 actual native canvas frames independently exact including PiP geometry',True);seek(15);gate('frame15 nominal 500ms source timing visible', '500.00 ms' in L('clipTiming').inner_text());L('clipSourcePanel').screenshot(path=D/'actual-clip-source-panel.png');page.screenshot(path=D/'actual-clip-source-desktop.png',full_page=True)
  seek(0);n=count('render');L('clipPlay').click();expect(L('clipScrub')).not_to_have_value('0',timeout=3000);L('clipPlay').click();i=int(L('clipScrub').input_value());page.wait_for_timeout(150);gate('actual nominal playback advances and pauses on exact cached frame, no new native render',i>0 and int(L('clipScrub').input_value())==i and pix('clipCanvas')==expected[i] and count('render')==n and pix('program')==old)
  page.set_viewport_size({'width':390,'height':844});gate('mobile actual clip panel no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));L('clipSourcePanel').screenshot(path=D/'actual-clip-source-mobile.png');page.set_viewport_size({'width':1440,'height':1050})
  seek(15);L('clipStage').click();expect(L('viewStudio')).to_have_attribute('aria-pressed','true');ready(1);actual=cap();gate('explicit single frame staged as normal portable v4 image, not a persistent clip source',actual['workspace_version']==4 and base64.b64decode(actual['assets'][0]['rgba_b64'])==frames[15] and len(actual['import']['project']['layers'])==len(before['layers'])+1 and pix('frame')==expected[15] and pix('program')==old and count('take')==1)
  L('viewProject').click()
  with page.expect_download(timeout=10000) as d:L('saveProjectFile').click()
  portable=D/'actual-staged-clip-still.json';d.value.save_as(portable);gate('saved ordinary v4 portable exact still, no video bytes or special schema',json.loads(portable.read_text())==actual)
  L('viewOutput').click();gate('occupied image slot blocks clip preparation; no silent asset replacement',L('clipRender').is_disabled() and 'occupied' in L('clipCompositeStatus').inner_text());L('viewStudio').click();L('take').click();expect(L('programStatus')).to_have_text(re.compile('Take 2.*Blood'));gate('only explicit Take changes frozen Program to staged exact native frame',pix('program')==expected[15] and count('take')==2)
  L('viewOutput').click();L('fixtureClose').click();expect(L('fixtureBadge')).to_have_text('Not enabled');gate('explicit close clears decoded clip, leaves downloaded proof and Program',L('reviewPanel').is_hidden() and L('clipResult').is_hidden() and not list(temp.iterdir()) and clip.is_file() and pix('program')==expected[15]);gate('local network only, no browser errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'clip-source-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'source_clip_sha256':sha(clip.read_bytes()),'raw_review_sha256':sha(raw),'source_frames':30,'max_source_pts_error_ms':error,'composed_frames':30,'measured_complete_native_preparation_ms':preparation_ms,'composed_rgba_sha256':sha(b''.join(expected)),'staged_frame_sha256':sha(expected[15]),'scope':'actual owned silent generated 720p FFV1 -> independently decoded bounded 128x72 -> all30 native Blood PiP composite stills, nominal cached playback, explicit one-frame stage/Take; no external media, persistent video layer, live or Windows'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
