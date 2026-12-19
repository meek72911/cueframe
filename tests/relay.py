"""Run after cargo build --locked. Uses only fake media and a loopback RTMP receiver.

Requires Python Playwright with Chromium, ffmpeg (libx264, AAC, RTMP) and ffprobe.
Set CHROMIUM to a custom browser executable if needed. Use --full for 30 seconds.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "target" / "debug" / ("cueframe.exe" if os.name == "nt" else "cueframe")
RTMP = "rtmp://127.0.0.1:1935/live/cueframe"


@contextmanager
def process(args, **kwargs):
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, **kwargs) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()


def check_clip(path, seconds):
    output = subprocess.check_output([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams",
        "-show_format", "-of", "json", str(path),
    ])
    data = json.loads(output)
    streams = {s["codec_type"]: s for s in data["streams"]}
    video, audio = streams["video"], streams["audio"]
    assert (video["width"], video["height"]) == (1280, 720)
    assert int(audio["nb_read_frames"]) > 0 and int(video["nb_read_frames"]) > 0
    if path.suffix == ".flv":
        assert video["codec_name"] == "h264" and audio["codec_name"] == "aac"
        assert abs(float(data["format"]["duration"]) - seconds) < 1.5
    # Check the actual packet clock. A frame-rate timebase in the null muxer
    # can round two adjacent VFR timestamps to the same integer.
    packets = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "packet=stream_index,dts",
        "-of", "json", str(path)]))["packets"]
    for stream in streams.values():
        ticks = [pkt["dts"] for pkt in packets if pkt["stream_index"] == stream["index"]]
        assert ticks and all(a < b for a,b in zip(ticks,ticks[1:])), "Invalid timestamp order"
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-xerror", "-i",
        str(path), "-fps_mode:v", "passthrough", "-enc_time_base:v", "1:1000", "-f", "null", "-",
    ], check=True)
    print(path.name, video["codec_name"], video["nb_read_frames"], "video frames,",
          audio["codec_name"], audio["nb_read_frames"], "audio frames")
    return int(video["nb_read_frames"])


def verify(page, receiver, url, folder, seconds):
    errors, posts = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept() if dialog.type == "confirm" else dialog.dismiss())

    def response(r):
        if r.request.method == "POST":
            posts.append((urlsplit(r.url).path.split("/")[-1], r.status))

    page.on("response", response)
    page.set_default_timeout(12000)
    page.goto(url)
    assert not errors, errors
    for name in ("cam", "mic"):
        page.click("#src-" + name)
        page.click("#attach")
        page.wait_for_selector("#src-" + name + ".on")
    assert receiver.poll() is None, "Could not start the loopback receiver. Is port 1935 busy?"
    page.click("#relay")
    page.wait_for_function("session?.mode==='relay'")
    page.wait_for_function("session.ownsRelay")
    # A second tab must be rejected without accidentally stopping this receiver.
    other = page.context.new_page()
    other.on("dialog", lambda dialog: dialog.accept())
    other_posts = []
    other.on("response", lambda r: other_posts.append(
        (r.url.split("/")[-1], r.status)) if r.request.method == "POST" else None)
    other.goto(url)
    other.click("#relay")
    other.wait_for_function("!cueframeStudio.busy")
    other.close()
    assert other_posts == [("start", 409)], other_posts
    page.bring_to_front()
    page.wait_for_function(
        "seconds => !session || performance.now()-session.began >= seconds*1000",
        arg=seconds, timeout=(seconds + 10) * 1000,
    )
    assert page.evaluate("session?.mode==='relay'"), posts
    assert ("chunk", 200) in posts
    page.click("#record")
    page.wait_for_selector("#take", timeout=30000)
    assert receiver.wait(timeout=10) == 0
    assert posts[0] == ("start", 200) and posts[-1] == ("stop", 200), posts
    assert all(status == 200 for _, status in posts), posts
    assert not page.evaluate("last.report.interrupted")
    assert not errors, errors
    with page.expect_download() as dl:
        page.click("#download")
    dl.value.save_as(folder / "copy.webm")
    page.click("#close")
    page.click("#clear")
    print("Sent", len(posts) - 2, "chunks to the local receiver")


def run(folder, pw, seconds):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg missing")
    with process(
        [APP, "relay", ffmpeg, "--headless"], stdout=subprocess.PIPE, text=True
    ) as app, process([
        ffmpeg, "-nostdin", "-loglevel", "fatal", "-listen", "1", "-timeout", "20",
        "-i", RTMP, "-c", "copy", "-f", "flv", folder / "received.flv",
    ]) as receiver:
        url = app.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:")
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or None,
            args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
        )
        try:
            verify(browser.new_context().new_page(), receiver, url, folder, seconds)
        finally:
            browser.close()
    counts = [check_clip(folder / name, seconds) for name in ("copy.webm", "received.flv")]
    assert counts[0] == counts[1], f"Relay frame mismatch: {counts}"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        run(Path(tmp), pw, 30 if "--full" in sys.argv else 6)
