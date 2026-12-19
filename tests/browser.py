"""End-to-end recorder test. Run python tests/browser.py [--full] with Playwright Chromium and FFmpeg."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

studio = Path(__file__).resolve().parents[1] / "studio"


def page_source():
    text = (studio / "index.html").read_text(encoding="utf-8")
    for marker, name in [("STYLE", "style.css"), ("ART", "art.js"), ("APP", "app.js")]:
        text = text.replace(f"/* {marker} */", (studio / name).read_text(encoding="utf-8"))
    return text


def verify(page, folder, full):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)
    page.goto((folder / "studio.html").as_uri())
    assert not errors, errors
    assert page.evaluate("cueframeStudio.reserve()")
    assert page.locator("#test").is_disabled()
    assert page.locator("#src-mic").is_disabled()
    page.evaluate("cueframeStudio.release()")
    page.click("#format")
    assert page.evaluate("[canvas.width,canvas.height]") == [720, 1280]
    for key in ["cam", "mic"]:
        page.click("#src-" + key)
        page.click("#attach")
        page.wait_for_selector("#src-" + key + ".on")
    assert not page.evaluate("cueframeStudio.reserve()")
    page.locator("#micDelay").fill("150")
    page.wait_for_function("channels.voice.delay.delayTime.value > .10")
    # Substitute a virtual video feed for the OS surface picker, keeping the
    # rest of capture, composition, audio and encoding real.
    page.evaluate("""navigator.mediaDevices.getDisplayMedia=async()=>
        navigator.mediaDevices.getUserMedia({video:{width:640,height:360},audio:true})""")
    page.click("#src-screen")
    page.wait_for_selector("#src-screen.on")
    assert page.evaluate("cueframeStudio.devices") == 3
    page.click("#test")
    page.wait_for_function("!!session")
    assert page.locator("#size").is_disabled()
    page.wait_for_timeout(650)
    page.keyboard.press("4")
    page.wait_for_timeout(300)
    assert page.evaluate("scene===3 && master.gain.value===0 && channels.voice.gate.gain.value===0")
    page.keyboard.press("2")
    page.keyboard.press("m")
    assert page.evaluate("channels.voice.muted")
    page.keyboard.press("m")
    page.wait_for_timeout(1500)
    if not full:
        page.click("#record")
    page.wait_for_selector("#take", timeout=40000)
    page.wait_for_function("document.getElementById('take').readyState >= 2")
    with page.expect_download() as dl:
        page.click("#download")
    clip = folder / "clip.webm"
    dl.value.save_as(clip)
    with page.expect_download() as dl:
        page.click("#report")
    report = json.loads(dl.value.path().read_text(encoding="utf-8"))
    assert report["check"] and not report["interrupted"]
    print("Stream Check", report)
    if full:
        assert 29.5 < report["seconds"] < 31
    data = subprocess.check_output(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(clip)])
    streams = {s["codec_type"]: s for s in json.loads(data)["streams"]}
    video = streams["video"]
    assert int(streams["audio"]["nb_read_frames"]) > 0
    assert (video["width"], video["height"]) == (720,1280)
    assert report["encoded_frames"] == int(video["nb_read_frames"]) > 0
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-xerror", "-i", str(clip), "-f", "null", "-"], check=True)
    page.click("#close")
    page.click("#clear")
    assert page.evaluate("cueframeStudio.devices===0 && !cueframeStudio.busy")
    page.wait_for_function("ac.state==='suspended' && !scheduled")
    assert not errors, errors
    print("Passed browser and FFmpeg checks")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        base = Path(tmp)
        (base / "studio.html").write_text(page_source(), encoding="utf-8")
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or None,
            args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
        )
        try:
            verify(browser.new_page(), base, "--full" in sys.argv)
        finally:
            browser.close()
