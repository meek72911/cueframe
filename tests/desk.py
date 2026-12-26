#!/usr/bin/env python3
"""Exercise both native tabs against the real Cueframe server with a stub Isocast.

On Linux run cargo build --locked, then python tests/desk.py. Requires Playwright
Chromium (or a CHROMIUM path). The fixture records JSON, never real media, and
cannot initiate output or connect to a streaming provider.
"""
import json
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def header_fixture():
    """Top-level box fixture, not playable video. The review test substitutes real MP4."""
    def box(kind, payload):
        return struct.pack(">I4s", 8 + len(payload), kind) + payload
    return (box(b"ftyp", b"isom" + bytes(4))
            + box(b"mdat", b"simulated data only")
            + box(b"moov", box(b"free", b"")))


def fixture():
    args = sys.argv[1:]
    assert args[:2] == ["--engine", "local"] and args[-1] == "--json"
    assert "ISOCAST_ENGINE" not in os.environ
    op = args[2:-1]
    base = Path(__file__).parent
    with (base / "commands").open("a", encoding="utf-8") as log:
        print(json.dumps(op), file=log)
    streaming = base / "streaming"
    replay = base / "replay"
    current = base / "current"
    scene = current.read_text() if current.exists() else "game"
    if op[0] == "stream":
        assert op[2:4] == ["--canvas", "main"]
        if op[1] == "start":
            assert op[4:] == ["--only", "selected"]
            streaming.touch()
        elif op[1] == "stop":
            assert op[4:] == ["--only", "selected"]
            streaming.unlink()
        else:
            assert op[1] == "status"
        target = dict(id="selected", service="youtube", enabled=True, key_set=True,
                      state="live" if streaming.exists() else "offline", total_kbps=6100,
                      dropped_frames=2, reconnects=1, server="rtmps://private.invalid/local",
                      last_error="PRIVATE", elapsed_seconds=67.5, audio_dropouts=2)
        if (base / "reroute").exists():
            target["server"] = "rtmps://private.invalid/other"
        if (base / "lost-status").exists():
            raise RuntimeError("No response")
        if (base / "bitrate").exists():
            target["total_kbps"] = 4545
        disabled = dict(target, id="main", enabled=False, state="offline")
        result = dict(target, destinations=[disabled, target])
    elif op[0] == "get":
        if (base / "slow-refresh").exists():
            import time
            end = time.monotonic() + 3
            while streaming.exists() and time.monotonic() < end:
                time.sleep(0.05)
            if not streaming.exists():
                (base / "stopped-while-busy").touch()
        result = dict(setup=dict(scenes=[dict(id="game", name="Game"),
                                        dict(id="camera", name="Facecam")],
                                 stream=dict(server="PRIVATE")))
    elif op[0] == "scene":
        assert op[1:4] in (["camera", "--canvas", "main"], ["game", "--canvas", "main"])
        assert op[4:] in (["--fade", "300"], ["--cut"])
        current.write_text(op[1])
        result = dict(scene=op[1])
    elif op[0] == "status":
        result = dict(scene=scene, state="recording", last_error="PRIVATE")
    elif op[0] == "replay":
        assert op[2:] == ["--canvas", "main"]
        if op[1] == "start":
            replay.touch()
        elif op[1] == "stop":
            replay.unlink()
        else:
            assert op[1] in ("status", "save")
        result = dict(state="running" if replay.exists() else "off", seconds=30,
                      buffered_seconds=12.5, dropped_frames=1)
        if op[1] == "save":
            assert replay.exists()
            result = dict(path="PRIVATE", seconds=12.5, frames=375)
    elif op[0] == "marker":
        assert op[1] == "Moment 1"
        result = dict(label=op[1], take=1, time_seconds=4.5)
    elif op[0] == "doctor":
        result = dict(machine=dict(chip="TestCPU", memory_gb=16, hardware_encoders=["NVENC"]),
                      windows_gpu=dict(graphics_adapter=dict(name="TestGPU")),
                      checks=[dict(name="disk", status="ok", detail="PRIVATE")])
    elif op[0] == "devices":
        result = dict(displays=[dict(id="display-0", name="Laptop", main=True, width=1920, height=1080)],
                      cameras=[dict(id="card", name="Capture card"), dict(id="cam", name="Camera")],
                      microphones=[dict(id="headset", name="Headset"), dict(id="card-in", name="HDMI")],
                      windows=[dict(id=45, title="Mirror", app="Phone", bundle_id="C:/Tools/mirror.exe")])
        if (base / "lost-card").exists():
            result["cameras"].pop(0)
        if (base / "new-window").exists():
            result["windows"][0]["title"] = "Different document"
        if (base / "ambiguous").exists():
            result["windows"].append(dict(result["windows"][0], id=46, title="Mirror – Other phone"))
    elif op[0] in ("setup", "record"):
        setup = json.loads(Path(op[2 if op[0] == "setup" else 1]).read_text())
        assert "stream" not in setup
        assert setup["canvas"]["fps"] == 30
        direct = not setup["recording"]["program"]["enabled"]
        if direct:
            assert setup["recording"]["iso"]["enabled"]
            assert setup["recording"]["iso"]["sources"] == ["main-video"]
            (base / ("direct-" + op[0])).write_text(json.dumps(setup))
        if op[0] == "setup":
            assert op[1] == "check"
            if setup["sources"][0]["kind"] == "window":
                (base / "window-plan").write_text(json.dumps(setup))
            result = dict(valid=True, issues=[])
        else:
            assert op[2:5] == ["--seconds", "10", "--folder"]
            if not direct:
                (base / "plan").write_text(json.dumps(setup))
            partial = (base / "partial").exists()
            folder = Path(op[5]) / ("Direct" if direct else "Partial" if partial else "Test project")
            folder.mkdir()
            files = []
            for src in (["main-video"] if direct else ["program", "main-video", "facecam"]):
                path = folder / (src + ".mp4")
                path.write_bytes(header_fixture())
                files.append(dict(path=str(path), frames=300, source=src, audio=["voice", "game"],
                                  dropped_frames=0, audio_dropouts=0))
            result = dict(folder=str(folder), duration_seconds=10, errors=[], warnings=[], files=files)
            if partial:
                del files[0]["dropped_frames"]
                files[0]["audio_stops"] = [dict(source="voice")]
    elif op[:2] == ["collection", "import"]:
        assert "--switch" in op and "stream" not in json.loads(Path(op[2]).read_text())
        result = dict(switched=True)
    else:
        raise ValueError("Unexpected action")
    print(json.dumps(result))


def review(page, base):
    from playwright.sync_api import expect
    errors = []
    prompts = []
    decisions = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(6000)

    def answer(dialog):
        prompts.append(dialog.message)
        if decisions and decisions.pop(0):
            dialog.accept()
        else:
            dialog.dismiss()

    def click(selector):
        page.click(selector)
        page.locator("main[aria-busy=true]").wait_for(state="detached")

    page.on("dialog", answer)
    click("#nativeTab")
    click("#scan")
    expect(page.locator("#nativeHeading")).to_have_text("Devices found")
    click("#diagnose")
    expect(page.locator("#nativeMessage")).to_contain_text("TestGPU")
    click("#validate")
    expect(page.locator("#nativeHeading")).to_have_text("Settings accepted")
    expect(page.locator("#direct")).not_to_be_checked()
    page.check("#direct")
    expect(page.locator("#saveSetup")).to_be_disabled()
    expect(page.locator("#useSetup")).to_be_disabled()
    expect(page.locator("#height")).to_be_enabled()
    page.select_option("#height", "1080")
    click("#validate")
    assert json.loads((base / "direct-setup").read_text())["sources"][0]["height"] == 1080
    click('[data-source="screen"]')
    expect(page.locator("#height")).to_be_disabled()
    expect(page.locator("#nativeInfo")).to_contain_text("Source size")
    page.select_option("#duration", "10")
    decisions.append(True)
    click("#runNative")
    assert json.loads((base / "direct-record").read_text())["sources"][0]["kind"] == "display"
    assert (base / "takes/Direct/Cueframe-check.json").exists()
    page.check("#separate")
    expect(page.locator("#direct")).to_be_disabled()
    expect(page.locator("#direct")).not_to_be_checked()
    page.uncheck("#separate")
    page.select_option("#face", "cam")
    expect(page.locator("#direct")).to_be_disabled()
    page.select_option("#face", "")
    page.select_option("#voiceIn", "headset")
    expect(page.locator("#direct")).to_be_enabled()
    page.locator("#offset").fill("80")
    expect(page.locator("#direct")).to_be_disabled()
    page.locator("#offset").fill("0")
    page.select_option("#gameIn", "card-in")
    expect(page.locator("#direct")).to_be_disabled()
    page.select_option("#voiceIn", "")
    page.select_option("#gameIn", "")
    expect(page.locator("#direct")).to_be_enabled()
    click('[data-source="window"]')
    expect(page.locator("#runNative")).to_be_disabled()
    click("#findWindows")
    expect(page.locator("#nativeHeading")).to_have_text("Windows found")
    expect(page.locator("#picture")).to_have_value("45")
    (base / "new-window").touch()
    click("#findWindows")
    expect(page.locator("#runNative")).to_be_disabled()
    expect(page.locator("#picture option:checked")).to_contain_text("Unavailable")
    (base / "new-window").unlink()
    click("#findWindows")
    expect(page.locator("#picture")).to_have_value("45")
    (base / "ambiguous").touch()
    click("#saveSetup")
    expect(page.locator("#nativeMessage")).to_contain_text("window changed")
    assert not (base / "window-plan").exists()
    (base / "ambiguous").unlink()
    click("#saveSetup")
    expect(page.locator("#nativeHeading")).to_have_text("Setup saved")
    source = json.loads((base / "window-plan").read_text())["sources"][0]
    assert source["app"] == "C:/Tools/mirror.exe" and source["title"] == "Mirror"
    click('[data-source="card"]')
    for key, value in (("picture", "card"), ("face", "cam"), ("corner", "tl"),
                       ("gameIn", "card-in"), ("voiceIn", "headset"), ("duration", "10"),
                       ("height", "1080")):
        page.select_option("#" + key, value)
    (base / "lost-card").touch()
    click("#scan")
    expect(page.locator("#picture option:checked")).to_contain_text("Unavailable")
    expect(page.locator("#runNative")).to_be_disabled()
    expect(page.locator("#saveSetup")).to_be_disabled()
    click('[data-source="screen"]')
    click('[data-source="card"]')
    expect(page.locator("#runNative")).to_be_disabled()
    (base / "lost-card").unlink()
    click("#scan")
    expect(page.locator("#picture")).to_have_value("card")
    page.check("#separate")
    page.locator("#offset").fill("120")
    expect(page.locator("#camBadge")).to_have_class("tl")
    click("#saveSetup")
    expect(page.locator("#nativeHeading")).to_have_text("Setup saved")
    decisions.extend([False, True])
    click("#runNative")
    assert not (base / "plan").exists()
    click("#runNative")
    expect(page.locator("#nativeHeading")).to_have_text("Recording saved")
    expect(page.locator("#nativeMessage")).to_contain_text("300 frames")
    assert (base / "takes/Test project/Cueframe-check.json").is_file()
    plan = json.loads((base / "plan").read_text())
    assert plan["canvas"]["height"] == 1080 and plan["recording"]["iso"]["enabled"]
    sources = {s["id"]: s for s in plan["sources"]}
    assert sources["main-video"]["device"] == "card" and sources["facecam"]["device"] == "cam"
    assert sources["voice"]["audio"]["offset_ms"] == 120
    assert sources["game"]["device"] == "card-in"
    assert sources["game"]["audio_filters"][0]["sidechain_source"] == "voice"
    (base / "partial").touch()
    decisions.append(True)
    click("#runNative")
    expect(page.locator("#nativeMessage")).to_contain_text("Partial metrics")
    expect(page.locator("#nativeMessage")).to_contain_text("unknown missed frames")
    expect(page.locator("#nativeMessage")).to_contain_text("at least 1 audio stop")
    decisions.append(True)
    click("#useSetup")
    expect(page.locator("#nativeHeading")).to_have_text("Collection selected")
    click("#liveTab")
    click("#loadLive")
    expect(page.locator("#targets button").first).to_be_disabled()
    expect(page.locator("#targets button").last).to_be_enabled()
    assert "PRIVATE" not in page.locator("#livePanel").inner_text()
    assert "private.invalid" not in page.locator("#livePanel").inner_text()
    page.uncheck("#follow")
    (base / "reroute").touch()
    decisions.append(True)
    click("#targets .target:last-child button")
    expect(page.locator("#deskHealth")).to_contain_text("Status unknown")
    # A failed start could still have reached Isocast. Only Stop may remain enabled.
    expect(page.locator("#targets button").last).to_have_text("Stop stream")
    expect(page.locator("#liveMessage")).to_contain_text("server changed")
    assert not (base / "streaming").exists()
    (base / "reroute").unlink()
    click("#loadLive")
    decisions.extend([False, True])
    click("#targets .target:last-child button")
    assert "YouTube" in prompts[-1] and "selected" in prompts[-1]
    assert not (base / "streaming").exists()
    click("#targets .target:last-child button")
    expect(page.locator("#targets")).to_contain_text("6100 kbps")
    assert (base / "streaming").is_file()
    expect(page.locator("#targets")).to_contain_text("1:07")
    expect(page.locator("#targets")).to_contain_text("2 audio gaps")
    (base / "bitrate").touch()
    page.check("#follow")
    expect(page.locator("#targets")).to_contain_text("4545 kbps")
    page.uncheck("#follow")
    (base / "lost-status").touch()
    click("#loadLive")
    expect(page.locator("#deskHealth")).to_contain_text("Status unknown")
    expect(page.locator("#targets button").last).to_be_enabled()
    (base / "lost-status").unlink()
    click("#loadLive")
    page.select_option("#transition", "fade")
    click('#cuts [data-key="camera"]')
    assert (base / "current").read_text() == "camera"
    page.select_option("#transition", "cut")
    click('#cuts [data-key="game"]')
    assert (base / "current").read_text() == "game"
    page.fill("#label", "Moment 1")
    click("#mark")
    expect(page.locator("#liveMessage")).to_contain_text("Marker saved")
    click("#roll")
    expect(page.locator("#buffer")).to_contain_text("12s buffered")
    click("#clip")
    expect(page.locator("#liveMessage")).to_contain_text("Saved 13s")
    decisions.append(True)
    click("#roll")
    assert not (base / "replay").exists()
    (base / "slow-refresh").touch()
    page.click("#loadLive")
    expect(page.locator("#livePanel")).to_have_attribute("aria-busy", "true")
    expect(page.locator("#cuts button")).to_have_count(0)
    decisions.append(True)
    click("#targets .target:last-child button")
    assert (base / "stopped-while-busy").exists()
    assert not (base / "streaming").exists()
    assert not decisions
    click("#quickTab")
    expect(page.locator("#record")).to_be_enabled()
    calls = [json.loads(line) for line in (base / "commands").read_text().splitlines()]
    assert sum(op[:2] == ["stream", "start"] for op in calls) == 1
    assert sum(op[:2] == ["stream", "stop"] for op in calls) == 1
    assert not errors, errors
    print(f"Passed {len(calls)} simulated native calls and {len(prompts)} confirmations")


def main():
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        base = Path(temp)
        cli = base / "isocast"
        cli.write_bytes(Path(__file__).read_bytes())
        cli.chmod(0o700)
        binary = Path(os.getenv("CUEFRAME_BIN", ROOT / "target/debug/cueframe"))
        server = subprocess.Popen([binary, "isocast", cli, base / "takes", "--headless"],
                                  stdout=subprocess.PIPE, text=True)
        try:
            url = server.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:")
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or None)
            try:
                page = browser.new_page(viewport={"width": 1366, "height": 800})
                page.goto(url)
                review(page, base)
            finally:
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=5)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--engine"]:
        fixture()
    else:
        main()
