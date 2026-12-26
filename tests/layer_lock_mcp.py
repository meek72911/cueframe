#!/usr/bin/env python3
"""Actual typed layer lock, atomic edit and undo with independent MCP client."""
import asyncio,copy,json,os,pathlib
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator
from local_studio_mcp import rect,binding
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
async def main():
 async with stdio_client(StdioServerParameters(command=str(B),args=['mcp-local-studio'])) as streams:
  async with ClientSession(*streams) as c:
   await c.initialize();tools={t.name:t.inputSchema for t in (await c.list_tools()).tools};validators={k:Draft202012Validator(v) for k,v in tools.items()};[Draft202012Validator.check_schema(v) for v in tools.values()]
   async def call(k,args):
    validators[k].validate(args);r=await c.call_tool(k,args);assert not r.isError,(k,r);return json.loads(r.content[0].text)
   async def edit(rev,edits):return await call('draft_apply',dict(expected_revision=rev,edits=edits))
   async def locks():return (await call('draft_snapshot',dict(collection='locked_layers',offset=0,limit=16)))['items']
   async def render(target):return bytes((await call('local_studio_render',dict(target=target,canvas=dict(width=2,height=2),bindings=[binding(10,[0,0,255,255]),binding(11,[255,0,0,255])])) )['rgba'])
   setup=[dict(kind='add_scene',id=1),dict(kind='add_source',id=10,source_kind='image'),dict(kind='add_source',id=11,source_kind='image'),dict(kind='add_layer',id=20,scene=1,source=10,order=0,rect=rect(),visible=True),dict(kind='add_layer',id=21,scene=1,source=11,order=1,rect=rect(),visible=True),dict(kind='stage',id=1)]
   gate('legacy setup and exact v1 no locks',(await edit(0,setup))['accepted'] and (await call('project_export',{}))['schema_version']==1)
   gate('explicit initial Program take',(await call('local_program_take',dict(expected_revision=1,confirm_local=True)))['accepted']);old=await render('program')
   gate('native typed lock operation and exact snapshot',(await edit(2,[dict(kind='lock_layer',id=21,locked=True)]))['accepted'] and await locks()==[{'id':21}])
   cap=await call('project_export',{});gate('actual export schema3 with lock and explicit neutral grades',cap['schema_version']==3 and cap['locked_layers']==[21] and all(s['grade']=={'saturation':1000,'contrast':1000,'lift':1000} for s in cap['sources']));validators['project_import'].validate(dict(expected_revision=0,project=cap))
   for op in [dict(kind='geometry',id=21,rect=rect(1,0)),dict(kind='remove_layer',id=21),dict(kind='swap_order',first=20,second=21)]:
    gate('locked '+op['kind']+' refused atomically',(await edit(3,[dict(kind='visibility',id=20,visible=False),op]))['code']=='locked' and await call('project_export',{})==cap)
   gate('stale unlock refused',(await edit(2,[dict(kind='lock_layer',id=21,locked=False)]))['code']=='stale_revision')
   gate('missing lock layer refuses',(await edit(3,[dict(kind='lock_layer',id=999,locked=True)]))['code']=='missing')
   gate('explicit visibility allowed while locked',(await edit(3,[dict(kind='visibility',id=21,visible=False)]))['accepted'] and await render('preview')==bytes([0,0,255,255]*4) and await render('program')==old)
   gate('undo visibility keeps lock and frozen Program',(await call('draft_undo',dict(expected_revision=4)))['accepted'] and await locks()==[{'id':21}] and await render('preview')==old)
   gate('explicit ordered unlock and geometry accepted in one atomic batch',(await edit(5,[dict(kind='lock_layer',id=21,locked=False),dict(kind='geometry',id=21,rect=rect(1,0))]))['accepted'] and await locks()==[] and await render('preview')!=old and await render('program')==old)
   gate('undo restores lock and original geometry',(await call('draft_undo',dict(expected_revision=6)))['accepted'] and await locks()==[{'id':21}] and await render('preview')==old)
 async with stdio_client(StdioServerParameters(command=str(B),args=['mcp-draft'])) as streams:
  async with ClientSession(*streams) as c:
   await c.initialize()
   for bad in [dict(cap,locked_layers=[21,21]),dict(cap,locked_layers=[999]),dict(cap,schema_version=2),dict(cap,locked_layers=['21'])]:
    r=await c.call_tool('project_import',dict(expected_revision=0,project=bad));gate('invalid lock capsule rejected',r.isError or not json.loads(r.content[0].text)['accepted'])
   r=await c.call_tool('project_import',dict(expected_revision=0,project=cap));gate('fresh exact v3 lock import accepted',not r.isError and json.loads(r.content[0].text)['accepted'])
   r=await c.call_tool('project_export',{});gate('fresh exact lock roundtrip',not r.isError and json.loads(r.content[0].text)==cap)
   r=await c.call_tool('draft_apply',dict(expected_revision=1,edits=[dict(kind='geometry',id=21,rect=rect(1,0))]));gate('reopened lock native guard',not r.isError and json.loads(r.content[0].text)['code']=='locked')
   r=await c.call_tool('draft_undo',dict(expected_revision=1));gate('native undo import removes all locks',not r.isError and json.loads(r.content[0].text)['accepted'])
 print(json.dumps({'passed':len(checks),'checks':checks,'scope':'actual typed native MCP revision lock/undo/portable; no device/live'}))
if __name__=='__main__':asyncio.run(main())
