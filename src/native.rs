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
    io::{Read, Write},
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
    if !matches!(height, 720 | 1080) {
        return Err("Use 720p or 1080p.".into());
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
        // Only the integration test binary can expose diagnostics from
        // the isolated, generated colour-bar probe. Never log real inputs.
        #[cfg(test)]
        if std::env::var("CUEFRAME_PATTERN_DIAGNOSTICS").as_deref() == Ok("1")
            && std::env::var("ISOCAST_TEST_RECORD").as_deref() == Ok("1")
            && std::env::var("GITHUB_ACTIONS").as_deref() == Ok("true")
        {
            eprintln!(
                "Synthetic engine probe: {}",
                String::from_utf8_lossy(&bytes)
            );
        }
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

// Saved summaries link to the files; they do not assert the media decodes.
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
            json!({"path":path,"exists":exists,"source":label(&f["source"]),"frames":frames,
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
    if short || duration + 0.5 < seconds as f64 {
        tips.push("The recording ended early. Check free disk space and device access.")
    }
    if drops > 0 {
        tips.push("Frames were missed. Check the sources, try 720p and disable separate files.")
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
        "audio_stops":stopped,"metrics_incomplete":incomplete,
        "errors":errors,"warnings":warnings,"tips":tips,"ok":ok}),
    )
}

/// The executable and folder are trusted launcher settings, never HTTP inputs.
/// 'doctor' and 'status' inspect the regular local daemon. A private capture
/// runs independently, so these GPU details cannot be attributed to its files.
pub fn run(exe: &Path, folder: &Path, action: &str, options: &Value) -> Reply {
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
            fs::create_dir_all(folder).map_err(|_| "Cannot create the recordings folder.")?;
            let root =
                fs::canonicalize(folder).map_err(|_| "Cannot find the recordings folder.")?;
            plan["recording"]["folder"] = json!(root);
            if action != "validate" {
                verify_inputs(exe, options, &mut plan)?;
            }
            if action == "preset" {
                plan["recording"]["program"]["enabled"] = json!(true);
                plan["recording"]["iso"]["enabled"] = json!(flag(options, "iso")?);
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
                let (report, success, route) = owned::record(exe, &temp.0, &root, seconds as u64)?;
                let mut result = summarize(&report, &root, success, seconds as u64, &plan)?;
                result["recording_gpu"] = route;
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
                summarize(&report, &root, success, seconds as u64, &plan)
            }
        }
        _ => Err("Unknown native action.".into()),
    }
}
