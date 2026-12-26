#!/usr/bin/env python3
"""Actual native offline profile batch validation and explicit rehearsal."""
import copy,json,pathlib,subprocess,sys
B=pathlib.Path(sys.argv[1]).resolve()
def draft(id):
    return dict(id=id,target="custom",transport="rtmps",height=720,fps=30,bitrate_kbps=2500,audio_kbps=128,keyframe_seconds=2)
def call(d):
    r=subprocess.run([B,"validate-delivery-profiles-stdin"],input=(json.dumps(d) if isinstance(d,dict) else d).encode(),capture_output=True,timeout=10)
    return (r.returncode,json.loads(r.stdout) if r.stdout else None)
base=dict(profiles=[draft(1),draft(2)],selected=2,rehearse=False)
code,d=call(base);assert code==0 and d["profiles"]==2 and not d["provider_connected"] and d["needs_external_setup"] and d["rehearsal"] is None
for target in ["custom","youtube","kick"]:
    for transport in ["rtmp","rtmps","srt"]:
        inp=copy.deepcopy(base);inp["profiles"][1].update(target=target,transport=transport,height=1080,bitrate_kbps=4500);inp["rehearse"]=True
        code,d=call(inp);assert code==0 and d["selected"]==2 and d["height"]==1080 and d["bitrate_kbps"]==4500 and not d["external_effects"]
        assert d["rehearsal"]==dict(scope="native_metadata_rehearsal_only",simulated_sent=2,simulated_dropped=1,generation=2,keyframe_recovery=True,terminal_phase="idle")
bad=[]
for change in [dict(height=2160),dict(fps=60),dict(bitrate_kbps=8001),dict(audio_kbps=12),dict(keyframe_seconds=0),dict(id=1),dict(target="unverified"),dict(transport="https"),dict(url="https://bad.invalid"),dict(stream_key="bad"),dict(id=0)]:
    inp=copy.deepcopy(base);inp["profiles"][1].update(change);bad.append(inp)
bad.extend([dict(base,selected=999),dict(base,profiles=[]),dict(base,profiles=[draft(i) for i in range(1,6)]),dict(base,profiles=[draft(1)]),dict(base,rehearse=1),dict(base,token="bad"),json.dumps(base).replace('"id": 1','"id": 1,"id": 1',1),"x"*16385])
for v in bad:assert call(v)[0]!=0
you=copy.deepcopy(base);you["profiles"][1].update(target="youtube",transport="rtmps",height=1080,bitrate_kbps=14000)
code,result=call(you);assert code==0 and result["provider_guidance"]==dict(target="youtube",h264_min_kbps=5000,h264_recommended_kbps=14000,below_h264_min=False,transport_documented=True,audio_sample_rate_intent=44100,video_codec_intent="h264",rate_control_intent="cbr",provider_verified=False)
you["profiles"][1]["bitrate_kbps"]=4500;you["profiles"][1]["transport"]="srt";code,result=call(you);assert code==0 and result["provider_guidance"]["below_h264_min"] and not result["provider_guidance"]["transport_documented"]
you["profiles"][1]["bitrate_kbps"]=14001;assert call(you)[0]!=0
kick=copy.deepcopy(base);kick["profiles"][1].update(target="kick",transport="rtmps",bitrate_kbps=8000);code,result=call(kick);assert code==0 and result["provider_guidance"]["h264_max_kbps"]==8000 and result["provider_guidance"]["audio_sample_rate_intent"]==48000 and not result["provider_guidance"]["provider_verified"]
kick["profiles"][1]["bitrate_kbps"]=8001;assert call(kick)[0]!=0
mcp_checks=0
for mode in ["mcp","mcp-draft","mcp-local-studio"]:
    p=subprocess.Popen([B,mode],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
    counter=0
    def rpc(method,params=None):
        global counter
        counter+=1;msg=dict(jsonrpc="2.0",id=counter,method=method)
        if params is not None:msg["params"]=params
        p.stdin.write(json.dumps(msg)+"\n");p.stdin.flush();return json.loads(p.stdout.readline())
    try:
        rpc("initialize",dict(protocolVersion="2025-11-25",capabilities={},clientInfo=dict(name="fixture",version="1")))
        tools={x["name"]:x for x in rpc("tools/list")["result"]["tools"]}
        response=rpc("tools/call",dict(name="local_delivery_validate",arguments=dict(base,rehearse=True)))["result"]
        if mode=="mcp-local-studio":
            assert "local_delivery_validate" in tools and tools["local_delivery_validate"]["inputSchema"]["additionalProperties"] is False and response["isError"] is False
            assert json.loads(response["content"][0]["text"])["rehearsal"]["terminal_phase"]=="idle"
            assert rpc("tools/call",dict(name="local_delivery_validate",arguments=dict(base,stream_key="bad")))["result"]["isError"]
            mcp_checks+=3
        else:
            assert "local_delivery_validate" not in tools and response["isError"];mcp_checks+=2
    finally:p.stdin.close();assert p.wait(timeout=5)==0
print(json.dumps(dict(passed=15+len(bad)+mcp_checks,valid_target_transport_intents=9,guards=len(bad),mcp_checks=mcp_checks,scope="native offline draft syntax, provider guidance and metadata rehearsal, not actual provider compatibility; no account/server/credential/network or actual broadcast")))
