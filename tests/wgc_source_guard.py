#!/usr/bin/env python3
"""Static source-boundary checks only, not Windows compile/runtime proof."""
import os,pathlib,subprocess,sys,json
R=pathlib.Path(__file__).resolve().parents[1];source=(R/'platform/windows_capture/owned_wgc_fixture.cpp').read_text();build=(R/'platform/windows_capture/Build-Owned-WGC-Fixture.ps1').read_text();workflow=(R/'.github/workflows/blood-windows-native.yml').read_text();checks=[]
def gate(k,v):assert v,k;checks.append(k)
gate('explicit double CI and exact fixture CLI guard','EnvTrue(L"GITHUB_ACTIONS",L"true")' in source and 'EnvTrue(L"CUEFRAME_OWNED_WGC_TEST",L"1")' in source and 'L"--owned-fixture"' in source)
gate('exact own window identity gate','GetCurrentProcessId()' in source and 'GetClassNameW' in source and 'OwnFixture(window.hwnd)' in source)
gate('one window-only native capture call',source.count('CreateForWindow(')==1 and 'CreateForMonitor(' not in source)
gate('no broader discovery or desktop selection',all(k not in source for k in ['EnumWindows(','EnumDisplayMonitors(','GetDesktopWindow(','GetForegroundWindow(','FindWindow(']))
gate('native indicator not disabled',all(k not in source for k in ['IsBorderRequired(false)','SetWindowDisplayAffinity(','DuplicateOutput(']))
gate('two-frame pool and twelve-frame bound','2,size)' in source and 'frames.size()>=12' in source and 'frames.size()!=12' in source)
gate('owned resource explicit cleanup','FrameArrived(arrived)' in source and 'item.Closed(closed)' in source and 'session.Close()' in source and 'pool.Close()' in source and 'frame.Close()' in source and 'context->Unmap' in source)
gate('closed source and synthetic palette proof required','!state->closed.load()' in source and 'synthetic_motion_unverified' in source and 'count<pixels/2' in source)
gate('official compile only script','Get-Command cl.exe' in build and 'cppwinrt' in build and 'runtime not executed' in build and '--owned-fixture' not in build)
gate('no automatic WGC device capture CI activation',all(k not in workflow for k in ['windows_owned_capture.py','CUEFRAME_OWNED_WGC_TEST','Build-Owned-WGC-Fixture.ps1']))
if sys.platform!='win32':
 env=dict(os.environ,GITHUB_ACTIONS='true',CUEFRAME_OWNED_WGC_TEST='1');r=subprocess.run([sys.executable,str(R/'tests/windows_owned_capture.py')],env=env,capture_output=True,timeout=3);gate('actual non-Windows harness refuses before fixture lookup',r.returncode!=0 and b'Explicit disposable Windows fixture guard required' in r.stderr)
print(json.dumps({'passed':len(checks),'checks':checks,'scope':'static WGC source boundaries and actual non-Windows guard refusal; no Windows compilation, capture or runtime claim'}))
