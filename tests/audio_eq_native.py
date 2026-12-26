#!/usr/bin/env python3
"""Independent exact three-band native PCM stream and actual frequency response."""
import hashlib,json,math,pathlib,random,statistics,struct,subprocess,sys,time,wave

def trunc(n,d):return (1 if n>=0 else -1)*(abs(n)//d)
def config(b=32768,m=32768,t=32768):return {'bass_q15':b,'mid_q15':m,'treble_q15':t}
class Oracle:
 def __init__(self,c):self.c=c;self.low=[0,0];self.upper=[0,0];self.frames=0
 def run(self,s):
  out=[];clips=0;pi=po=0
  for i,v in enumerate(s):
   side=i%2;x=v*65536;self.low[side]+=trunc((x-self.low[side])*847,32768);self.upper[side]+=trunc((x-self.upper[side])*10642,32768)
   low=self.low[side];mid=self.upper[side]-low;hi=x-self.upper[side];q=trunc(low*self.c['bass_q15']+mid*self.c['mid_q15']+hi*self.c['treble_q15'],2147483648);clipped=max(-32768,min(32767,q));clips+=(q!=clipped);out.append(clipped);pi=max(pi,abs(v));po=max(po,abs(clipped))
  self.frames+=len(s)//2
  return dict(ok=True,scope='offline_pcm16_three_band_eq',frames=len(s)//2,total_frames=self.frames,samples=out,peak_in=pi,peak_out=po,clipped_samples=clips)

def native(B,c,data,rng,malformed=False):
 p=subprocess.Popen([B,'eq-pcm16-stream'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
 def request(v):
  t=time.perf_counter();p.stdin.write((v if isinstance(v,str) else json.dumps(v,separators=(',',':')))+'\n');p.stdin.flush();return json.loads(p.stdout.readline()),(time.perf_counter()-t)*1000
 try:
  assert request({'samples':[1,-1]})[0]=={'ok':False};assert request({'config':c})[0]['reset'];oracle=Oracle(c);out=[];times=[];blocks=0;offset=0;clips=0
  while offset<len(data):
   n=min(len(data)-offset,2*rng.randint(1,512));s=data[offset:offset+n];offset+=n
   if malformed and blocks==2:
    assert request({'config':dict(c,bass_q15=65537)})[0]=={'ok':False};assert request('{"samples":[1,2],"samples":[3,4]}')[0]=={'ok':False};assert request({'samples':[1]})[0]=={'ok':False}
   d,ms=request({'samples':s});expect=oracle.run(s);assert d==expect,(blocks,d,expect);out.extend(d['samples']);times.append(ms);clips+=d['clipped_samples'];blocks+=1
  assert request({'config':c})[0]['reset'];assert request({'samples':data[:512]})[0]==Oracle(c).run(data[:512]);return out,{'config':c,'blocks':blocks,'exact_samples':len(out),'clips':clips,'roundtrip_ms_p50':statistics.median(times),'roundtrip_ms_p95':sorted(times)[int((len(times)-1)*.95)]}
 finally:p.stdin.close();assert p.wait(timeout=10)==0
if __name__=='__main__':
 B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);rng=random.Random(74622);data=[rng.randint(-32768,32767) for _ in range(96000)];data[:4]=[-32768,32767,32767,-32768];trials=[];wav=None
 for c in [config(),config(65536,65536,65536),config(0,0,0),config(49152,16384,32768)]:
  out,receipt=native(B,c,data,rng,True);receipt['pcm_sha256']=hashlib.sha256(struct.pack('<'+'h'*len(out),*out)).hexdigest();trials.append(receipt)
  if c==config():assert out==data and receipt['clips']==0
  if c==config(0,0,0):assert not any(out)
  if c==config(65536,65536,65536):assert out==[max(-32768,min(32767,2*x)) for x in data] and receipt['clips']>0
  if c==config(49152,16384,32768):wav=out
 # Actual steady-state RMS frequency response against exact independent oracle. Not lab calibrated/production response.
 rows=[];freqs=[100,1000,6000];bands=[config(32768,0,0),config(0,32768,0),config(0,0,32768)]
 for f in freqs:
  raw=[round(10000*math.sin(2*math.pi*f*i/48000)) for i in range(8192)];tone=[v for x in raw for v in (x,x)];ref=math.sqrt(statistics.mean(x*x for x in raw[2048:]));row=[]
  for key,c in zip(['bass','mid','treble'],bands):
   out,receipt=native(B,c,tone,rng);rms=math.sqrt(statistics.mean(x*x for x in out[4096::2]));row.append({'band':key,'rms_ratio':rms/ref,'db':20*math.log10(rms/ref),'exact_samples':len(out),'blocks':receipt['blocks']})
  assert max(range(3),key=lambda k:row[k]['rms_ratio'])==freqs.index(f),(f,row);rows.append({'hz':f,'bands':row})
 for name,s in [('input',data),('processed',wav)]:
  b=struct.pack('<'+'h'*len(s),*s);file=D/(name+'.wav');
  with wave.open(str(file),'wb') as w:w.setparams((2,2,48000,0,'NONE','not compressed'));w.writeframes(b)
  assert subprocess.check_output(['ffmpeg','-v','error','-i',str(file),'-f','s16le','-'],timeout=15)==b
 s=data[:1024];c=config(49152,16384,32768);p=subprocess.run([B,'measure-eq-stdin'],input=json.dumps({'config':c,'samples':s}).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5);assert p.returncode==0 and json.loads(p.stdout)==Oracle(c).run(s)
 print(json.dumps({'trials':trials,'frequency_response':rows,'exact_samples':sum(t['exact_samples'] for t in trials)+sum(b['exact_samples'] for r in rows for b in r['bands']),'exact_blocks':sum(t['blocks'] for t in trials)+sum(b['blocks'] for r in rows for b in r['bands']),'scope':'actual fixed first-order complementary native EQ and synthetic 48k tones/noise; no device/live/production calibrated response'},indent=2))
