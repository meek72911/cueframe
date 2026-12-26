#!/usr/bin/env python3
"""Independent exact fixed-point premultiplied photo resample oracle."""
import copy,hashlib,json,pathlib,statistics,subprocess,sys,time
from media_workspace_native import make_image,make_workspace
from scaled_preview_native import decode,rect

def axis(index,src,dst):
 q=max(0,min((src-1)*65536,((2*index+1)*src*65536)//(2*dst)-32768));lo,frac=divmod(q,65536);return lo,min(src-1,lo+1),frac

def linear(src,sw,sh,r,scale):
 W,H=128*scale,72*scale;out=bytearray(W*H*4);x0,y0=r['x']*scale,r['y']*scale;dw,dh=r['width']*scale,r['height']*scale;left=max(0,x0+r['crop_left']*scale);right=min(W,x0+dw-r['crop_right']*scale);top=max(0,y0+r['crop_top']*scale);bottom=min(H,y0+dh-r['crop_bottom']*scale)
 xs=[axis(x-x0,sw,dw) for x in range(left,right)]
 for y in range(top,bottom):
  yl,yh,ty=axis(y-y0,sh,dh)
  for x,(xl,xh,tx) in zip(range(left,right),xs):
   offsets=[(yl*sw+xl)*4,(yl*sw+xh)*4,(yh*sw+xl)*4,(yh*sw+xh)*4];weights=[(65536-tx)*(65536-ty),tx*(65536-ty),(65536-tx)*ty,tx*ty];premul=[src[o+3]*w for o,w in zip(offsets,weights)];den=sum(premul);a=(den+(1<<31))>>32;sa=(a*r['opacity_permille']+500)//1000
   if sa:
    out[(y*W+x)*4:(y*W+x+1)*4]=bytes([(sum(src[o+c]*v for o,v in zip(offsets,premul))+den//2)//den for c in range(3)]+[sa])
 return bytes(out)
def invoke(binary,obj,hd=False,program=False):
 command='compose-media-'+('scaled-' if hd else '')+('program' if program else 'preview')+'-stdin';return subprocess.run([binary,command],input=json.dumps(obj,separators=(',',':')).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
def pixels(res,hd,program=False):
 assert res.returncode==0,(res.returncode,res.stderr);return decode(res,1,program) if hd else bytes(json.loads(res.stdout)['rgba'])
if __name__=='__main__':
 B=str(pathlib.Path(sys.argv[1]).resolve());checks=[];report=[]
 for w,h,src,r in [(2,1,bytes([255,0,0,255,0,0,255,0]),rect(1,1,4,3)),(2,2,bytes([230,50,10,0,25,240,50,255,10,80,230,190,200,90,245,120]),rect(-2,3,97,61,2,4,3,1,643)),(320,180,make_image(320,180),rect(4,2,117,65,1,2,3,1,821))]:
  obj=make_workspace(w,h,src,r);asset=obj['workspace']['assets'][0];absent=pixels(invoke(B,obj,True),True);asset['sampling']='nearest';assert pixels(invoke(B,obj,True),True)==absent;checks.append('absent sampler exact explicit nearest');asset['sampling']='linear'
  for scale in [1,5]:
   expected=linear(src,w,h,r,scale);res=invoke(B,obj,scale==5);actual=pixels(res,scale==5);assert actual==expected,(w,h,scale,sum(a!=b for a,b in zip(actual,expected)));checks.append(f'exact independent linear {w}x{h} scale{scale}');report.append({'w':w,'h':h,'scale':scale,'sha256':hashlib.sha256(actual).hexdigest(),'bytes':len(actual)})
   if scale==5:
    assert pixels(invoke(B,obj,True,True),True,True)==expected;checks.append(f'exact immutable high Program {w}x{h}')
    if w==2 and h==1:assert all(actual[i+2]==0 for i in range(0,len(actual),4));checks.append('no hidden transparent blue fringe')
  assert actual!=absent;checks.append('explicit linear differs genuine native nearest')
  bad=copy.deepcopy(obj);bad['workspace']['assets'][0]['sampling']='cubic';res=invoke(B,bad);assert res.returncode!=0 and not res.stdout;checks.append('unknown filter rejects atomically')
 obj=make_workspace(320,180,make_image(320,180),rect(0,0,128,72));timing=[]
 for i in range(12):
  for mode in (['nearest','linear'] if i%2==0 else ['linear','nearest']):
   obj['workspace']['assets'][0]['sampling']=mode;start=time.perf_counter();r=invoke(B,obj,True);ms=(time.perf_counter()-start)*1000;got=pixels(r,True);timing.append({'mode':mode,'ms':ms,'sha256':hashlib.sha256(got).hexdigest()})
 for mode in ['nearest','linear']:assert len({x['sha256'] for x in timing if x['mode']==mode})==1
 checks.append('24 alternating exact repeat per-mode native output hashes')
 stats={mode:{'median_ms':statistics.median(x['ms'] for x in timing if x['mode']==mode),'p95_nearest_rank_ms':max(x['ms'] for x in timing if x['mode']==mode)} for mode in ['nearest','linear']};print(json.dumps({'passed':len(checks),'checks':checks,'records':report,'timing':timing,'summary':stats,'scope':'native actual Q16 premultiplied source sample centers/clipping/alpha, Linux process+import+IPC; not realtime/GPU'},indent=2))
