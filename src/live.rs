//! Allowlisted controls for Isocast's **existing local program**. No stream
//! configuration, secrets, or implicit fan-out. The rehearsal is independent.
//! Protocol reference: Isocast 0.0.11, api::{Live, Streaming, Status}, replay.
use crate::native;
use serde_json::{json, Value};
use std::{
    hash::{BuildHasher, RandomState},
    path::Path,
    sync::{Mutex, OnceLock},
};

type Reply = Result<Value, String>;
const INVALID: &str = "Unexpected Isocast response. Refresh the native controls.";
const STATUS: &[&str] = &["stream", "status", "--canvas", "main"];
static CHANGE: Mutex<()> = Mutex::new(());
static ENDPOINTS: OnceLock<RandomState> = OnceLock::new();

pub fn run(exe: &Path, action: &str, input: &Value) -> Reply {
    // Don't queue commands that could go stale while a start is pending.
    let _lock = match action {
        "stream_status" | "stream_stop" | "scenes" | "replay_status" => None,
        _ => Some(
            CHANGE
                .try_lock()
                .map_err(|_| "Another live control is busy. Refresh and try again.")?,
        ),
    };
    dispatch(action, input, |args| {
        // command forces --engine local; invoke appends --json and limits output.
        let mut cmd = native::command(exe)?;
        cmd.args(args);
        let advice = match args[0] {
            "marker" => "Check that a native recording is running before adding a marker.",
            "replay" => "Check replay settings, available memory and recording space in Isocast.",
            "stream" => {
                "Stream status unverified. Check the destination in Isocast before retrying."
            }
            _ => "Open Isocast and check the current scene collection.",
        };
        let timeout = if args == STATUS { 5 } else { 30 };
        let (data, success) = native::invoke(cmd, timeout).map_err(|_| advice)?;
        // Isocast stream commands return nonzero if ANY destination failed,
        // including when our chosen target succeeded and another one failed.
        let has_stream_status = args[0] == "stream" && data["state"].is_string();
        if !success && !has_stream_status {
            return Err(advice.into());
        }
        Ok(data)
    })
}

// Same character set as Isocast's setup IDs. Never interpret an ID as a flag.
fn valid_id(s: &str) -> bool {
    (1..=256).contains(&s.len())
        && !s.starts_with('-')
        && s.bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
}

fn requested(v: &Value) -> Result<&str, String> {
    v["id"]
        .as_str()
        .filter(|id| valid_id(id))
        .ok_or_else(|| "Choose a valid ID from the current list.".into())
}

fn main_canvas(v: &Value) -> bool {
    v.get("canvas").is_none_or(|canvas| canvas == "main")
}

fn destination(d: &Value) -> Reply {
    if !main_canvas(d) {
        return Err(INVALID.into());
    }
    let id = d["id"].as_str().filter(|id| valid_id(id)).ok_or(INVALID)?;
    let name = match d["service"].as_str() {
        Some("twitch") => "Twitch",
        Some("youtube") => "YouTube",
        Some("kick") => "Kick",
        Some("facebook") => "Facebook",
        Some("custom") => "Custom",
        _ => return Err(INVALID.into()),
    };
    let state = d["state"]
        .as_str()
        .filter(|s| {
            matches!(
                *s,
                "live" | "connecting" | "reconnecting" | "offline" | "failed"
            )
        })
        .ok_or(INVALID)?;
    let enabled = d["enabled"].as_bool().ok_or(INVALID)?;
    let key = d["key_set"].as_bool().ok_or(INVALID)?;
    let ready = enabled
        && key
        && d["key_problem"].is_null()
        && d["server"]
            .as_str()
            .is_some_and(|s| s.starts_with("rtmp://") || s.starts_with("rtmps://"))
        && matches!(state, "offline" | "failed");
    // Only compare endpoints across snapshots in one Cueframe process. The
    // actual channel behind a service key is not exposed by Isocast.
    let route = ENDPOINTS.get_or_init(RandomState::new).hash_one((
        name,
        id,
        d["server"].as_str().unwrap_or(""),
    ));
    let mut result = json!({"id":id,"name":name,"state":state,"enabled":enabled,"key_set":key,"ready":ready,
            "endpoint":format!("{route:016x}"), "bitrate_warning":d["bitrate_warning"].is_string()});
    for field in [
        "video_kbps",
        "total_kbps",
        "dropped_frames",
        "outage_frames",
        "reconnects",
        "elapsed_seconds",
        "audio_dropouts",
        "congestion",
        "outage_seconds",
    ] {
        result[field] = if d[field].is_number() {
            d[field].clone()
        } else {
            json!(0)
        };
    }
    Ok(result)
}

fn streams(data: &Value) -> Reply {
    if data.is_null() {
        return Ok(json!({"destinations":[]}));
    }
    // The first item is flattened into the response, then repeated in
    // destinations. A legacy single-output response has only the former.
    let list = match data.get("destinations") {
        Some(Value::Array(xs)) if !xs.is_empty() => xs.as_slice(),
        None | Some(Value::Array(_)) => std::slice::from_ref(data),
        _ => return Err(INVALID.into()),
    };
    let mut sanitized = Vec::new();
    for entry in list {
        let clean = destination(entry)?;
        if sanitized.iter().any(|v: &Value| v["id"] == clean["id"]) {
            return Err(INVALID.into());
        }
        sanitized.push(clean);
    }
    Ok(json!({"destinations":sanitized}))
}

fn find<'a>(data: &'a Value, key: &str, id: &str) -> Result<&'a Value, String> {
    data[key]
        .as_array()
        .and_then(|rows| rows.iter().find(|v| v["id"] == id))
        .ok_or_else(|| "The selection changed. Refresh the native controls.".into())
}

fn scenes(data: &Value) -> Reply {
    let mut scenes = Vec::new();
    if let Some(items) = data["setup"]["scenes"].as_array() {
        for row in items {
            let id = requested(row)?;
            let name = row["name"]
                .as_str()
                .filter(|s| {
                    !s.trim().is_empty()
                        && s.len() <= 160
                        && !s.contains("://")
                        && !s.chars().any(char::is_control)
                })
                .unwrap_or(id);
            scenes.push(json!({"id":id,"name":name}));
        }
    }
    Ok(json!({"scenes":scenes,"active":null}))
}

fn replay(data: &Value) -> Reply {
    if data.is_null() {
        return Ok(json!({"state":"off","seconds":0,"buffered_seconds":0,"dropped_frames":0}));
    }
    if !main_canvas(data) {
        return Err(INVALID.into());
    }
    let state = data["state"]
        .as_str()
        .filter(|s| matches!(*s, "off" | "running" | "failed"))
        .ok_or(INVALID)?;
    Ok(
        json!({"state":state,"seconds":data["seconds"].as_u64().unwrap_or(0),
        "buffered_seconds":data["buffered_seconds"].as_f64().unwrap_or(0.0),
        "dropped_frames":data["dropped_frames"].as_u64().unwrap_or(0)}),
    )
}

fn dispatch(action: &str, input: &Value, mut call: impl FnMut(&[&str]) -> Reply) -> Reply {
    if !input.is_object() || !main_canvas(input) {
        return Err("Choose the main canvas.".into());
    }
    match action {
        "stream_status" => streams(&call(STATUS)?),
        "stream_start" | "stream_stop" => {
            if input["confirm"] != true {
                return Err("Confirm the selected destination first.".into());
            }
            let id = requested(input)?;
            let current = streams(&call(STATUS)?)?;
            let d = find(&current, "destinations", id)?;
            if input.get("name").is_some_and(|s| s != &d["name"]) {
                return Err("The service changed. Check the destination again.".into());
            }
            let start = action == "stream_start";
            if start
                && input
                    .get("endpoint")
                    .is_some_and(|key| key != &d["endpoint"])
            {
                return Err("The destination server changed. Refresh the desk and confirm the channel again.".into());
            }
            if start && d["ready"] != true {
                return Err("Check the destination, stream key and status in Isocast.".into());
            }
            if !start && matches!(d["state"].as_str(), Some("offline" | "failed")) {
                return Err("That destination is no longer streaming.".into());
            }
            let reply = streams(&call(&[
                "stream",
                if start { "start" } else { "stop" },
                "--canvas",
                "main",
                "--only",
                id,
            ])?)?;
            let selected = find(&reply, "destinations", id)?;
            if start
                && !matches!(
                    selected["state"].as_str(),
                    Some("live" | "connecting" | "reconnecting")
                )
            {
                return Err(
                    "Could not start that stream. Check the service and stream key in Isocast."
                        .into(),
                );
            }
            if !start && !matches!(selected["state"].as_str(), Some("offline" | "failed")) {
                return Err("Stream may still be live. Check Isocast now.".into());
            }
            Ok(reply)
        }
        "scenes" => {
            let mut result = scenes(&call(&["get"])?)?;
            let status = call(&["status"])?;
            if let Some(id) = status["scene"]
                .as_str()
                .filter(|s| find(&result, "scenes", s).is_ok())
            {
                result["active"] = json!(id);
            }
            Ok(result)
        }
        "scene" => {
            let id = requested(input)?;
            let mut args = vec!["scene", id, "--canvas", "main"];
            match input["transition"].as_str() {
                Some("cut") => args.push("--cut"),
                Some("fade") => args.extend(["--fade", "300"]),
                _ => return Err("Choose cut or fade.".into()),
            }
            find(&scenes(&call(&["get"])?)?, "scenes", id)?;
            let result = call(&args)?;
            if result["scene"] != id || !main_canvas(&result) {
                return Err(INVALID.into());
            }
            Ok(json!({"active":id}))
        }
        "replay_status" | "replay_start" | "replay_stop" => {
            let op = match action {
                "replay_start" => "start",
                "replay_stop" => "stop",
                _ => "status",
            };
            let r = call(&["replay", op, "--canvas", "main"])?;
            if op != "status" && r.is_null() {
                return Err(INVALID.into());
            }
            replay(&r)
        }
        "replay_save" => {
            let r = call(&["replay", "save", "--canvas", "main"])?;
            if !main_canvas(&r) {
                return Err(INVALID.into());
            }
            let seconds = r["seconds"].as_f64().ok_or(INVALID)?;
            let frames = r["frames"].as_u64().ok_or(INVALID)?;
            Ok(json!({"saved":true,"seconds":seconds,"frames":frames}))
        }
        "marker" => {
            let label = input["label"]
                .as_str()
                .map(str::trim)
                .filter(|s| {
                    !s.is_empty()
                        && !s.starts_with('-')
                        && s.len() <= 256
                        && !s.chars().any(char::is_control)
                })
                .ok_or("Enter a short marker label.")?;
            let result = call(&["marker", label])?;
            if result["label"] != label {
                return Err(INVALID.into());
            }
            Ok(json!({"marked":true}))
        }
        _ => Err("Unknown live control.".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn state(state: &str) -> Value {
        json!({"id":"main","state":state,"service":"youtube","enabled":true,"key_set":true,
            "server":"rtmps://private.example.com/live","last_error":"PRIVATE","dropped_frames":4,
            "reconnects":2,"outage_frames":3, "total_kbps":3123.9})
    }

    #[test]
    fn no_default_fanout_and_no_cli_options() {
        for input in [
            json!({}),
            json!({"id":"main"}),
            json!({"id":"main","confirm":"true"}),
            json!({"id":"","confirm":true}),
            json!({"id":"--engine","confirm":true}),
            json!({"id":"main","confirm":true,"canvas":"vertical"}),
        ] {
            for op in ["stream_start", "stream_stop"] {
                assert!(dispatch(op, &input, |_| panic!("must not invoke")).is_err());
            }
        }
        assert!(dispatch("stream_key", &json!({}), |_| panic!()).is_err());
        assert!(dispatch("marker", &json!({"label":"--help"}), |_| panic!()).is_err());
    }

    #[test]
    fn reject_stale_disabled_or_unsafe_targets() {
        for (k, v) in [
            ("id", json!("other")),
            ("service", json!("kick")),
            ("enabled", json!(false)),
            ("key_set", json!(false)),
            ("server", json!("")),
            ("state", json!("live")),
            ("canvas", json!("vertical")),
            ("key_problem", json!("private")),
        ] {
            let mut result = state("offline");
            result[k] = v;
            assert!(dispatch(
                "stream_start",
                &json!({"id":"main","name":"YouTube","confirm":true}),
                |args| {
                    assert_eq!(args, STATUS);
                    Ok(result.clone())
                }
            )
            .is_err());
        }
    }

    #[test]
    fn changing_a_server_invalidates_a_pending_start() {
        let old = state("offline");
        let prev = destination(&old).unwrap();
        assert_eq!(prev["endpoint"], destination(&old).unwrap()["endpoint"]);
        let mut next = old.clone();
        next["server"] = json!("rtmps://other.invalid/secret");
        let input =
            json!({"id":"main","name":"YouTube","confirm":true,"endpoint":prev["endpoint"]});
        let err = dispatch("stream_start", &input, |args| {
            assert_eq!(args, STATUS);
            Ok(next.clone())
        })
        .unwrap_err();
        assert!(err.contains("server changed"));
        assert!(!err.contains("secret"));
    }

    #[test]
    fn target_one_main_destination_without_secrets() {
        for (op, verb, before, after) in [
            ("stream_start", "start", "offline", "live"),
            ("stream_stop", "stop", "live", "offline"),
        ] {
            let mut calls = 0;
            let result = dispatch(
                op,
                &json!({"id":"chosen","name":"YouTube","confirm":true}),
                |args| {
                    calls += 1;
                    let next = if calls == 1 {
                        assert_eq!(args, STATUS);
                        before
                    } else {
                        assert_eq!(
                            args,
                            ["stream", verb, "--canvas", "main", "--only", "chosen"]
                        );
                        after
                    };
                    let mut d = state(next);
                    d["id"] = json!("chosen");
                    Ok(json!({"destinations":[state("failed"),d]}))
                },
            )
            .unwrap();
            assert_eq!(calls, 2);
            assert!(!result.to_string().to_lowercase().contains("private"));
            let d = &result["destinations"][1];
            assert_eq!(d["state"], after);
            assert_eq!(d["dropped_frames"], 4);
            assert_eq!(d["outage_frames"], 3);
            assert_eq!(d["reconnects"], 2);
            assert_eq!(d["total_kbps"], 3123.9);
        }
    }

    #[test]
    fn scene_controls_reject_unknown_ids_and_strip_configuration() {
        let current = json!({"setup":{"scenes":[{"id":"face","name":"Camera","items":["PRIVATE"]},{"id":"game"}],
            "stream":{"server":"PRIVATE"}}});
        let list = dispatch("scenes", &json!({}), |args| {
            if args == ["get"] {
                Ok(current.clone())
            } else {
                Ok(json!({"scene":"game"}))
            }
        })
        .unwrap();
        assert_eq!(list["active"], "game");
        assert!(!list.to_string().contains("PRIVATE"));
        for transition in ["cut", "fade"] {
            let out = dispatch(
                "scene",
                &json!({"id":"face","transition":transition}),
                |args| {
                    if args == ["get"] {
                        return Ok(current.clone());
                    }
                    assert!(args.contains(&"face"));
                    assert!(args.contains(&"main"));
                    assert!(args.contains(&format!("--{transition}").as_str()));
                    Ok(json!({"scene":"face"}))
                },
            )
            .unwrap();
            assert_eq!(out["active"], "face");
        }
        assert!(dispatch(
            "scene",
            &json!({"id":"unknown","transition":"cut"}),
            |args| {
                assert_eq!(args, ["get"]);
                Ok(current.clone())
            }
        )
        .is_err());
    }

    #[test]
    fn replays_and_markers_never_return_paths() {
        assert_eq!(
            dispatch("replay_status", &json!({}), |_| Ok(Value::Null)).unwrap()["state"],
            "off"
        );
        let save = dispatch("replay_save", &json!({}), |_| {
            Ok(json!({"path":"PRIVATE","frames":500,"seconds":17.0}))
        })
        .unwrap();
        assert_eq!(save, json!({"saved":true,"frames":500,"seconds":17.0}));
        let marked = dispatch("marker", &json!({"label":"Finish"}), |args| {
            assert_eq!(args, ["marker", "Finish"]);
            Ok(json!({"label":"Finish","take":2}))
        })
        .unwrap();
        assert_eq!(marked, json!({"marked":true}));
    }
}
