#!/usr/bin/env python3
"""Independent typed source matte and compositing oracle, no camera input."""
import copy,hashlib,json,pathlib,sys
from media_workspace_native import make_workspace,low_composite
from media_linear_native import linear,invoke,pixels
from scaled_preview_native import composite,rect,W,H
def matte(src,k):
 c=1 if k['channel']=='green' else 2;o=3-c;t,s=k['threshold'],k['softness'];result=bytearray()
 for i in range(0,len(src),4):
  rgba=list(src[i:i+4]);d=max(0,rgba[c]-max(rgba[0],rgba[o]));keep=max(0,min(s,t+s-d));alpha=(rgba[3]*keep+s//2)//s
  if not alpha:result+=b'\0'*4;continue
  rgba[c]-=(d*(s-keep)*k['spill_permille']+s*500)//(s*1000);rgba[3]=alpha;result+=bytes(rgba)
 return bytes(result)
if __name__=='__main__':
 B=str(pathlib.Path(sys.argv[1]).resolve());checks=[];records=[]
 source=bytes([20,200,20,255,60,120,60,255,20,40,60,255,20,200,20,0,60,120,60,128,20,20,220,255])
 default={'channel':'green','threshold':40,'softness':40,'spill_permille':1000}
 r=rect(-1,3,117,65,2,3,4,2,873)
 for k in [default,dict(default,spill_permille=0),dict(default,channel='blue'),dict(default,threshold=254,softness=1)]:
  for mode in ['nearest','linear']:
   obj=make_workspace(3,2,source,r);obj['workspace']['assets'][0].update(sampling=mode,chroma=k);keyed=matte(source,k)
   for hd in [False,True]:
    expected=linear(keyed,3,2,r,5 if hd else 1) if mode=='linear' else bytes(composite(keyed,3,2,bytearray(W*H*4),r)) if hd else low_composite(keyed,3,2,r)
    got=pixels(invoke(B,obj,hd),hd);assert got==expected,(k,mode,hd);checks.append('exact native matte and resample '+str((k,mode,hd)));records.append({'key':k,'mode':mode,'hd':hd,'digest':hashlib.sha256(got).hexdigest()})
    if hd:assert pixels(invoke(B,obj,hd,True),hd,True)==expected;checks.append('exact native Program matte')
 obj=make_workspace(3,2,source,r);asset=obj['workspace']['assets'][0];asset.update(sampling='linear',chroma=default)
 # Opaque blue reference backdrop behind keyed photo. Independent source-over
 bg=[24,43,100,255];project=obj['workspace']['import']['project'];project['sources'].append({'id':42,'source_kind':'image','gain_centidb':0,'muted':False});project['layers'].append({'id':2,'scene':1,'source':42,'order':0,'rect':rect(0,0,128,72),'visible':True});obj['bindings'].append({'id':42,'size':{'width':1,'height':1},'rgba':bg})
 fg=linear(matte(source,default),3,2,r,5);expected=bytes(composite(fg,W,H,bytearray(bytes(bg)*(W*H)),rect(0,0,128,72)))
 assert pixels(invoke(B,obj,True),True)==expected;checks.append('actual high foreground key composited over independent opaque background')
 for field,value in [('channel','red'),('threshold',0),('threshold',256),('softness',0),('softness',216),('spill_permille',1001),('unknown',0)]:
  bad=copy.deepcopy(obj);bad['workspace']['assets'][0]['chroma'][field]=value;res=invoke(B,bad,True);assert res.returncode!=0 and not res.stdout,(field,value);checks.append('atomic invalid '+field)
 print(json.dumps({'passed':len(checks),'checks':checks,'records':records,'scope':'actual native still-image green/blue dominance soft matte and spill suppression, no capture/live/Windows'},indent=2))
