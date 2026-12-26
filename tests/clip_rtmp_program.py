#!/usr/bin/env python3
"""Actual committed native Program -> explicit private dual RTMP CLI -> independent decoded receivers."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();HOST=pathlib.Path(sys.argv[2]).resolve();D=pathlib.Path(sys.argv[3]).resolve();D.mkdir(parents=True,exist_ok=True,mode=0o700);FF=pathlib.Path(os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg')).resolve();FP=pathlib.Path(os.environ.get('FFPROBE_EXECUTABLE','/usr/bin/ffprobe')).resolve();temp=D/'owned-temp';temp.mkdir(exist_ok=True);assert not list(temp.iterdir());env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([HOST,'blood-preview',B,'--headless','--fixture-ffmpeg',FF],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env);checks=[];N=128*72*4
def gate(n,ok):assert ok,n;checks.append(n)
def sha(b):return hashlib.sha256(b).hexdigest()
def background():
 out=bytearray()
 for y in range(72):
  for x in range(128):
   if 82<=x<108 and 42<=y<62:a=(x-82)*16//26;b=(y-42)*12//20;out.extend([18+b*4%60,154+a*2%60,161,255])
   else:a=x*32//128;b=y*24//72;out.extend([17+a*2,26+b*2,45+(a+b)//2,255])
 return bytes(out)
def pip(raw):
 out=bytearray(background())
 for y in range(40,67):
  for x in range(80,128):a=((y-40)*72//27*128+(x-80)*128//48)*4;b=(y*128+x)*4;out[b:b+4]=raw[a:a+4]
 return bytes(out)
def decode(f,scaled=False):
 a=[FF,'-v','error','-nostdin','-protocol_whitelist','file,pipe','-i',f,'-map','0:v:0','-an','-sn','-dn'];a+=['-vf','scale=128:72:flags=neighbor'] if scaled else [];return subprocess.check_output(a+['-pix_fmt','rgba','-fps_mode','passthrough','-f','rawvideo','-'],timeout=30)
def probe(f):
 d=json.loads(subprocess.check_output([FP,'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_name,codec_type,width,height:frame=best_effort_timestamp_time','-of','json',f],timeout=20));s=d['streams'];pts=[float(z['best_effort_timestamp_time']) for z in d['frames']];assert len(s)==1 and s[0]['codec_type']=='video' and s[0]['codec_name']=='h264' and (s[0]['width'],s[0]['height'])==(128,72) and len(pts)==30 and all(b>a for a,b in zip(pts,pts[1:]));return pts
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1050},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  L=lambda n:page.locator('#'+n)
  def state():return page.request.get(url+'clip-program-state',headers=headers).json()
  def active(g):r=page.request.get(url+f'clip-program-frames/{g}',headers=headers);assert r.ok;return r.body()
  def cap():return json.loads(L('project').input_value())
  def run(req,output,label=None):
   args=[sys.executable,str(R/'tools/local_clip_rtmp.py'),str(B),str(HOST),str(FF),str(FP),str(output)];data=req if isinstance(req,str) else json.dumps(req,separators=(',',':'));r=subprocess.run(args,input=data.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=75);v=json.loads(r.stdout);require_secret= url in r.stdout.decode() or url in r.stderr.decode();assert not require_secret,'session capability leaked';return r.returncode,v
  expect(L('status')).to_have_text(re.compile('Scene 1.*Blood'));expect(L('take')).to_be_enabled();original=cap();L('take').click();expect(L('programStatus')).to_have_text(re.compile('Take 1.*Blood'));L('viewOutput').click();L('fixtureConfirm').check();L('fixtureProfile').select_option('lossless_720');L('fixtureSeconds').select_option('1');L('fixtureStart').click();expect(L('fixtureDownload')).to_be_visible(timeout=40000)
  with page.expect_download(timeout=15000) as d:L('fixtureDownload').click()
  source=D/'actual-owned-source-720.mkv';d.value.save_as(source);decoded=decode(source,True);assert len(decoded)==30*N;expected=b''.join(pip(decoded[i*N:(i+1)*N]) for i in range(30));digest=sha(expected);gate('independent complete native expected clip composite source',digest=='2077cfdd11eac4f245f19fd509ecf6a27f4e2cb9ec5006887fe725295e9120cf')
  L('reviewLoad').click();expect(L('reviewPanel')).to_be_visible(timeout=30000);L('clipCount').fill('30');L('clipLayout').select_option('pip');L('clipRender').click();expect(L('clipCompositeStatus')).to_have_text(re.compile('30 complete native composite frames.*'),timeout=40000);L('clipProgramConfirm').check();L('clipProgramTake').click();expect(L('programStatus')).to_have_text(re.compile('Clip Program 2 · frame.*'),timeout=40000);gate('actual explicit native clip Take exact host generation and RGBA',state()['active']['sha256']==digest and active(2)==expected and cap()==original)
  req={'session_url':url,'host_pid':p.pid,'generation':2,'sha256':digest,'confirm_local':True}
  for name,bad in [('unconfirmed',{**req,'confirm_local':False}),('external_url',{**req,'session_url':'http://example.invalid:12345/'+('0'*40)+'/'}),('wrong_pid',{**req,'host_pid':os.getpid()}),('stale_generation',{**req,'generation':1}),('wrong_digest',{**req,'sha256':'0'*64}),('duplicate_wire',json.dumps(req,separators=(',',':')).replace('"generation":2','"generation":2,"generation":3'))]:
   output=D/('refused-'+name);rc,v=run(bad,output);gate(name+' fails before output or transport and current Program unchanged',rc!=0 and v.get('ok') is False and not output.exists() and state()['generation']==2)
  output=D/'dual-owned-rehearsal';rc,report=run(req,output);require_report=output/'clip-rtmp-rehearsal.json';gate('actual local CLI completed explicit dual owned RTMP integration',rc==0 and report['ok'] and json.loads(require_report.read_text())==report and report['native_rgba_sha256']==digest and report['program_generation']==2 and report['slow_receiver_frames_before_failure']>=1)
  enc=output/'encoded-immutable-program-h264.mkv';fast=output/'fast-owner-received.mkv';slow=output/'reconnected-owner-received.mkv';encraw=decode(enc);fr=decode(fast);sr=decode(slow);pts=probe(enc);fpts=probe(fast);spts=probe(slow);gate('independent actual receiver decode all30 exact to same lossy encoded native Program',len(encraw)==30*N and fr==sr==encraw and sha(encraw)==report['encoded_decoded_rgba_sha256']);gate('independent relative PTS of both successful receiver files exact within 1.1ms',all(max(abs((a-pts[0])-(b-xs[0]))*1000 for a,b in zip(pts,xs))<=1.1 for xs in (fpts,spts)));gate('lossy conversion explicitly distinguished from native raw source',encraw!=expected and report['rgb_psnr_db']>=25 and report['minimum_frame_rgb_psnr_db']>=24 and report['audio'] is False)
  gate('host current immutable clip remains exact through complete transport and fault recovery',state()['generation']==2 and state()['active']['sha256']==digest and active(2)==expected and cap()==original and L('take').is_disabled())
  L('viewStudio').click();page.screenshot(path=D/'actual-immutable-program-after-rtmp.png');L('programClipCancel').click();expect(L('programStatus')).to_have_text(re.compile('Clip cancelled.*native Program 3'));r=page.request.get(url+'program-low/3',headers=headers);gate('ordinary cancellation still restores prior native Program exactly after transport',r.ok and bytes(r.json()['rgba'])==background())
  L('viewOutput').click();L('fixtureClose').click();expect(L('fixtureBadge')).to_have_text('Not enabled');gate('owned fixture cleanup does not remove actual exported proof outputs',not list(temp.iterdir()) and source.is_file() and fast.is_file() and slow.is_file());gate('browser only owned loopback and no JS errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'clip-rtmp-program-test.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'native_sequence_sha256':digest,'source_file_sha256':sha(source.read_bytes()),'cli_report_sha256':sha(require_report.read_bytes()),'cli_gates':report['passed'],'scope':'actual browser committed immutable native Program -> confirmed private CLI H264 lossy -> two owned literal local RTMP peers, one failure/restart, independent output decode/PTS, Program unchanged; no real external stream or Windows'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
