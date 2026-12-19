"""Exercise local report advice, private summaries and switching output angles.
Needs the debug build, Linux Chromium, Playwright and FFmpeg. No devices or service.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def wait_video(page, predicate):
    # Use direct CDP evaluations so the application can keep eval disabled.
    import time
    until=time.monotonic()+8
    while time.monotonic()<until:
        if page.evaluate(predicate):return
        time.sleep(.05)
    raise AssertionError(page.evaluate("() => {const v=document.querySelector('#nativeVideo');return [v.currentSrc,v.currentTime,v.readyState,v.error?.message]}"))

def verify(page, base):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('dialog', lambda prompt: prompt.accept())
    page.set_default_timeout(10000)
    page.click('#nativeTab')
    page.click('#readReport')
    file = page.locator('#reportFile')
    file.set_input_files(dict(name='empty.json', mimeType='application/json', buffer=b'{}'))
    expect(page.locator('#advice')).to_contain_text('Choose a complete')
    data = {"duration_seconds": 30.0, "folder": "PRIVATE", "errors": [], "warnings": ["PRIVATE"],
            "files": [{"audio":["PRIVATE"],"frames":800,"dropped_frames":100,"audio_dropouts":2}]}
    file.set_input_files(dict(name='sample.json', mimeType='application/json', buffer=json.dumps(data).encode()))
    expect(page.locator('#advice')).to_contain_text('100 dropped frames')
    with page.expect_download() as dl:
        page.get_by_text('Save plain summary').click()
    text = dl.value.path().read_text()
    assert 'PRIVATE' not in text and '2 audio dropouts' in text
    page.get_by_text('Use 720p for next Windows check').click()
    expect(page.locator('#height')).to_have_value('720')
    expect(page.locator('#separate')).not_to_be_checked()
    page.click('#scan')
    page.select_option('#face','cam')
    page.check('#separate')
    page.select_option('#duration','10')
    page.click('#runNative')
    page.click('#playNative')
    expect(page.locator('#outputs button')).to_have_count(3)
    wait_video(page,"document.querySelector('#nativeVideo').readyState>=2")
    page.evaluate("document.querySelector('#nativeVideo').currentTime=1.5")
    wait_video(page,"!document.querySelector('#nativeVideo').seeking")
    page.locator('#outputs button').last.click()
    wait_video(page,"""() => {
       const v=document.querySelector('#nativeVideo')
       return v.readyState>=2 && v.currentSrc.endsWith('/play/2') &&
         Math.abs(v.currentTime-1.5)<0.1
    }""")
    assert not errors,errors
    print("Report advice, private summary and output switching passed.")


with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
    base = Path(temp)
    cli = base/'isocast'
    fixture = (ROOT/'tests/desk.py').read_text()
    fixture = fixture.replace('path.write_bytes(b"simulated data only")',
                              "path.write_bytes((base/'pattern.mp4').read_bytes())")
    cli.write_text(fixture)
    cli.chmod(0o700)
    subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:duration=3:rate=30',
                    '-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p',str(base/'pattern.mp4')],check=True)
    p = subprocess.Popen([ROOT/'target/debug/cueframe','isocast',cli,base/'takes','--headless'],
                         stdout=subprocess.PIPE,text=True)
    try:
        url = p.stdout.readline().strip()
        assert url.startswith('http://127.0.0.1:')
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or None)
        page = browser.new_page()
        page.goto(url)
        verify(page,base)
        browser.close()
    finally:
        p.terminate()
        p.wait(timeout=5)
