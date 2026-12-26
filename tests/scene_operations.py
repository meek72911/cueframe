#!/usr/bin/env python3
"""Actual official MCP SDK -> Blood typed atomic scene operations -> exact native pixels."""
import asyncio,copy,hashlib,json,os,pathlib,subprocess
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve(); checks=[]
def gate(name,ok):assert ok,name;checks.append(name)
def unpack(r):assert not r.isError;return json.loads(r.content[0].text)
def rect():return dict(x=0,y=0,width=2,height=2,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=1000)
def add_layer(id,scene,source,order):return dict(kind='add_layer',id=id,scene=scene,source=source,order=order,rect=rect(),visible=True)
def rgba(i,col):return dict(id=i,size=dict(width=1,height=1),rgba=col)
def render(project,bindings):
 request=dict(canvas=dict(width=2,height=2),bindings=bindings,import_=dict(expected_revision=0,project=project));request['import']=request.pop('import_');raw=json.dumps(request,separators=(',',':')).encode();r=subprocess.run([str(B),'compose-project-reference-stdin'],input=raw,capture_output=True,timeout=10);assert r.returncode==0,r.stderr;return bytes(json.loads(r.stdout)['rgba'])
async def main():
 async with stdio_client(StdioServerParameters(command=str(B),args=['mcp-draft'])) as streams:
  async with ClientSession(*streams) as c:
   await c.initialize();tools={x.name:x for x in (await c.list_tools()).tools};schema=tools['draft_apply'].inputSchema;Draft202012Validator.check_schema(schema);validator=Draft202012Validator(schema)
   async def apply(rev,edits,want='applied'):
    args=dict(expected_revision=rev,edits=edits);validator.validate(args);r=unpack(await c.call_tool('draft_apply',args));gate('operation '+want,r['code']==want and r['accepted']==(want=='applied'));return r
   async def project():return unpack(await c.call_tool('project_export',{}))
   base=[dict(kind='add_scene',id=i) for i in [1,2]]+[dict(kind='add_source',id=i,source_kind='image') for i in [10,11]]+[add_layer(20,1,10,5),add_layer(21,1,11,10),add_layer(22,2,10,5),dict(kind='stage',id=1)]
   await apply(0,base);initial=await project();blue=[0,0,255,255];red=[255,0,0,255];bind=[rgba(10,blue),rgba(11,red)];before=render(initial,bind);gate('initial painter order exact',before==bytes(red*4))
   await apply(1,[dict(kind='remove_source',id=10)],'invalid');gate('referenced source retained',await project()==initial)
   await apply(1,[dict(kind='remove_scene',id=1)],'invalid');await apply(1,[dict(kind='remove_scene',id=2)],'invalid');await apply(1,[dict(kind='swap_order',first=20,second=22)],'invalid');gate('cross-scene and occupied scene intact',await project()==initial)
   await apply(0,[dict(kind='remove_layer',id=20)],'stale_revision');gate('stale rejection intact',await project()==initial)
   await apply(1,[dict(kind='swap_order',first=20,second=21),dict(kind='remove_source',id=10)],'invalid');gate('invalid batch rolled back exactly',await project()==initial)
   await apply(1,[dict(kind='swap_order',first=20,second=21)]);swapped=await project();gate('painter order typed swap',[(l['id'],l['order']) for l in swapped['layers']]==[(20,10),(21,5),(22,5)]);gate('native painter order exact',render(swapped,bind)==bytes(blue*4))
   await apply(2,[dict(kind='remove_layer',id=20),dict(kind='remove_source',id=10)],'invalid');gate('shared source preserves other-scene ref',await project()==swapped)
   remove=[dict(kind='remove_layer',id=20),dict(kind='remove_layer',id=22),dict(kind='remove_scene',id=2),dict(kind='remove_source',id=10)]
   await apply(2,remove);removed=await project();gate('explicit removals only',removed['scenes']==[1] and [s['id'] for s in removed['sources']]==[11] and [l['id'] for l in removed['layers']]==[21]);gate('native removal exact',render(removed,[rgba(11,red)])==bytes(red*4))
   undo=unpack(await c.call_tool('draft_undo',dict(expected_revision=3)));gate('undo accepted',undo['accepted']);gate('undo exact snapshot',await project()==swapped)
   for bad in [dict(kind='remove_layer',id=20,path='file'),dict(kind='swap_order',first=20,second=21,confirmed=True),dict(kind='take')]:
    v=dict(expected_revision=4,edits=[bad]);gate('schema refuses capability expansion',not validator.is_valid(v));r=await c.call_tool('draft_apply',v);gate('implementation refuses capability expansion',r.isError)
   gate('MCP still no take/external action',all('take' not in k and 'live' not in k for k in tools));gate('malformed edits preserve exact capsule',await project()==swapped)
 print(json.dumps({'passed':len(checks),'checks':checks,'scope':'isolated official MCP draft and native synthetic pixel oracle; no live or disk effects','before_sha256':hashlib.sha256(before).hexdigest(),'swapped_sha256':hashlib.sha256(bytes(blue*4)).hexdigest()}))
if __name__=='__main__':asyncio.run(main())
