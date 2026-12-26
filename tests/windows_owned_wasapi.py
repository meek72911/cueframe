#!/usr/bin/env python3
"""Future explicit disposable-Windows-only own-process synthetic audio receipt."""
import json,os,pathlib,subprocess,sys
# No native tool lookup or device call before these exact gates.
if os.name!="nt" or os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("CUEFRAME_OWNED_WASAPI_TEST")!="1":
    print(json.dumps(dict(ok=False,reason="explicit_disposable_windows_owned_fixture_required")));sys.exit(2)
if len(sys.argv)!=3:sys.exit(2)
fixture=pathlib.Path(sys.argv[1]).resolve();core=pathlib.Path(sys.argv[2]).resolve()
assert fixture.name.lower()=="owned_wasapi_fixture.exe" and core.name.lower()=="cueframe-core.exe"
assert fixture.is_file() and core.is_file()
r=subprocess.run([fixture,"--owned-audio-fixture"],capture_output=True,timeout=15)
assert r.returncode==0 and len(r.stdout)<=128*1024,r.returncode
receipt=json.loads(r.stdout)
assert set(receipt)=={"ok","scope","sample_rate","channels","rendered_frames","captured_frames","packets","silent_frames","later_discontinuities","timestamp_errors","position_gaps","backward_qpc","signal_correlation","signal_offset_frames","packet_metadata"}
assert receipt["ok"] and receipt["scope"]=="owned_process_synthetic_wasapi" and receipt["sample_rate"]==44100 and receipt["channels"]==2 and receipt["rendered_frames"]==88200
assert all(receipt[k]==0 for k in ["later_discontinuities","timestamp_errors","position_gaps","backward_qpc"])
assert .65<=receipt["signal_correlation"]<=1.000001 and 4096<=receipt["captured_frames"]<=176400
packets=receipt["packet_metadata"];assert len(packets)==receipt["packets"] and 1<=len(packets)<=512
p=subprocess.Popen([core,"simulate-audio-capture-stream"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
def rpc(op,code,**fields):
    p.stdin.write(json.dumps(dict(op=op,**fields),separators=(",",":"))+"\n");p.stdin.flush()
    a=json.loads(p.stdout.readline());assert a["ok"] and a["simulation"] and not a["external_effects"] and a["result"]["code"]==code;a=a["result"];return a
try:
    rpc("open","opened",source_id=1,kind="owned_process",rate=44100,consented=True)
    frames=0
    for i,row in enumerate(packets):
        assert set(row)=={"sample_position","qpc_100ns","frames","silent","discontinuity","timestamp_error"}
        assert row["sample_position"]==frames and 1<=row["frames"]<=4096
        frames+=row["frames"]
        rpc("submit","queued",epoch=1,source_id=1,lease=i+1,byte_len=0 if row["silent"] else row["frames"]*4,**row)
        assert rpc("claim","claimed")["lease"]==i+1
        assert rpc("complete","released",epoch=1,lease=i+1)["may_publish"]
    assert frames==receipt["captured_frames"]
    rpc("stop","stopped")
finally:
    p.stdin.close();assert p.wait(timeout=10)==0
# Output only aggregate synthetic counters; actual relative metadata checked,
# no raw audio, device names, absolute QPC, process IDs, or local paths.
print(json.dumps(dict(ok=True,scope="owned_process_synthetic_WASAPI_and_native_metadata_replay",packet_count=len(packets),captured_frames=frames,signal_correlation=receipt["signal_correlation"],sample_rate=44100,rendered_frames=receipt["rendered_frames"])))
