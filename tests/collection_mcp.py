#!/usr/bin/env python3
"""Official MCP client for the read-only structural collection validator only."""
import asyncio,json,os,pathlib
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();checks=[]
def gate(name,ok):assert ok,name;checks.append(name)
async def main():
 project={'schema_version':1,'scenes':[1],'sources':[],'layers':[],'preview':1};raw=json.dumps(project,separators=(',',':'))
 capsule={'collection_version':1,'entries':[{'id':1,'name':'Studio','workspace_raw':raw}]}
 for mode in ['mcp','mcp-draft']:
  async with stdio_client(StdioServerParameters(command=str(B),args=[mode])) as streams:
   async with ClientSession(*streams) as c:
    await c.initialize();gate(mode+' hides local collection tool',all(t.name!='local_collection_validate' for t in (await c.list_tools()).tools));gate(mode+' refuses direct call',(await c.call_tool('local_collection_validate',capsule)).isError)
 async with stdio_client(StdioServerParameters(command=str(B),args=['mcp-local-studio'])) as streams:
  async with ClientSession(*streams) as c:
   await c.initialize();tools={t.name:t for t in (await c.list_tools()).tools};tool=tools['local_collection_validate'];Draft202012Validator.check_schema(tool.inputSchema);Draft202012Validator(tool.inputSchema).validate(capsule);gate('actual typed schema discoverable read-only',tool.annotations.readOnlyHint is True)
   before=json.loads((await c.call_tool('draft_status',{})).content[0].text)
   r=await c.call_tool('local_collection_validate',capsule);assert not r.isError;v=json.loads(r.content[0].text);gate('native metadata only with no render claim',v['entries']==1 and v['all_projects_admitted'] is True and v['render_validated'] is False and v['raw_workspace_bytes']==len(raw))
   duplicate={'collection_version':1,'entries':[{'id':1,'name':'Studio','workspace_raw':raw[:-1]+',"preview":1}'}]};gate('embedded raw duplicate refused',(await c.call_tool('local_collection_validate',duplicate)).isError)
   after=json.loads((await c.call_tool('draft_status',{})).content[0].text);gate('no mutable draft or Program side effect',before==after)
 print(json.dumps({'passed':len(checks),'checks':checks,'scope':'actual opt-in small MCP collection structural/project admission; no persistent host list mutation or render'},indent=2))
if __name__=='__main__':asyncio.run(main())
