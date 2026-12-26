#!/usr/bin/env python3
"""Independent Pillow pixel remap and geometric containment oracle."""
import copy,hashlib,json,pathlib,sys
from PIL import Image
from media_workspace_native import make_workspace,low_composite
from media_linear_native import linear,invoke,pixels
from scaled_preview_native import composite,rect,W,H
from chroma_native import matte
def orient(src,w,h,o):
 im=Image.frombytes('RGBA',(w,h),src)
 turn=[None,Image.Transpose.ROTATE_270,Image.Transpose.ROTATE_180,Image.Transpose.ROTATE_90][o['quarter_turns']]
 if turn is not None:im=im.transpose(turn)
 if o['flip_x']:im=im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
 if o['flip_y']:im=im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
 return im.tobytes(),im.width,im.height
def fit(r,w,h):
 bw,bh=r['width'],r['height']
 if bw*h<=bh*w:fw,fh=bw,max(1,(bw*h+w//2)//w)
 else:fw,fh=max(1,(bh*w+h//2)//h),bh
 left,top=(bw-fw)//2,(bh-fh)//2;x,y=r['x']+left,r['y']+top
 cl=max(r['crop_left'],left)-left;ct=max(r['crop_top'],top)-top;right=min(bw-r['crop_right'],left+fw);bottom=min(bh-r['crop_bottom'],top+fh)
 if right<=left+cl or bottom<=top+ct:return None
 return rect(x,y,fw,fh,cl,ct,left+fw-right,top+fh-bottom,r['opacity_permille'])
def expected(src,w,h,r,o,mode,scale):
 raw,ow,oh=orient(src,w,h,o);rr=fit(r,ow,oh)
 if rr is None:return bytes(128*72*scale*scale*4)
 return linear(raw,ow,oh,rr,scale) if mode=='linear' else bytes(composite(raw,ow,oh,bytearray(W*H*4),rr)) if scale==5 else low_composite(raw,ow,oh,rr)
if __name__=='__main__':
 B=str(pathlib.Path(sys.argv[1]).resolve());checks=[];records=[]
 src=bytes([20,200,20,255,60,120,60,255,20,40,60,255,90,100,30,94,60,120,60,128,20,20,220,255])
 r=rect(-1,2,116,63,2,1,5,7,812)
 for q in range(4):
  for x in [False,True]:
   for y in [False,True]:
    o={'quarter_turns':q,'flip_x':x,'flip_y':y,'fit':'contain'}
    for mode in ['nearest','linear']:
     obj=make_workspace(3,2,src,r);obj['workspace']['assets'][0].update(sampling=mode,orientation=o)
     for scale in [1,5]:
      got=pixels(invoke(B,obj,scale==5),scale==5);exp=expected(src,3,2,r,o,mode,scale);assert got==exp,(q,x,y,mode,scale,sum(a!=b for a,b in zip(got,exp)));checks.append(str((q,x,y,mode,scale)));records.append({'turns':q,'fx':x,'fy':y,'mode':mode,'scale':scale,'hash':hashlib.sha256(got).hexdigest()})
 o={'quarter_turns':1,'flip_x':True,'flip_y':False,'fit':'contain'};k={'channel':'green','threshold':40,'softness':40,'spill_permille':1000};obj=make_workspace(3,2,src,r);obj['workspace']['assets'][0].update(sampling='linear',orientation=o,chroma=k)
 exp=expected(matte(src,k),3,2,r,o,'linear',5);assert pixels(invoke(B,obj,True,True),True,True)==exp;checks.append('exact native combined chroma then orientation and immutable Program')
 obj['workspace']['import']['project']['layers'][0]['rect']=rect(0,0,100,60,90,0,0,0);assert pixels(invoke(B,obj,True),True)==bytes(W*H*4);checks.append('fully clipped contained source draws none')
 for f,v in [('quarter_turns',4),('flip_x',1),('flip_y','false'),('fit','stretch'),('unknown',0)]:
  bad=copy.deepcopy(obj);bad['workspace']['assets'][0]['orientation'][f]=v;res=invoke(B,bad,True);assert res.returncode!=0 and not res.stdout;checks.append('invalid '+f)
 print(json.dumps({'passed':len(checks),'checks':checks,'records':records,'scope':'actual native local still orientation + aspect contain, independent Pillow pixel remap, no capture/live/Windows'},indent=2))
