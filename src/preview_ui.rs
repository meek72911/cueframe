//! Optional local synthetic preview. No capture, live or file endpoints.
use serde_json::{json,Value};
use sha2::{Digest,Sha256};
use std::{io::{self,Read,Write},path::PathBuf,process::{Command,Stdio},sync::mpsc,thread,time::{Duration,Instant}};
use tiny_http::{Header,Method,Response,Server};

fn sample(id:u64,w:u64,h:u64)->Value {
    let mut pixels=Vec::<u8>::with_capacity((w*h*4) as usize);
    for y in 0..h {
        for x in 0..w {
            let rgba=match id {
                10=>[17+(x*2) as u8,26+(y*2) as u8,45+((x+y)/2) as u8,255],
                11=>[18+((y*4)%60) as u8,154+((x*2)%60) as u8,161,255],
                _=>[100+(x*2) as u8,55+(y*2) as u8,133,255],
            };
            pixels.extend_from_slice(&rgba);
        }
    }
    json!({"id":id,"size":{"width":w,"height":h},"rgba":pixels})
}
fn render_input(payload:&Value,raw:&str)->Result<(String,bool,bool),&'static str>{
    let workspace=payload.get("workspace_version").is_some();let media=payload["workspace_version"]==4;
    if (media&&raw.len()>393216)||(workspace&&!media&&raw.len()>40960){return Err("Project exceeds workspace input limit.")}
    if !workspace&&raw.len()>16384{return Err("Project exceeds legacy limit.")}
    let project=if workspace{&payload["import"]["project"]}else{payload};
    // Existing typed capsule validation in Blood remains the source of truth.
    // Bind only documented local fixture ids; no host paths or media are exposed.
    let sources=project["sources"].as_array().ok_or("Invalid project.")?;
    let mut images=Vec::new();
    if sources.len()>8 {return Err("Project exceeds fixture limits.");}
    for s in sources {
        let id=s["id"].as_u64().ok_or("Invalid source id.")?;
        match id {
            10=>images.push(sample(10,32,24)),
            11=>images.push(sample(11,16,12)),
            12=>images.push(sample(12,32,24)),
            13 if s["source_kind"]=="microphone"=>{},
            100 if workspace&&s["source_kind"]=="image"=>{},
            101 if workspace&&matches!(payload["workspace_version"].as_u64(),Some(2|3|4))&&s["source_kind"]=="text"=>{},
            _=>return Err("Use synthetic fixture IDs 10, 11, 12 and optional audio metadata ID 13.")
        }
    }
    // Pass the already complete/validated raw JSON value through unchanged so
    // Blood can refuse duplicate keys, rather than hiding them in serde's map.
    let input=if workspace{format!(r#"{{"canvas":{{"width":128,"height":72}},"bindings":{},"workspace":{}}}"#,json!(images),raw)}else{format!(r#"{{"canvas":{{"width":128,"height":72}},"bindings":{},"import":{{"expected_revision":0,"project":{}}}}}"#,json!(images),raw)};
    if input.len()>if media{524288}else{65536}{return Err("Project exceeds fixture limit.")}
    Ok((input,workspace,media))
}
fn render(core:&PathBuf,payload:&Value,raw:&str,program:bool)->Result<Value,&'static str>{
    let (input,workspace,media)=render_input(payload,raw)?;
    let command=if media{if program{"compose-media-program-stdin"}else{"compose-media-preview-stdin"}}else if workspace{if program{"compose-workspace-program-stdin"}else{"compose-workspace-reference-stdin"}}else if program{"compose-program-reference-stdin"}else{"compose-project-reference-stdin"};
    let result=run_native(core,command,input)?;
    let scope=if program{"cpu_program_reference_only"}else{"cpu_reference_only"};
    if result["ok"]!=true||result["width"]!=128||result["height"]!=72||result["scope"]!=scope||
       result["rgba"].as_array().is_none_or(|a|a.len()!=128*72*4||!a.iter().all(|n|n.as_u64().is_some_and(|x|x<=255))){
       return Err("Blood preview pixel response invalid.");
    }
    Ok(result)
}
const CLIP_BYTES:usize=128*72*4;
struct ClipTake {expected:u64,job:u64,start:usize,count:usize,layout:String,workspace_raw:String,digest:String}
struct FrozenClip {generation:u64,scene:u64,frames:Vec<u8>,payloads:Vec<String>,digest:String,started:Instant,prior:crate::fixture_lab::FrozenProgram,prior_raw:String}
impl FrozenClip {
    fn count(&self)->usize{self.payloads.len()}
    fn state(&self)->Value{let elapsed=self.started.elapsed().as_millis().min(u64::MAX as u128) as u64;json!({"generation":self.generation,"scene":self.scene,"frames":self.count(),"width":128,"height":72,"fps":30,"audio":false,"sha256":self.digest,"elapsed_ms":elapsed.min((self.count() as u64*1000+29)/30),"state":if elapsed.saturating_mul(30)/1000>=self.count() as u64{"ended"}else{"playing"}})}
}
fn parse_clip_take(bytes:&[u8])->Option<ClipTake>{
    let v:Value=serde_json::from_slice(bytes).ok()?;let expected=v["expected_program"].as_u64().filter(|x|*x>0)?;let job=v["job"].as_u64().filter(|x|*x>0)?;
    let start=v["start"].as_u64().filter(|x|*x<120)? as usize;let count=v["count"].as_u64().filter(|x|(2..=30).contains(x))? as usize;if start+count>120{return None}
    let layout=v["layout"].as_str().filter(|x|matches!(*x,"full"|"pip"))?;let raw=v["workspace_raw"].as_str().filter(|x|!x.is_empty()&&x.len()<=40960)?;
    let digest=v["sha256"].as_str().filter(|x|x.len()==64&&x.bytes().all(|b|b.is_ascii_hexdigit()&&!b.is_ascii_uppercase()))?;
    let canonical=format!(r#"{{"expected_program":{},"job":{},"start":{},"count":{},"layout":"{}","workspace_raw":{},"sha256":"{}","confirm_local":true}}"#,expected,job,start,count,layout,serde_json::to_string(raw).ok()?,digest);
    if bytes!=canonical.as_bytes(){return None}Some(ClipTake{expected,job,start,count,layout:layout.into(),workspace_raw:raw.into(),digest:digest.into()})
}
fn encode_clip_b64(bytes:&[u8])->String{
    const TABLE:&[u8;64]=b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out=String::with_capacity((bytes.len()+2)/3*4);for chunk in bytes.chunks(3){let a=chunk[0];let b=*chunk.get(1).unwrap_or(&0);let c=*chunk.get(2).unwrap_or(&0);out.push(TABLE[(a>>2)as usize] as char);out.push(TABLE[(((a&3)<<4)|(b>>4))as usize] as char);out.push(if chunk.len()>1{TABLE[(((b&15)<<2)|(c>>6))as usize]as char}else{'='});out.push(if chunk.len()>2{TABLE[(c&63)as usize]as char}else{'='});}out
}
fn clip_project(raw:&str,core:&PathBuf,layout:&str)->Result<(Value,Value,u64),&'static str>{
    let v:Value=serde_json::from_str(raw).map_err(|_|"Invalid clip project")?;
    // First validate the original exact raw capsule, before serde normalization.
    render(core,&v,raw,false)?;
    let wrapped=v.get("workspace_version").is_some();if wrapped&&v["assets"].as_array().is_none_or(|x|!x.is_empty()){return Err("Existing image slot occupied")}
    let mut p=if wrapped{v["import"]["project"].clone()}else{v.clone()};let texts=if wrapped{v.get("texts").cloned().unwrap_or(json!([]))}else{json!([])};
    let scene=p["preview"].as_u64().filter(|x|*x>0).ok_or("No typed Preview scene")?;let version=p["schema_version"].as_u64().ok_or("Invalid project version")?;
    let sources=p["sources"].as_array_mut().ok_or("Invalid clip sources")?;if sources.len()>=8||sources.iter().any(|s|s["id"]==100){return Err("Existing image slot or source capacity")}
    let mut source=json!({"id":100,"source_kind":"image","gain_centidb":0,"muted":false});if version>=2{source["grade"]=json!({"saturation":1000,"contrast":1000,"lift":1000});}sources.push(source);
    let layers=p["layers"].as_array_mut().ok_or("Invalid clip layers")?;if layers.len()>=16{return Err("Layer capacity")}
    let id=(1u64..=17).find(|i|!layers.iter().any(|l|l["id"]==*i)).ok_or("No layer ID")?;let order=layers.iter().filter(|l|l["scene"]==scene).filter_map(|l|l["order"].as_u64()).max().map_or(0,|n|n+1);if order>511{return Err("Layer order capacity")}
    let(x,y,w,h)=match layout{"full"=>(0,0,128,72),"pip"=>(80,40,48,27),_=>return Err("Invalid clip layout")};layers.push(json!({"id":id,"scene":scene,"source":100,"order":order,"rect":{"x":x,"y":y,"width":w,"height":h,"crop_left":0,"crop_top":0,"crop_right":0,"crop_bottom":0,"opacity_permille":1000},"visible":true}));Ok((p,texts,scene))
}
fn prepare_clip(core:&PathBuf,lab:&mut crate::fixture_lab::FixtureLab,t:&ClipTake)->Result<(Vec<u8>,Vec<String>,u64),&'static str>{
    let began=Instant::now();let(decoded,total)=lab.review(t.job).map_err(|_|"Owned verified clip unavailable")?;if decoded.len()!=total*CLIP_BYTES||t.start+t.count>total{return Err("Clip range outside verified source")}
    let(project,texts,scene)=clip_project(&t.workspace_raw,core,&t.layout)?;let text_mode=match texts.as_array().and_then(|a|a.first()){Some(v) if v.get("font_size").is_some()=>"sans",Some(_)=>"block",None=>"none"};
    let mut frames=Vec::with_capacity(t.count*CLIP_BYTES);let mut payloads=Vec::with_capacity(t.count);
    for i in t.start..t.start+t.count{if began.elapsed()>Duration::from_secs(20){return Err("Clip preparation deadline")}
        let source=&decoded[i*CLIP_BYTES..(i+1)*CLIP_BYTES];let v=json!({"workspace_version":4,"import":{"expected_revision":0,"project":project},"assets":[{"id":100,"size":{"width":128,"height":72},"rgba_b64":encode_clip_b64(source),"sampling":"nearest"}],"text_mode":text_mode,"texts":texts});let raw=v.to_string();
        let frame=render(core,&v,&raw,true)?;if frame["preview_scene"]!=scene{return Err("Native clip scene mismatch")};frames.extend(frame["rgba"].as_array().ok_or("Invalid clip frame")?.iter().map(|x|x.as_u64().unwrap() as u8));payloads.push(raw);
    }
    if frames.len()!=t.count*CLIP_BYTES||format!("{:x}",Sha256::digest(&frames))!=t.digest{return Err("Native clip digest differs from prepared Preview")}
    Ok((frames,payloads,scene))
}
fn payload_scene(raw:&str)->Option<u64>{let v:Value=serde_json::from_str(raw).ok()?;if v.get("workspace_version").is_some(){v["import"]["project"]["preview"].as_u64()}else{v["preview"].as_u64()}}
// Only private fixed command literals from this module reach the subprocess.
fn run_native(core:&PathBuf,command:&'static str,input:String)->Result<Value,&'static str>{
    serde_json::from_slice(&run_native_bytes(core,command,input,196608)?).map_err(|_|"Blood preview response invalid.")
}
const HD_FRAME_LEN:usize=18+640*360*4;
fn render_hd(core:&PathBuf,payload:&Value,raw:&str,program:bool)->Result<Vec<u8>,&'static str>{
    let (input,workspace,media)=render_input(payload,raw)?;
    let command=if media{if program{"compose-media-scaled-program-stdin"}else{"compose-media-scaled-preview-stdin"}}else{match (workspace,program){(true,false)=>"compose-scaled-workspace-preview-stdin",(true,true)=>"compose-scaled-workspace-program-stdin",(false,false)=>"compose-scaled-project-preview-stdin",(false,true)=>"compose-scaled-project-program-stdin"}};
    let project=if workspace{&payload["import"]["project"]}else{payload};let scene=project["preview"].as_u64().filter(|n|*n>0).ok_or("Invalid scene")?;
    let raw=run_native_bytes(core,command,input,HD_FRAME_LEN)?;
    if raw.len()!=HD_FRAME_LEN||raw[..5]!=[67,70,82,71,1]||raw[5]!=u8::from(program)||raw[6..10]!=[128,2,104,1]||u64::from_le_bytes(raw[10..18].try_into().unwrap())!=scene{return Err("Invalid native scaled frame receipt")}
    Ok(raw)
}
fn run_native_bytes(core:&PathBuf,command:&'static str,input:String,cap:usize)->Result<Vec<u8>,&'static str>{
    let mut cmd=Command::new(core);
    #[cfg(windows)] {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let mut child=cmd.arg(command).stdin(Stdio::piped()).stderr(Stdio::null()).stdout(Stdio::piped()).spawn().map_err(|_|"Blood preview is unavailable.")?;
    let started=Instant::now();
    // Read and write concurrently so an unresponsive child cannot block this
    // request during a pipe write. The same deadline encloses child exit.
    let mut stdin=match child.stdin.take(){Some(x)=>x,None=>{let _=child.kill();let _=child.wait();return Err("Blood preview has no input.")}};
    let stdout=match child.stdout.take(){Some(x)=>x,None=>{let _=child.kill();let _=child.wait();return Err("Blood preview has no response.")}};
    let (written_tx,written_rx)=mpsc::channel();
    thread::spawn(move||{
        let written=stdin.write_all(input.as_bytes()).is_ok();
        drop(stdin); // EOF is protocol framing
        let _=written_tx.send(written);
    });
    let (tx,rx)=mpsc::channel();
    thread::spawn(move||{
        let mut bytes=Vec::new();
        if stdout.take((cap+1) as u64).read_to_end(&mut bytes).is_ok()&&bytes.len()<=cap{
            let _=tx.send(bytes);
        }
    });
    loop{
        match child.try_wait(){
            Ok(Some(s)) if s.success()=>break,
            Ok(Some(_))=>return Err("Blood rejected this typed project."),
            Ok(None) if started.elapsed()<Duration::from_secs(5)=>thread::sleep(Duration::from_millis(5)),
            _=>{let _=child.kill();let _=child.wait();return Err("Blood preview timed out.");}
        }
    }
    if written_rx.recv_timeout(Duration::from_millis(500)).ok()!=Some(true){return Err("Blood preview input incomplete.")}
    let bytes=rx.recv_timeout(Duration::from_millis(500)).map_err(|_|"Blood preview response invalid.")?;
    Ok(bytes)
}
fn mix(core:&PathBuf,raw:&str)->Result<Value,&'static str>{
    if raw.len()>16384||raw.contains('\n')||raw.contains('\r'){return Err("Mixer request must be one bounded JSON record.")}
    let result=run_native(core,"mix-four-pcm16-stream",format!("{raw}\n"))?;
    let frames=result["frames"].as_u64().filter(|x|*x>=1&&*x<=128).ok_or("Blood rejected this local mixer block.")?;
    if result["ok"]!=true||result["scope"]!="offline_four_source_pcm16"||
       result["pcm16le_interleaved"].as_array().is_none_or(|a|a.len()!=frames as usize*2||!a.iter().all(|x|x.as_i64().is_some_and(|n|(-32768..=32767).contains(&n))))||
       result["source_peaks"].as_array().is_none_or(|a|a.len()!=8||!a.iter().all(|x|x.as_u64().is_some_and(|n|n<=65536)))||
       ["peak_out_left","peak_out_right"].iter().any(|k|result[*k].as_u64().is_none_or(|n|n>32768))||
       result["clipped_samples"].as_u64().is_none_or(|n|n>frames*2){return Err("Blood rejected this local mixer block.")}
    Ok(result)
}
fn dynamics(core:&PathBuf,raw:&str)->Result<Value,&'static str>{
    let v=run_native(core,"measure-dynamics-stdin",raw.to_owned())?;
    let frames=v["frames"].as_u64().filter(|n|(1..=512).contains(n)).ok_or("Native dynamics refused")?;
    if v["ok"]!=true||v["scope"]!="offline_pcm16_dynamics"||v["total_frames"]!=frames||v["samples"].as_array().is_none_or(|a|a.len()!=frames as usize*2||!a.iter().all(|x|x.as_i64().is_some_and(|n|(-32768..=32767).contains(&n))))||["peak_in","peak_out","min_gate_q15","min_compressor_q15","gate_q15","compressor_q15"].iter().any(|k|v[*k].as_u64().is_none_or(|n|n>32768))||v["closed_frames"].as_u64().is_none_or(|n|n>frames)||!v["open"].is_boolean(){return Err("Native dynamics response invalid")}
    Ok(v)
}
fn eq(core:&PathBuf,raw:&str)->Result<Value,&'static str>{
    let v=run_native(core,"measure-eq-stdin",raw.to_owned())?;
    let frames=v["frames"].as_u64().filter(|n|(1..=512).contains(n)).ok_or("Native EQ refused")?;
    if v["ok"]!=true||v["scope"]!="offline_pcm16_three_band_eq"||v["total_frames"]!=frames||v["samples"].as_array().is_none_or(|a|a.len()!=frames as usize*2||!a.iter().all(|x|x.as_i64().is_some_and(|n|(-32768..=32767).contains(&n))))||["peak_in","peak_out"].iter().any(|k|v[*k].as_u64().is_none_or(|n|n>32768))||v["clipped_samples"].as_u64().is_none_or(|n|n>frames*2){return Err("Native EQ response invalid")}
    Ok(v)
}
fn delivery(core:&PathBuf,raw:&str)->Result<Value,&'static str>{
    let result=run_native(core,"validate-delivery-profiles-stdin",raw.to_owned())?;
    if result["ok"]!=true||result["scope"]!="offline_delivery_profiles"||result["provider_connected"]!=false||result["external_effects"]!=false||result["needs_external_setup"]!=true||
       result["profiles"].as_u64().is_none_or(|n|!(1..=4).contains(&n)){return Err("Invalid offline delivery response.")}
    if !result["rehearsal"].is_null()&&(result["rehearsal"]["scope"]!="native_metadata_rehearsal_only"||result["rehearsal"]["terminal_phase"]!="idle"){return Err("Invalid rehearsal response.")}
    Ok(result)
}

#[derive(Clone,Copy,PartialEq,Eq)]
enum TransitionKind { Fade,LeftToRight,RightToLeft,TopToBottom,BottomToTop }
impl TransitionKind {
    fn parse(s:&str)->Option<Self>{Some(match s{""|"fade"=>Self::Fade,"wipe-left-to-right"=>Self::LeftToRight,"wipe-right-to-left"=>Self::RightToLeft,"wipe-top-to-bottom"=>Self::TopToBottom,"wipe-bottom-to-top"=>Self::BottomToTop,_=>return None})}
    fn label(self)->&'static str{match self{Self::Fade=>"fade",Self::LeftToRight=>"wipe-left-to-right",Self::RightToLeft=>"wipe-right-to-left",Self::TopToBottom=>"wipe-top-to-bottom",Self::BottomToTop=>"wipe-bottom-to-top"}}
}
struct PreparedMotion{from_raw:String,steps:usize,kind:TransitionKind,digest:[u8;32]}
struct FrozenMotion{generation:u64,from_raw:String,to_raw:String,steps:usize,kind:TransitionKind,digest:[u8;32]}
struct PendingFade{ticket:u64,from_generation:u64,target:Vec<u8>,scene:u64,raw:String,motion:Option<PreparedMotion>}
fn recreate_motion(core:&PathBuf,m:&FrozenMotion)->Result<Vec<u8>,&'static str>{
    let a=serde_json::from_str::<Value>(&m.from_raw).map_err(|_|"Invalid recorded transition source")?;let b=serde_json::from_str::<Value>(&m.to_raw).map_err(|_|"Invalid recorded transition destination")?;
    let a=render_hd(core,&a,&m.from_raw,true)?;let b=render_hd(core,&b,&m.to_raw,true)?;let frames=native_transition(core,&a[18..],&b[18..],m.steps,m.kind)?;let actual:[u8;32]=Sha256::digest(&frames).into();if actual!=m.digest{return Err("Recreated transition differs from exact prepared frame digest")};Ok(frames)
}
fn native_transition(core:&PathBuf,from:&[u8],to:&[u8],steps:usize,kind:TransitionKind)->Result<Vec<u8>,&'static str>{
    let frame_len=from.len();if !matches!(frame_len,36864|921600)||to.len()!=frame_len||!(1..=30).contains(&steps){return Err("Invalid transition dimensions or steps")}
    let mut bytes=Vec::with_capacity(frame_len*2);bytes.extend_from_slice(from);bytes.extend_from_slice(to);
    let mut cmd=Command::new(core);
    #[cfg(windows)]{use std::os::windows::process::CommandExt;cmd.creation_flags(0x08000000);}
    let command=match (frame_len==921600,kind==TransitionKind::Fade){(true,true)=>"transition-scaled-rgba8-binary",(false,true)=>"transition-rgba8-binary",(true,false)=>"transition-scaled-wipe-rgba8-binary",(false,false)=>"transition-wipe-rgba8-binary"};
    cmd.args([command,&steps.to_string()]);if kind!=TransitionKind::Fade{cmd.arg(kind.label());}
    let mut child=cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn().map_err(|_|"Native transition unavailable")?;
    let mut input=match child.stdin.take(){Some(x)=>x,None=>{let _=child.kill();let _=child.wait();return Err("No transition input")}};
    let output=match child.stdout.take(){Some(x)=>x,None=>{let _=child.kill();let _=child.wait();return Err("No transition output")}};
    let cap=frame_len*(steps+1);
    let (tx,rx)=mpsc::sync_channel(1);let w=thread::spawn(move||{let ok=input.write_all(&bytes).is_ok();drop(input);let _=tx.send(ok);});
    let (otx,orx)=mpsc::sync_channel(1);let reader=thread::spawn(move||{let mut out=Vec::new();let ok=output.take((cap+1) as u64).read_to_end(&mut out).is_ok();let _=otx.send((ok,out));});
    let started=Instant::now();let good=loop{
        match child.try_wait(){Ok(Some(status))=>break status.success(),Ok(None) if started.elapsed()<Duration::from_secs(5)=>thread::sleep(Duration::from_millis(5)),_=>{let _=child.kill();let _=child.wait();break false}}
    };
    let write_ok=rx.recv_timeout(Duration::from_millis(500)).ok()==Some(true);
    let read=orx.recv_timeout(Duration::from_millis(500));let _=w.join();let _=reader.join();
    let (ok,result)=read.map_err(|_|"Native transition response unavailable")?;
    if !good||!write_ok||!ok||result.len()!=cap||result[..frame_len]!=*from||result[cap-frame_len..]!=*to{return Err("Native transition rejected or endpoint mismatch")}
    Ok(result)
}
const COLLECTION_CAP:usize=1_048_576;
struct SceneCollections {revision:u64,capsule:Value}
impl SceneCollections {
    fn new()->Self{Self{revision:0,capsule:json!({"collection_version":1,"entries":[]})}}
    fn snapshot(&self)->Value{json!({"scope":"private_scene_collections","revision":self.revision,"capsule":self.capsule})}
    fn prepare(core:&PathBuf,raw:&str)->Result<Value,&'static str>{
        if raw.is_empty()||raw.len()>COLLECTION_CAP{return Err("Collection capsule size invalid")}
        // Preserve raw outer key duplicates for native structural/project validation.
        let receipt=run_native(core,"validate-collection-stdin",raw.to_owned())?;
        let v:Value=serde_json::from_str(raw).map_err(|_|"Invalid collection capsule")?;
        let entries=v["entries"].as_array().ok_or("Missing collection entries")?;
        if receipt["ok"]!=true||receipt["scope"]!="collection_project_metadata_only"||receipt["all_projects_admitted"]!=true||receipt["render_validated"]!=false||receipt["external_effects"]!=false||entries.len()>4||receipt["entries"].as_u64()!=Some(entries.len() as u64){return Err("Invalid native collection receipt")}
        // Each original raw member is independently fully admitted and rendered.
        // Nothing is published until every member succeeds; no live boundary.
        let mut total=0usize;
        for entry in entries{
            let member=entry["workspace_raw"].as_str().ok_or("Invalid member workspace")?;
            total=total.checked_add(member.len()).ok_or("Collection byte limit")?;
            let p:Value=serde_json::from_str(member).map_err(|_|"Invalid member workspace JSON")?;
            let _=render(core,&p,member,false)?;
        }
        if total>COLLECTION_CAP||receipt["raw_workspace_bytes"].as_u64()!=Some(total as u64){return Err("Collection member receipt mismatch")}
        Ok(v)
    }
    fn replace(&mut self,expected:u64,next:Value)->Result<Value,&'static str>{
        if expected!=self.revision{return Err("Stale collection revision")}
        let rev=self.revision.checked_add(1).ok_or("Collection revision exhausted")?;
        self.capsule=next;self.revision=rev;Ok(self.snapshot())
    }
    fn member(&self,revision:u64,id:u64)->Option<&str>{
        if revision!=self.revision{return None}
        self.capsule["entries"].as_array()?.iter().find(|e|e["id"].as_u64()==Some(id))?["workspace_raw"].as_str()
    }
}
pub fn serve(core:PathBuf,headless:bool,ffmpeg:Option<PathBuf>,rtmp:Option<(PathBuf,PathBuf)>)->Result<(),Box<dyn std::error::Error+Send+Sync>>{
    let mut fixture=ffmpeg.as_ref().map(|f|crate::fixture_lab::FixtureLab::new(&core,f)).transpose()?;let mut rtmp_lab=match(rtmp,ffmpeg.as_ref()){(Some((python,ffprobe)),Some(ff))=>Some(crate::local_rtmp_lab::LocalRtmpLab::new(&python,&ffprobe,ff,&core)?),(None,_)=>None,_=>return Err("Missing explicit diagnostic dependencies".into())};
    let server=Server::http("127.0.0.1:0")?;
    let host=server.server_addr().to_string();
    let origin=format!("http://{host}");
    let mut random=[0u8;20];
    getrandom::fill(&mut random).map_err(|_|"No randomness")?;
    let prefix=format!("/{}/",random.iter().map(|b|format!("{b:02x}")).collect::<String>());
    let url=format!("{origin}{prefix}");
    if headless {println!("{url}");io::stdout().flush()?;}else{crate::open(&url)?;}
    let mut collections=SceneCollections::new();let mut idle=Instant::now();
    let mut taken:Option<crate::fixture_lab::FrozenProgram>=None;let mut frozen_payload:Option<(u64,String)>=None;let mut program_generation:u64=0;let mut fade_ticket:u64=0;let mut pending_fade:Option<PendingFade>=None;let mut last_motion:Option<FrozenMotion>=None;let mut active_clip:Option<FrozenClip>=None;
    while idle.elapsed()<Duration::from_secs(600){
        let Some(mut req)=server.recv_timeout(Duration::from_secs(2))?else{continue};
        let header=|name:&'static str|req.headers().iter().find(|h|h.field.equiv(name)).map(|h|h.value.as_str()).unwrap_or("");
        let route=req.url().strip_prefix(&prefix).unwrap_or("invalid").to_owned();
        let mut content="application/json; charset=utf-8";
        let mut body=String::new();
        let mut code=404;let mut binary:Option<Vec<u8>>=None;let mut fade_header:Option<(u64,u64,usize,usize,TransitionKind)>=None;let mut review_header:Option<(u64,usize)>=None;let mut excerpt_header:Option<(u64,usize,usize,usize,usize)>=None;
        if header("Host")==host{
            if req.method()==&Method::Get&&route.is_empty(){
                content="text/html; charset=utf-8";body=include_str!("../studio/blood-preview.html").into();code=200;
            }else if req.method()==&Method::Get&&route=="local-rtmp-status"&&header("X-Cueframe")=="1"{
                code=200;body=rtmp_lab.as_mut().map(|r|r.status()).unwrap_or(json!({"scope":"owned_loopback_program_diagnostic","available":false,"state":"unavailable","job":0,"generation":0,"remaining_jobs":0,"result":null})).to_string();
            }else if req.method()==&Method::Get&&route.starts_with("local-rtmp-download/")&&header("X-Cueframe")=="1"{
                let key=route.strip_prefix("local-rtmp-download/").and_then(|s|s.split_once('/')).and_then(|(job,label)|Some((job.parse::<u64>().ok()?,label)));if let Some((job,label))=key{if let Some(r)=rtmp_lab.as_mut(){if let Ok(data)=r.download(job,label){code=200;content="video/x-matroska";binary=Some(data);}}}
            }else if req.method()==&Method::Post&&(route=="local-rtmp-start"||route=="local-rtmp-cancel"||route=="local-rtmp-close")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();if req.body_length().is_some_and(|n|n<=128)&&req.as_reader().take(129).read_to_end(&mut bytes).is_ok()&&bytes.len()<=128{
                    if route=="local-rtmp-close"{if let Some(r)=rtmp_lab.as_mut(){if bytes==format!(r#"{{"job":{},"close":true}}"#,r.job()).as_bytes()&&r.close(r.job()).is_ok(){drop(rtmp_lab.take());code=200;body=json!({"scope":"owned_loopback_program_diagnostic","available":false,"state":"unavailable","job":0,"generation":0,"remaining_jobs":0,"result":null}).to_string();}}}else if let Some(r)=rtmp_lab.as_mut(){if route=="local-rtmp-cancel"{if bytes==format!(r#"{{"job":{},"cancel":true}}"#,r.job()).as_bytes(){if let Ok(status)=r.cancel(r.job()){code=200;body=status.to_string();}}}else if let Some(c)=active_clip.as_ref(){if c.generation==program_generation&&c.count()==30&&c.frames.chunks_exact(4).all(|x|x[3]==255)&&bytes==format!(r#"{{"expected_job":{},"expected_program":{},"confirm_local":true}}"#,r.job(),c.generation).as_bytes(){if let Ok(status)=r.start(r.job(),c.generation,&c.digest,&url){code=200;body=status.to_string();}}}}
                    if code!=200{code=409;body=json!({"error":"Local diagnostic unavailable, stale, unconfirmed or busy"}).to_string();}
                }else{code=413;body=json!({"error":"Local diagnostic request exceeds bound"}).to_string();}
            }else if req.method()==&Method::Post&&matches!(route.as_str(),"clip-program-freeze"|"clip-program-cancel"|"fixture-clip-start")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"&&rtmp_lab.as_mut().is_some_and(|r|r.active()){
                code=409;body=json!({"error":"Wait for or cancel owned local rehearsal before resolving Program or recording"}).to_string();
            }else if req.method()==&Method::Get&&route=="clip-program-state"&&header("X-Cueframe")=="1"{
                code=200;body=json!({"scope":"local_clip_program_state","generation":program_generation,"active":active_clip.as_ref().map(|c|c.state()),"static_available":taken.is_some()&&frozen_payload.is_some()&&active_clip.is_none()}).to_string();
            }else if req.method()==&Method::Get&&route.starts_with("clip-program-frames/")&&header("X-Cueframe")=="1"{
                let generation=route.strip_prefix("clip-program-frames/").and_then(|s|s.parse::<u64>().ok());if let Some(c)=active_clip.as_ref().filter(|c|generation==Some(c.generation)&&c.generation==program_generation){code=200;content="application/octet-stream";binary=Some(c.frames.clone());}
            }else if req.method()==&Method::Get&&route.starts_with("program-low/")&&header("X-Cueframe")=="1"{
                let generation=route.strip_prefix("program-low/").and_then(|s|s.parse::<u64>().ok());if active_clip.is_none(){if let(Some(p),Some((g,raw)))=(&taken,&frozen_payload){if generation==Some(*g)&&*g==program_generation&&p.generation==*g{if let Some(scene)=payload_scene(raw){code=200;body=json!({"scope":"local_static_program","generation":g,"scene":scene,"rgba":p.pixels}).to_string();}}}}
            }else if req.method()==&Method::Post&&route=="clip-program-take"&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();if req.body_length().is_some_and(|n|n<=65536)&&req.as_reader().take(65537).read_to_end(&mut bytes).is_ok()&&bytes.len()<=65536{
                    if let Some(t)=parse_clip_take(&bytes){if t.expected==program_generation&&active_clip.is_none()&&pending_fade.is_none()&&taken.as_ref().is_some_and(|p|p.generation==program_generation)&&frozen_payload.as_ref().is_some_and(|(g,_)|*g==program_generation){if let(Some(next),Some(lab))=(program_generation.checked_add(1),fixture.as_mut()){
                        match prepare_clip(&core,lab,&t){Ok((frames,payloads,scene))=>{let prior=taken.take().unwrap();let(_,prior_raw)=frozen_payload.take().unwrap();let clip=FrozenClip{generation:next,scene,frames,payloads,digest:t.digest,started:Instant::now(),prior,prior_raw};program_generation=next;last_motion=None;code=200;body=json!({"scope":"local_clip_program_take","active":clip.state()}).to_string();active_clip=Some(clip);},Err(e)=>{code=400;body=json!({"error":e}).to_string();}}
                    }}}
                    if code==404{code=409;body=json!({"error":"Stale, unconfirmed or unavailable stable Program/owned clip"}).to_string();}
                }else{code=413;body=json!({"error":"Clip Take request exceeds bound"}).to_string();}
            }else if req.method()==&Method::Post&&(route=="clip-program-freeze"||route=="clip-program-cancel")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();if req.body_length().is_some_and(|n|n<=128)&&req.as_reader().take(129).read_to_end(&mut bytes).is_ok()&&bytes.len()<=128{
                    if let(Some(c),Some(next))=(&active_clip,program_generation.checked_add(1)){if c.generation==program_generation{
                        let index=if route=="clip-program-cancel"{if bytes==format!(r#"{{"generation":{},"confirm_local":true}}"#,c.generation).as_bytes(){Some(None)}else{None}}else{serde_json::from_slice::<Value>(&bytes).ok().and_then(|v|v["index"].as_u64()).filter(|i|*i<c.count() as u64).filter(|i|bytes==format!(r#"{{"generation":{},"index":{},"confirm_local":true}}"#,c.generation,i).as_bytes()).map(|i|Some(i as usize))};
                        if let Some(index)=index{let c=active_clip.take().unwrap();let(raw,pixels)=if let Some(i)=index{(c.payloads[i].clone(),c.frames[i*CLIP_BYTES..(i+1)*CLIP_BYTES].to_vec())}else{(c.prior_raw,c.prior.pixels)};let scene=payload_scene(&raw).unwrap();program_generation=next;frozen_payload=Some((next,raw));taken=Some(crate::fixture_lab::FrozenProgram{generation:next,pixels:pixels.clone()});code=200;body=json!({"scope":"local_clip_program_resolved","generation":next,"scene":scene,"rgba":pixels,"action":if index.is_some(){"freeze"}else{"cancel"}}).to_string();}
                    }}if code!=200{code=409;body=json!({"error":"Stale or invalid clip Program resolution"}).to_string();}
                }else{code=413;body=json!({"error":"Clip resolution exceeds bound"}).to_string();}
            }else if req.method()==&Method::Post&&route=="fixture-clip-start"&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();if req.body_length().is_some_and(|n|n<=128)&&req.as_reader().take(129).read_to_end(&mut bytes).is_ok()&&bytes.len()<=128{
                    if let(Some(c),Some(lab))=(&active_clip,fixture.as_mut()){if c.generation==program_generation&&bytes==format!(r#"{{"expected_job":{},"expected_program":{},"confirm_local":true}}"#,lab.job(),c.generation).as_bytes(){if let Ok(status)=lab.start_clip(lab.job(),c.generation,c.count(),c.frames.clone()){code=200;body=status.to_string();}}}if code!=200{code=409;body=json!({"error":"Stale, busy or unconfirmed clip recording"}).to_string();}
                }else{code=413;body=json!({"error":"Clip recording request exceeds bound"}).to_string();}
            }else if active_clip.is_some()&&req.method()==&Method::Post&&matches!(route.as_str(),"take"|"fade-prepare"|"fade-prepare-hd"|"fade-finish"|"fade-cancel"|"fixture-start"|"fixture-transition-start")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                code=409;body=json!({"error":"Freeze or cancel current clip Program before ordinary Take, transition or still fixture"}).to_string();
            }else if req.method()==&Method::Get&&route=="collections"&&header("X-Cueframe")=="1"{
                code=200;body=collections.snapshot().to_string();
            }else if req.method()==&Method::Post&&route=="collections-commit"&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let expected=header("X-Cueframe-Collection-Revision").parse::<u64>().ok();
                if expected!=Some(collections.revision)||pending_fade.is_some(){code=409;body=json!({"error":"Collection revision stale or transition pending"}).to_string();}
                else{
                    let mut bytes=Vec::new();
                    if req.body_length().is_some_and(|n|n<=COLLECTION_CAP)&&req.as_reader().take((COLLECTION_CAP+1) as u64).read_to_end(&mut bytes).is_ok()&&bytes.len()<=COLLECTION_CAP{
                        let result=std::str::from_utf8(&bytes).map_err(|_|"Invalid collection UTF-8").and_then(|raw|SceneCollections::prepare(&core,raw)).and_then(|next|collections.replace(expected.unwrap(),next));
                        match result{Ok(v)=>{code=200;body=v.to_string()},Err(e)=>{code=400;body=json!({"error":e}).to_string()}}
                    }else{code=413;body=json!({"error":"Collection capsule exceeds 1 MiB"}).to_string();}
                }
            }else if req.method()==&Method::Get&&route.starts_with("collection-entry/")&&header("X-Cueframe")=="1"{
                let key=route.strip_prefix("collection-entry/").and_then(|s|s.split_once('/')).and_then(|(rev,id)|Some((rev.parse::<u64>().ok()?,id.parse::<u64>().ok()?)));
                if pending_fade.is_none(){if let Some(raw)=key.and_then(|(rev,id)|collections.member(rev,id)){code=200;body=raw.to_owned();}}
                if code!=200{code=409;body=json!({"error":"Collection missing, stale or transition pending"}).to_string();}
            }else if req.method()==&Method::Get&&route=="fixture-status"{
                let mut status=fixture.as_mut().map(|f|f.status()).unwrap_or(json!({"available":false,"scope":"fixed_generated_fixture_only","state":"unavailable","download_available":false}));let available=last_motion.as_ref().filter(|m|m.generation==program_generation&&pending_fade.is_none()&&status["available"]==true);status["transition_export_available"]=json!(available.is_some());status["transition_export_steps"]=json!(available.map(|m|m.steps));status["transition_export_kind"]=json!(available.map(|m|m.kind.label()));status["transition_export_generation"]=json!(available.map(|m|m.generation));code=200;body=status.to_string();
            }else if req.method()==&Method::Post&&route=="fixture-excerpt"&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();
                if req.body_length().is_some_and(|n|n<=128)&&req.as_reader().take(129).read_to_end(&mut bytes).is_ok()&&bytes.len()<=128{
                    let parsed=serde_json::from_slice::<Value>(&bytes).ok().and_then(|v|{let job=v["job"].as_u64()?;let start=v["start"].as_u64().filter(|n|*n<=120)? as usize;let end=v["end"].as_u64().filter(|n|*n<=120)? as usize;if bytes!=format!(r#"{{"job":{},"start":{},"end":{},"confirm_video_only":true}}"#,job,start,end).as_bytes(){return None}Some((job,start,end))});
                    if let (Some(lab),Some((job,start,end)))=(fixture.as_mut(),parsed){if let Ok((clip,w,h))=lab.excerpt(job,start,end){code=200;content="video/x-matroska";binary=Some(clip);excerpt_header=Some((job,start,end,w,h));}}
                }
                if code!=200{code=400;body=json!({"error":"Invalid, stale, unconfirmed or failed owned video excerpt"}).to_string();}
            }else if req.method()==&Method::Get&&route.starts_with("fixture-review/")&&header("X-Cueframe")=="1"{
                let job=route.strip_prefix("fixture-review/").and_then(|x|x.parse::<u64>().ok());
                match fixture.as_mut().and_then(|lab|job.and_then(|j|lab.review(j).ok().map(|(pixels,n)|(j,pixels,n)))){
                    Some((job,pixels,n))=>{code=200;content="application/octet-stream";binary=Some(pixels);review_header=Some((job,n));}
                    None=>{code=404;body=json!({"error":"No completed local fixture review"}).to_string();}
                }
            }else if req.method()==&Method::Get&&route.starts_with("fixture-download/"){
                let job=route.strip_prefix("fixture-download/").and_then(|x|x.parse::<u64>().ok());
                match fixture.as_mut().and_then(|f|job.and_then(|j|f.download(j).ok())){
                    Some(bytes)=>{code=200;content="video/x-matroska";binary=Some(bytes);}
                    None=>{code=404;body=json!({"error":"No verified synthetic file"}).to_string();}
                }
            }else if req.method()==&Method::Post&&route=="move-layer-selection"&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();if req.body_length().is_some_and(|n|n<=24576)&&req.as_reader().take(24577).read_to_end(&mut bytes).is_ok()&&bytes.len()<=24576{
                    match String::from_utf8(bytes).map_err(|_|"Invalid selection UTF-8").and_then(|raw|run_native(&core,"move-layer-selection-stdin",raw)){
                        Ok(v) if v["scope"]=="layer_selection_move"&&v["ok"].is_boolean()&&v["positions"].is_array()=>{code=if v["ok"]==true{200}else{400};body=v.to_string()},
                        _=>{code=400;body=json!({"error":"Native selection move refused"}).to_string()}
                    }
                }else{code=413;body=json!({"error":"Selection request too large"}).to_string();}
            }else if req.method()==&Method::Post&&route=="render-hd"&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();if req.body_length().is_some_and(|n|n<=393216)&&req.as_reader().take(393217).read_to_end(&mut bytes).is_ok()&&bytes.len()<=393216{
                    match std::str::from_utf8(&bytes).map_err(|_|"Invalid scaled project JSON").and_then(|raw|serde_json::from_str::<Value>(raw).map_err(|_|"Invalid scaled project JSON").and_then(|v|render_hd(&core,&v,raw,false))){Ok(frame)=>{code=200;content="application/octet-stream";binary=Some(frame);},Err(e)=>{code=400;body=json!({"error":e}).to_string();}}
                }else{code=413;body=json!({"error":"Scaled project input too large"}).to_string();}
            }else if req.method()==&Method::Get&&route.starts_with("program-hd/")&&header("X-Cueframe")=="1"{
                let requested=route.strip_prefix("program-hd/").and_then(|v|v.parse::<u64>().ok());
                if let Some((generation,raw))=&frozen_payload{if requested==Some(*generation)&&*generation==program_generation&&pending_fade.is_none(){if let Ok(v)=serde_json::from_str::<Value>(raw){if let Ok(frame)=render_hd(&core,&v,raw,true){code=200;content="application/octet-stream";binary=Some(frame);}}}}
                if code!=200{code=404;body=json!({"error":"No current accepted native scaled Program"}).to_string();}
            }else if req.method()==&Method::Post&&(route=="fade-prepare"||route=="fade-prepare-hd")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let generation=header("X-Cueframe-Program").parse::<u64>().ok();
                let steps=header("X-Cueframe-Fade-Steps").parse::<usize>().ok().filter(|n|(1..=30).contains(n));let kind=TransitionKind::parse(header("X-Cueframe-Transition-Kind"));
                let mut bytes=Vec::new();
                if req.body_length().is_some_and(|n|n<=393216)&&req.as_reader().take(393217).read_to_end(&mut bytes).is_ok()&&bytes.len()<=393216{
                    if let (Some(current),Some(n),Some(ticket),Some(kind))=(&taken,steps,fade_ticket.checked_add(1),kind){
                        if generation==Some(current.generation)&&pending_fade.is_none(){
                            let result=std::str::from_utf8(&bytes).ok().and_then(|raw|serde_json::from_str::<Value>(raw).ok().and_then(|v|render(&core,&v,raw,true).ok()));
                            if let Some(v)=result{
                                let target=v["rgba"].as_array().unwrap().iter().map(|x|x.as_u64().unwrap() as u8).collect::<Vec<_>>();
                                let frames=if route=="fade-prepare-hd"{
                                    (||->Result<Vec<u8>,&'static str>{
                                        let (g,old_raw)=frozen_payload.as_ref().filter(|(g,_)|*g==current.generation).ok_or("No stable native scaled Program")?;
                                        if *g!=current.generation{return Err("Stale scaled Program")}
                                        let old=serde_json::from_str::<Value>(old_raw).map_err(|_|"Invalid frozen Program")?;let new_raw=std::str::from_utf8(&bytes).map_err(|_|"Invalid target")?;let new=serde_json::from_str::<Value>(new_raw).map_err(|_|"Invalid scaled target")?;
                                        let a=render_hd(&core,&old,old_raw,true)?;let b=render_hd(&core,&new,new_raw,true)?;native_transition(&core,&a[18..],&b[18..],n,kind)
                                    })()
                                }else{native_transition(&core,&current.pixels,&target,n,kind)};
                                if let (Some(scene),Ok(frames))=(v["preview_scene"].as_u64(),frames){
                                    let motion=if route=="fade-prepare-hd"{frozen_payload.as_ref().map(|(_,raw)|PreparedMotion{from_raw:raw.clone(),steps:n,kind,digest:Sha256::digest(&frames).into()})}else{None};
                                    fade_ticket=ticket;pending_fade=Some(PendingFade{ticket,from_generation:current.generation,target,scene,raw:String::from_utf8(bytes.clone()).unwrap(),motion});
                                    code=200;content="application/octet-stream";binary=Some(frames);fade_header=Some((ticket,current.generation,n,if route=="fade-prepare-hd"{640}else{128},kind));
                                }
                            }
                        }
                    }
                    if code!=200{code=400;body=json!({"error":"Native transition refused, stale Program, or another fade pending"}).to_string();}
                }else{code=413;body=json!({"error":"Transition input too large"}).to_string();}
            }else if req.method()==&Method::Post&&(route=="fade-finish"||route=="fade-cancel")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();
                if req.body_length().is_some_and(|n|n<=128)&&req.as_reader().take(129).read_to_end(&mut bytes).is_ok()&&bytes.len()<=128{
                    if pending_fade.as_ref().is_some_and(|f|f.from_generation==program_generation&&bytes==format!(r#"{{"ticket":{},"expected_program":{}}}"#,f.ticket,f.from_generation).as_bytes()){
                        if route=="fade-cancel"{
                            pending_fade=None;code=200;body=json!({"scope":"native_program_fade_cancel","studio_program_generation":program_generation}).to_string();
                        }else if let Some(next)=program_generation.checked_add(1){
                            let f=pending_fade.take().unwrap();
                            program_generation=next;last_motion=f.motion.map(|m|FrozenMotion{generation:next,from_raw:m.from_raw,to_raw:f.raw.clone(),steps:m.steps,kind:m.kind,digest:m.digest});frozen_payload=Some((next,f.raw));taken=Some(crate::fixture_lab::FrozenProgram{generation:next,pixels:f.target});
                            code=200;body=json!({"scope":"native_program_fade_commit","studio_program_generation":next,"preview_scene":f.scene}).to_string();
                        }
                    }
                    if code!=200{code=400;body=json!({"error":"Stale or invalid transition ticket"}).to_string();}
                }else{code=413;body=json!({"error":"Transition ticket too large"}).to_string();}
            }else if req.method()==&Method::Post&&route=="fixture-transition-start"&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();if req.body_length().is_some_and(|n|n<=512)&&req.as_reader().take(513).read_to_end(&mut bytes).is_ok()&&bytes.len()<=512{
                    if let Some(lab)=fixture.as_mut(){if let Some(plan)=std::str::from_utf8(&bytes).ok().and_then(|raw|run_native(&core,"validate-transition-clip-stdin",raw.to_owned()).ok()){
                        if let Ok(status)=lab.start_motion(&plan,|generation,steps|{
                            let m=last_motion.as_ref().filter(|m|m.generation==generation&&m.steps==steps&&generation==program_generation&&pending_fade.is_none()).ok_or("No matching current committed high fade")?;
                            recreate_motion(&core,m).map_err(|e|e.into())
                        }){code=200;body=status.to_string();}
                    }}
                    if code!=200{code=400;body=json!({"error":"No matching confirmed current high transition export or fixture lab busy"}).to_string();}
                }else{code=413;body=json!({"error":"Transition clip input too large"}).to_string();}
            }else if req.method()==&Method::Post&&(route=="fixture-start"||route=="fixture-cancel"||route=="fixture-close")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();
                if req.body_length().is_some_and(|n|n<=16384)&&req.as_reader().take(16385).read_to_end(&mut bytes).is_ok()&&bytes.len()<=16384{
                    if route=="fixture-close"{
                        if !fixture.as_ref().is_some_and(|lab|bytes==format!(r#"{{"job":{},"close":true}}"#,lab.job()).as_bytes()){code=400;body=json!({"error":"Invalid close request"}).to_string();}
                        else if fixture.as_mut().is_some_and(|lab|matches!(lab.status()["state"].as_str(),Some("running"|"cancelling"))){code=409;body=json!({"error":"Cancel and wait before closing the fixture lab"}).to_string();}
                        else{drop(fixture.take());code=200;body=json!({"available":false,"scope":"fixed_generated_fixture_only","state":"unavailable","download_available":false}).to_string();}
                    }else if let Some(lab)=fixture.as_mut(){
                        if route=="fixture-cancel"{
                            if bytes==format!(r#"{{"job":{},"cancel":true}}"#,lab.job()).as_bytes(){code=200;body=lab.cancel().to_string();}else{code=400;body=json!({"error":"Invalid cancel request"}).to_string();}
                        }else{
                            match std::str::from_utf8(&bytes).ok().and_then(|raw|run_native(&core,"validate-fixture-job-stdin",raw.to_owned()).ok()).and_then(|plan|lab.start(&plan,taken.as_ref(),|requested|{
                                let (generation,raw)=frozen_payload.as_ref().filter(|(generation,_)|*generation==requested&&*generation==program_generation).ok_or("No current frozen scaled Program")?;
                                if *generation!=requested||pending_fade.is_some(){return Err("Scaled Program generation not stable".into())}
                                let value:Value=serde_json::from_str(raw)?;let frame=render_hd(&core,&value,raw,true).map_err(|e|e.to_owned())?;Ok(frame[18..].to_vec())
                            }).ok()){
                                Some(status)=>{code=200;body=status.to_string();}
                                None=>{code=400;body=json!({"error":"Native fixture plan refused, unconfirmed, or another job running"}).to_string();}
                            }
                        }
                    }else{code=403;body=json!({"error":"Synthetic recorder not enabled for this session"}).to_string();}
                }else{code=413;body=json!({"error":"Fixture request too large"}).to_string();}
            }else if req.method()==&Method::Post&&(route=="render"||route=="take"||route=="mix"||route=="delivery"||route=="dynamics"||route=="eq")&&header("Origin")==origin&&header("X-Cueframe")=="1"&&header("Content-Type")=="application/json"{
                let mut bytes=Vec::new();
                let cap=if route=="render"||route=="take"{393216}else{16384};
                if req.body_length().is_some_and(|n|n<=cap)&&req.as_reader().take((cap+1) as u64).read_to_end(&mut bytes).is_ok()&&bytes.len()<=cap {
                    match std::str::from_utf8(&bytes).map_err(|_|"Invalid project JSON.").and_then(|raw|if route=="mix"{mix(&core,raw)}else if route=="dynamics"{dynamics(&core,raw)}else if route=="eq"{eq(&core,raw)}else if route=="delivery"{delivery(&core,raw)}else{serde_json::from_str::<Value>(raw).map_err(|_|"Invalid project JSON.").and_then(|v|render(&core,&v,raw,route=="take"))}){
                        Ok(mut v)=>{
                            if route=="take"{
                                if let Some(next)=program_generation.checked_add(1){
                                    let pixels=v["rgba"].as_array().unwrap().iter().map(|x|x.as_u64().unwrap() as u8).collect::<Vec<_>>();
                                    program_generation=next;pending_fade=None;last_motion=None;frozen_payload=Some((next,String::from_utf8(bytes.clone()).unwrap()));taken=Some(crate::fixture_lab::FrozenProgram{generation:next,pixels});
                                    v["studio_program_generation"]=json!(next);code=200;body=v.to_string();
                                }else{code=400;body=json!({"error":"Native Program revision exhausted"}).to_string();}
                            }else{code=200;body=v.to_string();}
                        }
                        Err(e)=>{code=400;body=json!({"error":e}).to_string();}
                    }
                }else{code=413;body=json!({"error":"Project too large or incomplete."}).to_string();}
            }
        }
        if code==200{idle=Instant::now();}
        let is_download=binary.is_some()&&route.starts_with("fixture-download/");
        let mut response=Response::from_data(binary.unwrap_or_else(||body.into_bytes())).with_status_code(code);
        if is_download{response.add_header(Header::from_bytes("Content-Disposition","attachment; filename=cueframe-synthetic-fixture.mkv").unwrap());}
        if let Some((job,start,end,w,h))=excerpt_header{for (k,v) in [("X-Cueframe-Excerpt-Job",job.to_string()),("X-Cueframe-Excerpt-Start",start.to_string()),("X-Cueframe-Excerpt-End",end.to_string()),("X-Cueframe-Excerpt-Width",w.to_string()),("X-Cueframe-Excerpt-Height",h.to_string()),("Cross-Origin-Resource-Policy","same-origin".into())]{if let Ok(h)=Header::from_bytes(k,v){response.add_header(h);}}}
        if let Some((job,n))=review_header{for (k,v) in [("X-Cueframe-Review-Job",job.to_string()),("X-Cueframe-Review-Frames",n.to_string()),("X-Cueframe-Review-Width","128".into()),("X-Cueframe-Review-Height","72".into()),("Cross-Origin-Resource-Policy","same-origin".into())]{if let Ok(h)=Header::from_bytes(k,v){response.add_header(h);}}}
        if let Some((ticket,generation,steps,width,kind))=fade_header{for (name,value) in [("X-Cueframe-Fade-Ticket",ticket.to_string()),("X-Cueframe-Fade-Program",generation.to_string()),("X-Cueframe-Fade-Steps",steps.to_string()),("X-Cueframe-Fade-Width",width.to_string()),("X-Cueframe-Fade-Height",(if width==640{360}else{72}).to_string()),("X-Cueframe-Transition-Kind",kind.label().to_string())]{response.add_header(Header::from_bytes(name,value).unwrap());}}

        for (k,v) in [("Content-Type",content),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),("X-Frame-Options","DENY"),("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")]{
            response.add_header(Header::from_bytes(k,v).unwrap());
        }
        let _=req.respond(response);
    }
    Ok(())
}
