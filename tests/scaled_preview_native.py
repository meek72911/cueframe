#!/usr/bin/env python3
"""Exact independent scaled geometry and native outline raster; fixed raw transport proof."""
import hashlib,json,pathlib,statistics,subprocess,sys,time,copy,struct
W,H=640,360;S=5

def request(binary,obj,program=False,workspace=True):
 cmd=f'compose-scaled-{"workspace" if workspace else "project"}-{"program" if program else "preview"}-stdin';raw=obj if isinstance(obj,str) else json.dumps(obj,separators=(',',':'))
 return subprocess.run([binary,cmd],input=raw.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
def decode(r,scene,program=False):
 assert r.returncode==0,(r.returncode,r.stderr);assert len(r.stdout)==18+W*H*4;assert r.stdout[:10]==b'CFRG'+bytes([1,int(program)])+struct.pack('<HH',W,H);assert int.from_bytes(r.stdout[10:18],'little')==scene;return r.stdout[18:]
def composite(src,sw,sh,target,r,scale=S):
 x0=r['x']*scale;y0=r['y']*scale;dw=r['width']*scale;dh=r['height']*scale
 for y in range(max(0,y0+r['crop_top']*scale),min(H,y0+dh-r['crop_bottom']*scale)):
  sy=(y-y0)*sh//dh
  for x in range(max(0,x0+r['crop_left']*scale),min(W,x0+dw-r['crop_right']*scale)):
   sx=(x-x0)*sw//dw;si=(sy*sw+sx)*4;di=(y*W+x)*4;sa=(src[si+3]*r['opacity_permille']+500)//1000;da=target[di+3]
   if not sa:continue
   if sa==255 or da==0:target[di:di+4]=bytes([*src[si:si+3],sa]);continue
   den=sa*255+da*(255-sa)
   for k in range(3):target[di+k]=(src[si+k]*sa*255+target[di+k]*da*(255-sa)+den//2)//den
   target[di+3]=(den+127)//255
 return target

def rect(x,y,w,h,cl=0,ct=0,cr=0,cb=0,opacity=1000):return {'x':x,'y':y,'width':w,'height':h,'crop_left':cl,'crop_top':ct,'crop_right':cr,'crop_bottom':cb,'opacity_permille':opacity}
def source(i):return {'id':i,'source_kind':'image','gain_centidb':0,'muted':False}
if __name__=='__main__':
 # The standalone Linux RSS benchmark alone needs the Unix resource module.
 import resource
 from workspace_sans_native import oracle,capsule,run
 B=str(pathlib.Path(sys.argv[1]).resolve());checks=[];records=[];lat=[]
 pixels=bytes([230,10,30,255,30,220,55,140,100,230,255,248,245,210,9,64]);pixels2=bytes([40,90,220,255,200,120,30,100,60,120,80,90,50,220,170,0]);r1=rect(-2,2,87,61,1,2,3,4);r2=rect(33,24,23,29,2,0,3,1,637);project={'schema_version':1,'scenes':[5],'sources':[source(1),source(2)],'layers':[{'id':1,'scene':5,'source':1,'order':9,'rect':r1,'visible':True},{'id':2,'scene':5,'source':2,'order':15,'rect':r2,'visible':True}],'preview':5};obj={'canvas':{'width':128,'height':72},'bindings':[{'id':1,'size':{'width':2,'height':2},'rgba':list(pixels)},{'id':2,'size':{'width':2,'height':2},'rgba':list(pixels2)}],'import':{'expected_revision':0,'project':project}};expected=bytes(composite(pixels2,2,2,composite(pixels,2,2,bytearray(W*H*4),r1),r2));
 for program in [False,True]:
  got=decode(request(B,obj,program,False),5,program);assert got==expected;checks.append('exact native scaled image/crop/negative position/alpha/painter '+str(program));records.append({'kind':'image','program':program,'sha256':hashlib.sha256(got).hexdigest(),'bytes':len(got)})
 legacy=subprocess.run([B,'compose-project-reference-stdin'],input=json.dumps(obj).encode(),stdout=subprocess.PIPE,check=True);old=bytes(json.loads(legacy.stdout)['rgba']);assert len(old)==128*72*4;checks.append('legacy128 still native output')
 upscaled=bytes(old[((y//S)*128+x//S)*4+k] for y in range(H) for x in range(W) for k in range(4));assert upscaled!=expected;checks.append('nonintegral source geometry genuinely rerendered at target')
 text=capsule('Live now',20,700,96,2,[240,199,91,255],4,4,128,72);outline=oracle('Live now',20,700,96,2,[240,199,91,255],S);rr=text['workspace']['import']['project']['layers'][0]['rect'];text_expected=bytes(composite(outline,96*S,33*S,bytearray(W*H*4),rr));assert len(set(text_expected[3::4]))>8
 for program in [False,True]:
  out=decode(request(B,text,program),1,program);assert out==text_expected,(program,sum(a!=b for a,b in zip(out,text_expected)));checks.append('actual native target-resolution outline parity '+str(program));records.append({'kind':'text','program':program,'sha256':hashlib.sha256(out).hexdigest(),'bytes':len(out)})
 old=bytes(json.loads(run(B,text).stdout)['rgba']);upscaled=bytes(old[((y//5)*128+x//5)*4+k] for y in range(H) for x in range(W) for k in range(4));assert upscaled!=text_expected and sum(a!=b for a,b in zip(upscaled,text_expected))>1000;checks.append('native outline not nearest upscaled low reference')
 # Preserve exact original 128 coordinate model. Invalid target shape/duplicate/extra refused.
 for name,mut in [('non-reference width',lambda x:x['canvas'].update(width=127)),('non-reference height',lambda x:x['canvas'].update(height=73)),('wrong workspace version',lambda x:x['workspace'].update(workspace_version=4)),('excess source width',lambda x:x['workspace']['texts'][0].update(width=121)),('unknown field',lambda x:x.update(target_width=640))]:
  bad=copy.deepcopy(text);mut(bad);r=request(B,bad);assert r.returncode!=0 and not r.stdout,name;checks.append(name)
 raw=json.dumps(text).replace('"weight": 700','"weight": 700, "weight": 400');r=request(B,raw);assert r.returncode!=0 and not r.stdout;checks.append('duplicate refused no partial raw frame')
 for _ in range(10):
  start=time.perf_counter();r=request(B,text);lat.append((time.perf_counter()-start)*1000);assert decode(r,1)==text_expected
 checks.append('10 repeated exact native output')
 report={'passed':len(checks),'checks':checks,'records':records,'native640_process_ms':{'count':len(lat),'median':statistics.median(lat),'p95_nearest_rank':sorted(lat)[-1],'max_child_rss_kib':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'scope':'actual Linux process startup, typed import, composition/raster and raw IPC, not display FPS'},'raw_bytes':18+W*H*4,'scope':'actual 640x360 CPU native re-render with fixed 128x72 coordinates, no device/live/Windows'};print(json.dumps(report,indent=2))
