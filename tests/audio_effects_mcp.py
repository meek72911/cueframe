#!/usr/bin/env python3
"""Actual explicitly scoped native PCM gate/compressor + EQ agent measures."""
import asyncio,json,os,pathlib
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator
from audio_eq_native import Oracle as EqOracle,config
from audio_dynamics_native import Oracle as DynOracle,cfg
B=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
async def run():
 s=[(i*137%60000)-30000 for i in range(1024)];commands={'local_audio_eq_measure':(config(49152,16384,32768),EqOracle),'local_audio_dynamics_measure':(cfg(),DynOracle)}
 for mode in ['mcp','mcp-draft','mcp-local-studio']:
  async with stdio_client(StdioServerParameters(command=str(B),args=[mode])) as st:
   async with ClientSession(*st) as c:
    await c.initialize();tools={t.name:t for t in (await c.list_tools()).tools}
    for name,(config_value,oracle) in commands.items():
     arg={'config':config_value,'samples':s}
     if mode!='mcp-local-studio':gate(mode+' hides '+name,name not in tools);gate(mode+' refuses direct '+name,(await c.call_tool(name,arg)).isError);continue
     t=tools[name];Draft202012Validator.check_schema(t.inputSchema);Draft202012Validator(t.inputSchema).validate(arg);gate('explicit local typed '+name,t.annotations.readOnlyHint is True)
     r=await c.call_tool(name,arg);gate('actual native complete '+name,not r.isError and json.loads(r.content[0].text)==oracle(config_value).run(s));bad=dict(arg,samples=[1]);gate('odd block refused '+name,(await c.call_tool(name,bad)).isError);bad=dict(arg,device='none');gate('extra device refused '+name,(await c.call_tool(name,bad)).isError)
asyncio.run(run());print(json.dumps({'passed':len(checks),'checks':checks,'scope':'actual explicit local stateless native PCM measurement MCP; no device/playback/live'},indent=2))
