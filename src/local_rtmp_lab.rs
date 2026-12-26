//! Linux-only explicit owned literal-loopback diagnostic. Embeds the exact
//! previously reviewed standalone CLI. No URL/file/transport settings from UI.
use serde_json::{json,Value};
use sha2::{Digest,Sha256};
use std::{fs::{self,DirBuilder,OpenOptions},io::{Read,Write},path::{Path,PathBuf},process::{Child,Command,Stdio},sync::{Arc,mpsc,atomic::{AtomicBool,Ordering}},thread::{self,JoinHandle},time::{Duration,Instant}};
type R<T>=Result<T,Box<dyn std::error::Error+Send+Sync>>;
const SCRIPT:&[u8]=include_bytes!("../tools/local_clip_rtmp.py");
const WRAPPER:&str="import runpy,signal,sys\ndef stop(*_): raise KeyboardInterrupt\nsignal.signal(signal.SIGTERM,stop)\nsys.argv=sys.argv[1:]\ntry: runpy.run_path(sys.argv[0],run_name='__main__')\nexcept KeyboardInterrupt: sys.exit(3)\n";
const MAX_FILE:u64=32*1024*1024;const MAX_JOBS:u64=3;
struct Root(PathBuf);
impl Drop for Root{fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}
fn local(path:&Path)->R<PathBuf>{let p=fs::canonicalize(path)?;if !p.is_file(){return Err("Trusted local executable required".into())}Ok(p)}
fn hash(data:&[u8])->String{format!("{:x}",Sha256::digest(data))}
fn absent(path:&Path)->bool{matches!(fs::symlink_metadata(path),Err(e) if e.kind()==std::io::ErrorKind::NotFound)}
fn digest(s:&str)->bool{s.len()==64&&s.bytes().all(|x|x.is_ascii_hexdigit()&&!x.is_ascii_uppercase())}
fn exact_file(path:&Path,bytes:u64,sha:&str)->R<Vec<u8>>{
    let meta=fs::symlink_metadata(path)?;if !meta.file_type().is_file()||bytes==0||bytes>MAX_FILE||meta.len()!=bytes||!digest(sha){return Err("Verified receiver file unavailable".into())}
    let f=fs::File::open(path)?;if !f.metadata()?.is_file(){return Err("Invalid owned receiver file".into())}let mut out=Vec::with_capacity(bytes as usize);f.take(bytes+1).read_to_end(&mut out)?;if out.len() as u64!=bytes||hash(&out)!=sha{return Err("Receiver file integrity changed".into())}Ok(out)
}
// The child is placed into a new process group at spawn. When cancelling,
// signal only that owned group. Crucially do not reap its leader until after
// the TERM grace and final KILL: its PID cannot be reused during this interval.
struct GroupChild{child:Child,reaped:bool}
impl GroupChild{
    #[cfg(target_os="linux")]
    fn owned_state(&self)->R<char>{let pid=self.child.id();let stat=fs::read_to_string(format!("/proc/{pid}/stat"))?;let tail=stat.rsplit_once(") ").ok_or("Owned process stat invalid")?.1;let fields:Vec<&str>=tail.split_whitespace().collect();if fields.get(2).and_then(|s|s.parse::<u32>().ok())!=Some(pid){return Err("Owned process group identity unavailable".into())}fields.first().and_then(|x|x.chars().next()).ok_or_else(||"Owned process state missing".into())}
    #[cfg(target_os="linux")]
    fn poll(&mut self)->R<Option<bool>>{unsafe extern "C"{fn kill(pid:i32,sig:i32)->i32;}let state=self.owned_state()?;if !matches!(state,'Z'|'X'|'x'){return Ok(None)}let pid=self.child.id();if pid==0||pid>i32::MAX as u32{return Err("Invalid owned child group".into())}unsafe{kill(-(pid as i32),9);};let status=self.child.wait()?;self.reaped=true;Ok(Some(status.success()))}
    #[cfg(not(target_os="linux"))]
    fn poll(&mut self)->R<Option<bool>>{let status=self.child.try_wait()?;if status.is_some(){self.reaped=true}Ok(status.map(|s|s.success()))}
    #[cfg(target_os="linux")]
    fn stop(&mut self){if self.reaped{return}unsafe extern "C"{fn kill(pid:i32,sig:i32)->i32;}
        let pid=self.child.id();if pid>0&&pid<=i32::MAX as u32{unsafe{kill(-(pid as i32),15);};thread::sleep(Duration::from_millis(350));unsafe{kill(-(pid as i32),9);};}else{let _=self.child.kill();}let _=self.child.wait();self.reaped=true;}
    #[cfg(not(target_os="linux"))]
    fn stop(&mut self){if !self.reaped{let _=self.child.kill();let _=self.child.wait();self.reaped=true;}}
}
impl Drop for GroupChild{fn drop(&mut self){if !self.reaped{self.stop()}}}
struct Receiver{label:&'static str,file:PathBuf,bytes:u64,digest:String}
struct Complete{summary:Value,receivers:Vec<Receiver>}
enum Work{Complete(Complete),Cancelled,Failed}
struct Running{cancel:Arc<AtomicBool>,thread:JoinHandle<()>,rx:mpsc::Receiver<Work>,directory:PathBuf}
pub struct LocalRtmpLab{root:Root,python:PathBuf,ffprobe:PathBuf,ffmpeg:PathBuf,core:PathBuf,host:PathBuf,script:PathBuf,counter:u64,generation:u64,state:&'static str,running:Option<Running>,result:Option<Complete>}
impl LocalRtmpLab{
    pub fn new(python:&Path,ffprobe:&Path,ffmpeg:&Path,core:&Path)->R<Self>{
        if !cfg!(target_os="linux"){return Err("Owned loopback diagnostic is Linux-only".into())}
        let python=local(python)?;let ffprobe=local(ffprobe)?;let ffmpeg=local(ffmpeg)?;let core=local(core)?;let host=local(&std::env::current_exe()?)?;
        let random=getrandom::u64().map_err(|_|"No diagnostic directory randomness")?;let directory=std::env::temp_dir().join(format!("cueframe-rtmp-local-{random:016x}"));let mut builder=DirBuilder::new();#[cfg(unix)]{use std::os::unix::fs::DirBuilderExt;builder.mode(0o700);}builder.create(&directory)?;let root=Root(directory);let script=root.0.join("local_clip_rtmp.py");let mut options=OpenOptions::new();options.write(true).create_new(true);#[cfg(unix)]{use std::os::unix::fs::OpenOptionsExt;options.mode(0o600);}let mut file=options.open(&script)?;file.write_all(SCRIPT)?;file.sync_all()?;
        Ok(Self{root,python,ffprobe,ffmpeg,core,host,script,counter:0,generation:0,state:"idle",running:None,result:None})
    }
    fn refresh(&mut self){
        let work=self.running.as_ref().and_then(|r|match r.rx.try_recv(){Ok(v)=>Some(v),Err(mpsc::TryRecvError::Empty)=>None,Err(mpsc::TryRecvError::Disconnected)=>Some(Work::Failed)});
        if let Some(work)=work{if let Some(r)=self.running.take(){let cancelled=r.cancel.load(Ordering::Acquire);let _=r.thread.join();match work{Work::Complete(result) if !cancelled=>{self.state="complete";self.result=Some(result);},other=>{let was_cancelled=cancelled||matches!(other,Work::Cancelled);let _=fs::remove_dir_all(&r.directory);let removed=absent(&r.directory);self.state=if !removed{"cleanup_failed"}else if was_cancelled{"cancelled"}else{"failed"};self.result=None;}}}}
    }
    pub fn active(&mut self)->bool{self.refresh();self.running.is_some()}
    pub fn job(&self)->u64{self.counter}
    pub fn status(&mut self)->Value{self.refresh();let state=if self.running.as_ref().is_some_and(|r|r.cancel.load(Ordering::Acquire)){"cancelling"}else{self.state};json!({"scope":"owned_loopback_program_diagnostic","available":true,"state":state,"job":self.counter,"generation":self.generation,"remaining_jobs":MAX_JOBS.saturating_sub(self.counter),"result":self.result.as_ref().map(|r|&r.summary)})}
    pub fn start(&mut self,expected:u64,generation:u64,digest_value:&str,url:&str)->R<Value>{
        self.refresh();if self.running.is_some()||self.state=="cleanup_failed"||expected!=self.counter||self.counter>=MAX_JOBS||generation==0||!digest(digest_value){return Err("Stale or unavailable confirmed local diagnostic".into())}
        let directory=self.root.0.join(format!("job-{}",self.counter+1));fs::create_dir(&directory)?;let output=directory.join("receivers");let input=json!({"session_url":url,"host_pid":std::process::id(),"generation":generation,"sha256":digest_value,"confirm_local":true}).to_string();let cancel=Arc::new(AtomicBool::new(false));let worker_cancel=cancel.clone();let (tx,rx)=mpsc::sync_channel(1);
        let (python,script,core,host,ffmpeg,ffprobe,digest_value)=(self.python.clone(),self.script.clone(),self.core.clone(),self.host.clone(),self.ffmpeg.clone(),self.ffprobe.clone(),digest_value.to_owned());
        let thread=thread::spawn(move||{let work=match run_worker(&python,&script,&core,&host,&ffmpeg,&ffprobe,&output,&input,generation,&digest_value,&worker_cancel){Ok(v)=>v,Err(_)=>if worker_cancel.load(Ordering::Acquire){Work::Cancelled}else{Work::Failed}};let _=tx.send(work);});
        self.counter+=1;self.generation=generation;self.result=None;self.state="running";self.running=Some(Running{cancel,thread,rx,directory});Ok(self.status())
    }
    pub fn cancel(&mut self,job:u64)->R<Value>{self.refresh();if job!=self.counter{return Err("Stale diagnostic job".into())}let r=self.running.as_ref().ok_or("No running local diagnostic")?;r.cancel.store(true,Ordering::Release);Ok(self.status())}
    pub fn close(&mut self,job:u64)->R<()>{self.refresh();if job!=self.counter||self.running.is_some(){return Err("Wait for current owned diagnostic cleanup".into())}if !absent(&self.root.0){fs::remove_dir_all(&self.root.0)?;}if !absent(&self.root.0){return Err("Owned diagnostic cleanup not verified".into())}Ok(())}
    pub fn download(&mut self,job:u64,label:&str)->R<Vec<u8>>{self.refresh();if job!=self.counter||self.state!="complete"{return Err("No current verified receiver".into())}let r=self.result.as_ref().and_then(|r|r.receivers.iter().find(|r|r.label==label)).ok_or("Unknown receiver")?;exact_file(&r.file,r.bytes,&r.digest)}
}
impl Drop for LocalRtmpLab{fn drop(&mut self){if let Some(r)=self.running.take(){r.cancel.store(true,Ordering::Release);let _=r.thread.join();}}}
fn run_worker(python:&Path,script:&Path,core:&Path,host:&Path,ffmpeg:&Path,ffprobe:&Path,output:&Path,input:&str,generation:u64,digest_value:&str,cancel:&AtomicBool)->R<Work>{
    if cancel.load(Ordering::Acquire){return Ok(Work::Cancelled)}
    let mut cmd=Command::new(python);cmd.args(["-I","-B","-c",WRAPPER]).arg(script).arg(core).arg(host).arg(ffmpeg).arg(ffprobe).arg(output).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());#[cfg(target_os="linux")]{use std::os::unix::process::CommandExt;cmd.process_group(0);}
    let mut child=GroupChild{child:cmd.spawn()?,reaped:false};let mut stdin=child.child.stdin.take().ok_or("No local diagnostic stdin")?;stdin.write_all(input.as_bytes())?;drop(stdin);let stdout=child.child.stdout.take().ok_or("No local diagnostic output")?;let(tx,rx)=mpsc::sync_channel(1);let reader=thread::spawn(move||{let mut data=Vec::new();if stdout.take(65537).read_to_end(&mut data).is_ok()&&data.len()<=65536{let _=tx.send(data);}});
    let began=Instant::now();let success=loop{
        if cancel.load(Ordering::Acquire){child.stop();let _=reader.join();return Ok(Work::Cancelled)}
        if began.elapsed()>Duration::from_secs(80){child.stop();let _=reader.join();return Ok(Work::Failed)}
        match child.poll(){Ok(Some(success))=>break success,Ok(None)=>thread::sleep(Duration::from_millis(20)),Err(_)=>{child.stop();let _=reader.join();return Ok(Work::Failed)}}
    };
    let data=rx.recv_timeout(Duration::from_secs(2)).map_err(|_|"Diagnostic report unavailable")?;reader.join().map_err(|_|"Diagnostic reader failed")?;if cancel.load(Ordering::Acquire){return Ok(Work::Cancelled)}if !success{return Ok(Work::Failed)}
    let v:Value=serde_json::from_slice(&data)?;Ok(Work::Complete(admit_report(v,output,generation,digest_value)?))
}
fn finite(v:&Value,min:f64,max:f64)->R<f64>{v.as_f64().filter(|x|x.is_finite()&&*x>=min&&*x<=max).ok_or_else(||"Diagnostic numeric receipt invalid".into())}
fn admit_report(v:Value,output:&Path,generation:u64,digest_value:&str)->R<Complete>{
    if v["ok"]!=true||v["program_generation"].as_u64()!=Some(generation)||v["native_rgba_sha256"]!=digest_value||v["native_frames"]!=30||v["audio"]!=false||v["opaque_only"]!=true||v["passed"].as_u64().is_none_or(|n|n<18)||v["slow_receiver_frames_before_failure"].as_u64().is_none_or(|n|!(1..30).contains(&n))||v["slow_sender_failure_exit"].as_i64().is_none_or(|n|n==0){return Err("Diagnostic receipt not verified".into())}
    let decoded=v["encoded_decoded_rgba_sha256"].as_str().filter(|x|digest(x)).ok_or("Missing encoded source digest")?;let psnr=finite(&v["rgb_psnr_db"],25.0,99.0)?;let min=finite(&v["minimum_frame_rgb_psnr_db"],24.0,99.0)?;let rows=v["results"].as_array().filter(|x|x.len()==2).ok_or("Diagnostic receiver count invalid")?;let mut receivers=Vec::new();let mut summaries=Vec::new();
    for (i,(label,filename)) in [("fast","fast-owner-received.mkv"),("reconnected","reconnected-owner-received.mkv")].into_iter().enumerate(){let row=&rows[i];if row["id"]!=label||row["generation"]!=(i+1) as u64||row["frames"]!=30||row["decoded_rgba_sha256"]!=decoded{return Err("Diagnostic decoded receiver evidence differs".into())}let bytes=row["output_bytes"].as_u64().ok_or("Missing receiver byte count")?;let sha=row["output_sha256"].as_str().filter(|x|digest(x)).ok_or("Missing receiver digest")?;let relative=finite(&row["relative_pts_max_difference_ms"],0.0,1.1)?;let nominal=finite(&row["nominal_pts_error_ms"],0.0,1.1)?;let elapsed=finite(&row["elapsed_seconds"],0.0,45.0)?;let file=output.join(filename);exact_file(&file,bytes,sha)?;receivers.push(Receiver{label,file,bytes,digest:sha.into()});summaries.push(json!({"id":label,"generation":i+1,"frames":30,"bytes":bytes,"sha256":sha,"relative_pts_ms":relative,"nominal_pts_ms":nominal,"elapsed_seconds":elapsed}));}
    let summary=json!({"frames":30,"native_sha256":digest_value,"encoded_decoded_sha256":decoded,"rgb_psnr_db":psnr,"minimum_frame_psnr_db":min,"slow_receiver_frames_before_failure":v["slow_receiver_frames_before_failure"],"slow_failure_exit":v["slow_sender_failure_exit"],"receivers":summaries});Ok(Complete{summary,receivers})
}
