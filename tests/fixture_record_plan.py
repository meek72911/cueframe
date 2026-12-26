#!/usr/bin/env python3
import copy,json,pathlib,subprocess,sys
B=pathlib.Path(sys.argv[1]).resolve()
def call(d):
    r=subprocess.run([B,"validate-fixture-recording-stdin"],input=(json.dumps(d) if isinstance(d,dict) else d).encode(),capture_output=True,timeout=10)
    return r.returncode,json.loads(r.stdout) if r.stdout else None
profiles={"program_still":(128,72,False,False),"program_still_640":(640,360,False,False),"unified_av":(128,72,True,False),"lossless_720":(1280,720,False,False),"lossless_1080":(1920,1080,False,False),"h264_720":(1280,720,True,True),"h264_1080":(1920,1080,True,True)}
passed=0
for profile,(w,h,a,l) in profiles.items():
    for seconds in [1,4]:
        for explicit in [False,True]:
            code,v=call(dict(profile=profile,seconds=seconds,confirm_local=explicit));assert code==0 and v==dict(ok=True,scope="frozen_native_program_plan_only" if profile in {"program_still","program_still_640"} else "fixed_synthetic_record_plan_only",profile=profile,seconds=seconds,frames=seconds*30,width=w,height=h,fps=30,audio=a,lossy=l,explicit_local_confirmation=explicit,external_effects=False,max_output_bytes=33554432);passed+=1
base=dict(profile="unified_av",seconds=1,confirm_local=True)
bad=[dict(base,seconds=0),dict(base,seconds=5),dict(base,seconds=1.5),dict(base,profile="live"),dict(base,confirm_local=1),dict(base,output="/bad"),dict(base,device="screen"),dict(base,server="bad"),'{"profile":"unified_av","profile":"unified_av","seconds":1,"confirm_local":true}',"x"*16385]
for v in bad:assert call(v)[0]!=0;passed+=1
mcp=0
for mode in ["mcp","mcp-draft","mcp-local-studio"]:
    p=subprocess.Popen([B,mode],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1);i=0
    def rpc(method,params=None):
        global i
        i+=1;msg=dict(jsonrpc="2.0",id=i,method=method)
        if params is not None:msg["params"]=params
        p.stdin.write(json.dumps(msg)+"\n");p.stdin.flush();return json.loads(p.stdout.readline())
    try:
        rpc("initialize",dict(protocolVersion="2025-11-25",capabilities={},clientInfo=dict(name="fixture",version="1")))
        tools={t["name"]:t for t in rpc("tools/list")["result"]["tools"]}
        res=rpc("tools/call",dict(name="local_recording_plan",arguments=base))["result"]
        if mode=="mcp-local-studio":
            assert tools["local_recording_plan"]["inputSchema"]["additionalProperties"] is False and res["isError"] is False
            assert json.loads(res["content"][0]["text"])["scope"]=="fixed_synthetic_record_plan_only"
            assert rpc("tools/call",dict(name="local_recording_plan",arguments=dict(base,path="bad")))["result"]["isError"]
            program=rpc("tools/call",dict(name="local_recording_plan",arguments=dict(base,profile="program_still")))["result"]
            assert not program["isError"] and json.loads(program["content"][0]["text"])["scope"]=="frozen_native_program_plan_only";scaled=rpc("tools/call",dict(name="local_recording_plan",arguments=dict(base,profile="program_still_640")))["result"];assert not scaled["isError"] and json.loads(scaled["content"][0]["text"])["width"]==640 and "program_still_640" in tools["local_recording_plan"]["inputSchema"]["properties"]["profile"]["enum"];mcp+=5
        else:assert "local_recording_plan" not in tools and res["isError"];mcp+=2
    finally:p.stdin.close();assert p.wait(timeout=5)==0
print(json.dumps(dict(passed=passed+mcp,profile_cases=len(profiles)*4,invalid_cases=len(bad),mcp_cases=mcp,scope="native fixed synthetic planning only, no file writes/device/live actions")))
