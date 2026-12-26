#!/usr/bin/env python3
"""Actual native compact canonical base64 media workspace and exact high image pixels."""
import base64,copy,hashlib,json,pathlib,subprocess,sys,time
from scaled_preview_native import composite,W,H,rect,decode
from workspace_sans_native import oracle
B=pathlib.Path(sys.argv[1]).resolve() if __name__=='__main__' else None

def make_image(w,h):return bytes(v for y in range(h) for x in range(w) for v in ((x*9+y*5)%256,(x*3+y*11)%256,(x*7+y*13)%256,255 if (x+y)%7 else 128))
def make_workspace(w,h,raw,layer=None):
 project={'schema_version':1,'scenes':[1],'sources':[{'id':100,'source_kind':'image','gain_centidb':0,'muted':False}],'layers':[{'id':1,'scene':1,'source':100,'order':1,'rect':layer or rect(4,4,120,64),'visible':True}],'preview':1};return {'canvas':{'width':128,'height':72},'bindings':[],'workspace':{'workspace_version':4,'import':{'expected_revision':0,'project':project},'assets':[{'id':100,'size':{'width':w,'height':h},'rgba_b64':base64.b64encode(raw).decode()}],'text_mode':'none','texts':[]}}
def call(obj,high=False,program=False,command=None):
 cmd=command or ('compose-media-'+('scaled-' if high else '')+('program' if program else 'preview')+'-stdin');return subprocess.run([B,cmd],input=(obj if isinstance(obj,str) else json.dumps(obj,separators=(',',':'))).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
def low_composite(src,sw,sh,r):
 out=bytearray(128*72*4);x0,y0=r['x'],r['y'];dw,dh=r['width'],r['height'];
 for y in range(max(0,y0+r['crop_top']),min(72,y0+dh-r['crop_bottom'])):
  for x in range(max(0,x0+r['crop_left']),min(128,x0+dw-r['crop_right'])):
   si=((y-y0)*sh//dh*sw+(x-x0)*sw//dw)*4;di=(y*128+x)*4;aa=(src[si+3]*r['opacity_permille']+500)//1000
   if aa:out[di:di+4]=bytes([*src[si:si+3],aa])
 return bytes(out)
if __name__=='__main__':
 checks=[];raw=make_image(320,180);r=rect(-2,3,120,64,2,3,4,2,821);obj=make_workspace(320,180,raw,r);low=low_composite(raw,320,180,r);high=bytes(composite(raw,320,180,bytearray(W*H*4),r));records=[]
 for program in [False,True]:
  for hd in [False,True]:
   start=time.perf_counter();res=call(obj,hd,program);elapsed=(time.perf_counter()-start)*1000;assert res.returncode==0,(res.returncode,res.stderr);got=decode(res,1,program) if hd else bytes(json.loads(res.stdout)['rgba']);assert got==(high if hd else low),(hd,program,sum(a!=b for a,b in zip(got,high if hd else low)));checks.append(f'exact native 320x180 source {hd}/{program}');records.append({'hd':hd,'program':program,'process_ipc_ms':elapsed,'sha256':hashlib.sha256(got).hexdigest(),'bytes':len(got)})
 combined=copy.deepcopy(obj);w=combined['workspace'];w['text_mode']='sans';w['texts']=[{'id':101,'codes':list(map(ord,'Studio')),'font_size':16,'weight':700,'width':96,'alignment':1,'rgba':[255,255,255,255]}];w['import']['project']['sources'].append({'id':101,'source_kind':'text','gain_centidb':0,'muted':False});tr=rect(12,20,96,33);w['import']['project']['layers'].append({'id':2,'scene':1,'source':101,'order':2,'rect':tr,'visible':True});tex=oracle('Studio',16,700,96,1,[255,255,255,255],5);assert decode(call(combined,True),1)==bytes(composite(tex,480,165,bytearray(high),tr));checks.append('actual v4 image plus native high outline exact alpha painter')
 small=make_workspace(1,1,bytes([1,2,3,255]));assert call(small).returncode==0;checks.append('canonical padding compact valid');
 def refuse(label,mutate,base=small):
  o=copy.deepcopy(base);mutate(o);r=call(o);assert r.returncode!=0 and not r.stdout,(label,r.returncode,r.stderr);checks.append(label)
 for label,field,value in [('bad alphabet','rgba_b64','AQID_w=='),('noncanonical tail','rgba_b64','AQID/x=='),('bad padding','rgba_b64','AQID/w=A'),('whitespace','rgba_b64','AQID /w=='),('extra encoded byte','rgba_b64','AQID/wAA'),('short','rgba_b64','AQID'),('data URL','rgba_b64','data:image/png;base64,AQID/w=='),('external path','path','private.png'),('old array','rgba',[1,2,3,255])]:refuse(label,lambda o,f=field,v=value:o['workspace']['assets'][0].update({f:v}))
 refuse('excess width',lambda o:o['workspace']['assets'][0]['size'].update(width=321));refuse('excess pixels',lambda o:o['workspace']['assets'][0]['size'].update(width=320,height=320));refuse('unknown text mode',lambda o:o['workspace'].update(text_mode='invalid'));refuse('no asset',lambda o:o['workspace'].update(assets=[]));refuse('duplicate asset',lambda o:o['workspace']['assets'].append(o['workspace']['assets'][0]));refuse('wrong source kind',lambda o:o['workspace']['import']['project']['sources'][0].update(source_kind='text'));refuse('source substitute',lambda o:o['bindings'].append({'id':100,'size':{'width':1,'height':1},'rgba':[1,2,3,255]}));refuse('non reference canvas',lambda o:o['canvas'].update(width=127));
 escaped=json.dumps(small).replace('AQID/w==','\\u0041QID/w==');assert call(escaped).returncode!=0;checks.append('escaped canonical base64 refused');duplicate=json.dumps(small).replace('"rgba_b64":','"rgba_b64":"AQID/w==","rgba_b64":');assert call(duplicate).returncode!=0;checks.append('duplicate key refused');assert call(small,command='compose-workspace-reference-stdin').returncode!=0 and call(obj,command='compose-workspace-reference-stdin').returncode!=0;checks.append('legacy routes reject media v4 and large input')
 report={'passed':len(checks),'checks':checks,'input_bytes':len(json.dumps(obj,separators=(',',':')).encode()),'actual_asset_bytes':len(raw),'records':records,'scope':'actual native strict compact media asset with exact source RGBA and 128/640 composition; no external image path/device/live'};print(json.dumps(report,indent=2))
