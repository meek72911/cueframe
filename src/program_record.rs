//! Explicit, disposable, local synthetic Program recorder. Actual Blood RGBA
//! -> bounded pipe -> trusted FFmpeg lossless MKV. No device or network paths.
use serde_json::{json,Value};
use std::{fs::{self,File,OpenOptions},io::{self,BufRead,BufReader,Read,Write},path::{Path,PathBuf},process::{Child,Command,Stdio},sync::{mpsc,Arc,atomic::{AtomicBool,Ordering}},thread,time::{Duration,Instant}};
const W:usize=128;const H:usize=72;const FRAME_BYTES:usize=W*H*4;
const MAX_LINE:usize=196_608;const MAX_FILE:u64=32*1024*1024;
const STEP_TIMEOUT:Duration=Duration::from_secs(5);
type R<T>=Result<T,Box<dyn std::error::Error+Send+Sync>>;
struct OwnedChild(Child);
impl Drop for OwnedChild{fn drop(&mut self){if !matches!(self.0.try_wait(),Ok(Some(_))){let _=self.0.kill();let _=self.0.wait();}}}
fn command(executable:&Path)->Command{
    let mut c=Command::new(executable);
    #[cfg(windows)] {use std::os::windows::process::CommandExt;c.creation_flags(0x08000000);}
    c.stderr(Stdio::null());c
}
fn finish(child:&mut OwnedChild)->R<()> {
    let until=Instant::now()+STEP_TIMEOUT;
    loop{if let Some(s)=child.0.try_wait()? {return if s.success(){Ok(())}else{Err("Local recording child failed".into())}}if Instant::now()>=until{return Err("Local recording child did not finalize".into())}thread::sleep(Duration::from_millis(10));}
}
fn rect(x:usize,y:usize,w:usize,h:usize)->Value{json!({"x":x,"y":y,"width":w,"height":h,"crop_left":0,"crop_top":0,"crop_right":0,"crop_bottom":0,"opacity_permille":1000})}
fn request(frame:usize)->Value{
    // Original synthetic test chart: opaque background with independent moving
    // chart patch. The Blood compositor, not this host, creates output pixels.
    let bg=[24+(frame%40) as u8,32,70,255];let top=[210,80+(frame%100) as u8,120,255];
    json!({"canvas":{"width":W,"height":H},"bindings":[{"id":10,"size":{"width":1,"height":1},"rgba":bg},{"id":11,"size":{"width":1,"height":1},"rgba":top}],"import":{"expected_revision":0,"project":{"schema_version":1,"scenes":[1],"sources":[{"id":10,"source_kind":"display","gain_centidb":0,"muted":false},{"id":11,"source_kind":"image","gain_centidb":0,"muted":false}],"layers":[{"id":20,"scene":1,"source":10,"order":0,"rect":rect(0,0,W,H),"visible":true},{"id":21,"scene":1,"source":11,"order":1,"rect":rect((frame*3)%(W-24+1),(frame*2)%(H-16+1),24,16),"visible":true}],"preview":1}}})
}
fn frame_response(bytes:&[u8])->R<Vec<u8>>{
    let v:Value=serde_json::from_slice(bytes)?;
    if v["ok"]!=true||v["scope"]!="cpu_program_reference_only"||v["width"]!=W||v["height"]!=H||v["preview_scene"]!=1{return Err("Unexpected native Program receipt".into())}
    let a=v["rgba"].as_array().ok_or("Missing native Program pixels")?;
    if a.len()!=FRAME_BYTES{return Err("Invalid native Program pixel length".into())}
    a.iter().map(|n|n.as_u64().filter(|x|*x<=255).map(|x|x as u8).ok_or_else(||"Invalid native Program channel".into())).collect()
}
fn collect_file(mut read:impl Read,mut file:File)->R<u64>{
    let mut total=0u64;let mut buf=[0u8;65536];
    loop{let n=read.read(&mut buf)?;if n==0{break}if total+n as u64>MAX_FILE{return Err("Local encoded output exceeds size limit".into())}file.write_all(&buf[..n])?;total+=n as u64;}
    file.flush()?;file.sync_all()?;Ok(total)
}
fn percentile(mut values:Vec<f64>,p:f64)->f64{
    if values.is_empty(){return 0.0} values.sort_by(f64::total_cmp);let idx=((values.len() as f64*p).ceil() as usize).saturating_sub(1).min(values.len()-1);values[idx]
}
struct TempOutput{partial:PathBuf,final_path:PathBuf,finished:bool}
impl TempOutput{
    fn create(output:&Path)->R<(Self,File)>{
        if output.extension().and_then(|x|x.to_str())!=Some("mkv"){return Err("Choose a new local .mkv file".into())}
        let abs=std::path::absolute(output)?;let parent=fs::canonicalize(abs.parent().ok_or("Output needs an existing directory")?)?;
        let name=abs.file_name().ok_or("Missing output file name")?;
        // A private, user-controlled folder is required; no adversarial shared
        // directory race guarantee. POSIX refuses group/world-writable parents.
        #[cfg(unix)] {use std::os::unix::fs::PermissionsExt;if fs::metadata(&parent)?.permissions().mode()&0o022!=0{return Err("Choose a private non-shared output directory".into())}}
        let final_path=parent.join(name);
        match fs::symlink_metadata(&final_path){Ok(_)=>return Err("Output already exists; choose a new file".into()),Err(e) if e.kind()==io::ErrorKind::NotFound=>{},Err(e)=>return Err(e.into())}
        let id=getrandom::u64().map_err(|_|"No output randomness")?;let partial=parent.join(format!("cueframe-{id:016x}.partial.mkv"));
        let mut options=OpenOptions::new();options.create_new(true).write(true);
        #[cfg(unix)] {use std::os::unix::fs::OpenOptionsExt;options.mode(0o600);}
        let file=options.open(&partial)?;
        Ok((Self{partial,final_path,finished:false},file))
    }
    fn publish(&mut self)->R<()>{
        // Atomic create-without-replacement. Never use rename-over-existing.
        fs::hard_link(&self.partial,&self.final_path)?;self.finished=true;let _=fs::remove_file(&self.partial);Ok(())
    }
}
// On every failure preserve the exclusively owned partial path, even if
// empty. It must never replace the requested file or be silently discarded.
impl Drop for TempOutput{fn drop(&mut self){if !self.finished&&self.partial.exists(){eprintln!("Local partial retained: {}",self.partial.file_name().unwrap_or_default().to_string_lossy());}}}
fn verify_decoded<I:Iterator<Item=Vec<u8>>+Send+'static>(ffmpeg:&Path,partial:&Path,expected:I,frame_bytes:usize,decoder_threads:Option<usize>)->R<()> {
    let mut decoder_command=command(ffmpeg);
    decoder_command.args(["-hide_banner","-loglevel","error","-xerror","-nostdin","-protocol_whitelist","file,pipe"]);
    if let Some(n)=decoder_threads{decoder_command.args(["-threads",&n.to_string()]);}
    let mut decoder=OwnedChild(decoder_command.arg("-i").arg(partial).args(["-map","0:v:0","-an","-sn","-dn","-pix_fmt","rgba","-threads","2","-f","rawvideo","pipe:1"]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let mut output=decoder.0.stdout.take().ok_or("No verification decoder output")?;
    let (tx,rx)=mpsc::sync_channel::<R<()>>(1);
    let worker=thread::spawn(move||{
        let result=(||->R<()>{let mut actual=vec![0;frame_bytes];for frame in expected{output.read_exact(&mut actual)?;if actual!=frame{return Err("Decoded recording pixels differ from native Program".into())}}let mut extra=[0];if output.read(&mut extra)?!=0{return Err("Unexpected extra decoded frame data".into())}Ok(())})();let _=tx.send(result);
    });
    rx.recv_timeout(Duration::from_secs(30))??;finish(&mut decoder)?;worker.join().map_err(|_|"Decoder verification worker failed")?;Ok(())
}
fn recorded(core:&Path,ffmpeg:&Path,output:&Path,frames:usize,cancel:Arc<AtomicBool>)->R<Value>{
    if !(1..=300).contains(&frames){return Err("Choose between 1 and 300 synthetic frames".into())}
    let core=fs::canonicalize(core)?;let ffmpeg=fs::canonicalize(ffmpeg)?;
    if !core.is_file()||!ffmpeg.is_file(){return Err("Choose trusted local executables".into())}
    let start=Instant::now();let (mut target,file)=TempOutput::create(output)?;
    let mut blood=OwnedChild(command(&core).arg("compose-program-stream").stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut blood_in=blood.0.stdin.take().ok_or("No Blood frame input")?;let blood_out=blood.0.stdout.take().ok_or("No Blood frame output")?;
    let (req_tx,req_rx)=mpsc::sync_channel::<Vec<u8>>(1);let (frame_tx,frame_rx)=mpsc::sync_channel::<R<Vec<u8>>>(1);
    let blood_worker=thread::spawn(move||{let mut reader=BufReader::new(blood_out);for req in req_rx{
        let result=(||->R<Vec<u8>>{blood_in.write_all(&req)?;blood_in.write_all(b"\n")?;blood_in.flush()?;let mut line=Vec::new();(&mut reader).take((MAX_LINE+1) as u64).read_until(b'\n',&mut line)?;if line.len()>MAX_LINE||line.last()!=Some(&b'\n'){return Err("Malformed or oversized Program response".into())}frame_response(&line)})();let failed=result.is_err();if frame_tx.send(result).is_err()||failed{break}
    }});
    let mut enc=OwnedChild(command(&ffmpeg).args(["-hide_banner","-loglevel","error","-nostdin","-f","rawvideo","-pixel_format","rgba","-video_size","128x72","-framerate","30","-i","pipe:0","-map","0:v:0","-an","-sn","-dn","-c:v","ffv1","-level","3","-pix_fmt","bgra","-f","matroska","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut enc_in=enc.0.stdin.take().ok_or("No encoder frame input")?;let enc_out=enc.0.stdout.take().ok_or("No encoder output")?;
    let (enc_tx,enc_rx)=mpsc::sync_channel::<Vec<u8>>(1);let (ack_tx,ack_rx)=mpsc::sync_channel::<R<()>>(1);
    let enc_worker=thread::spawn(move||{for pixels in enc_rx{let result=enc_in.write_all(&pixels).map_err(Into::into);let failed=result.is_err();if ack_tx.send(result).is_err()||failed{break}}});
    let (file_tx,file_rx)=mpsc::sync_channel::<R<u64>>(1);let file_worker=thread::spawn(move||{let _=file_tx.send(collect_file(enc_out,file));});
    let mut completed=0usize;let mut blood_times=Vec::new();let mut pipe_times=Vec::new();let mut expected=Vec::<Vec<u8>>::with_capacity(frames);
    while completed<frames&&!cancel.load(Ordering::Acquire){
        if start.elapsed()>Duration::from_secs(120){return Err("Synthetic recording deadline exceeded; partial retained if written".into())}
        let t=Instant::now();let req=serde_json::to_vec(&request(completed))?;if req.len()>65536{return Err("Program request exceeds input cap".into())}
        req_tx.send(req)?;let pixels=frame_rx.recv_timeout(STEP_TIMEOUT)??;blood_times.push(t.elapsed().as_secs_f64()*1000.0);
        let t=Instant::now();expected.push(pixels.clone());enc_tx.send(pixels)?;ack_rx.recv_timeout(STEP_TIMEOUT)??;pipe_times.push(t.elapsed().as_secs_f64()*1000.0);completed+=1;
    }
    let cancelled=completed<frames;
    drop(req_tx);drop(enc_tx);finish(&mut blood)?;
    // Cancellation before the first frame cannot produce a valid clip. Close
    // the exclusively owned encoder without treating it as a completed file.
    if cancelled&&completed==0{let _=enc.0.kill();let _=enc.0.wait();}else{finish(&mut enc)?;}
    // The children closed their streams. Collect only the bounded regular file.
    let bytes=file_rx.recv_timeout(STEP_TIMEOUT)??;
    blood_worker.join().map_err(|_|"Blood frame worker failed")?;enc_worker.join().map_err(|_|"Encoder frame worker failed")?;file_worker.join().map_err(|_|"Output worker failed")?;
    let verified_pixels=completed>0;
    let decode_start=Instant::now();
    if verified_pixels{if bytes==0{return Err("Encoder produced no local file".into())}verify_decoded(&ffmpeg,&target.partial,expected.into_iter(),FRAME_BYTES,None)?;}
    let verify_ms=decode_start.elapsed().as_secs_f64()*1000.0;
    if !cancelled&&verified_pixels{target.publish()?}
    if cancelled&&bytes==0{let _=fs::remove_file(&target.partial);}
    if !cancelled&&!verified_pixels{return Err("No local Program frames".into())}
    Ok(json!({"scope":"synthetic_blood_program_ffmpeg_lossless_only","complete":!cancelled,"cancelled":cancelled,"frames":completed,"requested_frames":frames,"width":W,"height":H,"fps":30,"audio":false,"bytes":bytes,"partial_retained":(!target.finished||target.partial.exists())&&bytes>0,"verified_decoded_pixels":verified_pixels,"verify_ms":verify_ms,"render_p50_ms":percentile(blood_times.clone(),0.5),"render_p95_ms":percentile(blood_times,0.95),"pipe_p95_ms":percentile(pipe_times,0.95),"elapsed_ms":start.elapsed().as_secs_f64()*1000.0}))
}
fn hd_oracle(w:usize,h:usize,i:usize)->Vec<u8>{
    // Independent row-fill oracle verifies, but never supplies, encoded frames.
    let bg=[24+(i%40) as u8,32,70,255];let fg=[210,80+(i%100) as u8,120,255];
    let ow=w/5;let oh=h/5;let x=(i*31)%(w-ow+1);let y=(i*17)%(h-oh+1);
    let base=bg.repeat(w);let mut patch=Vec::with_capacity(w*4);patch.extend_from_slice(&bg.repeat(x));patch.extend_from_slice(&fg.repeat(ow));patch.extend_from_slice(&bg.repeat(w-x-ow));
    let mut out=Vec::with_capacity(w*h*4);for row in 0..h{out.extend_from_slice(if (y..y+oh).contains(&row){&patch}else{&base})}out
}
#[derive(Clone,Copy)]
pub enum SoftwareProfile{Baseline,Balanced,Memory,Throughput}
impl SoftwareProfile{
    pub fn parse(s:&str)->R<Self>{match s{"baseline"=>Ok(Self::Baseline),"balanced"=>Ok(Self::Balanced),"memory"=>Ok(Self::Memory),"throughput"=>Ok(Self::Throughput),_=>Err("Unknown fixed software profile".into())}}
    fn name(self)->&'static str{match self{Self::Baseline=>"baseline",Self::Balanced=>"balanced",Self::Memory=>"memory",Self::Throughput=>"throughput"}}
    fn encoder_threads(self)->usize{match self{Self::Throughput=>4,_=>2}}
    fn decoder_threads(self)->Option<usize>{match self{Self::Baseline=>None,Self::Memory=>Some(1),_=>Some(2)}}
}
fn recorded_hd(core:&Path,ffmpeg:&Path,output:&Path,preset:&str,frames:usize,cancel:Arc<AtomicBool>,profile:SoftwareProfile)->R<Value>{
    let (w,h) = match preset {"720"=>(1280usize,720usize),"1080"=>(1920,1080),_=>return Err("Choose native generated preset 720 or 1080".into())};
    if !(1..=120).contains(&frames){return Err("Choose between 1 and 120 HD synthetic frames".into())}
    let size=w*h*4;let core=fs::canonicalize(core)?;let ffmpeg=fs::canonicalize(ffmpeg)?;
    if !core.is_file()||!ffmpeg.is_file(){return Err("Choose trusted local executables".into())}
    let start=Instant::now();let (mut target,file)=TempOutput::create(output)?;
    let mut blood=OwnedChild(command(&core).args(["compose-hd-fixture-binary",preset,&frames.to_string()]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let mut raw=blood.0.stdout.take().ok_or("No native HD frame output")?;
    let (tx,rx)=mpsc::sync_channel::<R<Vec<u8>>>(1);let (done_tx,done_rx)=mpsc::sync_channel::<R<()>>(1);
    let reader=thread::spawn(move||{for _ in 0..frames{let mut buf=vec![0;size];let result=raw.read_exact(&mut buf).map(|_|buf).map_err(Into::into);let failed=result.is_err();if tx.send(result).is_err()||failed{return}}
        let mut extra=[0];let result=raw.read(&mut extra).map_err(Into::into).and_then(|n|if n==0{Ok(())}else{Err("Extra native HD frame bytes".into())});let _=done_tx.send(result);
    });
    let video_size=format!("{w}x{h}");let encoder_threads=profile.encoder_threads().to_string();
    let mut enc=OwnedChild(command(&ffmpeg).args(["-hide_banner","-loglevel","error","-nostdin","-f","rawvideo","-pixel_format","rgba","-video_size",&video_size,"-framerate","30","-i","pipe:0","-map","0:v:0","-an","-sn","-dn","-c:v","ffv1","-threads",&encoder_threads,"-level","3","-pix_fmt","bgra","-f","matroska","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut enc_in=enc.0.stdin.take().ok_or("No HD encoder input")?;let enc_out=enc.0.stdout.take().ok_or("No HD encoder output")?;
    let (enc_tx,enc_rx)=mpsc::sync_channel::<Vec<u8>>(1);let (ack_tx,ack_rx)=mpsc::sync_channel::<R<()>>(1);
    let enc_worker=thread::spawn(move||{for pixels in enc_rx{let result=enc_in.write_all(&pixels).map_err(Into::into);let failed=result.is_err();if ack_tx.send(result).is_err()||failed{break}}});
    let (file_tx,file_rx)=mpsc::sync_channel::<R<u64>>(1);let file_worker=thread::spawn(move||{let _=file_tx.send(collect_file(enc_out,file));});
    let mut completed=0usize;let mut receive_times=Vec::new();let mut pipe_times=Vec::new();
    while completed<frames&&!cancel.load(Ordering::Acquire){
        if start.elapsed()>Duration::from_secs(120){return Err("HD synthetic recording deadline exceeded; partial retained".into())}
        let t=Instant::now();let pixels=rx.recv_timeout(STEP_TIMEOUT)??;receive_times.push(t.elapsed().as_secs_f64()*1000.0);
        if pixels!=hd_oracle(w,h,completed){return Err("Native HD fixture pixels differ from independent chart oracle".into())}
        let t=Instant::now();enc_tx.send(pixels)?;ack_rx.recv_timeout(STEP_TIMEOUT)??;pipe_times.push(t.elapsed().as_secs_f64()*1000.0);completed+=1;
    }
    let cancelled=completed<frames;
    if cancelled{drop(rx);let _=blood.0.kill();let _=blood.0.wait();}else{done_rx.recv_timeout(STEP_TIMEOUT)??;finish(&mut blood)?;drop(rx)}
    drop(enc_tx);if cancelled&&completed==0{let _=enc.0.kill();let _=enc.0.wait();}else{finish(&mut enc)?;}
    let bytes=file_rx.recv_timeout(STEP_TIMEOUT)??;reader.join().map_err(|_|"HD reader failed")?;enc_worker.join().map_err(|_|"HD encoder worker failed")?;file_worker.join().map_err(|_|"HD file worker failed")?;
    let verified_pixels=completed>0;let decode_start=Instant::now();
    if verified_pixels{if bytes==0{return Err("No HD recording bytes".into())}verify_decoded(&ffmpeg,&target.partial,(0..completed).map(move|i|hd_oracle(w,h,i)),size,profile.decoder_threads())?;}
    let verify_ms=decode_start.elapsed().as_secs_f64()*1000.0;
    if !cancelled&&verified_pixels{target.publish()?}if cancelled&&bytes==0{let _=fs::remove_file(&target.partial);}if !cancelled&&!verified_pixels{return Err("No HD Program frames".into())}
    Ok(json!({"scope":"native_hd_synthetic_blood_program_ffmpeg_lossless_only","software_profile":profile.name(),"encoder_threads":profile.encoder_threads(),"decoder_threads":profile.decoder_threads(),"complete":!cancelled,"cancelled":cancelled,"frames":completed,"requested_frames":frames,"width":w,"height":h,"fps":30,"audio":false,"bytes":bytes,"partial_retained":(!target.finished||target.partial.exists())&&bytes>0,"verified_decoded_pixels":verified_pixels,"verify_ms":verify_ms,"receive_p95_ms":percentile(receive_times,0.95),"pipe_p95_ms":percentile(pipe_times,0.95),"elapsed_ms":start.elapsed().as_secs_f64()*1000.0}))
}

// Two exclusive bounded raw staging files are used for the small A/V fixture.
// This avoids platform-specific multiple inherited pipes, not a live workflow.
// Both are owned by the process and removed on scope exit; size bounded by
// 120 x 43,264 raw packet bytes (<5.2 MiB). User output still create-only.
struct ScratchCleanup(PathBuf);
impl Drop for ScratchCleanup{fn drop(&mut self){let _=fs::remove_file(&self.0);}}
struct AvScratch{path:PathBuf,file:Option<File>,cleanup:Arc<ScratchCleanup>}
impl AvScratch{
    fn open(parent:&Path,kind:&str)->R<Self>{
        let id=getrandom::u64().map_err(|_|"No scratch randomness")?;
        let path=parent.join(format!("cueframe-{id:016x}.{kind}.scratch"));
        let mut opt=OpenOptions::new();opt.create_new(true).write(true);
        #[cfg(unix)] {use std::os::unix::fs::OpenOptionsExt;opt.mode(0o600);}
        let file=opt.open(&path)?;
        Ok(Self{path:path.clone(),file:Some(file),cleanup:Arc::new(ScratchCleanup(path))})
    }
    fn write(&mut self,data:&[u8])->R<()>{self.file.as_mut().ok_or("Scratch file already closed")?.write_all(data)?;Ok(())}
    fn close(&mut self)->R<()>{let mut f=self.file.take().ok_or("Scratch file already closed")?;f.flush()?;f.sync_all()?;Ok(())}
}
impl Drop for AvScratch{fn drop(&mut self){drop(self.file.take());}}
const AV_AUDIO_BYTES:usize=6400;
const AV_PACKET:usize=FRAME_BYTES+AV_AUDIO_BYTES;
fn av_video_oracle(i:usize)->Vec<u8>{
    let bg=[24+(i%40) as u8,32,70,255];let fg=[210,80+(i%100) as u8,120,255];
    let x=(i*3)%(W-24+1);let y=(i*2)%(H-16+1);
    let base=bg.repeat(W);let mut patch=bg.repeat(x);patch.extend_from_slice(&fg.repeat(24));patch.extend_from_slice(&bg.repeat(W-x-24));
    let mut out=Vec::with_capacity(FRAME_BYTES);for row in 0..H{out.extend_from_slice(if (y..y+16).contains(&row){&patch}else{&base})}out
}
fn av_audio_oracle(frame:usize)->Vec<u8>{
    // Independent signed fixed-point reference; never supplies encoded PCM.
    let mut out=Vec::with_capacity(AV_AUDIO_BYTES);
    for j in 0..1600{
        let n=frame*1600+j;
        for side in 0..2{
            let mut sum=0i64;
            for src in 0..4{
                if src==1 && (15..30).contains(&frame){continue}
                let v=if side==0{((n*83+src*701)%12000) as i64-6000}else{((n*151+src*913)%16000) as i64-8000};
                sum+=if src==1&&frame>=30{v/2}else{v};
            }
            let value=(sum/2).clamp(-32768,32767) as i16;out.extend_from_slice(&value.to_le_bytes());
        }
    }
    out
}
fn verify_audio_decoded(ffmpeg:&Path,partial:&Path,frames:usize)->R<()>{
    let expected_size=frames*AV_AUDIO_BYTES;
    let mut decoder=OwnedChild(command(ffmpeg).args(["-hide_banner","-loglevel","error","-xerror","-nostdin","-protocol_whitelist","file,pipe","-i"]).arg(partial).args(["-map","0:a:0","-vn","-sn","-dn","-acodec","pcm_s16le","-f","s16le","pipe:1"]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let output=decoder.0.stdout.take().ok_or("No audio verification output")?;
    let (tx,rx)=mpsc::sync_channel::<R<Vec<u8>>>(1);
    let worker=thread::spawn(move||{let mut data=Vec::new();let result=output.take((expected_size+1) as u64).read_to_end(&mut data).map(|_|data).map_err(Into::into);let _=tx.send(result);});
    let data=rx.recv_timeout(STEP_TIMEOUT)??;finish(&mut decoder)?;worker.join().map_err(|_|"Audio verification worker failed")?;
    if data.len()!=expected_size{return Err("Decoded audio frame count mismatch".into())}
    for i in 0..frames{if data[i*AV_AUDIO_BYTES..(i+1)*AV_AUDIO_BYTES]!=av_audio_oracle(i){return Err("Decoded audio differs from Program oracle".into())}}
    Ok(())
}
fn recorded_av(core:&Path,ffmpeg:&Path,output:&Path,frames:usize,cancel:Arc<AtomicBool>)->R<Value>{
    if !(1..=120).contains(&frames){return Err("Choose 1 to 120 generated A/V frames".into())}
    let core=fs::canonicalize(core)?;let ffmpeg=fs::canonicalize(ffmpeg)?;
    if !core.is_file()||!ffmpeg.is_file(){return Err("Choose trusted local executables".into())}
    let started=Instant::now();let (mut target,file)=TempOutput::create(output)?;
    let parent=target.partial.parent().ok_or("No output parent")?;
    let mut video=AvScratch::open(parent,"rgba")?;let mut audio=AvScratch::open(parent,"pcm")?;
    let mut source=OwnedChild(command(&core).args(["compose-av-fixture-binary",&frames.to_string()]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let mut raw=source.0.stdout.take().ok_or("No native A/V packet")?;
    let (tx,rx)=mpsc::sync_channel::<R<Vec<u8>>>(1);let (done_tx,done_rx)=mpsc::sync_channel::<R<()>>(1);
    let reader=thread::spawn(move||{for _ in 0..frames{let mut buf=vec![0;AV_PACKET];let r=raw.read_exact(&mut buf).map(|_|buf).map_err(Into::into);let failed=r.is_err();if tx.send(r).is_err()||failed{return}}let mut extra=[0];let r=raw.read(&mut extra).map_err(Into::into).and_then(|n|if n==0{Ok(())}else{Err("Extra native A/V bytes".into())});let _=done_tx.send(r);});
    let mut accepted=0usize;
    while accepted<frames&&!cancel.load(Ordering::Acquire){
        let packet=rx.recv_timeout(STEP_TIMEOUT)??;
        if packet[..FRAME_BYTES]!=av_video_oracle(accepted)||packet[FRAME_BYTES..]!=av_audio_oracle(accepted){return Err("Native A/V packet differs from independent scene/audio oracle".into())}
        video.write(&packet[..FRAME_BYTES])?;audio.write(&packet[FRAME_BYTES..])?;accepted+=1;
    }
    if cancel.load(Ordering::Acquire){
        drop(rx);let _=source.0.kill();let _=source.0.wait();reader.join().map_err(|_|"A/V reader failed")?;drop(file);let _=fs::remove_file(&target.partial);
        return Ok(json!({"scope":"synthetic_native_program_av","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"partial_retained":false}));
    }
    done_rx.recv_timeout(STEP_TIMEOUT)??;finish(&mut source)?;drop(rx);reader.join().map_err(|_|"A/V reader failed")?;
    video.close()?;audio.close()?;
    let mut enc=OwnedChild(command(&ffmpeg).args(["-hide_banner","-loglevel","error","-nostdin","-protocol_whitelist","file,pipe","-f","rawvideo","-pixel_format","rgba","-video_size","128x72","-framerate","30","-i"]).arg(&video.path).args(["-f","s16le","-ar","48000","-ac","2","-i"]).arg(&audio.path).args(["-map","0:v:0","-map","1:a:0","-sn","-dn","-c:v","ffv1","-level","3","-pix_fmt","bgra","-threads","2","-c:a","pcm_s16le","-f","matroska","pipe:1"]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let enc_out=enc.0.stdout.take().ok_or("No A/V encoder output")?;let (file_tx,file_rx)=mpsc::sync_channel::<R<u64>>(1);
    let file_worker=thread::spawn(move||{let _=file_tx.send(collect_file(enc_out,file));});
    let deadline=Instant::now()+STEP_TIMEOUT;
    let mut cancelled=false;
    loop{
        if cancel.load(Ordering::Acquire){let _=enc.0.kill();let _=enc.0.wait();cancelled=true;break}
        if let Some(s)=enc.0.try_wait()?{if !s.success(){return Err("Local A/V encoder failed".into())}break}
        if Instant::now()>=deadline{return Err("A/V encoder timed out".into())}thread::sleep(Duration::from_millis(10));
    }
    let bytes=file_rx.recv_timeout(STEP_TIMEOUT)??;file_worker.join().map_err(|_|"A/V file worker failed")?;
    if cancelled||cancel.load(Ordering::Acquire){if bytes==0{let _=fs::remove_file(&target.partial);}return Ok(json!({"scope":"synthetic_native_program_av","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"partial_retained":bytes>0}));}
    if bytes==0{return Err("Empty A/V output".into())}
    verify_decoded(&ffmpeg,&target.partial,(0..frames).map(av_video_oracle),FRAME_BYTES,Some(2))?;
    verify_audio_decoded(&ffmpeg,&target.partial,frames)?;
    if cancel.load(Ordering::Acquire){return Ok(json!({"scope":"synthetic_native_program_av","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"partial_retained":true}));}
    target.publish()?;
    Ok(json!({"scope":"synthetic_native_program_av", "complete":true,"cancelled":false,"frames":frames,"requested_frames":frames,"width":W,"height":H,"fps":30,"audio":true,"sample_rate":48000,"channels":2,"audio_frames":frames*1600,"verified_decoded_pixels":true,"verified_decoded_audio":true,"bytes":bytes,"partial_retained":false,"elapsed_ms":started.elapsed().as_secs_f64()*1000.0}))
}
pub fn run_av(core:&Path,ffmpeg:&Path,output:&Path,frames:usize,cancel_stdin:bool)->R<()>{
    let result=recorded_av(core,ffmpeg,output,frames,cancel_flag(cancel_stdin))?;println!("{result}");io::stdout().flush()?;Ok(())
}

// Local software H.264/AAC encoder adapter proof. No network protocols, stream
// credentials, service endpoints, hardware acceleration claim or external IO.
fn finish_with_cancel(child:&mut OwnedChild,cancel:&AtomicBool)->R<bool>{
    let until=Instant::now()+STEP_TIMEOUT;
    loop{
        if cancel.load(Ordering::Acquire){let _=child.0.kill();let _=child.0.wait();return Ok(false)}
        if let Some(s)=child.0.try_wait()?{return if s.success(){Ok(true)}else{Err("Local codec child failed".into())}}
        if Instant::now()>=until{return Err("Local codec child timed out".into())}
        thread::sleep(Duration::from_millis(5));
    }
}
fn verify_lossy_video(ffmpeg:&Path,partial:&Path,w:usize,h:usize,frames:usize)->R<(f64,f64)>{
    let mut child=OwnedChild(command(ffmpeg).args(["-hide_banner","-loglevel","error","-xerror","-nostdin","-protocol_whitelist","file,pipe","-i"]).arg(partial).args(["-map","0:v:0","-an","-sn","-dn","-pix_fmt","rgba","-threads","2","-fps_mode","passthrough","-f","rawvideo","pipe:1"]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let mut output=child.0.stdout.take().ok_or("No lossy verification output")?;
    let (tx,rx)=mpsc::sync_channel::<R<(f64,f64)>>(1);
    let worker=thread::spawn(move||{
        let result=(||->R<(f64,f64)>{
            let mut actual=vec![0u8;w*h*4];let mut total_sse=0u64;let mut minimum=100.0f64;
            for i in 0..frames{
                output.read_exact(&mut actual)?;let expected=hd_oracle(w,h,i);let mut sse=0u64;
                for (a,b) in actual.chunks_exact(4).zip(expected.chunks_exact(4)){
                    if a[3]!=255{return Err("Decoded H.264 alpha conversion invalid".into())}
                    for k in 0..3{let d=a[k] as i64-b[k] as i64;sse+=(d*d) as u64;}
                }
                let mse=sse as f64/(w*h*3) as f64;let psnr=if mse==0.0{100.0}else{10.0*(65025.0/mse).log10()};minimum=minimum.min(psnr);total_sse+=sse;
            }
            let mut extra=[0];if output.read(&mut extra)?!=0{return Err("Extra decoded H.264 frames".into())}
            let mse=total_sse as f64/(w*h*3*frames) as f64;let aggregate=if mse==0.0{100.0}else{10.0*(65025.0/mse).log10()};
            if minimum<30.0{return Err("Synthetic H.264 minimum frame PSNR below 30 dB".into())}
            Ok((aggregate,minimum))
        })();let _=tx.send(result);
    });
    let result=rx.recv_timeout(Duration::from_secs(30))??;finish(&mut child)?;worker.join().map_err(|_|"Lossy video verifier failed")?;Ok(result)
}
fn verify_lossy_audio(ffmpeg:&Path,partial:&Path,frames:usize)->R<(usize,usize,f64,f64,f64,usize)>{
    let max_frames=frames*1600+4096;
    let mut child=OwnedChild(command(ffmpeg).args(["-hide_banner","-loglevel","error","-xerror","-nostdin","-protocol_whitelist","file,pipe","-i"]).arg(partial).args(["-map","0:a:0","-vn","-sn","-dn","-acodec","pcm_s16le","-f","s16le","pipe:1"]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let raw=child.0.stdout.take().ok_or("No AAC verifier output")?;
    let (tx,rx)=mpsc::sync_channel::<R<Vec<u8>>>(1);
    let worker=thread::spawn(move||{let mut bytes=Vec::new();let result=raw.take((max_frames*4+1) as u64).read_to_end(&mut bytes).map(|_|bytes).map_err(Into::into);let _=tx.send(result);});
    let bytes=rx.recv_timeout(STEP_TIMEOUT)??;finish(&mut child)?;worker.join().map_err(|_|"AAC verifier failed")?;
    if bytes.len()%4!=0||bytes.len()>max_frames*4{return Err("Invalid decoded AAC size".into())}
    let count=bytes.len()/4;let nominal=frames*1600;
    if count+1024<nominal||count>nominal+4096{return Err("AAC decoded duration outside bounded codec padding".into())}
    let actual:Vec<i16>=bytes.chunks_exact(2).map(|x|i16::from_le_bytes([x[0],x[1]])).collect();
    let expected:Vec<i16>=(0..frames).flat_map(av_audio_oracle).collect::<Vec<_>>().chunks_exact(2).map(|x|i16::from_le_bytes([x[0],x[1]])).collect();
    // AAC coding delay is not silently trimmed. Explicitly measure a bounded
    // signal alignment on the first 8192 expected samples, then correlation.
    let window=expected.len().min(8192).min(actual.len().saturating_sub(2));
    let mut best=(-2.0f64,0usize);
    for lag in 0..=2048usize.min((actual.len().saturating_sub(window))/2){
        let mut dot=0f64;let mut aa=0f64;let mut bb=0f64;
        for i in 0..window{
            let a=actual[lag*2+i] as f64;let b=expected[i] as f64;dot+=a*b;aa+=a*a;bb+=b*b;
        }
        if aa>0.0&&bb>0.0{let corr=dot/(aa*bb).sqrt();if corr>best.0{best=(corr,lag)}}
    }
    if best.0<0.7{return Err("Decoded AAC diagnostic signal correlation below 0.7".into())}
    let aligned=expected.len().min(actual.len().saturating_sub(best.1*2));
    if aligned<expected.len().saturating_sub(2048){return Err("AAC alignment omits too much diagnostic signal".into())}
    let mut dot=0f64;let mut aa=0f64;let mut bb=0f64;let mut error=0f64;
    for i in 0..aligned{
        let a=actual[best.1*2+i] as f64;let b=expected[i] as f64;dot+=a*b;aa+=a*a;bb+=b*b;let d=a-b;error+=d*d;
    }
    if aa==0.0||bb==0.0{return Err("AAC verification signal empty".into())}
    let full=dot/(aa*bb).sqrt();let snr=if error==0.0{100.0}else{10.0*(bb/error).log10()};
    if full<0.7{return Err("Full decoded AAC signal correlation below 0.7".into())}
    Ok((count,best.1,best.0,full,snr,aligned/2))
}
fn recorded_h264(core:&Path,ffmpeg:&Path,output:&Path,preset:&str,frames:usize,cancel:Arc<AtomicBool>)->R<Value>{
    let (w,h,bitrate)=match preset{"720"=>(1280usize,720usize,"3000k"),"1080"=>(1920,1080,"5000k"),_=>return Err("Choose locally generated preset 720 or 1080".into())};
    if !(30..=120).contains(&frames){return Err("Choose 30–120 generated local A/V frames".into())}
    let core=fs::canonicalize(core)?;let ffmpeg=fs::canonicalize(ffmpeg)?;
    if !core.is_file()||!ffmpeg.is_file(){return Err("Choose trusted local executables".into())}
    let start=Instant::now();let (mut target,file)=TempOutput::create(output)?;
    let parent=target.partial.parent().ok_or("No codec output parent")?;
    let mut video=AvScratch::open(parent,"h264")?;let mut audio=AvScratch::open(parent,"pcm")?;
    let size=w*h*4;let packet_len=size+AV_AUDIO_BYTES;
    let mut source=OwnedChild(command(&core).args(["compose-av-hd-fixture-binary",preset,&frames.to_string()]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let mut raw=source.0.stdout.take().ok_or("No native H.264 fixture packets")?;
    let (tx,rx)=mpsc::sync_channel::<R<Vec<u8>>>(1);let (done_tx,done_rx)=mpsc::sync_channel::<R<()>>(1);
    let reader=thread::spawn(move||{for _ in 0..frames{let mut buf=vec![0;packet_len];let r=raw.read_exact(&mut buf).map(|_|buf).map_err(Into::into);let failed=r.is_err();if tx.send(r).is_err()||failed{return}}let mut extra=[0];let r=raw.read(&mut extra).map_err(Into::into).and_then(|n|if n==0{Ok(())}else{Err("Extra H.264 fixture packet bytes".into())});let _=done_tx.send(r);});
    let dimensions=format!("{w}x{h}");let bufsize=if preset=="720"{"6000k"}else{"10000k"};
    let mut encoder=OwnedChild(command(&ffmpeg).args(["-hide_banner","-loglevel","error","-nostdin","-f","rawvideo","-pixel_format","rgba","-video_size",&dimensions,"-framerate","30","-i","pipe:0","-an","-sn","-dn","-c:v","libx264","-threads","4","-preset","ultrafast","-tune","zerolatency","-pix_fmt","yuv420p","-g","60","-keyint_min","60","-sc_threshold","0","-bf","0","-b:v",bitrate,"-minrate",bitrate,"-maxrate",bitrate,"-bufsize",bufsize,"-x264-params","nal-hrd=cbr:force-cfr=1","-f","matroska","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut enc_in=encoder.0.stdin.take().ok_or("No codec input")?;let enc_out=encoder.0.stdout.take().ok_or("No codec output")?;
    let (enc_tx,enc_rx)=mpsc::sync_channel::<Vec<u8>>(1);let (ack_tx,ack_rx)=mpsc::sync_channel::<R<()>>(1);
    let enc_worker=thread::spawn(move||{for pixels in enc_rx{let r=enc_in.write_all(&pixels).map_err(Into::into);let failed=r.is_err();if ack_tx.send(r).is_err()||failed{break}}});
    let (vtx,vrx)=mpsc::sync_channel::<R<u64>>(1);let video_file=video.file.take().ok_or("No owned codec scratch")?;
    let cleanup=video.cleanup.clone();
    let video_worker=thread::spawn(move||{let result=collect_file(enc_out,video_file);drop(cleanup);let _=vtx.send(result);});
    let mut accepted=0usize;let mut pipe_times=Vec::new();
    // No early ? may escape while an owned scratch writer is detached.
    // On every source/encode fault close channels, kill/wait both owned
    // children and join all three workers before returning to main.
    let stage=(||->R<bool>{
        while accepted<frames&&!cancel.load(Ordering::Acquire){
            if start.elapsed()>Duration::from_secs(120){return Err("Local H.264 rehearsal deadline exceeded".into())}
            let mut packet=rx.recv_timeout(STEP_TIMEOUT)??;
            if packet[..size]!=hd_oracle(w,h,accepted)||packet[size..]!=av_audio_oracle(accepted){return Err("Native H.264 fixture packet differs from independent oracle".into())}
            audio.write(&packet[size..])?;packet.truncate(size);
            let t=Instant::now();enc_tx.send(packet)?;ack_rx.recv_timeout(STEP_TIMEOUT)??;pipe_times.push(t.elapsed().as_secs_f64()*1000.0);accepted+=1;
        }
        if cancel.load(Ordering::Acquire){return Ok(false)}
        done_rx.recv_timeout(STEP_TIMEOUT)??;finish(&mut source)?;Ok(true)
    })();
    drop(rx);drop(enc_tx);drop(ack_rx);
    if !matches!(stage,Ok(true)){
        let _=source.0.kill();let _=source.0.wait();let _=encoder.0.kill();let _=encoder.0.wait();
        let _=reader.join();let _=enc_worker.join();let _=video_worker.join();
        if let Err(err)=stage{return Err(err)}
        drop(file);let _=fs::remove_file(&target.partial);
        return Ok(json!({"scope":"synthetic_local_h264_aac","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"partial_retained":false}));
    }
    let encoded=finish_with_cancel(&mut encoder,&cancel);
    if !matches!(encoded,Ok(true)){let _=encoder.0.kill();let _=encoder.0.wait();}
    let video_result=vrx.recv_timeout(STEP_TIMEOUT);
    let read_join=reader.join();let enc_join=enc_worker.join();let video_join=video_worker.join();
    let encoded=encoded?;let video_bytes=video_result??;
    read_join.map_err(|_|"Codec reader failed")?;enc_join.map_err(|_|"Codec writer failed")?;video_join.map_err(|_|"Codec file writer failed")?;
    if !encoded||cancel.load(Ordering::Acquire){drop(file);let _=fs::remove_file(&target.partial);return Ok(json!({"scope":"synthetic_local_h264_aac","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"partial_retained":false}));}
    if video_bytes==0{return Err("Empty H.264 staging".into())}
    audio.close()?;
    let mut mux=OwnedChild(command(&ffmpeg).args(["-hide_banner","-loglevel","error","-nostdin","-protocol_whitelist","file,pipe","-i"]).arg(&video.path).args(["-f","s16le","-ar","48000","-ac","2","-i"]).arg(&audio.path).args(["-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","128k","-f","matroska","pipe:1"]).stdin(Stdio::null()).stdout(Stdio::piped()).spawn()?);
    let mux_out=mux.0.stdout.take().ok_or("No local mux output")?;
    let (ftx,frx)=mpsc::sync_channel::<R<u64>>(1);let fw=thread::spawn(move||{let _=ftx.send(collect_file(mux_out,file));});
    let done=finish_with_cancel(&mut mux,&cancel)?;let bytes=frx.recv_timeout(STEP_TIMEOUT)??;fw.join().map_err(|_|"Mux writer failed")?;
    if !done||cancel.load(Ordering::Acquire){if bytes==0{let _=fs::remove_file(&target.partial);}return Ok(json!({"scope":"synthetic_local_h264_aac","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"partial_retained":bytes>0}));}
    let (psnr,min_psnr)=verify_lossy_video(&ffmpeg,&target.partial,w,h,frames)?;
    let (audio_frames,lag,corr,full_corr,snr,aligned)=verify_lossy_audio(&ffmpeg,&target.partial,frames)?;
    if cancel.load(Ordering::Acquire){return Ok(json!({"scope":"synthetic_local_h264_aac","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"partial_retained":true}));}
    target.publish()?;
    Ok(json!({"scope":"synthetic_local_h264_aac","complete":true,"cancelled":false,"frames":frames,"requested_frames":frames,"width":w,"height":h,"fps":30,"video_codec":"h264","audio_codec":"aac","configured_video_rate":bitrate,"configured_audio_kbps":128,"sample_rate":48000,"nominal_audio_frames":frames*1600,"decoded_audio_frames":audio_frames,"measured_signal_lag_samples":lag,"measured_initial_audio_correlation":corr,"measured_full_audio_correlation":full_corr,"measured_audio_snr_db":snr,"aligned_audio_frames":aligned,"video_psnr_db":psnr,"minimum_frame_psnr_db":min_psnr,"bytes":bytes,"partial_retained":false,"pipe_p95_ms":percentile(pipe_times,0.95),"elapsed_ms":start.elapsed().as_secs_f64()*1000.0}))
}
pub fn run_h264(core:&Path,ffmpeg:&Path,output:&Path,preset:&str,frames:usize,cancel_stdin:bool)->R<()>{
    let result=recorded_h264(core,ffmpeg,output,preset,frames,cancel_flag(cancel_stdin))?;println!("{result}");io::stdout().flush()?;Ok(())
}

// Exact immutable native Program still from the local server's accepted take.
// No device, audio or motion claim. The caller owns the verified pixel copy.
pub fn record_frozen_program(ffmpeg:&Path,output:&Path,pixels:Vec<u8>,generation:u64,frames:usize,width:usize,height:usize,cancel:Arc<AtomicBool>)->R<Value>{
    if !matches!((width,height),(128,72)|(640,360)){return Err("Invalid frozen native Program dimensions".into())}
    let frame_bytes=width*height*4;let video_size=if width==640{"640x360"}else{"128x72"};
    if generation==0||pixels.len()!=frame_bytes||!matches!(frames,30|60|90|120){return Err("Invalid frozen native Program recording".into())}
    let ffmpeg=fs::canonicalize(ffmpeg)?;if !ffmpeg.is_file(){return Err("Choose trusted local FFmpeg".into())}
    let start=Instant::now();let (mut target,file)=TempOutput::create(output)?;
    let mut enc=OwnedChild(command(&ffmpeg).args(["-hide_banner","-loglevel","error","-nostdin","-f","rawvideo","-pixel_format","rgba","-video_size",video_size,"-framerate","30","-i","pipe:0","-an","-sn","-dn","-c:v","ffv1","-level","3","-pix_fmt","bgra","-threads","2","-f","matroska","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut input=enc.0.stdin.take().ok_or("No Program encoder input")?;
    let output=enc.0.stdout.take().ok_or("No Program encoder output")?;
    let frame=pixels.clone();let write_cancel=cancel.clone();
    let count=Arc::new(std::sync::atomic::AtomicUsize::new(0));let wrote=count.clone();
    let (tx,rx)=mpsc::sync_channel::<R<()>>(1);
    let writer=thread::spawn(move||{
        let result=(||->R<()>{for _ in 0..frames{if write_cancel.load(Ordering::Acquire){break}input.write_all(&frame)?;wrote.fetch_add(1,Ordering::Release);}Ok(())})();drop(input);let _=tx.send(result);
    });
    let (ftx,frx)=mpsc::sync_channel::<R<u64>>(1);
    let worker=thread::spawn(move||{let _=ftx.send(collect_file(output,file));});
    let finished=finish_with_cancel(&mut enc,&cancel);
    if !matches!(finished,Ok(true)){let _=enc.0.kill();let _=enc.0.wait();}
    let wrote_result=rx.recv_timeout(STEP_TIMEOUT);let file_result=frx.recv_timeout(STEP_TIMEOUT);
    let writer_done=writer.join();let worker_done=worker.join();
    let finished=finished?;let bytes=file_result??;writer_done.map_err(|_|"Program writer failed")?;worker_done.map_err(|_|"Program output writer failed")?;
    let accepted=count.load(Ordering::Acquire);
    if !finished||cancel.load(Ordering::Acquire){
        if bytes==0{let _=fs::remove_file(&target.partial);}
        return Ok(json!({"scope":"frozen_native_program_still","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"program_generation":generation,"partial_retained":bytes>0}));
    }
    wrote_result??;
    if accepted!=frames||bytes==0{return Err("Frozen Program incomplete recording".into())}
    verify_decoded(&ffmpeg,&target.partial,(0..frames).map(move |_|pixels.clone()),frame_bytes,Some(2))?;
    if cancel.load(Ordering::Acquire){return Ok(json!({"scope":"frozen_native_program_still","complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"program_generation":generation,"partial_retained":true}));}
    target.publish()?;
    Ok(json!({"scope":"frozen_native_program_still","complete":true,"cancelled":false,"frames":frames,"requested_frames":frames,"program_generation":generation,"width":width,"height":height,"fps":30,"audio":false,"still":true,"verified_decoded_pixels":true,"bytes":bytes,"partial_retained":false,"elapsed_ms":start.elapsed().as_secs_f64()*1000.0}))
}
// Owned low-resolution clip only: independently decode showinfo timestamps from
// the same private candidate file before publication. Raw diagnostic text is
// bounded and never returned, only numeric timing evidence.
fn verify_clip_pts(ffmpeg:&Path,partial:&Path,frames:usize)->R<f64>{
    let mut child=OwnedChild(command(ffmpeg).args(["-hide_banner","-loglevel","info","-xerror","-nostdin","-protocol_whitelist","file,pipe","-i"]).arg(partial).args(["-map","0:v:0","-an","-sn","-dn","-vf","showinfo","-f","null","-"]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::piped()).spawn()?);
    let stderr=child.0.stderr.take().ok_or("No timestamp verifier pipe")?;let(tx,rx)=mpsc::sync_channel::<R<Vec<u8>>>(1);let worker=thread::spawn(move||{let r=(||->R<Vec<u8>>{let mut bytes=Vec::new();stderr.take(131073).read_to_end(&mut bytes)?;if bytes.len()>131072{return Err("Timestamp verifier output exceeds bound".into())}Ok(bytes)})();let _=tx.send(r);});
    let done=finish(&mut child);if done.is_err(){let _=child.0.kill();let _=child.0.wait();}let bytes=rx.recv_timeout(STEP_TIMEOUT)?;worker.join().map_err(|_|"Timestamp verifier worker failed")?;done?;let bytes=bytes?;let text=std::str::from_utf8(&bytes)?;let mut count=0usize;let mut previous=-1.0f64;let mut maximum=0.0f64;
    for line in text.lines(){if !line.contains("Parsed_showinfo_")||!line.contains("pts_time:"){continue}let index:usize=line.split_once(" n:").and_then(|(_,v)|v.split_whitespace().next()).ok_or("Missing timestamp frame index")?.parse()?;let pts:f64=line.split_once("pts_time:").and_then(|(_,v)|v.split_whitespace().next()).ok_or("Missing timestamp")?.parse()?;if index!=count||count>=frames||!pts.is_finite()||pts<=previous{return Err("Invalid ordered clip timestamps".into())}let err=(pts-count as f64/30.0).abs()*1000.0;if err>1.001{return Err("Clip timestamps differ from 30 fps source clock".into())}maximum=maximum.max(err);previous=pts;count+=1;}
    if count!=frames{return Err("Clip timestamp frame count differs".into())}Ok(maximum)
}
// Exact already committed high native motion clip, immutable raw frames owned
// by the local server, independently verified before exclusive publication.
pub fn record_native_transition(ffmpeg:&Path,output:&Path,raw:Vec<u8>,generation:u64,steps:usize,cancel:Arc<AtomicBool>)->R<Value>{
    if !(1..=30).contains(&steps){return Err("Invalid committed native transition clip".into())}
    record_native_sequence(ffmpeg,output,raw,generation,steps+1,640,360,"frozen_native_transition_clip",Some(steps),cancel)
}
pub fn record_native_clip(ffmpeg:&Path,output:&Path,raw:Vec<u8>,generation:u64,frames:usize,cancel:Arc<AtomicBool>)->R<Value>{
    if !(2..=30).contains(&frames){return Err("Invalid committed native clip frame count".into())}
    record_native_sequence(ffmpeg,output,raw,generation,frames,128,72,"frozen_native_clip_sequence",None,cancel)
}
fn record_native_sequence(ffmpeg:&Path,output:&Path,raw:Vec<u8>,generation:u64,frames:usize,width:usize,height:usize,scope:&'static str,steps:Option<usize>,cancel:Arc<AtomicBool>)->R<Value>{
    if !matches!((width,height),(128,72)|(640,360))||generation==0||!(2..=31).contains(&frames){return Err("Invalid committed native sequence".into())}
    let n=width*height*4;let video_size=if width==640{"640x360"}else{"128x72"};if raw.len()!=n*frames{return Err("Invalid committed sequence bytes".into())}
    let ffmpeg=fs::canonicalize(ffmpeg)?;if !ffmpeg.is_file(){return Err("Choose trusted local FFmpeg".into())}
    let start=Instant::now();let (mut target,file)=TempOutput::create(output)?;
    let mut enc=OwnedChild(command(&ffmpeg).args(["-hide_banner","-loglevel","error","-nostdin","-f","rawvideo","-pixel_format","rgba","-video_size",video_size,"-framerate","30","-i","pipe:0","-an","-sn","-dn","-c:v","ffv1","-level","3","-pix_fmt","bgra","-threads","2","-f","matroska","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut input=enc.0.stdin.take().ok_or("No transition encoder input")?;let output=enc.0.stdout.take().ok_or("No transition encoder output")?;
    let immutable=Arc::new(raw);let encoded=immutable.clone();let write_cancel=cancel.clone();let count=Arc::new(std::sync::atomic::AtomicUsize::new(0));let wrote=count.clone();
    let(tx,rx)=mpsc::sync_channel::<R<()>>(1);let writer=thread::spawn(move||{let result=(||->R<()>{for frame in encoded.chunks_exact(n){if write_cancel.load(Ordering::Acquire){break}input.write_all(frame)?;wrote.fetch_add(1,Ordering::Release);}Ok(())})();drop(input);let _=tx.send(result);});
    let(ftx,frx)=mpsc::sync_channel::<R<u64>>(1);let worker=thread::spawn(move||{let _=ftx.send(collect_file(output,file));});
    let finished=finish_with_cancel(&mut enc,&cancel);if !matches!(finished,Ok(true)){let _=enc.0.kill();let _=enc.0.wait();}
    let wrote_result=rx.recv_timeout(STEP_TIMEOUT);let file_result=frx.recv_timeout(STEP_TIMEOUT);let writer_done=writer.join();let worker_done=worker.join();let finished=finished?;let bytes=file_result??;writer_done.map_err(|_|"Transition writer failed")?;worker_done.map_err(|_|"Transition output worker failed")?;
    let accepted=count.load(Ordering::Acquire);let cancelled=||json!({"scope":scope,"complete":false,"cancelled":true,"frames":accepted,"requested_frames":frames,"program_generation":generation,"transition_steps":steps,"partial_retained":bytes>0});
    if !finished||cancel.load(Ordering::Acquire){if bytes==0{let _=fs::remove_file(&target.partial);}return Ok(cancelled())}
    wrote_result??;if accepted!=frames||bytes==0{return Err("Native motion clip incomplete".into())}
    verify_decoded(&ffmpeg,&target.partial,(0..frames).map(move |i|immutable[i*n..(i+1)*n].to_vec()),n,Some(2))?;if cancel.load(Ordering::Acquire){return Ok(cancelled())}
    let timing=if scope=="frozen_native_clip_sequence"{Some(verify_clip_pts(&ffmpeg,&target.partial,frames)?)}else{None};if cancel.load(Ordering::Acquire){return Ok(cancelled())}
    target.publish()?;let mut receipt=json!({"scope":scope,"complete":true,"cancelled":false,"frames":frames,"requested_frames":frames,"program_generation":generation,"transition_steps":steps,"width":width,"height":height,"fps":30,"audio":false,"still":false,"verified_decoded_pixels":true,"bytes":bytes,"partial_retained":false,"elapsed_ms":start.elapsed().as_secs_f64()*1000.0});if let Some(ms)=timing{receipt["verified_pts_max_error_ms"]=json!(ms);}Ok(receipt)
}
pub fn execute_fixture(core:&Path,ffmpeg:&Path,output:&Path,profile:&str,frames:usize,cancel:Arc<AtomicBool>)->R<Value>{
    match profile{
        "unified_av"=>recorded_av(core,ffmpeg,output,frames,cancel),
        "lossless_720"=>recorded_hd(core,ffmpeg,output,"720",frames,cancel,SoftwareProfile::Throughput),
        "lossless_1080"=>recorded_hd(core,ffmpeg,output,"1080",frames,cancel,SoftwareProfile::Throughput),
        "h264_720"=>recorded_h264(core,ffmpeg,output,"720",frames,cancel),
        "h264_1080"=>recorded_h264(core,ffmpeg,output,"1080",frames,cancel),
        _=>Err("Unknown fixed fixture profile".into()),
    }
}
// Completed owned synthetic MKV bytes only. No file/path/URL input, no audio
// playback, no decoder beyond explicit trusted local FFmpeg. Bounded exact
// count prevents partial/extra frame publication and keeps preview memory small.
pub fn review_fixture_frames(ffmpeg:&Path,encoded:Vec<u8>,frames:usize)->R<Vec<u8>>{
    review_frames_mode(ffmpeg,encoded,frames,false)
}
pub fn review_motion_frames(ffmpeg:&Path,encoded:Vec<u8>,frames:usize)->R<Vec<u8>>{review_frames_mode(ffmpeg,encoded,frames,true)}
fn review_frames_mode(ffmpeg:&Path,encoded:Vec<u8>,frames:usize,motion:bool)->R<Vec<u8>>{
    if (if motion{!(2..=31).contains(&frames)}else{!matches!(frames,30|60|90|120)})||encoded.is_empty()||encoded.len() as u64>MAX_FILE{return Err("Invalid verified fixture review input".into())}
    let expected=frames.checked_mul(FRAME_BYTES).ok_or("Review frame count overflow")?;
    let mut child=OwnedChild(command(ffmpeg).args(["-hide_banner","-loglevel","error","-xerror","-nostdin","-protocol_whitelist","pipe","-f","matroska","-threads","2","-i","pipe:0","-map","0:v:0","-an","-sn","-dn","-filter_threads","1","-vf","scale=128:72:flags=neighbor","-pix_fmt","rgba","-threads","2","-f","rawvideo","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut writer=child.0.stdin.take().ok_or("No review decoder input")?;let reader=child.0.stdout.take().ok_or("No review decoder output")?;
    let (wtx,wrx)=mpsc::sync_channel::<R<()>>(1);let (rtx,rrx)=mpsc::sync_channel::<R<Vec<u8>>>(1);
    let w=thread::spawn(move||{let result=writer.write_all(&encoded).map_err(Into::into);drop(writer);let _=wtx.send(result);});
    let r=thread::spawn(move||{let result=(||->R<Vec<u8>>{let mut bytes=Vec::with_capacity(expected);reader.take((expected+1) as u64).read_to_end(&mut bytes)?;if bytes.len()!=expected{return Err("Decoded review frame count differs from verified receipt".into())}Ok(bytes)})();let _=rtx.send(result);});
    let done=finish(&mut child);if done.is_err(){let _=child.0.kill();let _=child.0.wait();}
    let wrote=wrx.recv_timeout(STEP_TIMEOUT);let returned=rrx.recv_timeout(STEP_TIMEOUT);let wdone=w.join();let rdone=r.join();
    done?;wdone.map_err(|_|"Review writer failed")?;rdone.map_err(|_|"Review reader failed")?;trimmed_source_write(wrote?)?;returned?
}
// Exact silent video excerpt at original verified recording resolution.
// Input and output encoded bytes each capped; verification compares actual
// selected decoded frames with excerpt decode one frame at a time (no full
// HD raw-frame accumulation). Only trusted local FFmpeg pipe I/O.
fn wait_deadline(child:&mut OwnedChild,seconds:u64)->R<()> {
    let deadline=Instant::now()+Duration::from_secs(seconds);
    loop{if let Some(status)=child.0.try_wait()?{return if status.success(){Ok(())}else{Err("Excerpt codec child failed".into())}}if Instant::now()>=deadline{return Err("Excerpt codec deadline".into())}thread::sleep(Duration::from_millis(10));}
}
fn excerpt_decoder_command(ffmpeg:&Path)->Command{
    let mut c=command(ffmpeg);c.args(["-hide_banner","-loglevel","error","-xerror","-nostdin","-protocol_whitelist","pipe","-f","matroska","-threads","2","-i","pipe:0","-map","0:v:0","-an","-sn","-dn","-filter_threads","1"]);c
}
// A successful trim process may close its source pipe after consuming all
// selected frames, while the trusted input still contains later frames/audio.
// ONLY BrokenPipe at this specific source-write edge is tolerable. Exact
// selected and output decoded frames, EOF, child success and bounds still gate.
fn trimmed_source_write(r:R<()>)->R<()>{match r{Err(e) if e.downcast_ref::<io::Error>().is_some_and(|x|x.kind()==io::ErrorKind::BrokenPipe)=>Ok(()),other=>other}}
fn codec_bytes(mut cmd:Command,encoded:Vec<u8>,cap:usize)->R<Vec<u8>>{
    let mut child=OwnedChild(cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut stdin=child.0.stdin.take().ok_or("No excerpt input")?;let stdout=child.0.stdout.take().ok_or("No excerpt output")?;
    let (wtx,wrx)=mpsc::sync_channel::<R<()>>(1);let (rtx,rrx)=mpsc::sync_channel::<R<Vec<u8>>>(1);
    let w=thread::spawn(move||{let result=stdin.write_all(&encoded).map_err(Into::into);drop(stdin);let _=wtx.send(result);});
    let r=thread::spawn(move||{let result=(||->R<Vec<u8>>{let mut out=Vec::new();stdout.take((cap+1) as u64).read_to_end(&mut out)?;if out.is_empty()||out.len()>cap{return Err("Excerpt output outside byte limit".into())}Ok(out)})();let _=rtx.send(result);});
    let done=wait_deadline(&mut child,20);if done.is_err(){let _=child.0.kill();let _=child.0.wait();}
    let wrote=wrx.recv_timeout(STEP_TIMEOUT);let returned=rrx.recv_timeout(STEP_TIMEOUT);let wj=w.join();let rj=r.join();done?;wj.map_err(|_|"Excerpt writer failed")?;rj.map_err(|_|"Excerpt reader failed")?;trimmed_source_write(wrote?)?;returned?
}
fn verify_excerpt_bytes(ffmpeg:&Path,source:Vec<u8>,clip:Vec<u8>,filter:&str,frames:usize,frame_bytes:usize)->R<()> {
    let mut a=OwnedChild(excerpt_decoder_command(ffmpeg).args(["-vf",filter,"-fps_mode","passthrough","-pix_fmt","rgba","-threads","2","-f","rawvideo","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut b=OwnedChild(excerpt_decoder_command(ffmpeg).args(["-fps_mode","passthrough","-pix_fmt","rgba","-threads","2","-f","rawvideo","pipe:1"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?);
    let mut aw=a.0.stdin.take().ok_or("No source verify input")?;let mut bw=b.0.stdin.take().ok_or("No excerpt verify input")?;
    let mut ar=a.0.stdout.take().ok_or("No source verify output")?;let mut br=b.0.stdout.take().ok_or("No excerpt verify output")?;
    let (atx,arx)=mpsc::sync_channel::<R<()>>(1);let (btx,brx)=mpsc::sync_channel::<R<()>>(1);let (ctx,crx)=mpsc::sync_channel::<R<()>>(1);
    let aj=thread::spawn(move||{let r=aw.write_all(&source).map_err(Into::into);drop(aw);let _=atx.send(r);});let bj=thread::spawn(move||{let r=bw.write_all(&clip).map_err(Into::into);drop(bw);let _=btx.send(r);});
    let cj=thread::spawn(move||{let r=(||->R<()>{let mut x=vec![0;frame_bytes];let mut y=vec![0;frame_bytes];for _ in 0..frames{ar.read_exact(&mut x)?;br.read_exact(&mut y)?;if x!=y{return Err("Excerpt decoded pixels differ from selected source".into())}}let mut extra=[0];if ar.read(&mut extra)?!=0||br.read(&mut extra)?!=0{return Err("Unexpected extra excerpt pixels".into())}Ok(())})();let _=ctx.send(r);});
    let compared=crx.recv_timeout(Duration::from_secs(30));if !matches!(compared,Ok(Ok(()))){let _=a.0.kill();let _=a.0.wait();let _=b.0.kill();let _=b.0.wait();}
    let ad=wait_deadline(&mut a,5);let bd=wait_deadline(&mut b,5);if ad.is_err(){let _=a.0.kill();let _=a.0.wait();}if bd.is_err(){let _=b.0.kill();let _=b.0.wait();}
    let awritten=arx.recv_timeout(STEP_TIMEOUT);let bwritten=brx.recv_timeout(STEP_TIMEOUT);let aj=aj.join();let bj=bj.join();let cj=cj.join();compared??;ad?;bd?;aj.map_err(|_|"Source verification writer failed")?;bj.map_err(|_|"Clip verification writer failed")?;cj.map_err(|_|"Clip comparison failed")?;trimmed_source_write(awritten?)?;bwritten??;Ok(())
}
pub fn export_fixture_excerpt(ffmpeg:&Path,encoded:Vec<u8>,total:usize,start:usize,end:usize,width:usize,height:usize)->R<Vec<u8>>{
    excerpt_mode(ffmpeg,encoded,total,start,end,width,height,false)
}
pub fn export_motion_excerpt(ffmpeg:&Path,encoded:Vec<u8>,total:usize,start:usize,end:usize,width:usize,height:usize)->R<Vec<u8>>{excerpt_mode(ffmpeg,encoded,total,start,end,width,height,true)}
fn excerpt_mode(ffmpeg:&Path,encoded:Vec<u8>,total:usize,start:usize,end:usize,width:usize,height:usize,motion:bool)->R<Vec<u8>>{
    if (if motion{!(2..=31).contains(&total)||!matches!((width,height),(640,360)|(128,72))}else{!matches!(total,30|60|90|120)})||start>=end||end>total||end-start>30||!matches!((width,height),(128,72)|(640,360)|(1280,720)|(1920,1080))||encoded.is_empty()||encoded.len() as u64>MAX_FILE{return Err("Invalid owned video excerpt range or dimensions".into())}
    let frame_bytes=width.checked_mul(height).and_then(|n|n.checked_mul(4)).ok_or("Excerpt size overflow")?;
    let filter=format!("trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS");
    let mut encode=excerpt_decoder_command(ffmpeg);encode.args(["-vf",&filter,"-fps_mode","passthrough","-c:v","ffv1","-level","3","-pix_fmt","bgra","-threads","2","-f","matroska","pipe:1"]);
    let clip=codec_bytes(encode,encoded.clone(),MAX_FILE as usize)?;
    verify_excerpt_bytes(ffmpeg,encoded,clip.clone(),&filter,end-start,frame_bytes)?;Ok(clip)
}
fn cancel_flag(cancel_stdin:bool)->Arc<AtomicBool>{
    let cancel=Arc::new(AtomicBool::new(false));if cancel_stdin{let flag=cancel.clone();thread::spawn(move||{let mut line=String::new();if io::stdin().lock().take(128).read_line(&mut line).is_ok()&&line.trim()=="cancel"{flag.store(true,Ordering::Release)}});}cancel
}
pub fn run_hd(core:&Path,ffmpeg:&Path,output:&Path,preset:&str,frames:usize,cancel_stdin:bool,profile:SoftwareProfile)->R<()> {
    let result=recorded_hd(core,ffmpeg,output,preset,frames,cancel_flag(cancel_stdin),profile)?;println!("{result}");io::stdout().flush()?;Ok(())
}
pub fn run(core:&Path,ffmpeg:&Path,output:&Path,frames:usize,cancel_stdin:bool)->R<()> {
    let result=recorded(core,ffmpeg,output,frames,cancel_flag(cancel_stdin))?;println!("{result}");io::stdout().flush()?;Ok(())
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test] fn only_expected_trim_close_is_tolerated(){assert!(trimmed_source_write(Err(io::Error::from(io::ErrorKind::BrokenPipe).into())).is_ok());assert!(trimmed_source_write(Err(io::Error::from(io::ErrorKind::PermissionDenied).into())).is_err());}
    #[test] fn excerpt_invalid_admission_before_codec_launch(){let absent=Path::new("not-an-excerpt-codec");for (total,start,end,w,h) in [(30,5,5,128,72),(30,7,3,128,72),(30,0,31,128,72),(60,0,31,128,72),(30,0,1,1,1)]{assert!(export_fixture_excerpt(absent,vec![1],total,start,end,w,h).unwrap_err().to_string().contains("Invalid owned video excerpt"));}}
    #[test] fn review_invalid_admission_before_decoder_launch(){let absent=Path::new("not-a-review-decoder");assert!(review_fixture_frames(absent,vec![],30).unwrap_err().to_string().contains("Invalid verified fixture"));assert!(review_fixture_frames(absent,vec![1],29).unwrap_err().to_string().contains("Invalid verified fixture"));assert!(review_fixture_frames(absent,vec![1],121).unwrap_err().to_string().contains("Invalid verified fixture"));}
    #[test] fn bad_frame_receipts_refused(){assert!(frame_response(b"{}").is_err());let v=json!({"ok":true,"scope":"cpu_program_reference_only","width":W,"height":H,"preview_scene":1,"rgba":[256]});assert!(frame_response(v.to_string().as_bytes()).is_err());}
    #[test] fn fixture_request_is_bounded_and_distinct(){let a=request(0);let b=request(1);assert_ne!(a,b);assert!(serde_json::to_vec(&a).unwrap().len()<65536);assert!(serde_json::to_vec(&request(299)).unwrap().len()<65536);}
}
