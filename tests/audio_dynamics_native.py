#!/usr/bin/env python3
"""Independent exact fixed-point stereo gate/compressor oracle and native stream continuity."""
import hashlib,json,pathlib,random,statistics,struct,subprocess,sys,time,wave
def cfg(gate=True,compress=True):return dict(gate_enabled=gate,gate_open=1600,gate_close=800,gate_hold=48,gate_attack=96,gate_release=192,compressor_enabled=compress,threshold=10000,ratio_q8=1024,attack=96,release=192)
def trunc(n,d):return (1 if n>=0 else -1)*(abs(n)//d)
def slew(cur,target,frames):step=(32768+frames-1)//frames;return min(target,cur+step) if cur<target else max(target,cur-step)
class Oracle:
 def __init__(self,c):self.c=c;self.open=not c['gate_enabled'];self.below=0;self.g=0 if c['gate_enabled'] else 32768;self.comp=32768;self.frames=0
 def run(self,s):
  c=self.c;out=[];pi=po=closed=0;mg=mc=32768
  for i in range(0,len(s),2):
   peak=max(abs(s[i]),abs(s[i+1]));pi=max(pi,peak)
   if not c['gate_enabled']:self.open=True;self.below=0;self.g=32768
   else:
    if self.open:
     if peak<c['gate_close']:
      if self.below<c['gate_hold']:self.below+=1
      if self.below>=c['gate_hold']:self.open=False
     else:self.below=0
    elif peak>=c['gate_open']:self.open=True;self.below=0
    self.g=slew(self.g,32768 if self.open else 0,c['gate_attack'] if self.open else c['gate_release'])
   closed+=not self.open
   if not c['compressor_enabled']:self.comp=32768
   else:
    target=32768 if peak<=c['threshold'] else min(32768,(c['threshold']+(peak-c['threshold'])*256//c['ratio_q8'])*32768//peak)
    self.comp=slew(self.comp,target,c['attack'] if target<self.comp else c['release'])
   mg=min(mg,self.g);mc=min(mc,self.comp)
   for x in s[i:i+2]:y=trunc(x*self.g*self.comp,1073741824);out.append(y);po=max(po,abs(y))
  self.frames+=len(s)//2
  return dict(ok=True,scope='offline_pcm16_dynamics',frames=len(s)//2,total_frames=self.frames,samples=out,peak_in=pi,peak_out=po,min_gate_q15=mg,min_compressor_q15=mc,closed_frames=closed,gate_q15=self.g,compressor_q15=self.comp,open=self.open)
if __name__=='__main__':
 B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True)
 rng=random.Random(8491);data=[]
 for i in range(48000):
  a=[300,24000,900,320,32768,6000,100,18000][(i//6000)%8];data.extend([max(-32768,min(32767,rng.randrange(-a,a+1))),max(-32768,min(32767,rng.randrange(-a,a+1)))])
 trials=[];out_wave=None
 for c in [cfg(),cfg(True,False),cfg(False,True),cfg(False,False)]:
  p=subprocess.Popen([B,'dynamics-pcm16-stream'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
  def request(v):
   t=time.perf_counter();p.stdin.write((v if isinstance(v,str) else json.dumps(v,separators=(',',':')))+'\n');p.stdin.flush();d=json.loads(p.stdout.readline());return d,(time.perf_counter()-t)*1000
  try:
   assert request({'samples':[1,-1]})[0]=={'ok':False};assert request({'config':c})[0]['reset'];oracle=Oracle(c);out=[];times=[];blocks=0;offset=0
   while offset<len(data):
    n=min(len(data)-offset,2*rng.randint(1,512));s=data[offset:offset+n];offset+=n
    if blocks==2:
     bad=dict(c,gate_close=32768);assert request({'config':bad})[0]=={'ok':False};assert request('{"samples":[1,2],"samples":[3,4]}')[0]=={'ok':False};assert request({'samples':[1]})[0]=={'ok':False}
    d,ms=request({'samples':s});expected=oracle.run(s);assert d==expected,(blocks,d,expected);out.extend(d['samples']);times.append(ms);blocks+=1
   assert len(out)==len(data) and (c['gate_enabled'] or c['compressor_enabled'] or out==data)
   encoded=struct.pack('<'+'h'*len(out),*out);trials.append({'config':c,'blocks':blocks,'exact_samples':len(out),'pcm_sha256':hashlib.sha256(encoded).hexdigest(),'roundtrip_ms_p50':statistics.median(times),'roundtrip_ms_p95':sorted(times)[int((len(times)-1)*.95)]})
   if out_wave is None:out_wave=encoded;assert request({'config':c})[0]['reset'];d,_=request({'samples':data[:512]});assert d==Oracle(c).run(data[:512])
  finally:p.stdin.close();assert p.wait(timeout=10)==0
 # One-shot endpoint independently matches same sample block and fresh state.
 input_bytes=struct.pack('<'+'h'*len(data),*data)
 for name,bts in [('input',input_bytes),('processed',out_wave)]:
  f=D/(name+'.wav')
  with wave.open(str(f),'wb') as w:w.setparams((2,2,48000,0,'NONE','not compressed'));w.writeframes(bts)
  decoded=subprocess.check_output(['ffmpeg','-v','error','-i',str(f),'-f','s16le','-'],timeout=15);assert decoded==bts
 s=data[:1024];r=subprocess.run([B,'measure-dynamics-stdin'],input=json.dumps({'config':cfg(),'samples':s}).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5);assert r.returncode==0 and json.loads(r.stdout)==Oracle(cfg()).run(s)
 print(json.dumps({'trials':trials,'exact_samples':sum(t['exact_samples'] for t in trials),'malformed_state_refused':True,'explicit_reset_exact':True,'one_shot_exact':True,'input_pcm_sha256':hashlib.sha256(input_bytes).hexdigest(),'processed_pcm_sha256':hashlib.sha256(out_wave).hexdigest(),'scope':'generated nonmusical PCM16 fixture, fixed-point native gate/compressor with independent oracle and decoded WAV; no input device, live or real-time claim'},indent=2))
