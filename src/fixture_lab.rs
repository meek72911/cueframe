//! Explicit opt-in local synthetic recording lab. Private generated paths only;
//! no user project record, device, network, credentials, or arbitrary path API.
use serde_json::{json,Value};
use sha2::{Digest,Sha256};
use std::io::Read;
use std::{fs::{self,DirBuilder},path::{Path,PathBuf},sync::{Arc,mpsc,atomic::{AtomicBool,Ordering}},thread::{self,JoinHandle}};
type R<T>=Result<T,Box<dyn std::error::Error+Send+Sync>>;
const MAX_JOBS:u64=4;
const MAX_BYTES:u64=32*1024*1024;
// Bounded exact reads from the lab's own private file after codec verification.
// Digest detects subsequent content changes, not adversarial same-user directory races.
fn owned_bytes(file:&Path,expected:u64)->R<Vec<u8>>{
    let meta=fs::symlink_metadata(file)?;
    if !meta.file_type().is_file()||expected==0||expected>MAX_BYTES||meta.len()!=expected{return Err("Owned fixture changed or invalid".into())}
    let opened=fs::File::open(file)?;if !opened.metadata()?.is_file()||opened.metadata()?.len()!=expected{return Err("Owned fixture changed or invalid".into())}
    let mut data=Vec::with_capacity(expected as usize);opened.take(expected+1).read_to_end(&mut data)?;
    if data.len() as u64!=expected{return Err("Owned fixture read incomplete".into())}Ok(data)
}
fn sha256(data:&[u8])->String{format!("{:x}",Sha256::digest(data))}
fn seal_completed(file:&Path,mut receipt:Value)->R<Value>{
    if receipt["complete"]!=true||receipt["cancelled"]!=false{return Ok(receipt)}
    let expected=receipt["bytes"].as_u64().ok_or("Missing completed fixture bytes")?;
    receipt["sha256"]=json!(sha256(&owned_bytes(file,expected)?));Ok(receipt)
}
fn sealed_bytes(file:&Path,receipt:&Value)->R<Vec<u8>>{
    let expected=receipt["bytes"].as_u64().ok_or("Missing completed fixture bytes")?;
    let digest=receipt["sha256"].as_str().ok_or("Missing completed fixture digest")?;
    let data=owned_bytes(file,expected)?;
    if sha256(&data)!=digest{return Err("Owned fixture digest mismatch".into())}Ok(data)
}
struct OwnedRoot(PathBuf);
impl Drop for OwnedRoot{fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}
pub struct FrozenProgram{pub generation:u64,pub pixels:Vec<u8>}
struct Running{signal:Arc<AtomicBool>,thread:JoinHandle<()>,result:mpsc::Receiver<R<Value>>}
pub struct FixtureLab{
    root:OwnedRoot,core:PathBuf,ffmpeg:PathBuf,counter:u64,current_path:Option<PathBuf>,running:Option<Running>,state:&'static str,receipt:Option<Value>,
}
impl FixtureLab{
    pub fn new(core:&Path,ffmpeg:&Path)->R<Self>{
        let core=fs::canonicalize(core)?;let ffmpeg=fs::canonicalize(ffmpeg)?;
        if !core.is_file()||!ffmpeg.is_file(){return Err("Trusted local Blood and FFmpeg executables required".into())}
        let id=getrandom::u64().map_err(|_|"No fixture directory randomness")?;
        let root=std::env::temp_dir().join(format!("cueframe-fixture-{id:016x}"));
        let mut builder=DirBuilder::new();#[cfg(unix)]{use std::os::unix::fs::DirBuilderExt;builder.mode(0o700);}
        builder.create(&root)?;
        Ok(Self{root:OwnedRoot(root),core,ffmpeg,counter:0,current_path:None,running:None,state:"idle",receipt:None})
    }
    fn refresh(&mut self){
        if let Some(run)=self.running.as_ref(){
            let result=match run.result.try_recv(){Ok(v)=>Some(v),Err(mpsc::TryRecvError::Empty)=>None,Err(mpsc::TryRecvError::Disconnected)=>Some(Err("Fixture worker disconnected".into()))};
            if let Some(result)=result{
                if let Some(run)=self.running.take(){let _=run.thread.join();}
                match result{
                    Ok(v) if v["complete"]==true&&v["cancelled"]==false&&v["bytes"].as_u64().is_some_and(|n|n>0&&n<=MAX_BYTES)&&v["sha256"].as_str().is_some_and(|s|s.len()==64&&s.bytes().all(|b|b.is_ascii_hexdigit()&&!b.is_ascii_uppercase()))=>{self.state="complete";self.receipt=Some(v);}
                    Ok(v) if v["cancelled"]==true=>{self.state="cancelled";self.receipt=Some(v);}
                    _=>{self.state="failed";self.receipt=None;}
                }
            }
        }
    }
    pub fn status(&mut self)->Value{
        self.refresh();
        let state=if self.running.as_ref().is_some_and(|r|r.signal.load(Ordering::Acquire)){"cancelling"}else{self.state};
        json!({"available":true,"scope":"fixed_generated_fixture_only","state":state,"job":self.counter,"remaining_jobs":MAX_JOBS.saturating_sub(self.counter),"receipt":self.receipt,"download_available":self.state=="complete","recorded_program_generation":self.receipt.as_ref().and_then(|r|r["program_generation"].as_u64()),"current_program_recorded":false,"native_program_snapshot_recorded":self.state=="complete"&&self.receipt.as_ref().is_some_and(|r|r["scope"]=="frozen_native_program_still")})
    }
    pub fn job(&self)->u64{self.counter}
    pub fn start<F>(&mut self,wrapper:&Value,program:Option<&FrozenProgram>,scaled:F)->R<Value> where F:FnOnce(u64)->R<Vec<u8>>{
        self.refresh();
        if wrapper["expected_job"].as_u64()!=Some(self.counter){return Err("Stale fixture session".into())}
        let plan=&wrapper["plan"];
        if self.running.is_some(){return Err("Synthetic fixture job already running".into())}
        if self.counter>=MAX_JOBS{return Err("Session fixture limit reached; reopen local lab".into())}
        if plan["ok"]!=true||plan["explicit_local_confirmation"]!=true||plan["external_effects"]!=false||plan["max_output_bytes"]!=MAX_BYTES{return Err("Native plan must be explicitly confirmed".into())}
        let profile=plan["profile"].as_str().ok_or("Invalid native fixture profile")?;
        if !matches!(profile,"program_still"|"program_still_640"|"unified_av"|"lossless_720"|"lossless_1080"|"h264_720"|"h264_1080"){return Err("Invalid native fixture profile".into())}
        let generation=wrapper["expected_program"].as_u64().ok_or("Invalid Program generation")?;
        let still=if matches!(profile,"program_still"|"program_still_640"){
            if plan["scope"]!="frozen_native_program_plan_only"||generation==0{return Err("Take the native Program before recording".into())}
            let p=program.filter(|p|p.generation==generation).ok_or("Stale native Program generation")?;
            if profile=="program_still_640"{let pixels=scaled(generation)?;if pixels.len()!=640*360*4||plan["width"]!=640||plan["height"]!=360{return Err("Invalid scaled Program snapshot".into())};Some((pixels,640,360))}else{Some((p.pixels.clone(),128,72))}
        }else{
            if generation!=0||plan["scope"]!="fixed_synthetic_record_plan_only"{return Err("Invalid fixed chart recording plan".into())}
            None
        };
        let frames=plan["frames"].as_u64().filter(|n|[30,60,90,120].contains(n)).ok_or("Invalid native fixture frame count")? as usize;
        let directory=self.root.0.join(format!("job-{}",self.counter+1));
        fs::create_dir(&directory)?;let output=directory.join("synthetic-fixture.mkv");
        self.counter+=1;self.current_path=Some(output.clone());self.state="running";self.receipt=None;
        let signal=Arc::new(AtomicBool::new(false));let cancel=signal.clone();let (tx,rx)=mpsc::sync_channel(1);
        let core=self.core.clone();let ffmpeg=self.ffmpeg.clone();let profile=profile.to_owned();
        let worker=thread::spawn(move||{let result=if let Some((pixels,width,height))=still{crate::program_record::record_frozen_program(&ffmpeg,&output,pixels,generation,frames,width,height,cancel)}else{crate::program_record::execute_fixture(&core,&ffmpeg,&output,&profile,frames,cancel)};let _=tx.send(result.and_then(|r|seal_completed(&output,r)));});
        self.running=Some(Running{signal,thread:worker,result:rx});Ok(self.status())
    }
    pub fn start_motion<F>(&mut self,plan:&Value,frames_for:F)->R<Value> where F:FnOnce(u64,usize)->R<Vec<u8>>{
        self.refresh();if self.running.is_some()||self.counter>=MAX_JOBS||plan["expected_job"].as_u64()!=Some(self.counter){return Err("Stale or busy motion clip session".into())}
        if plan["ok"]!=true||plan["scope"]!="frozen_native_transition_plan_only"||plan["explicit_local_confirmation"]!=true||plan["external_effects"]!=false||plan["width"]!=640||plan["height"]!=360||plan["max_output_bytes"]!=MAX_BYTES{return Err("Motion plan must be explicitly confirmed".into())}
        let generation=plan["expected_program"].as_u64().filter(|v|*v>0).ok_or("Invalid motion generation")?;let steps=plan["steps"].as_u64().filter(|v|(1..=30).contains(v)).ok_or("Invalid motion steps")? as usize;
        if plan["frames"].as_u64()!=Some((steps+1) as u64){return Err("Motion frame count invalid".into())}let raw=frames_for(generation,steps)?;if raw.len()!=(steps+1)*640*360*4{return Err("Invalid owned motion pixel length".into())}
        let directory=self.root.0.join(format!("job-{}",self.counter+1));fs::create_dir(&directory)?;let output=directory.join("synthetic-fixture.mkv");self.counter+=1;self.current_path=Some(output.clone());self.state="running";self.receipt=None;
        let signal=Arc::new(AtomicBool::new(false));let cancel=signal.clone();let(tx,rx)=mpsc::sync_channel(1);let ffmpeg=self.ffmpeg.clone();let worker=thread::spawn(move||{let r=crate::program_record::record_native_transition(&ffmpeg,&output,raw,generation,steps,cancel);let _=tx.send(r.and_then(|v|seal_completed(&output,v)));});self.running=Some(Running{signal,thread:worker,result:rx});Ok(self.status())
    }
    pub fn start_clip(&mut self,expected_job:u64,generation:u64,frames:usize,raw:Vec<u8>)->R<Value>{
        self.refresh();if self.running.is_some()||self.counter>=MAX_JOBS||expected_job!=self.counter||generation==0||!(2..=30).contains(&frames)||raw.len()!=frames*128*72*4{return Err("Stale or invalid confirmed clip sequence".into())}
        let directory=self.root.0.join(format!("job-{}",self.counter+1));fs::create_dir(&directory)?;let output=directory.join("synthetic-fixture.mkv");self.counter+=1;self.current_path=Some(output.clone());self.state="running";self.receipt=None;
        let signal=Arc::new(AtomicBool::new(false));let cancel=signal.clone();let(tx,rx)=mpsc::sync_channel(1);let ffmpeg=self.ffmpeg.clone();let worker=thread::spawn(move||{let r=crate::program_record::record_native_clip(&ffmpeg,&output,raw,generation,frames,cancel);let _=tx.send(r.and_then(|v|seal_completed(&output,v)));});self.running=Some(Running{signal,thread:worker,result:rx});Ok(self.status())
    }
    pub fn cancel(&mut self)->Value{
        self.refresh();if let Some(run)=&self.running{run.signal.store(true,Ordering::Release);}
        self.status()
    }
    pub fn excerpt(&mut self,job:u64,start:usize,end:usize)->R<(Vec<u8>,usize,usize)>{
        let bytes=self.download(job)?;let receipt=self.receipt.as_ref().ok_or("No verified excerpt receipt")?;
        let motion=matches!(receipt["scope"].as_str(),Some("frozen_native_transition_clip"|"frozen_native_clip_sequence"));let total=receipt["frames"].as_u64().filter(|n|if motion{(2..=31).contains(n)}else{matches!(n,30|60|90|120)}).ok_or("Invalid verified excerpt count")? as usize;
        let width=receipt["width"].as_u64().filter(|n|matches!(n,128|640|1280|1920)).ok_or("Invalid verified excerpt width")? as usize;let height=receipt["height"].as_u64().filter(|n|matches!(n,72|360|720|1080)).ok_or("Invalid verified excerpt height")? as usize;
        let clip=if motion{crate::program_record::export_motion_excerpt(&self.ffmpeg,bytes,total,start,end,width,height)?}else{crate::program_record::export_fixture_excerpt(&self.ffmpeg,bytes,total,start,end,width,height)?};Ok((clip,width,height))
    }
    pub fn review(&mut self,job:u64)->R<(Vec<u8>,usize)>{
        // Use the same privately owned completed verified-job gate as download.
        let bytes=self.download(job)?;
        let motion=self.receipt.as_ref().is_some_and(|r|matches!(r["scope"].as_str(),Some("frozen_native_transition_clip"|"frozen_native_clip_sequence")));let frames=self.receipt.as_ref().and_then(|r|r["frames"].as_u64()).filter(|n|if motion{(2..=31).contains(n)}else{matches!(n,30|60|90|120)}).ok_or("Invalid verified review receipt")? as usize;
        let pixels=if motion{crate::program_record::review_motion_frames(&self.ffmpeg,bytes,frames)?}else{crate::program_record::review_fixture_frames(&self.ffmpeg,bytes,frames)?};
        Ok((pixels,frames))
    }
    pub fn download(&mut self,job:u64)->R<Vec<u8>>{
        self.refresh();
        if job!=self.counter{return Err("Stale fixture download".into())}
        if self.state!="complete"{return Err("No completed verified fixture".into())}
        let file=self.current_path.as_ref().ok_or("No owned output path")?;
        match sealed_bytes(file,self.receipt.as_ref().ok_or("No owned digest receipt")?){
            Ok(data)=>Ok(data),Err(e)=>{self.state="failed";self.receipt=None;Err(e)}
        }
    }
}
impl Drop for FixtureLab{
    fn drop(&mut self){
        if let Some(run)=self.running.take(){run.signal.store(true,Ordering::Release);let _=run.thread.join();}
    }
}

#[cfg(test)]mod digest_tests{
    use super::*;
    #[test]fn known_sha256_and_invalid_receipts(){
        assert_eq!(sha256(b"abc"),"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        assert!(owned_bytes(Path::new("not-a-fixture"),MAX_BYTES+1).is_err());
    }
    #[test]fn same_size_change_refused_and_restore_exact(){
        let root=std::env::temp_dir().join(format!("cueframe-digest-test-{:016x}",getrandom::u64().unwrap()));fs::create_dir(&root).unwrap();let owned=OwnedRoot(root);let file=owned.0.join("synthetic-fixture.mkv");let original=b"owned fixture bytes";fs::write(&file,original).unwrap();
        let receipt=seal_completed(&file,json!({"complete":true,"cancelled":false,"bytes":original.len()})).unwrap();assert_eq!(sealed_bytes(&file,&receipt).unwrap(),original);
        let mut changed=original.to_vec();changed[5]^=1;fs::write(&file,&changed).unwrap();assert!(sealed_bytes(&file,&receipt).unwrap_err().to_string().contains("digest mismatch"));fs::write(&file,original).unwrap();assert_eq!(sealed_bytes(&file,&receipt).unwrap(),original);
        assert!(sealed_bytes(&file,&json!({"bytes":original.len()})).is_err());fs::write(&file,b"short").unwrap();assert!(sealed_bytes(&file,&receipt).is_err());
    }
}
