#!/usr/bin/env python3
"""Actual native strict outer metadata and project admission; not member render proof."""
import copy,hashlib,json,pathlib,subprocess,sys
B=str(pathlib.Path(sys.argv[1]).resolve());checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
def req(c):
 return subprocess.run([B,'validate-collection-stdin'],input=(c if isinstance(c,bytes) else c.encode() if isinstance(c,str) else json.dumps(c,separators=(',',':')).encode()),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
def accept(c,n):
 r=req(c);assert r.returncode==0,(r.returncode,r.stderr);v=json.loads(r.stdout);return v['scope']=='collection_project_metadata_only' and v['entries']==n and v['all_projects_admitted'] is True and v['render_validated'] is False and v['external_effects'] is False
def refuse(label,c):
 r=req(c);gate(label,r.returncode!=0 and not r.stdout)
p={'schema_version':1,'scenes':[1],'sources':[],'layers':[],'preview':1}
v3=dict(p,schema_version=3,locked_layers=[])
workspace={'workspace_version':4,'import':{'expected_revision':0,'project':v3},'assets':[],'text_mode':'none','texts':[]}
def payload(entries):return {'collection_version':1,'entries':entries}
def entry(i,name,raw):return {'id':i,'name':name,'workspace_raw':raw}
raw=json.dumps(p,indent=1);c=payload([entry(1,'Scene A',raw),entry(2,'Scene B',json.dumps(v3)),entry(3,'V4 Metadata',json.dumps(workspace))]);gate('empty list admitted metadata only',accept(payload([]),0));gate('v1, v3, and structural v4 metadata admitted explicitly not render',accept(c,3));gate('exact escaped original raw byte count',json.loads(req(c).stdout)['raw_workspace_bytes']==sum(len(e['workspace_raw'].encode()) for e in c['entries']))
for field,v in [('id',0),('id',1_000_000_001),('id',True),('name',' A'),('name','A '),('name','x/y'),('name','A'*49),('name','é'),('name','---'),('workspace_raw',''),('workspace_raw','not json'),('workspace_raw',raw[:-1]+',"preview":2}'),('workspace_raw',json.dumps(dict(p,preview=2))),('workspace_raw',json.dumps(dict(p,program=1))),('path','synthetic')]:
 bad=copy.deepcopy(c);bad['entries'][0][field]=v;refuse('invalid '+field+' '+str(v)[:24],bad)
bad=copy.deepcopy(c);bad['entries'][1]['id']=1;refuse('duplicate ID',bad)
bad=copy.deepcopy(c);bad['entries'][1]['name']='scene a';refuse('case insensitive duplicate name',bad)
bad=copy.deepcopy(c);bad['entries'] +=[entry(4,'D',raw),entry(5,'E',raw)];refuse('fifth entry',bad)
refuse('duplicate outer key',json.dumps(c).replace('"collection_version": 1','"collection_version": 1,"collection_version":1'))
refuse('duplicate member field',json.dumps(c).replace('"id": 1','"id":1,"id":1',1))
refuse('oversize legacy member',payload([entry(1,'A',raw+' '*16385)]))
refuse('aggregate >1MiB',b' '*1_048_577)
refuse('unknown root',dict(c,path='synthetic'))
print(json.dumps({'passed':len(checks),'checks':checks,'scope':'actual native collection metadata/project admission only; member render separate'},indent=2))
