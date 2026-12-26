#!/usr/bin/env python3
"""Actual Windows test only: Blood policy -> Rust reference Isocast recording.
CI-exclusive generated silent color bars; never captures desktop/camera/audio input.
Only sanitized numerical receipts and fixture MP4 may be uploaded.
"""
import hashlib,http.client,json,os,pathlib,queue,re,shutil,subprocess,sys,threading,time,tempfile
from urllib.parse import urlsplit

def require_ci():
    if sys.platform!='win32' or os.environ.get('GITHUB_ACTIONS')!='true':
        raise SystemExit('Synthetic Windows recording restricted to GitHub Actions')

def call(u,operation,payload):
    c=http.client.HTTPConnection('127.0.0.1',u.port,timeout=155)
    try:
        c.request('POST',u.path+'native/'+operation,json.dumps(payload),{'Content-Type':'application/json','X-Cueframe':'1','Origin':'http://'+u.netloc})
        response=c.getresponse();body=response.read(1024*1024+1)
        assert len(body)<=1024*1024,'native reply exceeds bound'
        return response.status,json.loads(body)
    finally:c.close()

def relative_owned(path,root):
    p=pathlib.Path(path).resolve(strict=True)
    assert any(parent.samefile(root) for parent in p.parents),'recording is outside synthetic output folder'
    assert p.is_file() and p.suffix.lower()=='.mp4','missing generated MP4'
    return p

def decode(path,expected_frames,expected_height):
    import imageio_ffmpeg
    clean_path=str(path).removeprefix(chr(92)*2+"?"+chr(92))
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-nostdin','-v','info','-xerror','-i',clean_path,'-map','0:v:0','-vf','showinfo','-fps_mode','passthrough','-f','null','-']
    p=subprocess.run(cmd,capture_output=True,text=True,errors='replace',timeout=90)
    assert p.returncode==0,'independent FFmpeg decode failed'
    frames=[]
    for line in p.stderr.splitlines():
        if 'showinfo' not in line:continue
        m=re.search(r'\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:\s*([-+0-9.eE]+).*\bs:(\d+)x(\d+)\b',line)
        if m:frames.append((int(m[1]),float(m[3]),int(m[4]),int(m[5])))
    assert len(frames)==expected_frames and len(frames)>0,'native metadata/decoded frame count mismatch'
    assert all(w==expected_height*16//9 and h==expected_height for _,_,w,h in frames),'unexpected decoded dimensions'
    assert all(frames[i][0]==i and frames[i][1]>frames[i-1][1] for i in range(1,len(frames))),'nonmonotonic decoded frame timestamps'
    # Synthetic test pattern explicitly has no input audio; independent stream text check as well.
    assert not re.search(r'Stream #0:\d+.*Audio:',p.stderr),'unexpected input audio track'
    return {'decoded_video_frames':len(frames),'first_pts_seconds':frames[0][1],'last_pts_seconds':frames[-1][1],'width':frames[0][2],'height':frames[0][3],'strictly_increasing_pts':True,'audio_track':False}

def main():
    require_ci();assert len(sys.argv)==2
    output=pathlib.Path(sys.argv[1]).resolve();runner=pathlib.Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    assert output!=runner and output.is_relative_to(runner),'artifact directory must be runner-local'
    output.mkdir(parents=True,exist_ok=True)
    work=pathlib.Path(tempfile.mkdtemp(prefix='cueframe-blood-synthetic-',dir=runner))
    host=pathlib.Path(os.environ['CUEFRAME_BIN']).resolve(strict=True);core=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve(strict=True);engine=pathlib.Path(os.environ['ISOCAST_TEST_BIN']).resolve(strict=True)
    assert host.is_file() and core.is_file() and engine.is_file()
    report={'scope':'generated silent color bars via Blood preflight/receipt plus upstream Isocast Rust encoder; not Blood capture/encoding or physical hardware performance','cases':[],'status':'FAIL'}
    proc=None
    try:
        proc=subprocess.Popen([str(host),'isocast-blood',str(engine),str(work),str(core),'--headless'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        q=queue.Queue(maxsize=1);threading.Thread(target=lambda:q.put(proc.stdout.readline()),daemon=True).start()
        try:u=urlsplit(q.get(timeout=20).strip())
        except queue.Empty:raise RuntimeError('Native recording host did not emit loopback endpoint') from None
        assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and re.fullmatch(r'/[0-9a-f]{40}/',u.path),'invalid native loopback endpoint'
        # Separate positive Blood policy preflight on the genuine deployed binaries.
        options={'test_pattern':True,'composite':False,'iso':True,'duration_seconds':10,'height':720}
        status,validation=call(u,'validate',options);assert status==200 and validation.get('valid') is True,'synthetic validation failed'
        for height,seconds in [(720,10),(1080,10)]:
            options=dict(options,height=height,duration_seconds=seconds)
            started=time.monotonic();status,result=call(u,'check',options);elapsed=time.monotonic()-started
            assert status==200,'native recording HTTP failure'
            policy=result.get('blood_policy',{});assert policy.get('preflight') is True and policy.get('expected_outputs')==1,'Blood preflight missing'
            assert policy.get('receipt_phase') in ('complete','needs_review'),'Blood receipt unavailable or failed'
            if policy['receipt_phase']=='complete':assert policy.get('receipt_accepted') is True and result.get('ok') is True,'complete receipt inconsistent'
            else:assert result.get('ok') is False,'needs-review receipt not reflected by host'
            assert result.get('errors')==0 and result.get('metrics_incomplete') is False,'native recording incomplete'
            assert result.get('duration_seconds',0)>=seconds-.5,'recording cut short'
            files=result.get('files',[]);assert len(files)==1,'unexpected output count';f=files[0]
            assert f.get('exists') and f.get('mp4_headers_ok') and f.get('audio_tracks')==0 and f.get('frames',0)>0,'native MP4 metadata invalid'
            recording=relative_owned(f['path'],work)
            assert 0<recording.stat().st_size<=100*1024*1024,'synthetic MP4 exceeds 100MiB artifact bound'
            independent=decode(recording,f['frames'],height)
            # Retain only one copy of each generated recording; never raw engine reports.
            target=output/f'pattern-{height}p.mp4';shutil.copyfile(recording,target)
            report['cases'].append({'height':height,'requested_seconds':seconds,'native_duration_seconds':result['duration_seconds'],'native_dropped_frames':result.get('dropped_frames'),'native_audio_dropouts':result.get('audio_dropouts'),'host_elapsed_seconds':round(elapsed,3),'blood_preflight':policy['preflight'],'blood_receipt_phase':policy['receipt_phase'],'blood_receipt_accepted':policy.get('receipt_accepted'),'preflight_ms':policy.get('preflight_ms'),'receipt_ms':policy.get('receipt_ms'),'recording_bytes':target.stat().st_size,'recording_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),**independent})
        report['status']='PASS' if all(x['blood_receipt_phase']=='complete' for x in report['cases']) else 'NEEDS_REVIEW'
    finally:
        if proc is not None:
            if proc.poll() is None:proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
        (output/'blood-recording-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        # Only own isolated generated workspace. Keep no raw reports even after failure.
        shutil.rmtree(work,ignore_errors=True)
    print(json.dumps({'status':report['status'],'cases':len(report['cases']),'scope':report['scope']}))
    if report['status']!='PASS':raise SystemExit('Synthetic recording receipt needs review; partial proof preserved')
if __name__=='__main__':main()
