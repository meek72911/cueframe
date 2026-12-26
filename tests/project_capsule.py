#!/usr/bin/env python3
"""Official MCP clients roundtrip portable typed collection files.
Only test harness owns private synthetic JSON files; Blood MCP never sees paths.
"""
import asyncio,copy,json,os,pathlib,tempfile
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
B=pathlib.Path(os.environ["CUEFRAME_CORE_BIN"]).resolve()
R=dict(x=-20,y=10,width=640,height=360,crop_left=5,crop_top=3,crop_right=1,crop_bottom=2,opacity_permille=650)
def data(answer):
    assert not answer.isError,answer
    return json.loads(answer.content[0].text)
async def session(i,folder):
    async with stdio_client(StdioServerParameters(command=str(B),args=["mcp-draft"])) as streams:
        async with ClientSession(*streams) as c:
            await c.initialize()
            tools=await c.list_tools()
            schema=next(t.inputSchema for t in tools.tools if t.name=="project_import")
            assert schema["properties"]["project"]["properties"]["sources"]["items"]["additionalProperties"] is False
            assert schema["properties"]["project"]["properties"]["layers"]["items"]["properties"]["rect"]["additionalProperties"] is False
            assert (await c.call_tool("project_export",dict(path="synthetic.txt"))).isError
            edits=[dict(kind="add_scene",id=1),dict(kind="add_scene",id=2),dict(kind="add_source",id=10+i,source_kind="display"),dict(kind="add_source",id=20+i,source_kind="microphone"),dict(kind="add_layer",id=30,scene=1,source=10+i,order=3,rect=R,visible=False),dict(kind="add_layer",id=31,scene=2,source=10+i,order=4,rect=dict(R,x=32),visible=True),dict(kind="audio_mix",id=20+i,gain_centidb=-350,muted=True),dict(kind="stage",id=2)]
            applied=data(await c.call_tool("draft_apply",dict(expected_revision=0,edits=edits)))
            assert applied["accepted"] and applied["state"]["revision"]==1
            exported=data(await c.call_tool("project_export",{}))
            assert exported["sources"][1]["gain_centidb"]==-350 and exported["sources"][1]["muted"]
            assert exported["preview"]==2 and exported["layers"][0]["rect"]==R
            # existing draft refused, no implicit overwrite
            rejected=data(await c.call_tool("project_import",dict(expected_revision=1,project=exported)))
            assert not rejected["accepted"] and rejected["code"]=="invalid"
            assert data(await c.call_tool("project_export",{}))==exported
            path=folder/f"synthetic-{i}.json"
            with path.open("x",encoding="utf8") as f:json.dump(exported,f,separators=(",",":"),sort_keys=True)
    async with stdio_client(StdioServerParameters(command=str(B),args=["mcp-draft"])) as streams:
        async with ClientSession(*streams) as c:
            await c.initialize()
            loaded=json.loads(path.read_text())
            bad=copy.deepcopy(loaded);bad["layers"][1]["source"]=99999
            rejected=data(await c.call_tool("project_import",dict(expected_revision=0,project=bad)))
            assert not rejected["accepted"] and rejected["state"]["revision"]==0 and rejected["state"]["sources"]==0 and rejected["state"]["layers"]==0
            for bad in [dict(loaded,schema_version=2),dict(loaded,path="synthetic.txt"),dict(loaded,sources=[dict(loaded["sources"][0],url="synthetic.invalid")]),dict(loaded,scenes=list(range(1,10))),dict(loaded,sources=[dict(loaded["sources"][1],source_kind="image")])]:
                rejected=await c.call_tool("project_import",dict(expected_revision=0,project=bad))
                assert rejected.isError
            a=data(await c.call_tool("draft_status",{}));assert a["revision"]==0 and a["scenes"]==0
            stale=data(await c.call_tool("project_import",dict(expected_revision=1,project=loaded)))
            assert stale["code"]=="stale_revision"
            good=data(await c.call_tool("project_import",dict(expected_revision=0,project=loaded)))
            assert good["accepted"] and good["state"]["revision"]==1 and good["state"]["program"]==0
            again=data(await c.call_tool("project_export",{}))
            assert again==exported
            actual=data(await c.call_tool("draft_snapshot",dict(collection="sources",offset=0,limit=16)))
            assert actual["items"]==exported["sources"]
            actual=data(await c.call_tool("draft_snapshot",dict(collection="layers",offset=0,limit=16)))
            assert actual["items"]==exported["layers"]
            removed=data(await c.call_tool("draft_undo",dict(expected_revision=1)))
            assert removed["accepted"] and removed["state"]["revision"]==2 and removed["state"]["sources"]==0
            stale=data(await c.call_tool("project_import",dict(expected_revision=0,project=loaded)))
            assert stale["code"]=="stale_revision"
            many=data(await c.call_tool("draft_apply",dict(expected_revision=2,edits=[dict(kind="add_scene",id=n) for n in range(1,10)])))
            assert many["accepted"]
            assert (await c.call_tool("project_export",{})).isError
            assert data(await c.call_tool("draft_status",{}))["scenes"]==9
            return i
async def main():
    with tempfile.TemporaryDirectory(prefix="cueframe-project-") as tmp:
        got=await asyncio.wait_for(asyncio.gather(*(session(i,pathlib.Path(tmp)) for i in range(6))),timeout=30)
        assert got==list(range(6))
    print("Six independent typed capsule export/save/reload/import sessions; fresh process, exact scene/source/layer values, stale/occupied/late-invalid/malformed refusal and undo: PASS")
if __name__=="__main__":asyncio.run(main())
