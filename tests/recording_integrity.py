#!/usr/bin/env python3
"""Linux black-box recording contract with generated real MP4 fixtures.

The executable under test is Cueframe; the isolated CLI fixture is NOT Isocast.
FFmpeg generates synthetic colour and an optional test tone only: no display,
camera, microphone, stream service, network receiver or real user data.
FFmpeg metrics are software-encode baselines, not Windows/Isocast/game FPS.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    args = sys.argv[1:]
    assert args[:3] == ["--engine", "local", "record"] and args[-1] == "--json"
    assert args[4] == "--seconds" and args[6] == "--folder"
    plan = json.loads(Path(args[3]).read_text())
    assert "stream" not in plan
    assert plan["sources"][0]["kind"] == "test_pattern"
    assert plan["recording"]["iso"]["enabled"] and not plan["recording"]["program"]["enabled"]
    assert plan["canvas"]["fps"] == 30
    seconds = int(args[5])
    assert seconds == 10
    width, height = plan["canvas"]["width"], plan["canvas"]["height"]
    assert (width, height) in ((1280, 720), (1920, 1080))
    take = Path(args[7]) / f"fixture-{height}"
    take.mkdir()
    clip = take / "pattern.mp4"
    audio = plan["recording"]["iso"]["audio"]
    assert audio in ([], ["voice"])
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size={width}x{height}:rate=30:duration={seconds}",
    ]
    if audio:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}"]
    command += ["-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if audio:
        command += ["-c:a", "aac", "-b:a", "96k"]
    command += ["-movflags", "+faststart", str(clip)]
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    started = time.perf_counter()
    subprocess.run(command, check=True, timeout=60)
    elapsed = time.perf_counter() - started
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    reported_seconds = seconds + 6 if os.getenv("CUEFRAME_FIXTURE_LATE_REPORT") == "1" else seconds
    print(json.dumps(dict(folder=str(take), duration_seconds=reported_seconds, errors=[], warnings=[],
        files=[dict(path=str(clip), frames=seconds*30, source="main-video",
                    audio=audio, dropped_frames=0, audio_dropouts=0, duration_seconds=reported_seconds)],
        fixture_only=dict(ffmpeg_wall_s=elapsed,
            ffmpeg_cpu_s=(after.ru_utime+after.ru_stime)-(before.ru_utime+before.ru_stime),
            ffmpeg_child_peak_rss_kib=after.ru_maxrss))))


def request(url, op, body=None, headers=None):
    target = urlsplit(url)
    assert target.hostname == "127.0.0.1"
    con = http.client.HTTPConnection("127.0.0.1", target.port, timeout=90)
    try:
        if body is not None:
            con.request("POST", target.path + "native/" + op, json.dumps(body), {
                "Content-Type": "application/json", "X-Cueframe": "1",
                "Origin": "http://" + target.netloc})
        else:
            con.request("GET", target.path + op, headers=headers or {})
        r = con.getresponse()
        return r.status, r.read()
    finally:
        con.close()


def benchmark(url, folder, height, tone, policy=False):
    started = time.perf_counter()
    status, raw = request(url, "check", {"test_pattern": True, "composite": False,
                       "iso": True, "height": height, "duration_seconds": 10, "mic": tone})
    wall = time.perf_counter() - started
    assert status == 200, raw
    answer = json.loads(raw)
    assert answer["ok"] is True and len(answer["files"]) == 1, answer
    if policy:
        proof = answer["blood_policy"]
        assert proof["preflight"] is True and proof["expected_outputs"] == 1
        assert proof["receipt_phase"] == "complete" and proof["receipt_accepted"] is True, proof
    else:
        assert "blood_policy" not in answer
    media = answer["files"][0]
    assert media["exists"] and media["mp4_headers_ok"] and media["frames"] == 300
    assert media["audio_tracks"] == int(tone)
    clip = Path(media["path"])
    assert folder in clip.resolve().parents
    # Check local playback route serves exact initial bytes; no arbitrary file paths.
    code, data = request(url, "play/0", headers={"Range": "bytes=0-31", "Sec-Fetch-Site": "same-origin"})
    assert code == 206 and data == clip.read_bytes()[:32]
    stats = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(clip)], timeout=60))
    video = next(s for s in stats["streams"] if s["codec_type"] == "video")
    audio = [s for s in stats["streams"] if s["codec_type"] == "audio"]
    assert video["codec_name"] == "h264" and video["height"] == height
    assert video["width"] == height*16//9 and int(video["nb_read_frames"]) == 300
    assert abs(float(video["duration"])-10) <= 0.1
    assert len(audio) == int(tone)
    if tone:
        assert audio[0]["codec_name"] == "aac" and int(audio[0]["sample_rate"]) == 48000
        assert abs(float(audio[0]["duration"])-10) <= 0.1
    # Independently decode every stream, not just the MP4 header.
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", str(clip),
                    "-map", "0", "-f", "null", "-"], check=True, timeout=60)
    packets = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_packets", "-show_entries",
        "packet=stream_index,pts_time,dts_time,duration_time", "-of", "json", str(clip)], timeout=60))["packets"]
    starts, ends = {}, {}
    last_pts, last_dts = {}, {}
    for packet in packets:
        i = packet["stream_index"]
        pts, dts = float(packet["pts_time"]), float(packet["dts_time"])
        assert i not in last_pts or pts > last_pts[i]
        assert i not in last_dts or dts > last_dts[i]
        last_pts[i], last_dts[i] = pts, dts
        starts.setdefault(i, pts)
        ends[i] = pts + float(packet["duration_time"])
    assert len(starts) == 1 + int(tone)
    assert max(abs(v) for v in starts.values()) <= 0.05
    av_end_delta_ms = (max(ends.values()) - min(ends.values())) * 1000
    assert av_end_delta_ms <= 60
    recorded = json.loads(Path(answer["report_path"]).read_text())
    evidence = recorded["fixture_only"]
    evidence.update(height=height, fps=30, decoded=300, synthetic_audio=tone,
                    sha256=hashlib.sha256(clip.read_bytes()).hexdigest(),
                    bytes=clip.stat().st_size, api_wall_s=wall, monotonic_pts_dts=True, av_end_delta_ms=av_end_delta_ms)
    if policy:
        evidence["blood_policy"] = proof
    print(json.dumps(evidence, sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--engine":
        fixture()
    else:
        assert sys.platform.startswith("linux")
        selected = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
        with tempfile.TemporaryDirectory(prefix="cueframe-integrity-") as temp:
            base = Path(temp)
            cli = base / "fake-isocast"
            shutil.copyfile(__file__, cli)
            cli.chmod(0o700)
            folder = base / "takes"
            folder.mkdir()
            policy = base / "cueframe-core" if selected else None
            args = [ROOT / "target/release/cueframe", "isocast-blood" if policy else "isocast", cli, folder]
            if policy:
                shutil.copyfile(selected, policy)
                policy.chmod(0o700)
                args.append(policy)
            proc = subprocess.Popen(args + ["--headless"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
            try:
                url = proc.stdout.readline().strip()
                assert url.startswith("http://127.0.0.1:")
                if policy:
                    code, _ = request(url, "check", {"test_pattern":True,"composite":False,"iso":True,"height":720,"duration_seconds":10,"mic":True,"system_audio":True})
                    assert code != 200 and not list(folder.iterdir())
                    print("Blood preflight rejects illegal Direct two-audio combination before capture: PASS")
                benchmark(url, folder.resolve(), 720, False, bool(policy))
                benchmark(url, folder.resolve(), 1080, True, bool(policy))
                if policy:
                    before = sorted(folder.iterdir())
                    policy.rename(base / "unavailable-core")
                    code,_ = request(url,"check",{"test_pattern":True,"composite":False,"iso":True,"height":720,"duration_seconds":10})
                    assert code != 200 and sorted(folder.iterdir()) == before
                    print("Unavailable Blood executable fails closed before capture: PASS")
                    (base / "unavailable-core").rename(policy)
                print("Local real-MP4/FFmpeg fixture capture contract, decode and byte-range playback: PASS")
            finally:
                proc.terminate()
                proc.wait(timeout=10)
            if policy:
                bad_folder=base/"bad-receipt"
                bad_folder.mkdir()
                proc=subprocess.Popen([ROOT/"target/release/cueframe","isocast-blood",cli,bad_folder,policy,"--headless"],
                    stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,text=True,env={**os.environ,"CUEFRAME_FIXTURE_LATE_REPORT":"1"})
                try:
                    url=proc.stdout.readline().strip()
                    status,raw = request(url,"check",{"test_pattern":True,"composite":False,"iso":True,"height":720,"duration_seconds":10})
                    assert status == 200,raw
                    result=json.loads(raw)
                    assert result["ok"] is False and result["blood_policy"]["receipt_phase"]=="needs_review"
                    assert Path(result["files"][0]["path"]).is_file()
                    print("Inconsistent long receipt downgraded by Blood, recording preserved: PASS")
                finally:
                    proc.terminate()
                    proc.wait(timeout=10)
