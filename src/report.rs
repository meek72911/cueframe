//! A local check and one read-only MCP tool. Load the operator-selected file once.
//! Never forward report strings, paths, device names or raw diagnostics to clients.
use serde_json::{json, Value};
use std::fs::File;
use std::io::{self, BufRead, Read, Write};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;
const MAX_REPORT: u64 = 2 * 1024 * 1024;
const MAX_REQUEST: u64 = 128 * 1024;
const TOOL: &str = "explain_stream_check";
const INVALID: &str = "Choose a complete Cueframe or Isocast recording report in JSON format.";

fn read_summary(path: String) -> Result<String> {
    let file = File::open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file() || meta.len() > MAX_REPORT {
        return Err("Choose a regular JSON report up to 2 MiB.".into());
    }
    let mut buf = Vec::new();
    file.take(MAX_REPORT + 1).read_to_end(&mut buf)?;
    if buf.len() as u64 > MAX_REPORT {
        return Err("Report exceeds 2 MiB.".into());
    }
    let report = serde_json::from_slice(buf.strip_prefix(&[0xef, 0xbb, 0xbf]).unwrap_or(&buf))
        .map_err(|_| INVALID)?;
    summary(&report).ok_or_else(|| INVALID.into())
}

pub fn print(path: String) -> Result<()> {
    println!("{}", read_summary(path)?);
    Ok(())
}

pub(crate) fn summary(report: &Value) -> Option<String> {
    let mut lines = if report.get("schema").is_some() {
        preview(report)?
    } else {
        native(report.get("recording_report").unwrap_or(report))?
    };
    lines.push("If you have a clip, play it back and check motion, speech and lip sync. A local recording cannot verify a live broadcast.".into());
    Some(lines.join("\n"))
}

fn preview(r: &Value) -> Option<Vec<String>> {
    if r["schema"].as_u64()? != 1 {
        return None;
    }
    let (width, height) = (r["width"].as_u64()?, r["height"].as_u64()?);
    let seconds = r["seconds"].as_f64()?;
    let draws = r["draws"].as_u64()?;
    let missed = r["estimated_missed"].as_u64()?;
    let mic = r["mic_peak"].as_f64()?;
    let output = r["output_peak"].as_f64()?;
    let game = r["game_present"].as_bool()?;
    let audio = r["game_audio"].as_bool()?;
    if width == 0 || height == 0 || seconds <= 0.0 || mic < 0.0 || output < 0.0 {
        return None;
    }
    let mut out = vec![
        format!("Cueframe preview • {seconds:.1} s • {width} × {height}"),
        format!("{draws} preview frames drawn. About {missed} missed at a 30 fps target. This is a preview estimate only."),
    ];
    if let Some(count) = r.get("encoded_frames").filter(|v| !v.is_null()) {
        let frames = count.as_u64()?;
        out.push(format!("The video file contains {frames} frames."));
        if (frames as f64) < seconds * 28.5 {
            out.push("The file is below the target frame rate. Try 720p with the studio visible and repeat with moving video.".into());
        }
    }
    if r["hidden"] == true {
        out.push("The studio was hidden during this check. Keep it visible and repeat the test to rule out browser throttling.".into());
    }
    if r["interrupted"].as_bool()? {
        out.push(
            "Recording or relay was interrupted. Check that the clip plays to the end.".into(),
        );
    }
    if r["check"].as_bool()? && seconds < 29.5 {
        out.push("The check ended early. Run the full 30 seconds.".into());
    }
    if r["title_only_at_start"].as_bool()? {
        out.push("The check started on a title card. Choose Gameplay or Camera and move in view during the test.".into());
    }
    if r["changed"].as_bool()? {
        out.push(
            "A source changed during the take. Reconnect any missing devices and retest.".into(),
        );
    }
    if !r["mic_present"].as_bool()? {
        out.push("No microphone at the start. Add a mic if you plan to speak.".into());
    } else if mic < 0.012 {
        out.push("Very little mic sound detected. Check mute and input selection, then speak at your normal level.".into());
    }
    if game && !audio {
        out.push("No game audio input at the start. Share audio in the picker or select your capture card's audio device.".into());
    }
    if output < 0.01 {
        out.push(
            "Output was nearly silent. Check Output mute and choose a scene with sound.".into(),
        );
    } else if output >= 0.99 {
        out.push(
            "Output peaked near its limit. Lower Output a little and repeat your loudest phrase."
                .into(),
        );
    }
    if missed as f64 > seconds * 0.6 {
        out.push(
            "Preview fell behind. Keep the window visible, close heavy apps and try 720p.".into(),
        );
    }
    Some(out)
}

fn count(n: u64, label: &str) -> String {
    format!("{n} {label}{}", if n == 1 { "" } else { "s" })
}

fn native(r: &Value) -> Option<Vec<String>> {
    // Isocast v0.0.11 api::Report. Count each output independently, since one
    // dropped source frame may affect multiple files in the same take.
    let seconds = r["duration_seconds"].as_f64()?;
    let errors = r["errors"].as_array()?.len();
    let warnings = r["warnings"].as_array()?.len();
    let files = r["files"].as_array()?;
    if seconds < 0.0 {
        return None;
    }
    let mut out = vec![format!(
        "Isocast recording • {seconds:.1} s • {} • {} • {}",
        count(files.len() as u64, "file"),
        count(errors as u64, "error"),
        count(warnings as u64, "warning")
    )];
    if errors + warnings > 0 {
        out.push("Review the messages in Isocast before your next take.".into());
    }
    if files.is_empty() {
        out.push(
            "No output files reported. Check capture permissions and free disk space, then retry."
                .into(),
        );
        return Some(out);
    }
    if r.get("video_recovery").is_some_and(|v| !v.is_null()) {
        out.push("Video recovery was reported. Inspect the take for interrupted motion.".into());
    }
    let (mut failed, mut drops, mut audio_fault, mut has_audio) = (false, false, false, false);
    for (i, file) in files.iter().enumerate() {
        let frames = file["frames"].as_u64()?;
        let missed = file["dropped_frames"].as_u64()?;
        let gaps = file["audio_dropouts"].as_u64()?;
        let tracks = file["audio"].as_array()?.len();
        let stops = match file.get("audio_stops") {
            Some(v) => v.as_array()?.len(),
            None => 0,
        };
        failed |= frames == 0;
        drops |= missed > 0; // repeated_frames is already counted by Isocast.
        audio_fault |= gaps > 0 || stops > 0;
        has_audio |= tracks > 0;
        if i < 8 {
            out.push(format!(
                "Output {} • {} • {} • {} • {} • {}",
                i + 1,
                count(frames, "stored frame"),
                count(missed, "dropped frame"),
                count(tracks as u64, "audio track"),
                count(gaps, "audio dropout"),
                count(stops as u64, "audio stop")
            ));
        }
    }
    if files.len() > 8 {
        out.push("Showing the first eight outputs. Checks include all outputs.".into());
    }
    if failed {
        out.push("An output has no frames. Check its video input and capture permission.".into());
    }
    if drops {
        out.push("Recorded frames were lost. Retry with one output at 720p and add sources back one at a time.".into());
    }
    if !has_audio {
        out.push(
            "No audio tracks were recorded. Select a mic or game audio if sound was intended."
                .into(),
        );
    }
    if audio_fault {
        out.push(
            "Audio was interrupted. Reconnect your audio device and test one input at a time."
                .into(),
        );
    }
    if let (Some(measured), Some(needed)) = (
        r["disk"]["write_bytes_per_second"].as_f64(),
        r["disk"]["estimated_bytes_per_second"].as_f64(),
    ) {
        if measured > 0.0 && measured < needed {
            out.push(
                "Disk speed measured below the estimated recording rate. Try a faster local drive."
                    .into(),
            );
        }
    }
    Some(out)
}

fn error(id: &Value, code: i32, message: &str) -> Value {
    json!({"jsonrpc":"2.0","id":id,"error":{"code":code,"message":message}})
}

#[derive(Default)]
enum Phase {
    #[default]
    New,
    Starting,
    Ready,
}

fn dispatch(line: &[u8], phase: &mut Phase, text: &str) -> Option<Value> {
    let Ok(request) = serde_json::from_slice::<Value>(line) else {
        return Some(error(&Value::Null, -32700, "Parse error"));
    };
    let id = &request["id"];
    let Some(method) = request["method"].as_str() else {
        return Some(error(&Value::Null, -32600, "Invalid request"));
    };
    if request["jsonrpc"] != "2.0" {
        return Some(error(&Value::Null, -32600, "Invalid request"));
    }
    if request.get("id").is_none() {
        if method == "notifications/initialized" && matches!(phase, Phase::Starting) {
            *phase = Phase::Ready;
        }
        return None;
    }
    if !(id.is_string() || id.is_i64() || id.is_u64()) {
        return Some(error(&Value::Null, -32600, "Invalid request ID"));
    }
    let p = &request["params"];
    let result = match method {
        "ping" => json!({}),
        "initialize" if matches!(phase, Phase::New) => {
            let version = match p["protocolVersion"].as_str() {
                Some(v @ ("2024-11-05" | "2025-03-26" | "2025-06-18")) => v,
                Some(_) => "2025-11-25",
                None => return Some(error(id, -32602, "Missing protocol version")),
            };
            *phase = Phase::Starting;
            json!({
              "protocolVersion":version,
              "capabilities":{"tools":{"listChanged":false}},
              "serverInfo":{"name":"cueframe-check","version":env!("CARGO_PKG_VERSION")}
            })
        }
        _ if !matches!(phase, Phase::Ready) => return Some(error(id, -32002, "Initialize first")),
        "tools/list" => json!({"tools":[{
            "name":TOOL,
            "description":"Explain the selected local recording check and suggest fixes. Only measured counters and predefined guidance are returned. No device control.",
            "inputSchema":{"type":"object","properties":{},"additionalProperties":false},
            "annotations":{"readOnlyHint":true,"destructiveHint":false,"openWorldHint":false,"idempotentHint":true}
        }]}),
        "tools/call" => {
            if p["name"] != TOOL
                || p.get("arguments")
                    .is_some_and(|args| !args.as_object().is_some_and(|o| o.is_empty()))
            {
                return Some(error(
                    id,
                    -32602,
                    "Expected explain_stream_check with no arguments",
                ));
            }
            json!({"content":[{"type":"text","text":text}],"isError":false})
        }
        _ => return Some(error(id, -32601, "Method not found")),
    };
    Some(json!({"jsonrpc":"2.0","id":id,"result":result}))
}

pub fn mcp(path: String) -> Result<()> {
    let text = read_summary(path)?;
    let (mut input, mut output) = (io::stdin().lock(), io::stdout().lock());
    let mut phase = Phase::New;
    let mut line = Vec::new();
    loop {
        line.clear();
        let n = input
            .by_ref()
            .take(MAX_REQUEST + 1)
            .read_until(b'\n', &mut line)?;
        if n == 0 {
            return Ok(());
        }
        if n as u64 > MAX_REQUEST {
            return Err("MCP request exceeds 128 KiB.".into());
        }
        if let Some(reply) = dispatch(&line, &mut phase, &text) {
            writeln!(output, "{reply}")?;
            output.flush()?;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check() -> Value {
        json!({
            "schema":1,"seconds":30,"width":1280,"height":720,"draws":899,"estimated_missed":1,
            "mic_present":true,"game_present":true,"game_audio":true,"mic_peak":0.42,
            "output_peak":0.83,"title_only_at_start":false,"changed":false,
            "interrupted":false,"check":true,"secret":"PRIVATE"
        })
    }

    #[test]
    fn preview_reports_estimates_and_actionable_audio_advice() {
        let mut r = check();
        let good = summary(&r).unwrap();
        assert!(good.contains("About 1 missed"));
        assert!(!good.contains("PRIVATE") && !good.contains("fell behind"));
        r["game_audio"] = json!(false);
        r["mic_peak"] = json!(0);
        r["output_peak"] = json!(0);
        r["estimated_missed"] = json!(120);
        r["draws"] = json!(780);
        let s = summary(&r).unwrap();
        for message in [
            "mic sound",
            "game audio input",
            "nearly silent",
            "fell behind",
        ] {
            assert!(s.contains(message));
        }
    }

    #[test]
    fn encoded_frame_count_is_independent_of_preview_estimate() {
        let mut r = check();
        r["encoded_frames"] = Value::Null;
        assert!(!summary(&r).unwrap().contains("file contains"));
        r["encoded_frames"] = json!(651);
        let s = summary(&r).unwrap();
        assert!(s.contains("651 frames"));
        assert!(s.contains("below the target"));
        assert!(!s.contains("fell behind"));
    }

    #[test]
    fn preview_cautions_on_early_stop_and_peaks() {
        let mut r = check();
        r["seconds"] = json!(10.3);
        r["draws"] = json!(309);
        r["output_peak"] = json!(1.02);
        r["interrupted"] = json!(true);
        r["title_only_at_start"] = json!(true);
        let s = summary(&r).unwrap();
        for message in ["ended early", "interrupted", "Lower Output", "title card"] {
            assert!(s.contains(message));
        }
    }

    #[test]
    fn native_counts_drops_once_per_output_and_excludes_untrusted_strings() {
        let r = json!({
           "duration_seconds":30, "warnings":["PRIVATE"], "errors":["PRIVATE"],
           "folder":"PRIVATE", "disk":{"write_bytes_per_second":1000,"estimated_bytes_per_second":2000},
           "files":[
              {"audio":["PRIVATE"],"source":"PRIVATE","frames":898,"dropped_frames":3,"repeated_frames":1,"audio_dropouts":2,"audio_stops":[{"reason":"PRIVATE"}]},
              {"audio":[],"frames":900,"dropped_frames":0,"audio_dropouts":0}
           ]
        });
        let s = summary(&r).unwrap();
        assert_eq!(s, summary(&json!({"recording_report":r})).unwrap());
        assert!(!s.contains("PRIVATE") && !s.contains("4 dropped"));
        for phrase in [
            "3 dropped",
            "1 audio stop",
            "Output 2",
            "Disk speed",
            "Audio was interrupted",
        ] {
            assert!(s.contains(phrase));
        }
    }

    #[test]
    fn malformed_or_unknown_reports_are_never_treated_as_good() {
        assert!(summary(&json!({})).is_none());
        let mut r = check();
        r["schema"] = json!(9);
        assert!(summary(&r).is_none());
        r["schema"] = json!(1);
        r["estimated_missed"] = json!("private");
        assert!(summary(&r).is_none());
        assert!(
            summary(&json!({"duration_seconds":1,"files":[{}],"warnings":[],"errors":[]}))
                .is_none()
        );
    }

    #[test]
    fn mcp_exposes_only_read_only_tool_after_init() {
        let mut phase = Phase::New;
        let mut call = |req: Value| {
            dispatch(
                &serde_json::to_vec(&req).unwrap(),
                &mut phase,
                "Test summary",
            )
        };
        let list = json!({"jsonrpc":"2.0","id":"id","method":"tools/list"});
        assert_eq!(call(list.clone()).unwrap()["error"]["code"], -32002);
        let init = json!({"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18"}});
        assert_eq!(
            call(init).unwrap()["result"]["protocolVersion"],
            "2025-06-18"
        );
        assert!(call(json!({"jsonrpc":"2.0","method":"notifications/initialized"})).is_none());
        let response = call(list).unwrap();
        assert_eq!(response["id"], "id");
        let tools = response["result"]["tools"].as_array().unwrap();
        assert_eq!(tools.len(), 1);
        assert_eq!(tools[0]["annotations"]["readOnlyHint"], true);
        let mut tool = json!({"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":TOOL,"arguments":{}}});
        assert_eq!(
            call(tool.clone()).unwrap()["result"]["content"][0]["text"],
            "Test summary"
        );
        tool["params"]["arguments"] = json!({"path":"PRIVATE"});
        let rejected = call(tool.clone()).unwrap();
        assert_eq!(rejected["error"]["code"], -32602);
        assert!(!rejected.to_string().contains("PRIVATE"));
        tool["params"] = json!({"name":"start_stream"});
        assert_eq!(call(tool).unwrap()["error"]["code"], -32602);
    }
}
