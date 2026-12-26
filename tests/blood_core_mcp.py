#!/usr/bin/env python3
"""Official MCP Python client smoke against genuine Blood binary, six isolated
stdio sessions. No LLM, user account, capture device, network or external effects.
SceneStore same-revision conflict handling is separately tested in native Blood.
"""
import asyncio
import json
import os
from pathlib import Path
import subprocess
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BIN = Path(os.environ["CUEFRAME_CORE_BIN"]).resolve()
DEFAULT = dict(height=720, fps=30, seconds=30, direct=False, facecam=False,
               separate=False, audio_inputs=0, mic_delay_ms=0)

def cli(*args):
    return json.loads(subprocess.check_output([BIN,*args],timeout=10,text=True))
def data(answer):
    return json.loads(answer.content[0].text)

async def isolated(i):
    async with stdio_client(StdioServerParameters(command=str(BIN),args=["mcp"])) as streams:
        async with ClientSession(*streams) as client:
            init = await client.initialize()
            assert init.serverInfo.name == "cueframe-core"
            tools = await client.list_tools()
            assert {t.name for t in tools.tools} == {"inspect_capabilities","validate_recording"}
            caps = await client.call_tool("inspect_capabilities",{})
            assert not caps.isError and not data(caps)["stream"] and not data(caps)["capture"]
            opts = dict(DEFAULT,height=1080 if i%2 else 720,seconds=i+1)
            accepted = await client.call_tool("validate_recording",opts)
            assert not accepted.isError and data(accepted)["accepted"]
            assert data(accepted)["height"] == opts["height"] and data(accepted)["seconds"] == i+1
            rejected = await client.call_tool("validate_recording",dict(opts,direct=True,facecam=True))
            assert not rejected.isError and not data(rejected)["accepted"]
            invalid = await client.call_tool("validate_recording",dict(opts,credential="SYNTHETIC-NOT-A-KEY"))
            assert invalid.isError
            denied = await client.call_tool("start_stream",{})
            assert denied.isError
            return i
RECT = dict(x=0,y=0,width=1280,height=720,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=1000)

async def isolated_draft(i):
    async with stdio_client(StdioServerParameters(command=str(BIN),args=["mcp-draft"])) as streams:
        async with ClientSession(*streams) as client:
            await client.initialize()
            tools = await client.list_tools()
            assert {t.name for t in tools.tools} == {"inspect_capabilities","validate_recording","draft_status","draft_apply","draft_undo","draft_snapshot","project_export","project_import"}
            initial = data(await client.call_tool("draft_status",{}))
            assert initial["revision"] == 0 and initial["sources"] == 0 and initial["program"] == 0
            edits = [dict(kind="add_scene",id=i+1),
                     dict(kind="add_source",id=i+1,source_kind="display"),
                     dict(kind="add_layer",id=i+1,scene=i+1,source=i+1,order=0,rect=RECT,visible=True),
                     dict(kind="stage",id=i+1)]
            applied = data(await client.call_tool("draft_apply",dict(expected_revision=0,edits=edits)))
            assert applied["accepted"] and applied["state"]["preview"] == i+1 and applied["state"]["program"] == 0
            assert applied["state"]["revision"] == 1 and applied["state"]["layers"] == 1
            async def snapshot(kind,offset=0,limit=16):
                answer=await client.call_tool("draft_snapshot",dict(collection=kind,offset=offset,limit=limit))
                assert not answer.isError, answer
                return data(answer)
            original=(await snapshot("layers"))["items"][0]
            assert original["rect"]==RECT and original["visible"] is True and original["id"]==i+1
            assert (await snapshot("scenes"))["items"]==[dict(id=i+1)]
            assert (await snapshot("sources"))["items"][0]["source_kind"]=="display"
            assert (await snapshot("layers",1))["items"]==[]
            too_big=await client.call_tool("draft_snapshot",dict(collection="layers",offset=0,limit=17))
            assert too_big.isError
            # Two proposals targeting the same revision: only one may commit.
            proposals = [dict(expected_revision=1,edits=[dict(kind="visibility",id=i+1,visible=False)]),
                         dict(expected_revision=1,edits=[dict(kind="geometry",id=i+1,rect=dict(RECT,x=42))])]
            results = await asyncio.gather(*(client.call_tool("draft_apply",p) for p in proposals))
            codes = sorted(data(x)["code"] for x in results)
            assert codes == ["applied","stale_revision"]
            changed=(await snapshot("layers"))["items"][0]
            if data(results[0])["code"]=="applied":
                assert changed["visible"] is False and changed["rect"]==RECT
            else:
                assert changed["visible"] is True and changed["rect"]==dict(RECT,x=42)
            # Rejected transaction leaves previous content intact and revision unchanged.
            broken = data(await client.call_tool("draft_apply",dict(expected_revision=2,edits=[
                         dict(kind="add_source",id=999,source_kind="image"),dict(kind="stage",id=999)])))
            assert not broken["accepted"] and broken["code"] == "missing"
            assert broken["state"]["revision"] == 2 and broken["state"]["sources"] == 1
            assert (await snapshot("layers"))["items"]==[changed]
            assert len((await snapshot("sources"))["items"])==1
            unauthorized = await client.call_tool("draft_apply",dict(expected_revision=2,edits=[dict(kind="take_preview")]))
            assert unauthorized.isError
            bad_path = await client.call_tool("draft_apply",dict(expected_revision=2,edits=[dict(kind="add_source",id=5,source_kind="browser",url="synthetic.invalid")]))
            assert bad_path.isError
            undone = data(await client.call_tool("draft_undo",dict(expected_revision=2)))
            assert undone["accepted"] and undone["state"]["revision"] == 3 and undone["state"]["program"] == 0
            assert (await snapshot("layers"))["items"]==[original]
            mixed=data(await client.call_tool("draft_apply",dict(expected_revision=3,edits=[dict(kind="audio_mix",id=i+1,gain_centidb=-650,muted=True)])))
            assert mixed["accepted"] and mixed["state"]["revision"]==4
            source=(await snapshot("sources"))["items"][0]
            assert source["gain_centidb"]==-650 and source["muted"] is True
            return i

async def main():
    assert cli("info")["capture"] is False
    assert cli("schema")["additionalProperties"] is False
    assert cli("validate-recording",json.dumps(DEFAULT))["accepted"] is True
    assert cli("validate-recording",json.dumps(dict(DEFAULT,fps=60)))["accepted"] is False
    receipt=dict(spec=DEFAULT,host_success=True,stopped_by_user=False,receipt=dict(unique_outputs=1,headers_ok=True,frames_ok=True,audio_ok=True,duration_ms=30000,dropped_frames=0,duplicates=False,complete_metrics=True))
    assert cli("check-receipt",json.dumps(receipt))==dict(accepted=True,phase="complete",preserve_partial=False)
    assert cli("check-receipt",json.dumps(dict(receipt,host_success=False)))["phase"]=="failed"
    assert cli("check-receipt",json.dumps(dict(receipt,receipt=dict(receipt["receipt"],duration_ms=36000))))["phase"]=="needs_review"
    assert subprocess.run([BIN,"check-receipt",json.dumps(dict(receipt,other=True))],capture_output=True).returncode!=0
    assert subprocess.run([BIN,"check-receipt",json.dumps(dict(receipt,receipt=dict(receipt["receipt"],unknown=True)))],capture_output=True).returncode!=0
    # Back-to-back explicit raw probes preserve ID type and strict limits.
    overlong = "x"*16385
    requests = [json.dumps({"jsonrpc":"2.0","id":"probe","method":"ping"}), "not json", overlong]
    responses = subprocess.check_output([BIN,"mcp"],input="\n".join(requests)+"\n",text=True,timeout=10)
    a,b,c = map(json.loads,responses.splitlines())
    assert a["id"] == "probe" and a["result"] == {}
    assert b["error"]["code"] == -32700 and c["error"]["code"] == -32600
    finished = await asyncio.wait_for(asyncio.gather(*(isolated(i) for i in range(6))),timeout=30)
    assert finished == list(range(6))
    drafts = await asyncio.wait_for(asyncio.gather(*(isolated_draft(i) for i in range(6))),timeout=30)
    assert drafts == list(range(6))
    print("Blood CLI + raw JSON-RPC + six independent read-only and six opt-in ephemeral draft official MCP sessions PASS; stale/concurrent and atomic rollback verified")
if __name__ == "__main__":
    asyncio.run(main())
