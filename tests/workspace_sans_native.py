#!/usr/bin/env python3
"""Independent integer scanline oracle from the exact licensed original glyph outlines."""
import copy,hashlib,json,pathlib,statistics,subprocess,sys,time
from functools import lru_cache
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'tools'))
from make_cueframe_sans import extract
@lru_cache(maxsize=2)
def metrics(weight):return extract('Regular' if weight==400 else 'Bold')
def oracle(text,font_size,weight,width,alignment,color,resolution=1):
 glyphs=metrics(weight);runs=[];advance=left=right=0
 for code in map(ord,text):
  row=glyphs[code];runs.append((advance,row));left=min(left,advance+row[1]);right=max(right,advance+row[3]);advance+=row[0]
 right=max(right,advance);spare=width*1000-(right-left)*font_size;assert spare>=0
 off=[0,spare//2,spare][alignment]-left*font_size;factor=font_size*8*resolution;base=1069*factor+(33000-1362*font_size)*4*resolution;width*=resolution;height=33*resolution;mask=[0]*(width*height)
 # Independent scanline crossing implementation, union sample bits at each glyph.
 for offset,row in runs:
  edges=[(x*factor+(off+offset*font_size)*8*resolution,base-y*factor,X*factor+(off+offset*font_size)*8*resolution,base-Y*factor) for x,y,X,Y in zip(row[5::4],row[6::4],row[7::4],row[8::4])]
  if not edges:continue
  xmin=max(0,min(min(x,X) for x,y,X,Y in edges)//8000);xmax=min(width,(max(max(x,X) for x,y,X,Y in edges)+7999)//8000)
  for yy in range(height*4):
   y=(yy*2+1)*1000;crossings=[]
   for x,a,X,b in edges:
    if a<=y<b:crossings.append((x*(b-a)+(X-x)*(y-a),b-a,1))
    if b<=y<a:crossings.append((X*(a-b)+(x-X)*(y-b),a-b,-1))
   if not crossings:continue
   for xx in range(xmin*4,xmax*4):
    x=(xx*2+1)*1000
    if sum(sign for num,den,sign in crossings if num>x*den):mask[(yy//4)*width+xx//4]|=1<<((yy%4)*4+xx%4)
 return bytes(v for m in mask for v in ([*color[:3],(color[3]*m.bit_count()+8)//16] if m and (color[3]*m.bit_count()+8)//16 else [0,0,0,0]))
def capsule(text,size,weight,width,align,color,layer_x=0,layer_y=0,canvas_width=None,canvas_height=33):
 rect={'x':layer_x,'y':layer_y,'width':width,'height':33,'crop_left':0,'crop_top':0,'crop_right':0,'crop_bottom':0,'opacity_permille':1000};source={'id':101,'source_kind':'text','gain_centidb':0,'muted':False};project={'schema_version':1,'scenes':[1],'sources':[source],'layers':[{'id':1,'scene':1,'source':101,'order':1,'rect':rect,'visible':True}],'preview':1};return {'canvas':{'width':canvas_width or width,'height':canvas_height},'bindings':[],'workspace':{'workspace_version':3,'import':{'expected_revision':0,'project':project},'assets':[],'texts':[{'id':101,'codes':list(map(ord,text)),'font_size':size,'weight':weight,'width':width,'alignment':align,'rgba':color}]}}
def run(binary,payload,program=False):
 return subprocess.run([str(binary),'compose-workspace-program-stdin' if program else 'compose-workspace-reference-stdin'],input=(payload if isinstance(payload,str) else json.dumps(payload,separators=(',',':'))).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
if __name__=='__main__':
 B=pathlib.Path(sys.argv[1]).resolve();checks=[];reports=[];lat=[];color=[227,177,70,231]
 cases=[('Cueframe',16,400,96,0),('Cueframe',16,700,96,0),('Cueframe',20,400,110,1),('Cueframe',12,400,96,2),('AV Wj',24,700,120,1),(' !"#$%&',12,400,110,0),("'()*+,-./",12,700,110,1),('0123456789',12,400,110,0),(':;<=>?@',12,700,110,2),('ABCDEFGH',14,400,110,0),('IJKLMNOP',14,700,110,1),('QRSTUVWX',12,400,110,2),('YZ[\\]^_`',12,700,110,0),('abcdefgh',12,400,110,1),('ijklmnop',12,700,110,2),('qrstuvwx',12,400,110,0),('yz{|}~',12,700,110,1)]
 for text,size,weight,width,align in cases:
  obj=capsule(text,size,weight,width,align,color);expected=oracle(text,size,weight,width,align,color);assert any(0<a<231 for a in expected[3::4]);start=time.perf_counter();r=run(B,obj);lat.append((time.perf_counter()-start)*1000);assert r.returncode==0,(text,r.stderr);actual=bytes(json.loads(r.stdout)['rgba']);assert actual==expected,(text,size,weight,width,align,sum(a!=b for a,b in zip(actual,expected)));checks.append('exact native '+repr(text));reports.append({'text':text,'size':size,'weight':weight,'width':width,'alignment':align,'sha256':hashlib.sha256(actual).hexdigest(),'bytes':len(actual)})
  if text=='Cueframe':
   prog=run(B,obj,True);assert prog.returncode==0 and bytes(json.loads(prog.stdout)['rgba'])==expected;checks.append('exact native Program '+str(size)+' '+str(weight))
 base=capsule('Cueframe',16,400,96,1,color)
 def refuse(label,mutate):
  o=copy.deepcopy(base);mutate(o);r=run(B,o);assert r.returncode!=0 and not r.stdout,label;checks.append(label)
 for name,field,value in [('non-ASCII','codes',[128]),('whitespace','codes',[32]),('too many','codes',[65]*21),('bad size','font_size',25),('bad weight','weight',500),('small box','width',4),('bad align','alignment',3),('transparent','rgba',[1,2,3,0]),('path','path','external.ttf'),('legacy confusion','scale',2)]:refuse(name,lambda x,f=field,v=value:x['workspace']['texts'][0].update({f:v}))
 refuse('v2 cannot smuggle outline',lambda x:x['workspace'].update(workspace_version=2));refuse('no substitute text binding',lambda x:x['bindings'].append({'id':101,'size':{'width':1,'height':1},'rgba':color}));r=run(B,json.dumps(base).replace('"weight": 400','"weight": 400, "weight": 700'));assert r.returncode!=0 and not r.stdout;checks.append('raw duplicate weight refused')
 report={'passed':len(checks),'checks':checks,'cases':reports,'actual_process_ms':{'count':len(lat),'median':statistics.median(lat),'p95_nearest_rank':sorted(lat)[-1],'scope':'single process startup, compose and JSON output cloud; no physical FPS'},'scope':'independent exact ASCII derived OFL outlines, native CPU 4x4 coverage and Program; no Unicode shaping or live'};print(json.dumps(report,indent=2))
