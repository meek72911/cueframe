#!/usr/bin/env python3
"""Isocast CLI contract double. Outputs dummy bytes, never real footage."""
import json
import os
import struct
from pathlib import Path
import sys

args = sys.argv[1:]
assert args[:2] == ["--engine", "local"]
assert "ISOCAST_ENGINE" not in os.environ
assert args[-1] == "--json"
action = args[2]

if action == "devices":
    print(json.dumps({
        "displays": [{"id": "panel", "name": "Laptop", "main": True,
                      "width": 1920, "height": 1080}],
        "cameras": [{"id": "usb", "name": "Webcam"}],
        "microphones": [{"id": "mic", "name": "Headset", "default": True},
                        {"id": "card-audio", "name": "HDMI", "default": False}],
        "windows": [
            {"app": "scrcpy", "id": 31, "title": "Phone", "bundle_id": r"C:\Tools\scrcpy.exe"},
            {"app": "Editor", "id": 33, "title": "Notes", "bundle_id": r"C:\Apps\Editor.exe"},
            {"app": "Editor", "id": 34, "title": "private notes", "bundle_id": r"C:\Apps\Editor.exe"},
            {"app": "No title", "id": 35, "title": None}
        ]
    }))
elif action == "doctor":
    print(json.dumps({
        "machine": {"chip": "Processor", "hardware_encoders": ["NVENC"]},
        "windows_gpu": {"graphics_adapter": {"name": "GPU 0"}},
        "checks": [{"name": "disk", "status": "problem", "detail": "private path"}],
    }))
    sys.exit(1)  # A useful doctor response can have a nonzero exit code.
elif action == "status":
    print(json.dumps({
        "state": "idle", "last_error": "private details",
        "replay": {"state": "running", "buffered_seconds": 21.1},
        "windows_gpu": {"encoders": [{"provider": "NVENC",
                                      "encoder_adapter": {"name": "GPU 1"}}]}
    }))
elif action == "setup":
    assert args[3] == "check"
    path = Path(args[4])
    setup = json.loads(path.read_text())
    assert "stream" not in setup
    print(json.dumps({"valid": True, "issues": []}))
elif action == "record":
    assert args[4] == "--seconds" and args[6] == "--folder"
    setup = json.loads(Path(args[3]).read_text())
    assert "stream" not in setup
    assert setup["canvas"]["fps"] == 30
    assert setup["recording"]["program"]["enabled"]
    seconds = int(args[5])
    if seconds == 5:
        print("error: camera.format: private device ID", file=sys.stderr)
        sys.exit(1)
    folder = Path(args[7]) / "Project with spaces"
    folder.mkdir(exist_ok=True)
    clip = folder / "example.mp4"
    if seconds != 4:
        def box(kind, payload):
            return struct.pack(">I4s", 8 + len(payload), kind) + payload
        headers = box(b"ftyp", b"isom" + bytes(4)) + box(b"mdat", b"fixture only")
        if seconds != 11:
            headers += box(b"moov", box(b"free", b""))
        if seconds == 13:
            # truncated extended-size box
            headers += b"\x00\x00\x00\x01free\x00"
        clip.write_bytes(headers)
    elif clip.exists():
        clip.unlink()
    report = {
        "folder": str(folder), "duration_seconds": seconds,
        "errors": ["private device failure"] if seconds == 2 else [],
        "warnings": [], "files": [{
            "path": str(clip), "frames": seconds * 30,
            "source": "program", "audio": ["voice"],
            "dropped_frames": 3 if seconds == 2 else 0,
            "audio_dropouts": 1 if seconds == 2 else 0,
        }]
    }
    file = report["files"][0]
    if seconds == 6:
        del file["audio_dropouts"]
    if seconds == 7:
        report["video_recovery"] = {"incident_count": 1, "incidents": []}
        file["audio_stops"] = [{"source": "voice", "reason": "private"}]
    if seconds == 8:
        report["files"].append(dict(file))
    if seconds == 9:
        file["duration_seconds"] = 2
    if seconds == 12:
        report["files"].append(dict(file))
    if seconds == 10:
        report["captures"] = [{"source": "main-video", "frames_captured": 0}]
    print(json.dumps(report))
    sys.exit(int(seconds == 2))
else:
    raise AssertionError("Unrecognized command")
