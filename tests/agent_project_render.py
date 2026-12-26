#!/usr/bin/env python3
"""Agent MCP edits -> exported capsule -> native CPU-rendered synthetic pixels.
No LLM, real display/camera/device, filesystem service or actual capture.
"""
import asyncio,copy,hashlib,json,os,pathlib,subprocess,sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image
B=pathlib.Path(os.environ["CUEFRAME_CORE_BIN"]).resolve()
W,H=64,40
def rect(x,y,w,h,op=1000):
    return dict(x=x,y=y,width=w,height=h,crop_left=0,crop_top=0,crop_right=0,crop_bottom=0,opacity_permille=op)
def binding(i,rgba):return dict(id=i,size=dict(width=2,height=2),rgba=rgba*4)
blue=binding(10,[0,0,255,255]);red=binding(11,[255,0,0,255]);green=binding(12,[0,255,0,255]);mic=binding(13,[0,0,0,0])
def invoke(capsule,bindings):
    v=dict(canvas=dict(width=W,height=H),bindings=bindings,import_=dict(expected_revision=0,project=capsule))
    v["import"]=v.pop("import_")
    return subprocess.run([B,"compose-project-reference",json.dumps(v,separators=(",",":"))],capture_output=True,timeout=8)
def render(capsule,bindings,scene,expected):
    r=invoke(capsule,bindings)
    assert r.returncode==0,r.stderr
    d=json.loads(r.stdout)
    assert d["preview_scene"]==scene and d["width"]==W and d["height"]==H
    actual=bytes(d["rgba"])
    assert actual==expected
    return actual
def oracle(bg,overlay=None,region=None):
    data=bytearray()
    for y in range(H):
        for x in range(W):
            if region and region[0]<=x<region[0]+region[2] and region[1]<=y<region[1]+region[3]:
                data.extend(overlay)
            else:data.extend(bg)
    return bytes(data)
def result(r):
    assert not r.isError,r
    return json.loads(r.content[0].text)
async def main():
    async with stdio_client(StdioServerParameters(command=str(B),args=["mcp-draft"])) as streams:
        async with ClientSession(*streams) as c:
            await c.initialize()
            edits=[dict(kind="add_scene",id=1),dict(kind="add_scene",id=2),
                   dict(kind="add_source",id=10,source_kind="display"),
                   dict(kind="add_source",id=11,source_kind="camera"),
                   dict(kind="add_source",id=12,source_kind="image"),
                   dict(kind="add_source",id=13,source_kind="microphone"),
                   dict(kind="add_layer",id=20,scene=1,source=10,order=1,rect=rect(0,0,W,H),visible=True),
                   dict(kind="add_layer",id=21,scene=1,source=11,order=2,rect=rect(8,6,16,10),visible=True),
                   dict(kind="add_layer",id=22,scene=2,source=12,order=1,rect=rect(0,0,W,H),visible=True),
                   dict(kind="stage",id=1)]
            async def batch(rev,edits):
                a=result(await c.call_tool("draft_apply",dict(expected_revision=rev,edits=edits)))
                assert a["accepted"] and a["state"]["program"]==0
            async def project():return result(await c.call_tool("project_export",{}))
            await batch(0,edits)
            first=await project()
            a=render(first,[blue,red],1,oracle([0,0,255,255],[255,0,0,255],(8,6,16,10)))
            assert invoke(first,[blue]).returncode!=0 # active visible source binding missing
            assert invoke(first,[blue,red,blue]).returncode!=0
            assert invoke(first,[blue,red,mic]).returncode!=0
            assert invoke(first,[blue,red,binding(999,[1,2,3,4])]).returncode!=0
            await batch(1,[dict(kind="geometry",id=21,rect=rect(22,12,16,10,500))])
            second=await project()
            b=render(second,[blue,red],1,oracle([0,0,255,255],[128,0,127,255],(22,12,16,10)))
            await batch(2,[dict(kind="visibility",id=21,visible=False)])
            hidden=await project()
            d=render(hidden,[blue],1,oracle([0,0,255,255]))
            await batch(3,[dict(kind="stage",id=2)])
            third=await project()
            e=render(third,[green],2,oracle([0,255,0,255]))
            hashes=[hashlib.sha256(x).hexdigest()for x in [a,b,d,e]]
            assert len(set(hashes))==4
            if len(sys.argv)>1:
                Image.frombytes("RGBA",(W,H),b).save(sys.argv[1])
            print(json.dumps(dict(exact_render_variants=4,revisions=4,rgba_bytes_compared=4*W*H*4,invalid_bindings_refused=4,shas=hashes,scope="actual MCP project changes -> native CPU synthetic pixels, no capture"),sort_keys=True))
if __name__=="__main__":asyncio.run(main())
