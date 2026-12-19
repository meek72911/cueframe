use std::{env, path::PathBuf, process::Command};
fn main() {
    println!("cargo:rerun-if-changed=assets/cueframe.rc");
    println!("cargo:rerun-if-changed=assets/icon.ico");
    let target = env::var("TARGET").unwrap();
    if !target.contains("windows") {
        return;
    }
    let microsoft = target.ends_with("msvc");
    let mut out = PathBuf::from(env::var("OUT_DIR").unwrap());
    out.push(if microsoft {
        "resources.res"
    } else {
        "resources.o"
    });
    let status = if microsoft {
        Command::new("rc.exe")
            .arg("/nologo")
            .arg("/fo")
            .arg(&out)
            .arg("assets/cueframe.rc")
            .status()
    } else {
        let tool = if cfg!(windows) {
            "windres"
        } else {
            "x86_64-w64-mingw32-windres"
        };
        Command::new(tool)
            .args(["-i", "assets/cueframe.rc", "-O", "coff", "-o"])
            .arg(&out)
            .status()
    };
    assert!(status
        .expect("Install a Windows SDK resource compiler")
        .success());
    println!("cargo:rustc-link-arg-bin=cueframe={}", out.display());
}
