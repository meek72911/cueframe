# Build and test

Cueframe is a separate Rust application layered over the Isocast 0.0.11 command-line interface. The upstream source pin in .gitmodules is e2b4f98f16521af163c8bbb1a74068e1f086d6f9. Shipping executables are extracted from the matching official Windows release. No upstream patch is required. The Rust recorder is a separate process. Quick studio uses browser media APIs independently.

## Rust and packaging

Use Rust 1.90 or compatible. On a Windows developer machine build in an x64 Developer Command Prompt with the Windows SDK resource compiler. On Linux use the GNU Windows Rust target and MinGW-w64 GCC and windres.

```sh
cargo test --locked
cargo build --release --locked --target x86_64-pc-windows-gnu
python scripts/package.py --installer Isocast-0.0.11-windows-x64-setup.exe --out dist/Cueframe-Windows-x64.zip
```

The installer option needs innoextract 1.13 with Inno Setup 7 support. Alternatively, pass --engine followed by the complete original extracted app directory. For MSVC, use the native target and pass --exe pointing to target/release/cueframe.exe. The packaging script verifies the original manifest, all its payloads, the launcher's PE architecture and every file in the output.

[Upstream Windows package](https://github.com/anomalyco/isocast/releases/download/v0.0.11/Isocast-0.0.11-windows-x64-setup.exe)

SHA-256 `da90ec8c5f18df2e767e81ca23f6498dda3e0cf9bd06c9252eb79268fb677193`

The launcher looks for engine/isocast.exe beside itself, then the per-user Isocast installation. Without an engine, only the private browser studio is exposed. The desktop UI uses a random loopback path, same-origin checks on commands, a content policy and a restricted set of CLI actions. On Windows a private take launches isocastd as an ordinary child of Cueframe with its own IPC address, state, log and plug-in paths. An stdin lifetime pipe tells it to finish when the parent exits. The launcher checks the child PID and parent-owned status, starts a timed session and samples the GPU once. An early stop must match both the browser request ID and the engine session. In other environments the fallback is the foreground Isocast record command. Only an explicit collection import switches the live setup.

The 0.2 package uses the MSVC binary built on the Windows runner with Rust 1.100.1. Its SHA-256 is `5283062bb93486294a8cf21518113fabc4449e8d6b8c2e4d89f2fb323df65bc7`. The executable was verified against the archived job output before packaging. The additional GNU notices describe the cross-build alternative.

## Optional local tools

```text
cueframe export studio.html
cueframe isocast PATH_TO_ISOCAST OUTPUT_DIRECTORY
cueframe check PATH_TO_REPORT
cueframe mcp PATH_TO_REPORT
cueframe relay PATH_TO_FFMPEG
```

The MCP server speaks JSON-RPC on standard input and output. Add the full Cueframe.exe path as the command in a compatible desktop client. Supply two arguments, mcp and the full path to a selected Cueframe-check.json file. The single tool explain_stream_check takes no arguments. It reads a snapshot once, returns only derived metrics and advice and cannot control recording, inspect another path or broadcast. Restart it to select another report. The client may send the summary to its model provider. No generator, provider key or paid model is included.

The developer relay uses a separately installed FFmpeg with libx264 and AAC. It sends Quick studio output only to rtmp://127.0.0.1:1935/live/cueframe when explicitly started with the relay command and confirmed. No FFmpeg distribution is included. The normal Live desk uses the native program and the service set up in Isocast.

## Reproduce local tests

Run from a source checkout with Python, Playwright Chromium, FFmpeg and ffprobe available. Set CHROMIUM to override the browser executable. The desk and fake CLI contracts run on Linux.

```sh
cargo build --locked
cargo clippy --locked --all-targets -- -D warnings
ISOCAST_TEST_BIN=/absolute/path/to/isocast cargo test --locked
python tests/browser.py --full
python tests/desk.py
python tests/review.py
python tests/relay.py --full
git submodule update --init upstream/isocast
(cd tests && ./reproduce.sh ../upstream/isocast)
```

The optional Git bundle in the source archive restores a local repository. The GitHub repository has a separate commit history with the same source tree. Clone the bundle before initializing the submodule. The MP4 test also accepts a separately extracted [source archive](https://github.com/anomalyco/isocast/archive/refs/tags/v0.0.11.tar.gz). The helper creates its own temporary build directory.

On a Windows test PC set ISOCAST_TEST_BIN to the full path of engine/isocast.exe and ISOCAST_TEST_RECORD to 1. Run cargo test --locked --test native_engine to exercise a three-second private synthetic recording with no mic or screen. Review output manually. Use the in-app Windows capture check to test real hardware.
