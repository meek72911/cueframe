#!/usr/bin/env python3
"""Real generated private recording digest, same-size corruption refusal for every route."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);H=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');temp=D/'owned-temp';temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(H),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env);checks=[];records=[]
def gate(label,ok):assert ok,label;checks.append(label)
def decode(data):return subprocess.check_output([FF,'-v','error','-f','matroska','-i','pipe:0','-map','0:v:0','-an','-sn','-dn','-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgba','pipe:1'],input=data,timeout=20)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1'
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);page.goto(url);expect(page.locator('#status')).to_have_text(re.compile('Scene 1.*Blood'));page.locator('#viewOutput').click();page.locator('#fixtureConfirm').check();page.locator('#fixtureProfile').select_option('unified_av');page.locator('#fixtureSeconds').select_option('1');headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
  def state():return page.request.get(url+'fixture-status').json()
  def routes(job,kind,start=0,end=3):
   if kind=='excerpt':return page.request.post(url+'fixture-excerpt',data=json.dumps({'job':job,'start':start,'end':end,'confirm_video_only':True},separators=(',',':')),headers=headers)
   return page.request.get(url+f'fixture-{kind}/{job}',headers=headers)
  for job,kind in enumerate(['download','review','excerpt','healthy'],1):
   page.locator('#fixtureStart').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=30000);receipt=state()['receipt'];assert receipt['complete'];files=list(temp.glob(f'cueframe-fixture-*/job-{job}/synthetic-fixture.mkv'));assert len(files)==1;file=files[0];assert file.resolve().is_relative_to(temp) and not file.is_symlink();original=file.read_bytes();digest=hashlib.sha256(original).hexdigest();gate(f'job{job} actual source digest matches independent Python SHA256',receipt['sha256']==digest and receipt['bytes']==len(original));records.append({'job':job,'kind':kind,'sha256':digest,'bytes':len(original)})
   if kind!='healthy':
    if kind=='excerpt':
     page.locator('#reviewLoad').click();expect(page.locator('#reviewPanel')).to_be_visible(timeout=15000);page.locator('#excerptEnd').fill('3');page.locator('#excerptConfirm').check()
    new=bytearray(original);new[len(new)//2]^=1;file.write_bytes(new);gate(f'{kind} fixture mutation exact same size but different digest',file.stat().st_size==len(original) and hashlib.sha256(new).hexdigest()!=digest);expected=400 if kind=='excerpt' else 404;route='fixture-excerpt' if kind=='excerpt' else f'fixture-{kind}/{job}';button={'download':'#fixtureDownload','review':'#reviewLoad','excerpt':'#excerptExport'}[kind];
    with page.expect_response(lambda r:r.url==url+route,timeout=15000) as response:page.locator(button).click()
    gate(f'{kind} actual UI route rejects changed owned bytes',response.value.status==expected);gate(f'{kind} detected integrity fails closed',state()['state']=='failed' and not state()['download_available'] and state()['receipt'] is None);file.write_bytes(original);gate(f'{kind} restored bytes cannot silently reactivate failed job',routes(job,'download').status==404)
    expect(page.locator('#fixtureBadge')).to_have_text(re.compile('failed',re.I));
    if kind=='download':page.screenshot(path=D/'actual-integrity-refused.png',full_page=True)
    page.locator('#fixtureConfirm').check()
   else:
    gate('healthy verified original download exact',routes(job,'download').body()==original);gate('healthy verified review works',routes(job,'review').status==200);(D/'synthetic-healthy-original.mkv').write_bytes(original);page.screenshot(path=D/'actual-integrity-healthy.png',full_page=True);source=decode(original);assert len(source)==30*128*72*4
    for a,b in [(0,1),(0,3),(5,13),(28,30),(0,30)]:
     for attempt in range(2):
      r=routes(job,'excerpt',a,b);gate(f'healthy range {a}:{b} attempt {attempt+1} independent exact pixels',r.status==200 and decode(r.body())==source[a*128*72*4:b*128*72*4]);
      if attempt==0:(D/f'synthetic-range-{a}-{b}.mkv').write_bytes(r.body())
  page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('owned temp removed',not list(temp.iterdir()));br.close()
 (D/'recording-integrity.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'records':records,'scope':'same-account synthetic private route mutation test; not adversarial filesystem authentication'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
