//! Run the shipping CLI from a local test client. No model or network required.
use serde_json::{json, Value};
use std::{
    fs,
    io::Write,
    process::{Command, Stdio},
};

#[test]
fn stdio_matches_the_cli_and_never_returns_device_labels() {
    let path = std::env::temp_dir().join(format!(
        "cueframe-mcp-{}-{}.json",
        std::process::id(),
        getrandom::u64().unwrap()
    ));
    let entry = json!({"duration_seconds":30.0,"files":[
        {"frames":900,"audio":["PRIVATE"],"audio_dropouts":1,"dropped_frames":0}
    ],"warnings":["PRIVATE"],"errors":[]});
    fs::File::create_new(&path)
        .unwrap()
        .write_all(entry.to_string().as_bytes())
        .unwrap();
    let app = env!("CARGO_BIN_EXE_cueframe");
    let cli = Command::new(app).arg("check").arg(&path).output().unwrap();
    let mut child = Command::new(app)
        .arg("mcp")
        .arg(&path)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut input = child.stdin.take().unwrap();
    writeln!(input, "invalid").unwrap();
    for rpc in [
        json!({"jsonrpc":"2.0","method":"initialize","id":1,"params":{"capabilities":{},"clientInfo":{"name":"test","version":"1"},"protocolVersion":"2025-11-25"}}),
        json!({"jsonrpc":"2.0","method":"notifications/initialized"}),
        json!({"jsonrpc":"2.0","method":"ping","id":2}),
        json!({"jsonrpc":"2.0","method":"tools/call","id":3,"params":{"name":"explain_stream_check"}}),
    ] {
        writeln!(input, "{rpc}").unwrap();
    }
    drop(input);
    let out = child.wait_with_output().unwrap();
    fs::remove_file(path).unwrap();
    assert!(cli.status.success() && out.status.success());
    let text = String::from_utf8(out.stdout).unwrap();
    assert!(!text.contains("PRIVATE"));
    let responses: Vec<Value> = text
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect();
    assert_eq!(responses.len(), 4);
    assert_eq!(responses[0]["error"]["code"], -32700);
    assert_eq!(responses[1]["result"]["protocolVersion"], "2025-11-25");
    assert_eq!(responses[2]["result"], json!({}));
    let summary = String::from_utf8(cli.stdout).unwrap();
    assert!(summary.contains("1 audio dropout"));
    assert_eq!(responses[3]["result"]["content"][0]["text"], summary.trim());
}
