#![cfg_attr(windows, windows_subsystem = "windows")]
mod bridge;
mod live;
mod native;
mod playback;
mod preview_ui;
mod fixture_lab;
mod local_rtmp_lab;
mod program_record;
mod report;
use bridge::Engine;
use std::sync::Arc;

use std::{
    env, fs,
    io::{self, Read, Write},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    time::{Duration, Instant},
};
use tiny_http::{Header, Method, Response, Server};

fn page(relay: bool, engine: bool) -> String {
    include_str!("../studio/index.html")
        .replace("/* STYLE */", include_str!("../studio/style.css"))
        .replace("/* ART */", include_str!("../studio/art.js"))
        .replace("/* APP */", include_str!("../studio/app.js"))
        .replace(
            "/* REVIEW */",
            if engine {
                include_str!("../studio/review.js")
            } else {
                ""
            },
        )
        .replace(
            "/* NATIVE */",
            if engine {
                include_str!("../studio/native.js")
            } else {
                ""
            },
        )
        .replace(
            "/* OWNED */ false",
            if cfg!(windows) { "true" } else { "false" },
        )
        .replace("/* RELAY */false", if relay { "true" } else { "false" })
}
fn open(url: &str) -> io::Result<()> {
    #[cfg(windows)]
    {
        for folder in ["ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"] {
            if let Some(base) = env::var_os(folder) {
                for bin in [
                    "Microsoft/Edge/Application/msedge.exe",
                    "Google/Chrome/Application/chrome.exe",
                ] {
                    let path = PathBuf::from(&base).join(bin);
                    if path.is_file()
                        && Command::new(path)
                            .arg(format!("--app={url}"))
                            .spawn()
                            .is_ok()
                    {
                        return Ok(());
                    }
                }
            }
        }
        Command::new("rundll32.exe")
            .args(["url.dll,FileProtocolHandler", url])
            .spawn()?;
    }
    #[cfg(not(windows))]
    Command::new("xdg-open").arg(url).spawn()?;
    Ok(())
}
fn relay(ffmpeg: &Path) -> io::Result<Child> {
    // Explicit local test only. No shell, user URLs or stream keys.
    Command::new(ffmpeg)
        .args([
            "-loglevel",
            "error",
            "-nostdin",
            "-probesize",
            "300000",
            "-analyzeduration",
            "500000",
            "-f",
            "webm",
            "-i",
            "pipe:0",
            "-c:v",
            "libx264",
            "-fps_mode:v",
            "passthrough",
            "-enc_time_base:v",
            "1:1000",
            "-preset",
            "veryfast",
            "-tune",
            "zerolatency",
            "-pix_fmt",
            "yuv420p",
            "-b:v",
            "3500k",
            "-g",
            "60",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-f",
            "flv",
            "-rw_timeout",
            "4000000",
            "rtmp://127.0.0.1:1935/live/cueframe",
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .spawn()
}
fn end(mut child: Child) -> bool {
    drop(child.stdin.take());
    for _ in 0..100 {
        if let Ok(Some(status)) = child.try_wait() {
            return status.success();
        }
        std::thread::sleep(Duration::from_millis(50))
    }
    let _ = child.kill();
    let _ = child.wait();
    false
}
fn serve(
    ffmpeg: Option<PathBuf>,
    headless: bool,
    engine: Option<Engine>,
) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let engine = engine.map(Arc::new);
    let server = Server::http("127.0.0.1:0")?;
    let host = server.server_addr().to_string();
    let origin = format!("http://{host}");
    let mut bytes = [0u8; 20];
    getrandom::fill(&mut bytes).map_err(|_| "No randomness")?;
    let prefix = format!(
        "/{}/",
        bytes.iter().map(|b| format!("{b:02x}")).collect::<String>()
    );
    let url = format!("{origin}{prefix}");
    if headless {
        println!("{url}");
        io::stdout().flush()?
    } else {
        open(&url)?
    }
    let mut last = Instant::now();
    let mut process: Option<Child> = None;
    let mut sent = 0u64;
    while last.elapsed() < Duration::from_secs(600) || engine.as_ref().is_some_and(|e| e.busy()) {
        let Some(mut req) = server.recv_timeout(Duration::from_secs(2))? else {
            continue;
        };
        let header = |name: &'static str| {
            req.headers()
                .iter()
                .find(|h| h.field.equiv(name))
                .map(|v| v.value.as_str())
                .unwrap_or("")
        };
        let route = req
            .url()
            .strip_prefix(&prefix)
            .unwrap_or("invalid")
            .to_owned();
        let mut code = 404;
        let mut body = String::new();
        if header("Host") == host {
            if req.method() == &Method::Get
                && route.starts_with("play/")
                && header("Sec-Fetch-Site") == "same-origin"
            {
                if let (Some(eng), Ok(n)) = (&engine, route[5..].parse::<usize>()) {
                    eng.playback.serve(req, n);
                    continue;
                }
            }
            if req.method() == &Method::Get && (route.is_empty() || route == "ping") {
                code = 200;
                if route.is_empty() {
                    body = page(ffmpeg.is_some(), engine.is_some())
                }
            } else if req.method() == &Method::Post
                && header("Origin") == origin
                && header("X-Cueframe") == "1"
            {
                if route.starts_with("native/") && header("Content-Type") == "application/json" {
                    if let Some(engine) = &engine {
                        last = Instant::now();
                        engine.clone().handle(req, route);
                        continue;
                    }
                }
                if let Some(bin) = ffmpeg.as_ref() {
                    code = match route.as_str() {
                        "start" if process.is_none() => {
                            sent = 0;
                            process = relay(bin).ok();
                            if process.is_some() {
                                200
                            } else {
                                503
                            }
                        }
                        "chunk" if process.is_some() => {
                            let mut data = Vec::new();
                            let n = req.as_reader().take(8_000_001).read_to_end(&mut data)?;
                            sent += n as u64;
                            if n > 8_000_000 || sent > 210_000_000 {
                                413
                            } else if process
                                .as_mut()
                                .and_then(|p| p.stdin.as_mut())
                                .is_some_and(|s| s.write_all(&data).is_ok())
                            {
                                200
                            } else {
                                502
                            }
                        }
                        "stop" => {
                            if process.take().is_some_and(end) {
                                200
                            } else {
                                502
                            }
                        }
                        _ => 409,
                    }
                }
            }
        }
        if code == 200 {
            last = Instant::now()
        }
        let mut response = Response::from_string(body).with_status_code(code);
        const POLICY:&str="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; media-src 'self' blob:; img-src data:; frame-ancestors 'none'; base-uri 'none'";
        for (k, v) in [
            ("Cache-Control", "no-store"),
            ("Content-Type", "text/html; charset=utf-8"),
            ("Referrer-Policy", "no-referrer"),
            ("X-Frame-Options", "DENY"),
            ("Content-Security-Policy", POLICY),
        ] {
            response.add_header(Header::from_bytes(k, v).unwrap())
        }
        let _ = req.respond(response);
    }
    if let Some(p) = process {
        end(p);
    }
    Ok(())
}
fn main() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let mut args = env::args().skip(1);
    match args.next().as_deref() {
        Some("export") => {
            fs::write(args.next().ok_or("Specify HTML file")?, page(false, false))?;
            Ok(())
        }
        Some("blood-preview")=>{
            let core=fs::canonicalize(args.next().ok_or("Specify trusted Blood core executable")?)?;
            if !core.is_file(){return Err("Blood core executable must be local file".into())}
            let mut headless=false;let mut ffmpeg=None;let mut rtmp_python=None;let mut rtmp_ffprobe=None;
            while let Some(arg)=args.next(){
                if arg=="--headless"&&!headless{headless=true}
                else if arg=="--fixture-ffmpeg"&&ffmpeg.is_none(){ffmpeg=Some(PathBuf::from(args.next().ok_or("Specify trusted local FFmpeg executable")?));}
                else if arg=="--local-rtmp-python"&&rtmp_python.is_none(){rtmp_python=Some(PathBuf::from(args.next().ok_or("Specify trusted local Python executable")?));}
                else if arg=="--local-rtmp-ffprobe"&&rtmp_ffprobe.is_none(){rtmp_ffprobe=Some(PathBuf::from(args.next().ok_or("Specify trusted local FFprobe executable")?));}
                else{return Err("Unknown or duplicate preview option".into())}
            }
            let rtmp=match(rtmp_python,rtmp_ffprobe){(None,None)=>None,(Some(p),Some(f)) if ffmpeg.is_some()=>Some((p,f)),_=>return Err("Local RTMP diagnostic requires explicit Python, FFprobe and fixture FFmpeg opt-in".into())};
            preview_ui::serve(core,headless,ffmpeg,rtmp)
        }
        Some("blood-encode-h264-rehearsal")=>{
            let core=PathBuf::from(args.next().ok_or("Specify trusted Blood core executable")?);
            let ffmpeg=PathBuf::from(args.next().ok_or("Specify trusted FFmpeg executable")?);
            let output=PathBuf::from(args.next().ok_or("Specify a new local MKV file")?);
            let preset=args.next().ok_or("Specify 720 or 1080")?;
            let frames=args.next().ok_or("Specify generated frame count")?.parse::<usize>()?;
            let cancel=match args.next().as_deref(){None=>false,Some("--cancel-stdin")=>true,_=>return Err("Unknown codec rehearsal option".into())};
            if args.next().is_some(){return Err("Unexpected codec rehearsal args".into())}
            program_record::run_h264(&core,&ffmpeg,&output,&preset,frames,cancel)
        }
        Some("blood-record-av-fixture")=>{
            let core=PathBuf::from(args.next().ok_or("Specify trusted Blood core executable")?);
            let ffmpeg=PathBuf::from(args.next().ok_or("Specify trusted FFmpeg executable")?);
            let output=PathBuf::from(args.next().ok_or("Specify a new local MKV file")?);
            let frames=args.next().ok_or("Specify synthetic frame count")?.parse::<usize>()?;
            let cancel=match args.next().as_deref(){None=>false,Some("--cancel-stdin")=>true,_=>return Err("Unknown A/V fixture option".into())};
            if args.next().is_some(){return Err("Unexpected A/V fixture recorder args".into())}
            program_record::run_av(&core,&ffmpeg,&output,frames,cancel)
        }
        Some("blood-record-hd-fixture")=>{
            let core=PathBuf::from(args.next().ok_or("Specify trusted Blood core executable")?);
            let ffmpeg=PathBuf::from(args.next().ok_or("Specify trusted FFmpeg executable")?);
            let output=PathBuf::from(args.next().ok_or("Specify a new local MKV file")?);
            let preset=args.next().ok_or("Specify 720 or 1080 synthetic preset")?;
            let frames=args.next().ok_or("Specify synthetic frame count")?.parse::<usize>()?;
            let mut cancel=false;let mut profile=program_record::SoftwareProfile::Throughput;let mut profile_set=false;
            for arg in args {if arg=="--cancel-stdin"&&!cancel{cancel=true}else if let Some(value)=arg.strip_prefix("--software="){if profile_set{return Err("Duplicate software profile".into())}profile=program_record::SoftwareProfile::parse(value)?;profile_set=true;}else{return Err("Unknown or duplicate HD fixture recorder option".into())}}
            program_record::run_hd(&core,&ffmpeg,&output,&preset,frames,cancel,profile)
        }
        Some("blood-record-fixture")=>{
            let core=PathBuf::from(args.next().ok_or("Specify trusted Blood core executable")?);
            let ffmpeg=PathBuf::from(args.next().ok_or("Specify trusted FFmpeg executable")?);
            let output=PathBuf::from(args.next().ok_or("Specify a new local MKV file")?);
            let frames=args.next().ok_or("Specify synthetic frame count")?.parse::<usize>()?;
            let cancel=match args.next().as_deref(){None=>false,Some("--cancel-stdin")=>true,_=>return Err("Unknown fixture recorder option".into())};
            if args.next().is_some(){return Err("Unexpected fixture recorder arguments".into())}
            program_record::run(&core,&ffmpeg,&output,frames,cancel)
        }
        Some("mcp") => report::mcp(args.next().ok_or("Specify a check report")?),
        Some("check") => report::print(args.next().ok_or("Specify a check report")?),
        cmd @ (Some("isocast") | Some("isocast-blood")) => {
            let exe = fs::canonicalize(args.next().ok_or("Specify the Isocast executable")?)?;
            let folder = std::path::absolute(args.next().ok_or("Specify the output folder")?)?;
            let mut engine = Engine::new(exe, folder);
            if cmd == Some("isocast-blood") {
                let policy = fs::canonicalize(args.next().ok_or("Specify the trusted Blood core executable")?)?;
                if !policy.is_file() { return Err("Blood core executable must be a local file".into()); }
                engine.policy = Some(policy);
            }
            serve(None, args.next().as_deref() == Some("--headless"), Some(engine))
        }
        cmd @ (None | Some("serve") | Some("relay")) => {
            let ff = if cmd == Some("relay") {
                Some(fs::canonicalize(
                    args.next().ok_or("Specify FFmpeg executable path")?,
                )?)
            } else {
                None
            };
            serve(
                ff,
                cmd == Some("serve") || args.next().as_deref() == Some("--headless"),
                Engine::detect(),
            )
        }
        _ => Err("See README.md for Cueframe Studio commands.".into()),
    }
}

#[cfg(test)]
mod page_tests {
    use super::page;
    #[test]
    fn desktop_features_only_appear_with_the_backend() {
        let windows = page(false, true);
        assert!(windows.contains("const canFinish = ") && !windows.contains("/* OWNED */"));
        assert!(windows.contains(&format!("const canFinish = {};", cfg!(windows))));
        assert!(windows.contains("Read a report"));
        assert!(!page(false, false).contains("Read a report"));
        assert!(page(true, false).contains("const relayEnabled = true;"));
    }
}
