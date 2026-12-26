"""Black-box Windows test. Only generated silent colour bars. No network service."""
from pathlib import Path
import http.client
import json
import os
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "target/release/cueframe.exe"
TEST = Path(os.environ["RUNNER_TEMP"]) / ("cueframe-" + secrets.token_hex(8))
TEST.mkdir()
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def call(url, op, data):
    target = urlsplit(url)
    assert target.hostname == "127.0.0.1"
    con = http.client.HTTPConnection("127.0.0.1", target.port, timeout=145)
    try:
        con.request("POST", target.path + "native/" + op, json.dumps(data), {
            "Content-Type":"application/json","X-Cueframe":"1","Origin":"http://" + target.netloc})
        response = con.getresponse()
        return response.status, json.loads(response.read())
    finally:
        con.close()


def decode(result, name, minimum):
    file = result["files"][0]
    assert file["exists"] and file["audio_tracks"] == 0
    assert file["mp4_headers_ok"] is True, file
    assert result["errors"] == 0 and not result["metrics_incomplete"]
    assert result["duration_seconds"] >= minimum, result["duration_seconds"]
    assert file["frames"] >= 1
    print(name, "seconds", result["duration_seconds"], "frames", file["frames"],
          "missing", result["dropped_frames"], "audio gaps", result["audio_dropouts"],
          "GPU sample",result.get("recording_gpu"))
    path = Path(file["path"])
    assert path.suffix.lower()=='.mp4'
    # Rust returns a canonical Windows extended-length path while RUNNER_TEMP
    # can be a short DOS path. Check actual directory identity, not spelling.
    assert any(parent.samefile(TEST) for parent in path.resolve().parents)
    path=Path(str(path).removeprefix(chr(92)*2+"?"+chr(92)))
    assert Path(result["report_path"]).is_file()
    args = [FFMPEG, "-loglevel", "error", "-nostdin", "-xerror", "-i", str(path),
            "-map","0:v:0","-fps_mode:v","passthrough","-enc_time_base:v","1:1000","-progress","pipe:1","-f", "null", "-"]
    progress = subprocess.check_output(args, text=True, timeout=60)
    frames = [int(line[6:]) for line in progress.splitlines() if line.startswith("frame=")]
    assert frames and frames[-1] == file["frames"], frames
    print(name, "decoded frames", frames[-1])
    # Only the generated pattern may leave this job. No raw reports or profiles.
    if name=="direct":
        import shutil
        shutil.copyfile(path, ROOT / "Windows-pattern.mp4")


def verify(url):
    options = {"test_pattern":True,"composite":True,"duration_seconds":30,"height":720}
    code, result = call(url,"check",options)
    assert code == 200, result
    decode(result,"full",29.5)
    code, direct = call(url,"check",dict(options,composite=False,iso=True))
    assert code == 200,direct
    decode(direct,"direct",29.5)
    code, high = call(url, "check", dict(options, height=1080, duration_seconds=10, composite=False, iso=True))
    assert code == 200, high
    decode(high, "1080p direct", 9.5)
    token = secrets.token_hex(16)
    with ThreadPoolExecutor(max_workers=1) as pool:
        take = pool.submit(call,url,"check",dict(options,request_id=token,duration_seconds=45,composite=False,iso=True))
        time.sleep(10)
        assert call(url,"finish_take",{"request_id":"stale"})[0] == 400
        code, ack = call(url,"finish_take",{"request_id":token})
        assert code == 200 and ack.get("requested"), ack
        code, result = take.result(timeout=90)
        assert code == 200, result
        assert result["stopped_by_user"] and result["duration_seconds"] < 45
        decode(result,"manual stop",0.2)
        assert call(url,"finish_take",{"request_id":token})[0] == 400


if __name__ == "__main__":
    assert sys.platform == "win32"
    proc = subprocess.Popen([str(EXE),"isocast",os.environ["ISOCAST_TEST_BIN"],str(TEST),"--headless"],
                            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,text=True)
    try:
        url = proc.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:")
        verify(url)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
