#!/usr/bin/env python3
"""Typed local agent source grade, revision guard, v2 import and frozen source descriptors."""
import asyncio,json,os,pathlib
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();checks=[]
def gate(label,value):assert value,label;checks.append(label)
def unpack(r):assert not r.isError;return json.loads(r.content[0].text)
async def main():
 gray={'saturation':0,'contrast':1000,'lift':1000};rect={'x':0,'y':0,'width':1,'height':1,'crop_left':0,'crop_top':0,'crop_right':0,'crop_bottom':0,'opacity_permille':1000}
 binding={'id':10,'size':{'width':1,'height':1},'rgba':[255,0,0,255]}
 params=StdioServerParameters(command=str(B),args=['mcp-local-studio'])
 async with stdio_client(params) as st:
  async with ClientSession(*st) as c:
   await c.initialize();tools={t.name:Draft202012Validator(t.inputSchema) for t in (await c.list_tools()).tools};[Draft202012Validator.check_schema(t.schema) for t in tools.values()]
   async def call(name,a):tools[name].validate(a);return unpack(await c.call_tool(name,a))
   async def edit(rev,edits):return await call('draft_apply',{'expected_revision':rev,'edits':edits})
   async def render(which):return (await call('local_studio_render',{'target':which,'canvas':{'width':1,'height':1},'bindings':[binding]}))['rgba']
   gate('typed initial scene',(await edit(0,[{'kind':'add_scene','id':1},{'kind':'add_source','id':10,'source_kind':'image'},{'kind':'add_source','id':13,'source_kind':'microphone'},{'kind':'add_layer','id':1,'scene':1,'source':10,'order':0,'rect':rect,'visible':True},{'kind':'stage','id':1}]))['accepted']);gate('original red preview',await render('preview')==[255,0,0,255]);gate('take original',(await call('local_program_take',{'expected_revision':1,'confirm_local':True}))['accepted']);grade={'kind':'source_grade','id':10,'grade':gray};gate('stale revision refused',(await edit(1,[grade]))['code']=='stale_revision');gate('audio-only grade batch refused',(await edit(2,[grade,{'kind':'source_grade','id':13,'grade':gray}]))['code']=='invalid');gate('invalid batch atomic',await render('preview')==[255,0,0,255]);gate('real typed source grade accepted',(await edit(2,[grade]))['accepted']);gate('actual native gray preview, frozen red Program',await render('preview')==[54,54,54,255] and await render('program')==[255,0,0,255]);v2=await call('project_export',{});gate('portable v2 with graded source and neutral audio-only',v2['schema_version']==2 and v2['sources'][0]['grade']==gray and v2['sources'][1]['grade']['saturation']==1000);gate('confirmed new Program native grade',(await call('local_program_take',{'expected_revision':3,'confirm_local':True}))['accepted'] and await render('program')==[54,54,54,255]);gate('confirmed undo restores exact frozen red grade',(await call('local_program_undo',{'expected_revision':4,'confirm_local':True}))['accepted'] and await render('program')==[255,0,0,255]);
 async with stdio_client(params) as st:
  async with ClientSession(*st) as c:
   await c.initialize();tools={t.name:Draft202012Validator(t.inputSchema) for t in (await c.list_tools()).tools};args={'expected_revision':0,'project':v2};tools['project_import'].validate(args);gate('fresh v2 import accepted',unpack(await c.call_tool('project_import',args))['accepted']);gate('fresh v2 project export exact',unpack(await c.call_tool('project_export',{}))==v2);gate('fresh v2 native rendered gray',unpack(await c.call_tool('local_studio_render',{'target':'preview','canvas':{'width':1,'height':1},'bindings':[binding]}))['rgba']==[54,54,54,255])
asyncio.run(main());print(json.dumps({'passed':len(checks),'checks':checks,'scope':'actual private local MCP source grade and frozen typed snapshots; no media capture or external output'},indent=2))
