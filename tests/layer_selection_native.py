#!/usr/bin/env python3
"""Bounded native Blood selection transaction CLI, typed refusals and reversible positions."""
import copy,json,pathlib,subprocess,sys
B=pathlib.Path(sys.argv[1]).resolve();checks=[]
def gate(n,ok):assert ok,n;checks.append(n)
def rect(x,y,w,h,op=1000):return dict(x=x,y=y,width=w,height=h,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=op)
def source(id):return dict(id=id,source_kind='image',gain_centidb=0,muted=False)
def layer(id,scene,x,y,order):return dict(id=id,scene=scene,source=10,order=order,rect=rect(x,y,32,24),visible=True)
p=dict(schema_version=1,scenes=[1,2],sources=[source(10)],layers=[layer(20,1,0,0,0),layer(21,1,82,42,1),layer(22,2,0,0,0)],preview=1)
def request(proj=p,ids=(20,21),dx=4,dy=-3,scene=1,rev=0):return dict(import_=dict(expected_revision=rev,project=proj),scene=scene,ids=list(ids),dx=dx,dy=dy)
def call(v):
 if isinstance(v,dict):v=dict(v);v['import']=v.pop('import_');v=json.dumps(v,separators=(',',':'))
 r=subprocess.run([str(B),'move-layer-selection-stdin'],input=v.encode(),capture_output=True,timeout=10);return r.returncode,json.loads(r.stdout) if r.stdout else None
def refusal(label,req,code):
 rc,r=call(req);gate(label,rc==0 and r==dict(ok=False,scope='layer_selection_move',code=code,positions=[]))
rc,r=call(request());gate('valid selection exactly translated in native order',rc==0 and r==dict(ok=True,scope='layer_selection_move',code='applied',positions=[dict(id=20,x=4,y=-3),dict(id=21,x=86,y=39)]));moved=copy.deepcopy(p)
for row in r['positions']:
 for l in moved['layers']:
  if l['id']==row['id']:l['rect'].update(x=row['x'],y=row['y'])
rc,back=call(request(moved,dx=-4,dy=3));gate('inverse native selection restores original exact positions',rc==0 and back['positions']==[dict(id=20,x=0,y=0),dict(id=21,x=82,y=42)])
for label,req,code in [('duplicate',request(ids=(20,20)),'duplicate'),('missing',request(ids=(20,99)),'missing'),('cross-scene',request(ids=(20,22)),'invalid'),('wrong-scene',request(scene=2),'invalid'),('one',request(ids=(20,)),'invalid'),('empty',request(ids=()),'invalid'),('zero delta',request(dx=0,dy=0),'invalid'),('late bounds overflow',request(dx=16384,dy=0),'invalid'),('delta too large',request(dx=16385,dy=0),'invalid')]:refusal(label,req,code)
locked=copy.deepcopy(p);locked['schema_version']=3;locked['locked_layers']=[21]
for s in locked['sources']:s['grade']=dict(saturation=1000,contrast=1000,lift=1000)
refusal('late locked member refuses entire batch',request(locked),'locked')
other=copy.deepcopy(locked);other['locked_layers']=[22];rc,v=call(request(other,ids=(21,20)));gate('other scene locked layer does not affect same-scene selection',rc==0 and v['ok'] and [x['id'] for x in v['positions']]==[21,20]);gate('import revision must be zero',call(request(rev=1))[0]!=0)
raw=request();raw['import']=raw.pop('import_');wire=json.dumps(raw,separators=(',',':'));gate('duplicate field refused before normalization',call(wire.replace('"dx":4','"dx":4,"dx":8'))[0]!=0);gate('unknown fields refused',call(wire.replace('"dx":4','"dx":4,"file":"forbidden"'))[0]!=0);gate('overcap refused',call(wire+' '*24576)[0]!=0);gate('17 IDs refused',call(request(ids=range(1,18)))[0]!=0);gate('fractional delta refused',call(wire.replace('"dx":4','"dx":4.5'))[0]!=0);gate('duplicate project source ID refused',call(wire.replace('"sources":[','"sources":[{"id":10,"source_kind":"image","gain_centidb":0,"muted":false},'))[0]!=0);gate('unchanged original repeat after invalid cases',call(request())[1]==r)
print(json.dumps({'passed':len(checks),'checks':checks,'scope':'native bounded Blood project selection transaction, no persistence, capture or live'}))
