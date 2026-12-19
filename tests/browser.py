"""End-to-end recorder test. Run python tests/browser.py [--full] with Playwright Chromium and FFmpeg."""
import csv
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
    page.evaluate("window.previewDelay=channels.voice.delay")
    page.click("#test")
    page.wait_for_function("!!session")
    assert page.evaluate("window.previewDelay !== channels.voice.delay")
    assert page.locator("#size").is_disabled()
    page.wait_for_timeout(650)
    page.keyboard.press("k")
    assert page.evaluate("session.markers.length === 1")
    page.keyboard.press("4")
    page.wait_for_timeout(300)
    assert page.evaluate("scene===3 && master.gain.value===0 && channels.voice.gate.gain.value===0")
    page.click("#quickMark")
    page.keyboard.press("2")
    page.keyboard.press("m")
    assert page.evaluate("channels.voice.muted && channels.voice.gate.gain.value === 0")
    assert page.evaluate("session.markers.length === 2")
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
    original = Path(dl.value.suggested_filename).stem
    fields = page.locator(".markerRow input")
    assert fields.count() == 2
    fields.nth(0).fill('First, "shot"')
    fields.nth(1).fill("=1+7")
    page.click("#close")
    page.click("#library")
    page.wait_for_function("document.getElementById('take').readyState >= 2")
    assert fields.nth(0).input_value() == 'First, "shot"'
    page.locator(".markerRow button").first.click()
    page.wait_for_function("document.getElementById('take').currentTime > 0.35")
    with page.expect_download() as markers:
        page.click("#saveMarkers")
    assert markers.value.suggested_filename == original + "-markers.csv"
    with markers.value.path().open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [r["Scene"] for r in rows] == ["Gameplay", "Break"]
    assert [r["Note"] for r in rows] == ['First, "shot"', "'=1+7"]
    assert 0 < int(rows[0]["Milliseconds"]) < int(rows[1]["Milliseconds"])
    with page.expect_download() as dl:
        page.click("#report")
    report = json.loads(dl.value.path().read_text(encoding="utf-8"))
    assert report["check"] and not report["interrupted"]
    assert "=1+7" not in json.dumps(report)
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
    # Model independent loss of screen sound, then video, during another take.
    page.click("#record")
    page.wait_for_function("!!session")
    page.wait_for_timeout(500)
    page.evaluate("""() => {
        const audio = main.stream.getAudioTracks()[0];
        audio.stop();
        audio.dispatchEvent(new Event('ended'));
    }""")
    assert page.evaluate("main && !main.ch && scene === 1 && session.changed")
    page.evaluate("""() => {
        const video = main.stream.getVideoTracks()[0];
        video.stop();
        video.dispatchEvent(new Event('ended'));
    }""")
    page.wait_for_function("!main && scene===3 && master.gain.value===0")
    page.wait_for_timeout(350)
    page.click("#record")
    page.wait_for_selector("#take")
    assert page.evaluate("last.report.source_events.length === 2")
    assert not page.locator("#clipMarkers").count()
    page.click("#close")
    page.click("#clear")
    assert page.evaluate("cueframeStudio.devices===0 && !cueframeStudio.busy")
    page.wait_for_function("ac.state==='suspended' && !scheduled")
    # An already-open permission request cannot reattach after Disconnect all.
    page.evaluate("""() => {
        navigator.mediaDevices.getDisplayMedia = () =>
            new Promise(resolve => { window.approve = resolve; });
    }""")
    page.click("#src-screen")
    page.wait_for_function("typeof window.approve==='function'")
    page.click("#clear")
    page.evaluate("""async () => {
        window.late = await navigator.mediaDevices.getUserMedia({video:true});
        window.approve(window.late);
    }""")
    page.wait_for_function("!pending && window.late.getVideoTracks()[0].readyState === 'ended'")
    assert page.evaluate("cueframeStudio.devices===0 && scene===3")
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
