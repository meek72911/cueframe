#!/usr/bin/env python3
"""Explicit local synthetic MCP take/undo and real immutable native Program rendering."""
import asyncio,json,os,pathlib,hashlib
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();checks=[]
def gate(name,ok):assert ok,name;checks.append(name)
def unpack(r):assert not r.isError;return json.loads(r.content[0].text)
def rect(x=0,y=0):return dict(x=x,y=y,width=2,height=2,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=1000)
def binding(i,rgba):return dict(id=i,size=dict(width=1,height=1),rgba=rgba)
blue=[0,0,255,255];red=[255,0,0,255];bind=[binding(10,blue),binding(11,red)]
async def main():
 for mode in ['mcp','mcp-draft']:
  async with stdio_client(StdioServerParameters(command=str(B),args=[mode])) as streams:
   async with ClientSession(*streams) as c:
    await c.initialize();names={x.name for x in (await c.list_tools()).tools};gate(mode+' hides local take and render',all(k not in names for k in ['local_program_take','local_program_undo','local_studio_render']));gate(mode+' refuses direct take call',(await c.call_tool('local_program_take',dict(expected_revision=0,confirm_local=True))).isError)
 async with stdio_client(StdioServerParameters(command=str(B),args=['mcp-local-studio'])) as streams:
  async with ClientSession(*streams) as c:
   await c.initialize();tools={x.name:x for x in (await c.list_tools()).tools};gate('explicit local-only tools discovered',all(x in tools for x in ['local_program_take','local_program_undo','local_studio_render']));gate('no actual external tools',not any(k in tools for k in ['go_live','record','capture','execute','stream','upload']))
   validators={k:Draft202012Validator(v.inputSchema) for k,v in tools.items()};[Draft202012Validator.check_schema(v.inputSchema) for v in tools.values()]
   async def call(k,args):validators[k].validate(args);return unpack(await c.call_tool(k,args))
   async def edit(rev,edits):return await call('draft_apply',dict(expected_revision=rev,edits=edits))
   async def take(rev,yes):return await call('local_program_take',dict(expected_revision=rev,confirm_local=yes))
   async def undo(rev,yes):return await call('local_program_undo',dict(expected_revision=rev,confirm_local=yes))
   async def render(target):return bytes((await call('local_studio_render',dict(target=target,canvas=dict(width=2,height=2),bindings=bind)))['rgba'])
   setup=[dict(kind='add_scene',id=1),dict(kind='add_source',id=10,source_kind='image'),dict(kind='add_source',id=11,source_kind='image'),dict(kind='add_layer',id=20,scene=1,source=10,order=0,rect=rect(),visible=True),dict(kind='add_layer',id=21,scene=1,source=11,order=1,rect=rect(),visible=True),dict(kind='stage',id=1)]
   gate('setup revision1',(await edit(0,setup))['accepted']);gate('native preview red',await render('preview')==bytes(red*4));gate('no program before explicit take',(await c.call_tool('local_studio_render',dict(target='program',canvas=dict(width=2,height=2),bindings=bind))).isError)
   gate('take requires confirmation',(await take(1,False))['code']=='confirmation_required');gate('take stale revision refused',(await take(0,True))['code']=='stale_revision');gate('explicit local take accepted',(await take(1,True))['accepted']);gate('program red exact initial',await render('program')==bytes(red*4))
   gate('draft visibility change accepted',(await edit(2,[dict(kind='visibility',id=21,visible=False)]))['accepted']);gate('draft native blue after edit',await render('preview')==bytes(blue*4));gate('program still red same scene',await render('program')==bytes(red*4));capsule=await call('project_export',{});gate('local portable export is draft only',capsule['schema_version']==1 and 'program' not in capsule and not capsule['layers'][1]['visible'])
   gate('second take accepted',(await take(3,True))['accepted']);gate('same-scene program now blue',await render('program')==bytes(blue*4));gate('ordinary draft undo refuses changed program',(await call('draft_undo',dict(expected_revision=4)))['code']=='confirmation_required');gate('local rollback without consent refused',(await undo(4,False))['code']=='confirmation_required');gate('explicit confirmed rollback accepted',(await undo(4,True))['accepted']);gate('program red restored and preview remains blue',await render('program')==bytes(red*4) and await render('preview')==bytes(blue*4))
   gate('stale rollback refused',(await undo(4,True))['code']=='stale_revision');gate('unsupported external payload rejected',(await c.call_tool('local_program_take',dict(expected_revision=5,confirm_local=True,destination='not permitted'))).isError);gate('state remains frozen',await render('program')==bytes(red*4))
 print(json.dumps({'passed':len(checks),'checks':checks,'scope':'official MCP local synthetic program only; no live capture, files, permissions or network','program_sha256':hashlib.sha256(bytes(red*4)).hexdigest()}))
if __name__=='__main__':asyncio.run(main())
