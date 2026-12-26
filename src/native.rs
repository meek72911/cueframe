//! Isocast 0.0.11 native bridge. We create a fresh, local-only setup for each
//! run. Windows uses an attached child. Other hosts use foreground record.
//! Never use 'start', 'apply' or 'stop' on somebody's existing live session.
//! Schema references are in isocast-protocol/src/{lib,api,source,devices}.rs.
#[cfg(windows)]
#[path = "owned.rs"]
mod owned;
use serde_json::{json, Value};
use std::{
    fs::{self, OpenOptions},
    io::{Read, Seek, SeekFrom, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{mpsc, Mutex},
    thread,
    time::{Duration, Instant},
};

type Reply = Result<Value, String>;
static RECORDING: Mutex<()> = Mutex::new(());
const CLI_LIMIT: u64 = 8 * 1024 * 1024;

fn flag(o: &Value, key: &str) -> Result<bool, String> {
    match o.get(key) {
        None => Ok(false),
        Some(Value::Bool(v)) => Ok(*v),
        _ => Err(format!("Use true or false for {key}.")),
    }
}
fn number(o: &Value, key: &str, default: i64) -> Result<i64, String> {
    match o.get(key) {
        None => Ok(default),
        Some(v) => v
            .as_i64()
            .ok_or_else(|| format!("Use a whole number for {key}.")),
    }
}
fn selector<'a>(o: &'a Value, key: &str) -> Result<&'a str, String> {
    match o.get(key) {
        None => Ok(""),
        Some(Value::String(v))
            if v.len() <= 2048
                && !v.chars().any(char::is_control)
                && (v.is_empty() || !v.trim().is_empty()) =>
        {
            Ok(v)
        }
        _ => Err(format!("Invalid {key}. Refresh the device list.")),
    }
}

const WINDOW_CHANGED: &str =
    "The window changed, closed or has a similar title. Choose one uniquely named window again.";

// Separate, explicit picker. Never include titles or executable paths in the
// normal device list. Untitled windows cannot be safely reselected by title.
fn windows(v: &Value) -> Reply {
    let rows = v["windows"]
        .as_array()
        .ok_or("Isocast did not return a window list.")?;
    let items: Vec<_> = rows.iter().filter_map(|w| {
        let id = u32::try_from(w["id"].as_u64()?).ok()?;
        let app = selector(w, "app").ok()?;
        let title = selector(w, "title").ok()?;
        if id == 0 || app.is_empty() || title.is_empty() {return None;}
        Some(json!({"id":id,"app":app,"title":title,"width":w["width"].as_u64(),"height":w["height"].as_u64()}))
    }).collect();
    Ok(json!({"windows":items}))
}

// Windows Isocast 0.0.11 find_window matches app substrings OR executable
// paths, then case-insensitive title substrings. Largest wins. Bind to the
// full path, reject a second match, and never fall back to a display.
fn verify_window(snapshot: &Value, o: &Value, plan: &mut Value) -> Result<(), String> {
    let rows = list(&snapshot["windows"]);
    let selected = rows
        .iter()
        .find(|w| {
            w["id"] == o["window_id"]
                && w["app"] == o["window_app"]
                && w["title"] == o["window_title"]
        })
        .ok_or(WINDOW_CHANGED)?;
    let path = selector(selected, "bundle_id")?;
    if path.is_empty() {
        return Err(WINDOW_CHANGED.into());
    }
    let title = selector(selected, "title")?.to_lowercase();
    let query = path.to_lowercase();
    let matches = rows
        .iter()
        .filter(|w| {
            let lower = |name: &str| w[name].as_str().unwrap_or("").to_lowercase();
            let other = lower("bundle_id");
            (other == query
                || other.rsplit(['/', '\\']).next() == Some(query.as_str())
                || lower("app").contains(&query))
                && lower("title").contains(&title)
        })
        .count();
    if matches != 1 {
        return Err(WINDOW_CHANGED.into());
    }
    plan["sources"][0]["app"] = json!(path);
    Ok(())
}

// Upstream accepts partial device names and "default" can point to a capture
// card after it is plugged in. Check exact picker IDs before starting. Reuse
// a single snapshot for the entire group, and skip it for a synthetic test.
fn verify_inputs(exe: &Path, o: &Value, plan: &mut Value) -> Result<(), String> {
    let window = plan["sources"][0]["kind"] == "window";
    let card_audio = selector(o, "audio_input")?;
    let ids = [
        (
            "cameras",
            selector(o, "primary_camera")?,
            "capture card or camera",
        ),
        ("cameras", selector(o, "camera")?, "facecam"),
        ("microphones", card_audio, "game audio input"),
        (
            "microphones",
            if flag(o, "mic")? {
                selector(o, "mic_id")?
            } else {
                ""
            },
            "microphone",
        ),
        ("displays", selector(o, "display")?, "display"),
    ];
    if !window && ids.iter().all(|(_, id, _)| id.is_empty()) {
        return Ok(());
    }
    let mut cmd = command(exe)?;
    cmd.arg("devices");
    let (snapshot, success) = invoke(cmd, 45)?;
    if !success {
        return Err("Unable to check the selected devices. Refresh and try again.".into());
    }
    if window {
        verify_window(&snapshot, o, plan)?;
    }
    for (group, id, what) in ids {
        if id.is_empty() || (group == "displays" && id == "main") {
            continue;
        }
        let Some(dev) = list(&snapshot[group]).iter().find(|d| d["id"] == id) else {
            return Err(format!(
                "The selected {what} is no longer available. Reconnect it and refresh devices."
            ));
        };
        if dev["suspended"] == true {
            return Err(format!(
                "The {what} is unavailable. Close other camera apps and try again."
            ));
        }
    }
    if !card_audio.is_empty() && flag(o, "mic")? && selector(o, "mic_id")?.is_empty() {
        let default = list(&snapshot["microphones"])
            .iter()
            .find(|d| d["default"] == true)
            .and_then(|d| d["id"].as_str())
            .filter(|id| !id.is_empty())
            .ok_or("Choose a specific microphone when using a separate game audio input.")?;
        if default == card_audio {
            return Err("Your default mic is also the game audio input. Choose a different mic to prevent echo.".into());
        }
        if let Some(voice) = plan["sources"]
            .as_array_mut()
            .and_then(|a| a.iter_mut().find(|s| s["id"] == "voice"))
        {
            voice["device"] = json!(default);
        }
    }
    Ok(())
}
// Inputs become data fields, never command fragments. Only generate documented
// source kinds. In particular a remote URL, plugin, stream key or nested setup
// supplied by a client cannot become an output of the recording.
fn setup(o: &Value) -> Reply {
    if !o.is_object() {
        return Err("Select a source before recording.".into());
    }
    let height = number(o, "height", 720)?;
    if !matches!(height, 360 | 720 | 1080) {
        return Err("Use 360p, 720p or 1080p.".into());
    }
    let width = height * 16 / 9;
    let primary = selector(o, "primary_camera")?;
    let display = selector(o, "display")?;
    let pattern = flag(o, "test_pattern")?;
    let camera = selector(o, "camera")?;
    let game_input = selector(o, "audio_input")?;
    let mic_id = selector(o, "mic_id")?;
    let mic = flag(o, "mic")?;
    let desktop = flag(o, "system_audio")?;
    let composite = flag(o, "composite")?;
    let iso = flag(o, "iso")? || !composite;
    let offset = number(o, "mic_offset_ms", 0)?;
    if !(-500..=500).contains(&offset) {
        return Err("Use a mic delay between -500 and 500 ms.".into());
    }
    if !primary.is_empty() && primary == camera {
        return Err("Choose different devices for the main video and facecam.".into());
    }
    if !game_input.is_empty() && (desktop || (mic && game_input == mic_id)) {
        return Err("Choose one game audio source, separate from the mic.".into());
    }
    if (pattern && !primary.is_empty()) || (!display.is_empty() && (pattern || !primary.is_empty()))
    {
        return Err("Choose one main video source.".into());
    }
    let window = o.get("window_app").is_some()
        || o.get("window_title").is_some()
        || o.get("window_id").is_some();
    let main = if window {
        let app = selector(o, "window_app")?;
        let title = selector(o, "window_title")?;
        let id = number(o, "window_id", 0)?;
        if app.is_empty()
            || title.is_empty()
            || !(1..=i64::from(u32::MAX)).contains(&id)
            || !display.is_empty()
            || pattern
            || !primary.is_empty()
        {
            return Err(WINDOW_CHANGED.into());
        }
        json!({"id":"main-video","kind":"window","app":app,"title":title})
    } else if pattern {
        json!({"id":"main-video","kind":"test_pattern","width":width,"height":height,"fps":30})
    } else if !primary.is_empty() {
        json!({"id":"main-video","kind":"camera","device":primary})
    } else {
        json!({"id":"main-video","kind":"display","display":if display.is_empty(){"main"}else{display}})
    };
    let mut sources = vec![main];
    let mut video = vec!["main-video"];
    let mut audio = vec![];
    let mut items = vec![
        json!({"source":"main-video","fit":"contain","rect":{"x":0,"y":0,"width":width,"height":height}}),
    ];
    if !camera.is_empty() {
        let corner = selector(o, "corner")?;
        if !matches!(corner, "" | "tl" | "tr" | "bl" | "br") {
            return Err("Choose a facecam corner.".into());
        }
        let (w, h, p) = (width / 4, height / 4, height / 30);
        let x = if corner.ends_with('l') {
            p
        } else {
            width - w - p
        };
        let y = if corner.starts_with('t') {
            p
        } else {
            height - h - p
        };
        sources.push(json!({"id":"facecam","kind":"camera","device":camera}));
        video.push("facecam");
        items.push(
            json!({"source":"facecam","fit":"cover","rect":{"x":x,"y":y,"width":w,"height":h}}),
        );
    }
    if mic {
        sources.push(json!({"id":"voice","kind":"microphone","device":if mic_id.is_empty(){"default"}else{mic_id},"audio":{"offset_ms":offset}}));
        audio.push("voice");
    }
    if desktop || !game_input.is_empty() {
        let mut game = if desktop {
            json!({"id":"game","kind":"system_audio"})
        } else {
            json!({"id":"game","kind":"microphone","device":game_input})
        };
        if mic && composite && flag(o, "duck")? {
            game["audio_filters"] = json!([{"kind":"compressor","sidechain_source":"voice",
                "threshold_db":-32,"ratio":4,"attack_ms":15,"release_ms":320}]);
        }
        sources.push(game);
        audio.push("game");
    }
    let encoder = json!({"codec":"h264","container":"mp4"});
    let mut scenes = vec![json!({"id":"studio","name":"Studio","items":items})];
    if !camera.is_empty() {
        scenes.push(json!({"id":"gameplay","name":"Gameplay","items":[items[0]]}));
        scenes.push(json!({"id":"closeup","name":"Facecam","items":[
            {"source":"facecam","fit":"contain","rect":{"x":0,"y":0,"width":width,"height":height}}
        ]}));
    }
    Ok(json!({
        "version":1,"name":"Cueframe","canvas":{"width":width,"height":height,"fps":30},
        "sources":sources,"scenes":scenes,
        "recording":{"folder":".",
            "program":{"enabled":composite,"audio":audio,"encoder":encoder},
            "iso":{"enabled":iso,"sources":video,"audio":audio,"encoder":encoder}
        }
    }))
}

fn write_new(path: &Path, data: &Value) -> std::io::Result<()> {
    let mut file = OpenOptions::new().create_new(true).write(true).open(path)?;
    serde_json::to_writer_pretty(&mut file, data)?;
    file.flush()
}
struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
fn save_setup(folder: &Path, data: &Value) -> Result<Scratch, String> {
    let mut nonce = [0u8; 16];
    getrandom::fill(&mut nonce).map_err(|_| "Could not create a temporary setup.")?;
    let file = folder.join(format!(
        ".cueframe-{:032x}.json",
        u128::from_le_bytes(nonce)
    ));
    write_new(&file, data).map_err(|_| "Choose a writable recordings folder.")?;
    Ok(Scratch(file))
}
pub(crate) fn command(exe: &Path) -> Result<Command, String> {
    let path = fs::canonicalize(exe).map_err(|_| "Select your installed Isocast CLI.")?;
    if !path.is_file() {
        return Err("Select the Isocast executable.".into());
    }
    #[cfg(windows)]
    if !path
        .file_name()
        .and_then(|s| s.to_str())
        .is_some_and(|s| s.eq_ignore_ascii_case("isocast.exe"))
        || path.to_string_lossy().starts_with(r"\\?\UNC\")
    {
        return Err("Use the local isocast.exe from the Isocast installation.".into());
    }
    let mut cmd = Command::new(path);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
    }
    cmd.args(["--engine", "local"])
        .env_remove("ISOCAST_ENGINE")
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .stdout(Stdio::piped());
    Ok(cmd)
}

// Drain stdout concurrently to avoid filling the pipe. Do not forward raw
// output, logs, window titles, previous recordings or stream data to the UI.
fn guidance(error: &str) -> &'static str {
    let s = error.to_ascii_lowercase();
    let has = |terms: &[&str]| terms.iter().any(|t| s.contains(t));
    if has(&[
        "isolated daemon exited",
        "could not launch isolated daemon",
        "isocastd.exe not found",
    ]) {
        "The private recorder could not start. Extract the full package and check that the engine folder is intact."
    } else if has(&[
        "screen.title",
        "screen.app",
        "screen.display",
        "window closed",
    ]) {
        "The selected window or display is unavailable. Reopen it and refresh the source list."
    } else if has(&["camera.", "camera capture", "media source", "video device"]) {
        "The camera or capture card could not start. Check Windows camera access and close apps using the device."
    } else if has(&[
        "audio.device",
        "microphone",
        "wasapi",
        "audio endpoint",
        "loopback",
    ]) {
        "The sound input could not start. Check Windows microphone access and select the current audio device."
    } else if has(&[
        "disk space",
        "disk full",
        "free space",
        "no space left",
        "insufficient space",
    ]) {
        "The recording drive needs more free space. Clear space and retry."
    } else if has(&["nvenc", "encoder", "d3d11", "d3d12", "dxgi"]) {
        "Video encoding failed. Try 720p, disable separate files and check the graphics driver."
    } else if has(&["access denied", "access is denied", "permission denied"]) {
        "Access was denied. Check capture permissions and make sure the recording folder is writable."
    } else {
        "Isocast returned no usable result. Check Diagnostics and the recordings folder before retrying."
    }
}
pub(crate) fn invoke(mut cmd: Command, timeout: u64) -> Result<(Value, bool), String> {
    let failed = guidance("");
    let mut child = cmd
        .stderr(Stdio::piped())
        .arg("--json")
        .spawn()
        .map_err(|_| "Cannot launch Isocast. Check the installation.")?;
    let out = child.stdout.take().ok_or(failed)?;
    // Keep a bounded sample only for local classification. Never echo stderr,
    // which can include stream URLs, device IDs and other open window titles.
    let mut stderr = child.stderr.take().ok_or(failed)?;
    let (hint_tx, hint_rx) = mpsc::channel();
    thread::spawn(move || {
        let mut bytes = Vec::new();
        let _ = stderr.by_ref().take(65536).read_to_end(&mut bytes);
        let _ = hint_tx.send(guidance(&String::from_utf8_lossy(&bytes)));
        let _ = std::io::copy(&mut stderr, &mut std::io::sink());
    });
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        let mut bytes = Vec::new();
        if out.take(CLI_LIMIT + 1).read_to_end(&mut bytes).is_ok()
            && bytes.len() as u64 <= CLI_LIMIT
        {
            let _ = tx.send(bytes);
        }
    });
    let start = Instant::now();
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) if start.elapsed() < Duration::from_secs(timeout) => {
                thread::sleep(Duration::from_millis(80))
            }
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(
                    "Isocast timed out. Check your devices and recordings folder before retrying."
                        .into(),
                );
            }
        }
    };
    let bytes = rx
        .recv_timeout(Duration::from_secs(2))
        .map_err(|_| failed)?;
    let report = serde_json::from_slice(&bytes).map_err(|_| {
        hint_rx
            .recv_timeout(Duration::from_millis(250))
            .unwrap_or(failed)
    })?;
    Ok((report, status.success()))
}

fn list(v: &Value) -> &[Value] {
    v.as_array().map_or(&[], Vec::as_slice)
}
fn label(v: &Value) -> String {
    v.as_str()
        .unwrap_or("")
        .chars()
        .filter(|c| !c.is_control())
        .take(200)
        .collect()
}
fn names(v: &Value) -> Vec<String> {
    list(v).iter().map(label).collect()
}
fn devices(v: &Value) -> Reply {
    let mut result = json!({});
    for group in ["displays", "cameras", "microphones"] {
        let devices = v[group]
            .as_array()
            .ok_or("Isocast did not return a device list.")?;
        result[group] = Value::Array(
            devices
                .iter()
                .filter_map(|d| {
                    let id = selector(d, "id").ok()?;
                    if id.is_empty() {
                        return None;
                    }
                    let mut entry = json!({"id":id,"name":label(&d["name"])});
                    if group == "displays" {
                        entry["main"] = json!(d["main"].as_bool());
                        entry["width"] = json!(d["width"].as_u64());
                        entry["height"] = json!(d["height"].as_u64());
                    }
                    if group == "microphones" {
                        entry["default"] = json!(d["default"].as_bool());
                    }
                    Some(entry)
                })
                .collect(),
        );
    }
    Ok(result)
}
fn diagnostic(v: &Value, doctor: bool) -> Reply {
    let gpu = &v["windows_gpu"];
    let mut result = json!({
        "graphics_adapter":label(&gpu["graphics_adapter"]["name"]),
        "render_adapter":label(&gpu["render_adapter"]["name"])
    });
    if doctor {
        let checks = v["checks"]
            .as_array()
            .ok_or("Isocast did not return diagnostic checks.")?;
        let m = &v["machine"];
        result["chip"] = json!(label(&m["chip"]));
        result["memory_gb"] = json!(m["memory_gb"].as_f64());
        result["hardware_encoders"] = json!(names(&m["hardware_encoders"]));
        result["display_devices"] = json!(names(&gpu["display_devices"]));
        result["checks"] = Value::Array(
            checks
                .iter()
                .map(|c| {
                    let name = label(&c["name"]);
                    let status = label(&c["status"]);
                    let lower = name.to_lowercase();
                    // Use targeted guidance without returning raw logs or saved paths.
                    let fix = if status == "ok" {
                        ""
                    } else if lower.contains("permission") {
                        "Allow capture in Windows privacy settings."
                    } else if lower.contains("disk") || lower.contains("space") {
                        "Choose a local drive with more free space."
                    } else if lower.contains("encoder") {
                        "Try 720p with separate files disabled."
                    } else if lower.contains("source") {
                        "Reconnect the device and refresh the source list."
                    } else {
                        "Open Isocast Diagnostics for details."
                    };
                    json!({"name":name,"status":status,"fix":fix})
                })
                .collect(),
        );
    } else {
        if !v["state"].is_string() {
            return Err("Isocast did not return its state.".into());
        }
        result["state"] = json!(label(&v["state"]));
        result["encoders"]=Value::Array(list(&gpu["encoders"]).iter().map(|e|
            json!({"provider":label(&e["provider"]),"adapter":label(&e["encoder_adapter"]["name"])})).collect());
        let replay = &v["replay"];
        result["replay"] = if replay.is_object() {
            json!({"state":label(&replay["state"]),"buffered_seconds":replay["buffered_seconds"].as_f64()})
        } else {
            Value::Null
        };
    }
    Ok(result)
}

// Read only top-level ISO-BMFF headers, never the video payload. This detects
// interrupted/truncated containers without spawning an encoder, allocating an
// entire file, or claiming successful codec decode. Isocast v0.0.11 writes MP4.
const BOX_LIMIT: usize = 4096;
fn mp4_header_check(path: &Path) -> bool {
    let Ok(mut file) = fs::File::open(path) else { return false; };
    // Follow the already-canonical, contained path used by summarize.
    let Ok(meta) = file.metadata() else { return false; };
    if !meta.is_file() || !path.extension().is_some_and(|e| e.eq_ignore_ascii_case("mp4")) {
        return false;
    }
    let end = meta.len();
    let mut position = 0u64;
    let (mut ftyp, mut moov, mut mdat) = (false, false, false);
    for _ in 0..BOX_LIMIT {
        if position == end {
            return ftyp && moov && mdat;
        }
        if end - position < 8 || file.seek(SeekFrom::Start(position)).is_err() {
            return false;
        }
        let mut header = [0u8; 8];
        if file.read_exact(&mut header).is_err() {
            return false;
        }
        let short = u32::from_be_bytes(header[..4].try_into().unwrap()) as u64;
        let mut header_len = 8u64;
        let size = if short == 1 {
            let mut extended = [0u8; 8];
            if end - position < 16 || file.read_exact(&mut extended).is_err() {
                return false;
            }
            header_len = 16;
            u64::from_be_bytes(extended)
        } else if short == 0 {
            end - position // this last box extends through EOF
        } else {
            short
        };
        if size < header_len || size > end - position {
            return false;
        }
        let payload = size - header_len;
        match &header[4..] {
            b"ftyp" if payload >= 8 => ftyp = true,
            b"moov" if payload >= 8 => moov = true,
            b"mdat" if payload > 0 => mdat = true,
            _ => (),
        }
        position += size;
    }
    // A pathological box count is not a confirmed good container.
    position == end && ftyp && moov && mdat
}

// Saved summaries link to the files; the bounded header check does not assert the media decodes.
// Dropped frame counts are per encoded output, not gameplay or network FPS.
fn summarize(v: &Value, root: &Path, success: bool, seconds: u64, plan: &Value) -> Reply {
    let bad = "Incomplete Isocast report. Check the recordings folder.";
    let reported = Path::new(v["folder"].as_str().ok_or(bad)?);
    let folder = fs::canonicalize(reported).map_err(|_| bad)?;
    if !folder.starts_with(root) {
        return Err("Isocast returned a folder outside the selected location.".into());
    }
    let mut incomplete =
        !v["duration_seconds"].is_number() || !v["errors"].is_array() || !v["warnings"].is_array();
    let duration = v["duration_seconds"].as_f64().unwrap_or_default();
    let errors = list(&v["errors"]).len();
    let warnings = list(&v["warnings"]).len();
    let mut files = vec![];
    let mut drops = 0u64;
    let mut dropouts = 0u64;
    let mut missing = false;
    let mut missing_audio = false;
    let mut invalid_container = false;
    let mut unexpected_output = false;
    let mut seen_paths = std::collections::HashSet::new();
    let mut seen_sources = std::collections::HashSet::new();
    let mut stopped = 0usize;
    let mut short = false;
    let record = &plan["recording"];
    let has_audio = !list(&record["program"]["audio"]).is_empty();
    let mut expected = vec![];
    if record["program"]["enabled"] == true {
        expected.push("program");
    }
    if record["iso"]["enabled"] == true {
        expected.extend(
            list(&record["iso"]["sources"])
                .iter()
                .filter_map(Value::as_str),
        )
    }
    for f in v["files"].as_array().ok_or(bad)? {
        let original = folder.join(f["path"].as_str().ok_or(bad)?);
        let path = fs::canonicalize(&original).unwrap_or(original);
        if !path.starts_with(&folder)
            || path
                .components()
                .any(|c| c == std::path::Component::ParentDir)
        {
            return Err(bad.into());
        }
        let exists = fs::canonicalize(&path).is_ok_and(|p| p.starts_with(&folder))
            && path.metadata().is_ok_and(|m| m.is_file() && m.len() > 0);
        // Keep the working recordings accessible even with partial counters.
        incomplete |= ["frames", "dropped_frames", "audio_dropouts"]
            .iter()
            .any(|k| !f[*k].is_u64())
            || !f["audio"].is_array();
        let headers_ok = exists && mp4_header_check(&path);
        invalid_container |= exists && !headers_ok;
        let source = f["source"].as_str().unwrap_or_default();
        let expected_output = expected.contains(&source);
        unexpected_output |= !expected_output || !seen_sources.insert(source)
            || !seen_paths.insert(path.clone());
        let frames = f["frames"].as_u64().unwrap_or_default();
        let dropped = f["dropped_frames"].as_u64().unwrap_or_default();
        let audio_dropouts = f["audio_dropouts"].as_u64().unwrap_or_default();
        let audio_tracks = list(&f["audio"]).len();
        missing |= !exists || frames == 0;
        missing_audio |= has_audio && audio_tracks == 0;
        if f["source"] != "program" {
            missing_audio |= list(&record["iso"]["audio"])
                .iter()
                .any(|id| !list(&f["audio"]).contains(id));
        }
        expected.retain(|id| f["source"] != *id);
        stopped += list(&f["audio_stops"]).len();
        short |= f["duration_seconds"]
            .as_f64()
            .is_some_and(|len| len + 0.5 < duration);
        drops = drops.saturating_add(dropped);
        dropouts = dropouts.saturating_add(audio_dropouts);
        files.push(
            json!({"path":path,"exists":exists,"mp4_headers_ok":headers_ok,"source":label(&f["source"]),"frames":frames,
            "dropped_frames":dropped,"audio_dropouts":audio_dropouts,"audio_tracks":audio_tracks}),
        );
    }
    let mut tips = vec![];
    if !success || errors > 0 {
        tips.push("Isocast reported a problem. Review its diagnostics before trying again.")
    }
    if incomplete {
        tips.push(
            "Some recording stats are missing. Treat the counts as partial and review playback.",
        );
    }
    if missing || !expected.is_empty() {
        tips.push("Missing or empty recording. Check free space and reconnect the source.")
    }
    if invalid_container {
        tips.push("One or more files have incomplete or unrecognized MP4 headers. Keep them for recovery; do not assume they are playable.");
    }
    if unexpected_output {
        tips.push("The output list contains an unexpected or duplicate source/file. Review each recording before using it.");
    }
    if short || duration + 0.5 < seconds as f64 {
        tips.push("The recording ended early. Check free disk space and device access.")
    }
    if drops > 0 {
        tips.push("Frames were missed. Check your sources and reduce the recording resolution or extra outputs.")
    }
    let recovery = &v["video_recovery"];
    if recovery["incident_count"].as_u64().unwrap_or_default() > 0
        || recovery["history_limited"] == true
        || !list(&recovery["incidents"]).is_empty()
    {
        tips.push("Video was interrupted. Check the recording for freezes or gaps.");
    }
    if list(&v["captures"]).iter().any(|c| {
        c["frames_captured"] == 0
            && list(&plan["sources"])
                .iter()
                .any(|s| s["id"] == c["source"] && s["kind"] == "camera")
    }) {
        tips.push(
            "A camera or capture card supplied no new frames. Check its preview and connection.",
        );
    }
    if dropouts > 0 || missing_audio || stopped > 0 {
        tips.push("Check your audio device, reconnect it and listen again.")
    }
    if warnings > 0 {
        tips.push("Review the warnings in the saved Isocast report.")
    }
    // Never replace an earlier report, even if an upstream version reuses folders.
    let mut report_path = folder.join("Cueframe-check.json");
    let saved = match write_new(&report_path, v) {
        Ok(()) => true,
        Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
            getrandom::u64().is_ok_and(|unique| {
                report_path = folder.join(format!("Cueframe-check-{unique:016x}.json"));
                write_new(&report_path, v).is_ok()
            })
        }
        Err(_) => false,
    };
    if !saved {
        tips.push("Could not save the report. Your recording files were left untouched.")
    }
    let ok = tips.is_empty();
    if !has_audio {
        tips.push("No audio was requested. Select a microphone or game audio for a sound check.")
    }
    tips.push("Play back the clip to check motion and sync. Track counts do not prove the sound is audible.");
    Ok(
        json!({"folder":folder,"report_path":saved.then_some(report_path),"files":files,
        "duration_seconds":duration,"dropped_frames":drops,"audio_dropouts":dropouts,
        "audio_stops":stopped,"metrics_incomplete":incomplete,"unexpected_output":unexpected_output,
        "errors":errors,"warnings":warnings,"tips":tips,"ok":ok}),
    )
}

// Policy binary is supplied by the local launcher, never by HTTP input.
// No shell, device names, URLs, paths or credentials enter the Blood process.
fn policy_call(exe: &Path, op: &str, data: &Value) -> Reply {
    let error = "Blood recording policy is unavailable or returned an invalid result.";
    let mut command = Command::new(exe);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command.arg(op).arg(data.to_string())
        .stdin(Stdio::null()).stderr(Stdio::null()).stdout(Stdio::piped())
        .spawn().map_err(|_|error)?;
    let out = child.stdout.take().ok_or(error)?;
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        let mut bytes=Vec::new();
        if out.take(8193).read_to_end(&mut bytes).is_ok() && bytes.len() <= 8192 {
            let _=tx.send(bytes);
        }
    });
    let start=Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(status)) if status.success()=>break,
            Ok(None) if start.elapsed()<Duration::from_secs(5)=>thread::sleep(Duration::from_millis(5)),
            _=>{let _=child.kill();let _=child.wait();return Err(error.into())}
        }
    }
    let bytes=rx.recv_timeout(Duration::from_millis(500)).map_err(|_|error)?;
    serde_json::from_slice(&bytes).map_err(|_|error.into())
}

fn policy_spec(plan: &Value, seconds: i64) -> Value {
    let record=&plan["recording"];
    let direct=record["program"]["enabled"] != true;
    let delay=list(&plan["sources"]).iter().find(|s|s["id"]=="voice")
        .and_then(|s|s["audio"]["offset_ms"].as_i64()).unwrap_or(0);
    json!({"height":plan["canvas"]["height"],"fps":plan["canvas"]["fps"],"seconds":seconds,
        "direct":direct,"facecam":list(&plan["sources"]).iter().any(|s|s["id"]=="facecam"),
        "separate":!direct && record["iso"]["enabled"]==true,
        "audio_inputs":list(&record["program"]["audio"]).len(),"mic_delay_ms":delay})
}

fn validate_policy(exe: &Path,spec:&Value)->Reply {
    let started=Instant::now();
    let result=policy_call(exe,"validate-recording",spec)?;
    if result["accepted"]!=true || result["dry_run"]!=true || result["height"]!=spec["height"] ||
       result["fps"]!=spec["fps"] || result["seconds"]!=spec["seconds"] ||
       result["width"].as_u64()!=spec["height"].as_u64().map(|x|x*16/9) ||
       !matches!(result["expected_outputs"].as_u64(),Some(1..=3)) {
        return Err("Blood recording policy rejected this recording profile.".into());
    }
    Ok(json!({"schema_version":1,"preflight":true,"expected_outputs":result["expected_outputs"],"preflight_ms":started.elapsed().as_millis() as u64}))
}

fn finish_policy(exe:&Path, spec:&Value, result:&mut Value, mut proof:Value, host_success:bool, early:bool) {
    let files=list(&result["files"]);
    let need_audio=spec["audio_inputs"].as_u64().unwrap_or(0)>0;
    let duration=result["duration_seconds"].as_f64().unwrap_or(0.);
    let payload=json!({"spec":spec,"host_success":host_success,"stopped_by_user":early,"receipt":{
       "unique_outputs":files.len(),"headers_ok":files.iter().all(|f| f["mp4_headers_ok"]==true),
       "frames_ok":files.iter().all(|f|f["frames"].as_u64().is_some_and(|n|n>0)),
       "audio_ok":!need_audio || files.iter().all(|f|f["audio_tracks"].as_u64().is_some_and(|n|n>0)),
       "duration_ms":(duration*1000.).round().clamp(0.,400000.) as u64,
       "dropped_frames":result["dropped_frames"],"duplicates":result["unexpected_output"],
       "complete_metrics":result["metrics_incomplete"]==false && result["ok"]==true
    }});
    let started=Instant::now();
    match policy_call(exe,"check-receipt",&payload) {
        Ok(verdict) if verdict["accepted"].is_boolean() && matches!(verdict["phase"].as_str(),Some("complete"|"needs_review"|"failed")) => {
            proof["receipt_phase"]=verdict["phase"].clone();
            proof["receipt_accepted"]=verdict["accepted"].clone();
            if verdict["phase"]!="complete" || verdict["accepted"]!=true {result["ok"]=json!(false);}
        },
        _=>{proof["receipt_phase"]=json!("unavailable");proof["receipt_accepted"]=json!(false);result["ok"]=json!(false);}
    }
    proof["receipt_ms"]=json!(started.elapsed().as_millis() as u64);
    if proof["receipt_accepted"]!=true {
        if let Some(t)=result["tips"].as_array_mut(){t.push(json!("Blood receipt needs review. Keep the recording files."));}
    }
    result["blood_policy"]=proof;
}

/// The executable and folder are trusted launcher settings, never HTTP inputs.
/// 'doctor' and 'status' inspect the regular local daemon. A private capture
/// runs independently, so these GPU details cannot be attributed to its files.
pub fn run_with_policy(exe: &Path, folder: &Path, action: &str, options: &Value, policy: Option<&Path>) -> Reply {
    #[cfg(windows)]
    if action == "finish_take" {
        return owned::end(selector(options, "request_id")?);
    }
    let mut cmd = command(exe)?;
    match action {
        "devices" | "windows" | "status" | "doctor" => {
            cmd.arg(if action == "windows" {
                "devices"
            } else {
                action
            });
            if action == "doctor" {
                fs::create_dir_all(folder).map_err(|_| "Cannot create the recordings folder.")?;
                cmd.arg("--folder").arg(folder);
            }
            let (r, success) = invoke(cmd, 45)?;
            if !success && action != "doctor" {
                return Err("Isocast could not inspect this PC.".into());
            }
            if action == "windows" {
                windows(&r)
            } else if action == "devices" {
                devices(&r)
            } else {
                diagnostic(&r, action == "doctor")
            }
        }
        "validate" | "check" | "preset" => {
            let _lock = RECORDING
                .try_lock()
                .map_err(|_| "A native recording or setup check is already running.")?;
            let seconds = number(options, "duration_seconds", 30)?;
            if !(1..=300).contains(&seconds) {
                return Err("Choose 1 to 300 seconds.".into());
            }
            let mut plan = setup(options)?;
            if action == "preset" {
                plan["recording"]["program"]["enabled"] = json!(true);
                plan["recording"]["iso"]["enabled"] = json!(flag(options, "iso")?);
            }
            let spec = policy_spec(&plan,seconds);
            let proof = policy.map(|p|validate_policy(p,&spec)).transpose()?;
            fs::create_dir_all(folder).map_err(|_| "Cannot create the recordings folder.")?;
            let root =
                fs::canonicalize(folder).map_err(|_| "Cannot find the recordings folder.")?;
            plan["recording"]["folder"] = json!(root);
            if action != "validate" {
                verify_inputs(exe, options, &mut plan)?;
            }
            let temp = save_setup(&root, &plan)?;
            if action != "check" {
                cmd.args(["setup", "check"]).arg(&temp.0);
                let (v, success) = invoke(cmd, 45)?;
                if action == "preset" {
                    if !success || v["valid"] != true {
                        return Err(
                            "Isocast rejected the setup. Check your devices and output settings."
                                .into(),
                        );
                    }
                    let mut nonce = [0u8; 8];
                    getrandom::fill(&mut nonce).map_err(|_| "Could not create a setup name.")?;
                    let path = root.join(format!(
                        "Cueframe-setup-{:016x}.json",
                        u64::from_le_bytes(nonce)
                    ));
                    write_new(&path, &plan).map_err(|_| "Could not save the setup file.")?;
                    return Ok(json!({"path":path}));
                }
                let issues: Vec<_> = list(&v["issues"])
                    .iter()
                    .map(|i| label(&i["path"]))
                    .collect();
                return Ok(json!({"valid":success && v["valid"]==true,"issues":issues}));
            }
            #[cfg(windows)]
            {
                let (report, success, route, early) = owned::record(
                    exe,
                    &temp.0,
                    &root,
                    seconds as u64,
                    selector(options, "request_id")?,
                )?;
                let expected = if early { 0 } else { seconds as u64 };
                let mut result = summarize(&report, &root, success, expected, &plan)?;
                result["stopped_by_user"] = json!(early);
                result["recording_gpu"] = route;
                if let (Some(p),Some(proof))=(policy,proof){finish_policy(p,&spec,&mut result,proof,success,early);}
                Ok(result)
            }
            #[cfg(not(windows))]
            {
                cmd.arg("record")
                    .arg(&temp.0)
                    .arg("--seconds")
                    .arg(seconds.to_string())
                    .arg("--folder")
                    .arg(&root);
                let (report, success) = invoke(cmd, seconds as u64 + 90)?;
                let mut result=summarize(&report, &root, success, seconds as u64, &plan)?;
                if let (Some(p),Some(proof))=(policy,proof){finish_policy(p,&spec,&mut result,proof,success,false);}
                Ok(result)
            }
        }
        _ => Err("Unknown native action.".into()),
    }
}


// The integration tests import this module directly; keep the original
// baseline entrypoint available in test builds (production uses the explicit
// optional-policy entrypoint, with None for the original path).
#[cfg(test)]
#[allow(dead_code)]
pub fn run(exe:&Path,folder:&Path,action:&str,options:&Value)->Reply{
    run_with_policy(exe,folder,action,options,None)
}
