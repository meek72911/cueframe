//! A Windows private take stays inside the caller's job. The 0.0.11 foreground
//! launcher requires a detached job, which Windows refuses on hosted runners.
//! Here the recorder is an ordinary child, with its own setup and IPC address.
//! It finalizes on session timeout or when its private stdin owner disappears.
use super::{command, diagnostic, guidance, invoke};
use serde_json::{json, Value};
use std::os::windows::process::CommandExt;
use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    thread,
    time::{Duration, Instant},
};
type Result<T> = std::result::Result<T, String>;
const LOST:&str="The private recording engine stopped responding. Keep the recordings folder and check the MP4 before retrying.";
fn isolate(cmd: &mut Command, dir: &Path) {
    for (key, _) in env::vars_os() {
        if key
            .to_string_lossy()
            .to_ascii_uppercase()
            .starts_with("ISOCAST_")
        {
            cmd.env_remove(key);
        }
    }
    cmd.env("ISOCAST_SOCKET", dir.join("daemon.sock"))
        .env("ISOCAST_SETUP", dir.join("setup.toml"))
        .env("ISOCAST_PLUGINS", dir.join("plugins"))
        .env("ISOCAST_LOG_DIR", dir.join("logs"))
        .env("ISOCAST_CALIBRATION", "off");
}
struct Owner {
    child: Child,
    dir: PathBuf,
    exe: PathBuf,
}
impl Owner {
    fn launch(exe: &Path) -> Result<Self> {
        let exe = fs::canonicalize(exe).map_err(|_| "Missing Isocast executable.")?;
        let id = getrandom::u64().map_err(|_| "Could not create a private recording session.")?;
        let dir = env::temp_dir().join(format!("isocast-cueframe-{id:016x}"));
        fs::create_dir(&dir).map_err(|_| "Cannot create a temporary folder for the recording.")?;
        let mut daemon = Command::new(exe.with_file_name("isocastd.exe"));
        isolate(&mut daemon, &dir);
        let child = daemon
            .arg("--exit-on-stdin-close")
            .creation_flags(0x08000000)
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| {
                let _ = fs::remove_dir(&dir);
                "Cannot open the private engine. Extract the full ZIP including the engine folder."
            })?;
        Ok(Self { child, dir, exe })
    }
    fn cli(&mut self) -> Result<Command> {
        if self.child.try_wait().map_err(|_| LOST)?.is_some() {
            return Err(LOST.into());
        }
        let mut cmd = command(&self.exe)?;
        isolate(&mut cmd, &self.dir);
        Ok(cmd)
    }
    fn status(&mut self, launching: bool) -> Result<Option<Value>> {
        let mut cmd = self.cli()?;
        cmd.arg("status");
        let (v, ok) = invoke(cmd, 10)?;
        if !ok {
            return Err(LOST.into());
        }
        if launching && v["daemon"].is_null() {
            return Ok(None);
        }
        if v["daemon"]["pid"] != self.child.id() || v["daemon"]["parent_owned"] != true {
            return Err("Private engine identity could not be verified. Recording stopped.".into());
        }
        Ok(Some(v))
    }
    fn wait_ready(&mut self) -> Result<()> {
        let until = Instant::now() + Duration::from_secs(20);
        while Instant::now() < until {
            if let Some(status) = self.status(true)? {
                if status["state"] != "idle"
                    || status["last"].is_object()
                    || status["session"].is_string()
                {
                    return Err("Expected a fresh private recorder.".into());
                }
                return Ok(());
            }
            thread::sleep(Duration::from_millis(100))
        }
        Err("The private recording engine did not start in time.".into())
    }
    fn finish(&mut self) -> bool {
        drop(self.child.stdin.take());
        let until = Instant::now() + Duration::from_secs(12);
        while Instant::now() < until {
            match self.child.try_wait() {
                Ok(Some(code)) => return code.success(),
                Err(_) => break,
                _ => thread::sleep(Duration::from_millis(80)),
            }
        }
        false
    }
}
impl Drop for Owner {
    fn drop(&mut self) {
        if self.child.stdin.is_some() {
            self.finish();
        }
    }
}
use std::sync::{mpsc, Mutex};
static CURRENT: Mutex<Option<(String, mpsc::SyncSender<()>)>> = Mutex::new(None);
struct Active(mpsc::Receiver<()>);
impl Active {
    fn claim(id: &str) -> Result<Self> {
        let (send, rx) = mpsc::sync_channel(1);
        let mut slot = CURRENT.lock().unwrap();
        if slot.is_some() {
            return Err("Finish the current take first.".into());
        }
        *slot = Some((id.to_owned(), send));
        Ok(Self(rx))
    }
}
impl Drop for Active {
    fn drop(&mut self) {
        CURRENT.lock().unwrap().take();
    }
}
pub(super) fn end(id: &str) -> Result<Value> {
    let slot = CURRENT.lock().unwrap();
    let Some((expected, sender)) = slot.as_ref() else {
        return Err("The recorder is starting or the take already ended.".into());
    };
    if id.is_empty() || id != expected {
        return Err("This control is for another take.".into());
    }
    sender
        .try_send(())
        .map_err(|_| "Already finishing the take.")?;
    Ok(json!({"requested":true}))
}
pub(super) fn record(
    exe: &Path,
    setup: &Path,
    root: &Path,
    seconds: u64,
    token: &str,
) -> Result<(Value, bool, Value, bool)> {
    let signal = Active::claim(token)?;
    let mut early = false;
    let mut owner = Owner::launch(exe)?;
    owner.wait_ready()?;
    let mut start = owner.cli()?;
    start
        .arg("start")
        .arg(setup)
        .arg("--seconds")
        .arg(seconds.to_string())
        .arg("--folder")
        .arg(root);
    let (started, ok) = invoke(start, 60)?;
    if !ok || !started["session"].is_string() || started["already_recording"] == true {
        return Err("The private engine could not start a new take.".into());
    }
    let began = Instant::now();
    let mut gpu = Value::Null;
    loop {
        if began.elapsed() > Duration::from_secs(seconds + 60) {
            return Err(LOST.into());
        }
        // One active sample, then sleep until the scheduled end. Do not
        // continuously start CLI processes while the user is playing.
        let wait = if gpu.is_null() {
            Duration::from_millis(450)
        } else {
            Duration::from_secs(seconds)
                .saturating_sub(began.elapsed())
                .max(Duration::from_millis(250))
        };
        let requested = !early && signal.0.recv_timeout(wait).is_ok();
        if early {
            thread::sleep(Duration::from_millis(250))
        }

        let status = owner.status(false)?.ok_or(LOST)?;
        if status["state"] == "idle" && status["finalizing"] != true {
            if let Some(why) = status["last_error"].as_str() {
                return Err(guidance(why).into());
            }
            let report = status
                .get("last")
                .filter(|r| r.is_object())
                .ok_or(LOST)?
                .clone();
            let closed = owner.finish();
            if closed && report["errors"].as_array().is_some_and(Vec::is_empty) {
                // This private temp folder contains only generated engine state.
                // The actual recordings live in a distinct user-selected root.
                let _ = fs::remove_dir_all(&owner.dir);
            }
            return Ok((report, closed, gpu, early));
        }
        if status["session"] != started["session"] {
            return Err(LOST.into());
        }
        if requested && status["finalizing"] != true {
            // Only stop this exact recording on the private, verified engine.
            let session = started["session"].as_str().ok_or(LOST)?;
            let mut stop = owner.cli()?;
            stop.arg("stop").arg(format!("--session={session}"));
            let (_, ok) = invoke(stop, 15)?;
            if !ok {
                return Err(LOST.into());
            }
            early = true;
        }
        if gpu.is_null() && status["state"] == "recording" {
            gpu = diagnostic(&status, false).unwrap_or_else(|_| json!({}));
        }
    }
}
