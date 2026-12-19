# Preview verification • 20 December 2026

The build machine ran Linux x86-64. Windows code was cross-compiled for x86_64-pc-windows-gnu. No Windows PC, physical camera, PS5, iQOO phone or public streaming account was used.

| Check | Observation |
| --- | --- |
| Windows executable | Rust release build completed. PE x64 GUI, icon and version resource present. Imported DLLs are Windows system components. Runtime unverified. |
| Upstream | SHA-256 of the unsigned official Windows installer matched GitHub's release digest. The extracted manifest and 26 listed payloads were checked. The archive retains all 27 files. |
| Rust | 15 tests passed with the real upstream CLI enabled for setup validation. Clippy passed for Linux and Windows targets. |
| Setup validation | Six native plans passed the official 0.0.11 Linux CLI, including capture-card audio, ducking, facecam corners, window selection and separate files. Validation checks the setup format only. |
| Browser rehearsal | Chromium captured synthetic camera and mic inputs with a simulated screen picker. A 30.01-second portrait take contained 898 encoded frames and decoded audio. The WebM frame counter matched ffprobe. |
| Local relay | The developer-only FFmpeg relay sent synthetic 720p video and sound over loopback. An earlier run had 899 local frames and 896 received. Preserving input timestamps corrected the mismatch. Three subsequent runs matched at 900, 901 and 902 frames respectively. Times include the stop click after the 30-second threshold. The last run also verified strictly increasing audio and video packet timestamps. This measures the local relay only. |
| MP4 writer | Compiled Isocast's unmodified mux and protocol crates. A 30-second test pattern with silent AAC yielded 900 frames at 1280 × 720. FFmpeg decoded the file and the decoded frame hash matched the original. Chromium loaded this MP4 through the local playback handler, including a byte-range read. |
| Native desktop controls | A simulated CLI exercised 28 calls and seven confirmations through the real Rust server and Chromium. Tested ambiguous window rejection, cancellation, card and facecam routing, voice priority, separate files, collection switching, one service, scene fades, cuts, replay and markers. This did not start an actual broadcast. |
| AI | A local JSON-RPC test verified the read-only MCP tool against the CLI summary. Private source labels were absent. No external model was invoked. |
| Comparison helper | PowerShell syntax and simulated counter groupings checked. Real hardware counters and gameplay frame times remain unknown. |

## What still needs Windows

The native Linux recorder could not start its private daemon because this host disallows Unix socket creation. The successful MP4 writer test and browser recordings cover different parts of the app. Neither validates the complete Windows capture path.

First run the private pattern capture, then try a moving game window, mic, facecam and game sound. Check playback and the report. Compare GPU selection on integrated and hybrid PCs. Repeat with an HDMI card, headset and mirrored phone. Finally verify end-to-end service streaming, disconnect recovery and stopping on an authorized private channel. Do not use this preview as the sole recorder for an irreplaceable event.

No measured advantage over OBS or standalone Isocast is claimed.
