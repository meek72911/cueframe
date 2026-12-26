#!/usr/bin/env python3
"""Actual local native Studio keyboard control, focus scope, repeat and cancel gates."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();assert urlsplit(url).hostname=='127.0.0.1'
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1050});errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  L=lambda x:page.locator('#'+x);scope=L('shortcutScope');toggle=L('shortcutToggle')
  def ready(n):expect(L('status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=15000)
  def count(route):return sum(x==url+route for x in requests)
  def digest(n):return L(n).evaluate("""async e=>{let a=e.getContext('2d').getImageData(0,0,e.width,e.height).data;return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',a)),x=>x.toString(16).padStart(2,'0')).join('')}""")
  def cap():return json.loads(L('project').input_value())
  def focus():scope.focus();expect(scope).to_be_focused()
  def key(k):page.keyboard.press(k)
  def idle():page.wait_for_timeout(150)
  ready(1);raw=cap();a=digest('frame');gate('actual native first frame independent prior oracle',a=='a39f829f9e5da66b54e5d32b497a2e9c5de8ed402cc294bef97cdfc34ce2f2f3')
  n=count('render');key('2');key('Shift+T');idle();gate('off by default: keys outside focus scope never stage or Take',scope.is_hidden() and toggle.get_attribute('aria-pressed')=='false' and count('render')==n and count('take')==0 and cap()==raw)
  toggle.click();expect(scope).to_be_focused();gate('explicit opt-in provides focused visible semantic control',toggle.get_attribute('aria-pressed')=='true' and scope.get_attribute('aria-keyshortcuts')=='1 2 3 4 5 6 7 8 Shift+T Escape')
  key('8');key('Control+2');key('Alt+2');key('Shift+2');idle();gate('out-of-range/modifier combinations cause no request',count('render')==n and count('take')==0 and cap()==raw)
  scope.dispatch_event('keydown',{'key':'2','isComposing':True});scope.dispatch_event('keydown',{'key':'T','shiftKey':True});idle();gate('untrusted synthetic and composition events do not cause actions',count('render')==n and count('take')==0)
  key('2');ready(2);b=digest('frame');gate('actual keyboard stage native alternate exact, Program remains empty',b=='9db8296d98454cf0666516711912e21b7d8a0a03894f2f1cd49f8f4f0de85d0a' and count('render')==n+1 and count('take')==0 and cap()['preview']==2)
  # Genuine repeated browser keydown after native request resolves: no second Take.
  page.keyboard.down('Shift');page.keyboard.down('T');expect(L('programStatus')).to_have_text(re.compile('Take 1.*Blood'));page.keyboard.down('T');idle();page.keyboard.up('T');page.keyboard.up('Shift');gate('Shift+T explicit local native Take; held repeated key does not retake',count('take')==1 and digest('program')==b)
  focus();key('2');idle();gate('same scene shortcut avoids redundant native render',count('render')==n+1)
  key('1');ready(1);gate('next keyboard Preview scene changes only Preview, Program frozen',cap()['preview']==1 and digest('frame')==a and digest('program')==b and count('take')==1)
  # Real text input and Tab outside the focused control do not trigger shortcuts.
  L('quickText').click();expect(L('textInput')).to_be_focused();n=count('render');page.keyboard.press('Control+A');page.keyboard.press('Shift+T');page.keyboard.press('1');page.keyboard.press('2');idle();gate('typing into real text field has no shortcut effects',L('textInput').input_value()=='T12' and count('render')==n and count('take')==1 and digest('program')==b)
  focus();key('Tab');gate('Tab leaves keyboard scope without a trap',not scope.evaluate('e=>document.activeElement===e'));key('2');idle();gate('enabled but not focused: scene and Program unchanged',count('render')==n and cap()['preview']==1 and count('take')==1)
  # Actual draft dirty via layer input; shortcut must not overwrite draft or take stale.
  L('width').fill('25');L('width').dispatch_event('input');expect(L('take')).to_be_disabled();dirty=cap();focus();key('2');key('Shift+T');idle();gate('dirty draft refuses both shortcut stage and Take, preserves raw and Program',count('render')==n and count('take')==1 and cap()==dirty and digest('program')==b)
  L('render').click();ready(1);expect(L('take')).to_be_enabled();focus();key('Shift+T');expect(L('programStatus')).to_have_text(re.compile('Take 2.*Blood'));c=digest('program');gate('validated edited native Preview can be explicitly taken exactly',c==digest('frame') and c!=b and count('take')==2)
  # A real 30-step local transition is cancellable using Esc only after native ticket.
  focus();key('2');ready(2);L('fadeSteps').select_option('30');L('fadeTake').click();expect(L('programStatus')).to_have_text(re.compile('Native fade [0-9]+/30.*uncommitted'),timeout=10000);focus();key('Shift+T');expect(L('shortcutStatus')).to_contain_text('Take unavailable');key('Escape');expect(L('programStatus')).to_have_text(re.compile('Fade cancelled'),timeout=10000);gate('Esc uses real native cancellation and restores previous frozen Program',digest('program')==c and count('fade-cancel')==1 and count('fade-finish')==0 and count('take')==2)
  focus();key('Escape');idle();gate('Esc with no transition does nothing',count('fade-cancel')==1 and digest('program')==c)
  # Imported non-canonical scene ordering: shortcuts map visible ordered position.
  L('viewProject').click();expect(scope).to_be_hidden();expect(toggle).to_be_disabled();gate('Project view disables shortcut control',scope.is_hidden() and toggle.is_disabled());project=cap();project['scenes']=[2,1];project['preview']=2;L('project').fill(json.dumps(project,separators=(',',':')));L('renderProject').click();ready(2);L('viewStudio').click();focus();key('2');ready(1);gate('scene number maps ordered position, not hardcoded ID; Program frozen',cap()['scenes']==[2,1] and cap()['preview']==1 and digest('program')==c)
  page.screenshot(path=D/'actual-shortcuts-desktop.png');page.set_viewport_size({'width':390,'height':844});gate('actual mobile no overflow and focused scope visible',page.evaluate('document.documentElement.scrollWidth<=innerWidth') and scope.is_visible());scope.screenshot(path=D/'actual-shortcuts-mobile.png')
  toggle.click();n=count('render');key('2');key('Shift+T');idle();gate('explicit off disables actions and retains Program',scope.is_hidden() and toggle.get_attribute('aria-pressed')=='false' and count('render')==n and count('take')==2 and digest('program')==c)
  page.reload();ready(1);gate('preference is session page-local, not persisted inside portable project',scope.is_hidden() and toggle.get_attribute('aria-pressed')=='false' and cap()==raw)
  gate('only owned local requests and no JS errors',not errors and all(r.startswith(url) for r in requests));br.close()
 (D/'shortcut-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'initial_frame_sha256':a,'alternate_frame_sha256':b,'edited_program_sha256':c,'scope':'actual private focus-scoped browser keyboard stage/Take/transition cancel; no global OS shortcut, capture, external stream or Windows proof'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
