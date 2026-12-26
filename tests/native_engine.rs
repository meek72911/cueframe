//! Native smoke tests using a CLI double. To also validate all setups with
//! upstream, set ISOCAST_TEST_BIN to the absolute path of Isocast v0.0.11.
//! Set ISOCAST_TEST_RECORD=1 as well to exercise the real encoder on moving
//! color bars for three seconds. This opens no microphones, cameras or displays.
#[path = "../src/native.rs"]
mod native;
use serde_json::json;
use std::{
    fs,
    path::{Path, PathBuf},
};
static TEST_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());
fn sandbox() -> PathBuf {
    let mut nonce = [0; 8];
    getrandom::fill(&mut nonce).unwrap();
    let folder =
        std::env::temp_dir().join(format!("cueframe-native-{}", u64::from_le_bytes(nonce)));
    fs::create_dir(&folder).unwrap();
    folder.canonicalize().unwrap()
}
#[test]
fn upstream_validation() {
    let Ok(exe) = std::env::var("ISOCAST_TEST_BIN") else {
        return;
    };
    let _guard = TEST_LOCK.lock().unwrap();
    let folder = sandbox();
    for options in [
        json!({"composite":true,"test_pattern":true}),
        json!({"composite":true,"test_pattern":true,"height":360}),
        json!({"composite":false,"test_pattern":true,"height":720,"iso":true}),
        json!({"composite":true,"height":1080,"camera":"Facecam","mic":true,"mic_offset_ms":-100,"duck":true,"system_audio":true,"iso":true,"corner":"tl"}),
        json!({"composite":true,"primary_camera":"Capture Card","audio_input":"Card Audio","mic":true,"mic_id":"Microphone","duck":true,"camera":"USB camera"}),
        json!({"display":"primary","mic":true,"system_audio":true}),
        json!({"composite":true,"window_id":101,"window_app":"scrcpy","window_title":"iQOO 15R","camera":"USB camera"}),
        json!({"composite":true,"window_id":101,"window_app":r"C:\Tools\scrcpy.exe","window_title":"iQOO 15R"}),
    ] {
        let result = native::run(Path::new(&exe), &folder, "validate", &options).unwrap();
        assert_eq!(result["valid"], true, "{options}: {result}");
    }
    if std::env::var("ISOCAST_TEST_RECORD").as_deref() == Ok("1") {
        let result = native::run(
            Path::new(&exe),
            &folder,
            "check",
            &json!({"composite":true, "test_pattern":true, "duration_seconds":3}),
        )
        .unwrap();
        let file = &result["files"][0];
        assert_eq!(result["errors"], 0, "{result}");
        assert!(file["frames"].as_u64().unwrap() > 0);
        assert_eq!(file["audio_tracks"], 0);
        let bytes = fs::read(file["path"].as_str().unwrap()).unwrap();
        assert_eq!(&bytes[4..8], b"ftyp");
        assert!(Path::new(result["report_path"].as_str().unwrap()).is_file());
        // Foreground record registers the output location with Isocast.
        // Preserve this run so its media can be inspected manually.
        eprintln!("Synthetic recording saved in {}", folder.display());
    } else {
        fs::remove_dir(folder).unwrap();
    }
}

#[cfg(unix)]
#[test]
fn local_cli_contract() {
    use std::os::unix::fs::PermissionsExt;
    let _guard = TEST_LOCK.lock().unwrap();
    let folder = sandbox();
    let fake = folder.join("fake-cli");
    fs::write(&fake, include_bytes!("native_fake.py")).unwrap();
    fs::set_permissions(&fake, fs::Permissions::from_mode(0o700)).unwrap();
    let call =
        |action: &str, options: serde_json::Value| native::run(&fake, &folder, action, &options);
    assert!(call("start", json!({})).is_err());
    for options in [
        json!({"duration_seconds":301}),
        json!({"duration_seconds":0}),
        json!({"duration_seconds":"30"}),
        json!({"height":2160}),
        json!({"mic":"yes"}),
        json!({"mic_offset_ms":600}),
        json!({"primary_camera":"usb","camera":"usb"}),
        json!({"system_audio":true,"audio_input":"same"}),
        json!({"display":"abc\n--source camera"}),
        json!({"mic":true,"audio_input":"mic"}),
        json!({"camera":"old-camera-id"}),
        json!({"mic":true,"mic_id":"old-mic-id"}),
        json!({"display":"main","primary_camera":"usb"}),
        json!({"window_id":31,"window_app":"scrcpy"}),
        json!({"window_app":"","window_title":""}),
        json!({"window_id":31,"window_title":"Phone","window_app":"scrcpy","display":"panel"}),
        json!({"window_id":32,"window_title":"Phone","window_app":"scrcpy"}),
        json!({"window_id":31,"window_title":"phone","window_app":"scrcpy"}),
        json!({"window_id":31,"window_title":"Phone","window_app":"wrong"}),
        json!({"window_id":33,"window_title":"Notes","window_app":"Editor"}),
    ] {
        assert!(call("check", options).is_err())
    }
    let d = call("devices", json!({})).unwrap();
    assert!(d.get("windows").is_none());
    let windows = call("windows", json!({})).unwrap();
    assert_eq!(windows["windows"].as_array().unwrap().len(), 3);
    assert_eq!(windows["windows"][0]["id"], 31);
    assert!(!windows.to_string().contains("scrcpy.exe"));
    let window = call(
        "preset",
        json!({"composite":true,"window_id":31,"window_app":"scrcpy","window_title":"Phone"}),
    )
    .unwrap();
    let path = Path::new(window["path"].as_str().unwrap());
    let plan: serde_json::Value = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    assert_eq!(plan["sources"][0]["kind"], "window");
    assert_eq!(plan["sources"][0]["title"], "Phone");
    assert_eq!(plan["sources"][0]["app"], r"C:\Tools\scrcpy.exe");
    assert!(!plan.to_string().contains("display"));
    fs::remove_file(path).unwrap();
    assert_eq!(d["cameras"][0]["id"], "usb");
    let doctor = call("doctor", json!({})).unwrap();
    assert_eq!(doctor["graphics_adapter"], "GPU 0");
    assert_eq!(doctor["checks"][0]["status"], "problem");
    let status = call("status", json!({})).unwrap();
    assert_eq!(status["encoders"][0]["adapter"], "GPU 1");
    assert_eq!(status["replay"]["buffered_seconds"], 21.1);
    for result in [d, doctor, status] {
        assert!(!result.to_string().contains("private"))
    }

    let preset = call(
        "preset",
        json!({"test_pattern":true,"camera":"usb","corner":"tr","height":1080,
        "composite":true,"iso":true,"mic":true,"mic_offset_ms":85,"duck":true,"system_audio":true,
        "stream":{"url":"must-never-appear"}}),
    )
    .unwrap();
    let path = Path::new(preset["path"].as_str().unwrap());
    let plan: serde_json::Value = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    assert_eq!(plan["scenes"].as_array().unwrap().len(), 3);
    assert_eq!(plan["sources"][0]["kind"], "test_pattern");
    assert_eq!(plan["sources"][2]["audio"]["offset_ms"], 85);
    assert_eq!(
        plan["sources"][3]["audio_filters"][0]["sidechain_source"],
        "voice"
    );
    assert_eq!(plan["scenes"][0]["items"][1]["rect"]["x"], 1404);
    assert_eq!(plan["scenes"][0]["items"][1]["rect"]["y"], 36);
    assert!(!plan.to_string().contains("must-never-appear"));
    let ok = call("check", json!({"composite":true,"mic":true})).unwrap();
    assert_eq!(ok["ok"], true);
    assert_eq!(ok["duration_seconds"], 30.);
    assert_eq!(ok["files"][0]["mp4_headers_ok"],true);
    let report = Path::new(ok["report_path"].as_str().unwrap());
    let saved = fs::read(report).unwrap();
    let err = call(
        "check",
        json!({"composite":true,"mic":true,"duration_seconds":2}),
    )
    .unwrap();
    assert_eq!(err["ok"], false);
    assert_eq!(err["errors"], 1);
    assert_eq!(err["dropped_frames"], 3);
    assert_eq!(err["audio_dropouts"], 1);
    assert!(Path::new(err["report_path"].as_str().unwrap()).is_file());
    assert_ne!(err["report_path"], ok["report_path"]);
    assert_eq!(fs::read(report).unwrap(), saved);
    assert!(!err.to_string().contains("private"));
    let missing = call("check", json!({"composite":true,"duration_seconds":4})).unwrap();
    assert_eq!(missing["files"][0]["exists"], false);
    assert_eq!(missing["ok"], false);
    let fault = call("check", json!({"composite":true,"duration_seconds":5})).unwrap_err();
    assert!(fault.contains("camera") && !fault.contains("private"));
    let partial = call("check", json!({"composite":true,"duration_seconds":6})).unwrap();
    assert_eq!(partial["metrics_incomplete"], true);
    assert_eq!(partial["files"][0]["exists"], true);
    assert_eq!(partial["ok"], false);
    let interrupted = call("check", json!({"composite":true,"duration_seconds":7})).unwrap();
    assert_eq!(interrupted["audio_stops"], 1);
    assert_eq!(interrupted["ok"], false);
    assert!(!interrupted.to_string().contains("private"));
    let duplicate = call(
        "check",
        json!({"composite":true,"iso":true,"duration_seconds":8}),
    )
    .unwrap();
    assert_eq!(duplicate["ok"], false);
    let short = call("check", json!({"composite":true,"duration_seconds":9})).unwrap();
    assert_eq!(short["ok"], false);
    let camera=call("check",json!({"composite":true,"primary_camera":"usb","duration_seconds":10,"mic":true,"audio_input":"card-audio"})).unwrap();
    assert_eq!(camera["ok"], false);
    // Upstream reports successful nonzero frames even if the MP4 is unfinished.
    // The fixture has structural headers only; production Windows CI decodes real media.
    let trace = call("check",json!({"composite":true,"duration_seconds":11})).unwrap();
    assert_eq!(trace["files"][0]["exists"],true);
    assert_eq!(trace["files"][0]["mp4_headers_ok"],false);
    assert_eq!(trace["ok"],false);
    assert!(Path::new(trace["files"][0]["path"].as_str().unwrap()).is_file());
    let duplicated = call("check",json!({"composite":true,"duration_seconds":12})).unwrap();
    assert_eq!(duplicated["ok"],false);
    let truncated = call("check",json!({"composite":true,"duration_seconds":13})).unwrap();
    assert_eq!(truncated["ok"],false);
    assert_eq!(truncated["files"][0]["mp4_headers_ok"],false);
    assert_eq!(folder.read_dir().unwrap().count(), 3);
    fs::remove_dir_all(folder).unwrap();
}
