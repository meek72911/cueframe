//! Narrow local actions. The browser never chooses executables, directories,
//! arbitrary CLI options, URLs or stream keys.
use crate::{live, native};
use serde_json::{json, Value};
use std::{
    env, fs,
    io::Read,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicBool, Ordering},
};
use tiny_http::{Header, Request, Response};
pub struct Engine {
    pub exe: PathBuf,
    pub folder: PathBuf,
    pub policy: Option<PathBuf>,
    working: [AtomicBool; 4],
    pub playback: crate::playback::Playback,
}
impl Engine {
    pub fn new(exe: PathBuf, folder: PathBuf) -> Self {
        Self {
            exe,
            folder,
            policy: None,
            working: std::array::from_fn(|_| AtomicBool::new(false)),
            playback: Default::default(),
        }
    }
    pub fn detect() -> Option<Self> {
        let exe = env::current_exe()
            .ok()?
            .parent()?
            .join("engine")
            .join("isocast.exe");
        let exe = if exe.is_file() {
            exe
        } else {
            PathBuf::from(env::var_os("LOCALAPPDATA")?).join("Programs/Isocast/isocast.exe")
        };
        if !exe.is_file() {
            return None;
        }
        let folder = PathBuf::from(env::var_os("USERPROFILE").or_else(|| env::var_os("HOME"))?)
            .join("Videos/Cueframe");
        Some(Self::new(exe, folder))
    }
    pub fn busy(&self) -> bool {
        self.working.iter().any(|v| v.load(Ordering::Acquire))
    }
    fn call(&self, route: &str, v: &Value) -> Result<Value, String> {
        if !v.is_object() {
            return Err("Expected settings.".into());
        }
        let act = route.strip_prefix("native/").ok_or("Unknown operation.")?;
        match act {
            "review" => crate::report::summary(v)
                .map(|summary| json!({"summary":summary}))
                .ok_or_else(|| "Choose a complete Cueframe or Isocast check report.".to_string()),
            "open" => {
                let program = self.exe.with_file_name("isocast-ui.exe");
                if !program.is_file() {
                    return Err(
                        "The Isocast desktop is missing. Extract the complete Windows package."
                            .into(),
                    );
                }
                Command::new(program)
                    .env_remove("ISOCAST_ENGINE")
                    .spawn()
                    .map_err(|_| "Could not open the native studio.")?;
                Ok(json!({"opened":true}))
            }
            "folder" => {
                fs::create_dir_all(&self.folder)
                    .map_err(|_| "Cannot open the recordings folder.")?;
                #[cfg(windows)]
                Command::new("explorer.exe")
                    .arg(&self.folder)
                    .spawn()
                    .map_err(|_| "Cannot open the recordings folder.")?;
                Ok(json!({"folder":self.folder}))
            }
            "use" => {
                if v["confirm"] != true {
                    return Err("Confirm the new collection first.".into());
                }
                let preset = native::run_with_policy(&self.exe, &self.folder, "preset", v, self.policy.as_deref())?;
                let file = preset["path"]
                    .as_str()
                    .ok_or("Could not create a new collection.")?;
                let mut cmd = native::command(&self.exe)?;
                cmd.args([
                    "collection",
                    "import",
                    file,
                    "--name",
                    &format!(
                        "Cueframe {:08x}",
                        getrandom::u32().map_err(|_| "Could not name the collection.")?
                    ),
                    "--switch",
                ]);
                let (_, ok) = native::invoke(cmd, 45)?;
                if !ok {
                    return Err("Isocast could not switch. Check the Collections list, stop active outputs and try again.".into());
                }
                Ok(preset)
            }
            "finish_take" | "devices" | "windows" | "doctor" | "check" | "preset" | "status"
            | "validate" => {
                let result = native::run_with_policy(&self.exe, &self.folder, act, v, self.policy.as_deref())?;
                if act == "check" {
                    self.playback.update(&self.folder, &result)
                }
                Ok(result)
            }
            "stream_status" | "stream_start" | "stream_stop" | "replay_start" | "replay_stop"
            | "replay_save" | "replay_status" | "scenes" | "scene" | "marker" => {
                live::run(&self.exe, act, v)
            }
            _ => Err("Unknown operation.".into()),
        }
    }
    pub fn handle(self: std::sync::Arc<Self>, mut req: Request, route: String) {
        // Never queue an end-stream request behind a private take, a slow
        // device scan or an in-flight status poll. Bound each group independently.
        let slot = match route.as_str() {
            "native/finish_take" => 3,
            "native/stream_stop" => 2,
            "native/stream_status" => 1,
            _ => 0,
        };
        if self.working[slot].swap(true, Ordering::AcqRel) {
            respond(req, Err("Wait for the current action to finish.".into()));
            return;
        }
        std::thread::spawn(move || {
            let mut bytes = Vec::new();
            let cap = if route == "native/review" {
                2 * 1024 * 1024
            } else {
                32768
            };
            let result = if req.body_length().is_some_and(|n| n <= cap)
                && req
                    .as_reader()
                    .take(cap as u64 + 1)
                    .read_to_end(&mut bytes)
                    .is_ok()
                && bytes.len() <= cap
            {
                serde_json::from_slice(&bytes)
                    .map_err(|_| "Invalid request.".into())
                    .and_then(|v| self.call(&route, &v))
            } else {
                Err("Request too large or incomplete.".into())
            };
            self.working[slot].store(false, Ordering::Release);
            respond(req, result);
        });
    }
}
fn respond(req: Request, result: Result<Value, String>) {
    let (code, body) = match result {
        Ok(data) => (200, data),
        Err(error) => (400, json!({"error":error})),
    };
    let _ = req.respond(
        Response::from_string(body.to_string())
            .with_status_code(code)
            .with_header(Header::from_bytes("Content-Type", "application/json").unwrap())
            .with_header(Header::from_bytes("Cache-Control", "no-store").unwrap())
            .with_header(Header::from_bytes("X-Content-Type-Options", "nosniff").unwrap()),
    );
}
