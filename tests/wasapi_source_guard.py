#!/usr/bin/env python3
"""Static source-only boundary checks; never attempt actual device on Linux."""
import json,pathlib
R=pathlib.Path(__file__).resolve().parents[1];s=(R/"platform/windows_audio/owned_wasapi_fixture.cpp").read_text();ps=(R/"platform/windows_audio/Build-Owned-WASAPI-Fixture.ps1").read_text()
checks=[]
def gate(n,c):assert c,n;checks.append(n)
gate("exact disposable gate precedes COM activation",s.index('L"GITHUB_ACTIONS"')<s.index("ComScope com;") and 'L"CUEFRAME_OWNED_WASAPI_TEST"' in s and 'L"--owned-audio-fixture"' in s)
gate("only own process include mode not arbitrary PID",s.count("GetCurrentProcessId()")==1 and "PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE" in s and "EXCLUDE_TARGET_PROCESS_TREE" not in s and "wcstoul" not in s)
gate("only virtual process loopback capture",s.count("ActivateAudioInterfaceAsync(")==1 and "VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK" in s and "eCapture" not in s)
gate("render endpoint only, no capture endpoint enumeration",s.count("GetDefaultAudioEndpoint(")==1 and "eRender,eConsole" in s and "EnumAudioEndpoints(" not in s)
gate("cap PCM and capture packet, silent handling", "capture_cap=4*rate" in s and "frames>4096" in s and "AUDCLNT_BUFFERFLAGS_SILENT" in s and "capture_cap-captured.size()/2" in s)
gate("explicit buffer release and interface cleanup", "CaptureGuard" in s and "guard.release()" in s and "ClientStop" in s and "CoUninitialize" in s)
gate("timestamp errors and data gaps must refuse", "timestamp_errors||discontinuities||position_gaps||backward_qpc" in s and "AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR" in s)
gate("bounded signal provenance requires correlation", "best<.65" in s and "signal_correlation" in s and "capture_cap" in s)
gate("no raw audio file or externally selected path", all(x not in s for x in ["CreateFileW(","fopen(","ofstream","WriteFile(","GetCommandLineW(","GetPrivateProfileString"]))
gate("official compile-only command and no auto device run", "cl.exe" in ps and "Mmdevapi.lib" in ps and "VCToolsInstallDir" in ps and "compile only" in ps and "owned_wasapi_fixture" not in (R/".github/workflows/blood-windows-native.yml").read_text())
print(json.dumps(dict(passed=len(checks),checks=checks,scope="static Windows own-process WASAPI source scope only; not compiled or executed, no endpoint access")))
