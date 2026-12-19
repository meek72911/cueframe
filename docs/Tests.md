# Cueframe 0.2 verification • 20 December 2026

The build used Linux x86-64 and a temporary GitHub-hosted Windows Server 2025 machine. No physical camera, PS5, iQOO phone, gaming laptop or public streaming service was used.

Windows exposed a recorder launch failure that the Linux tests could not detect. The original Isocast 0.0.11 command tried to start a detached child. Windows refused it inside the hosted job. Cueframe now owns the private recorder inside that job and verifies its identity. The [first passing Windows test](https://github.com/meek72911/cueframe/actions/runs/50543013343) recorded three seconds of generated colour bars through the new path.

## Windows recording comparison

The [first side-by-side run](https://github.com/meek72911/cueframe/actions/runs/50543635791) used an identical 30-second generated 1280 × 720 picture with no audio at 30 fps. The machine used the Microsoft Basic Render Driver and the Media Foundation H.264 software encoder. The layout stored 106 frames and reported 795 missed. Direct recording stored 900 frames and reported zero missed. Both files decoded to exactly their stored counts. The early-stop test produced a playable 229-frame file, and a stale stop request was refused.

The [second run on the shipped 0.2 executable](https://github.com/meek72911/cueframe/actions/runs/50543826552) again saved and decoded 900 frames in Direct mode, with no missed frames. An independent decode found 900 distinct frame hashes. The combined output saved 280 frames and reported 621 missed. Stop and save produced a playable 223-frame recording. Both tests were silent and synthetic. They do not measure desktop capture, gameplay or audio sync.

The runner tests verify file integrity and session handling. Passing those checks does not establish smooth playback. The software-rendered combined layout is a known performance problem. A lower 360p option is available for rehearsal. Game frame times and hardware capture still need a real gaming PC.

| Check | Observation |
| --- | --- |
| Windows executable | Rust release build completed. PE x64 GUI, icon and version resource present. Imported DLLs are Windows system components. The native test used the Windows SDK and MSVC. A separate MinGW x64 build also passed compilation. |
| Upstream | SHA-256 of the unsigned official Windows installer matched GitHub's release digest. The extracted manifest and 26 listed payloads were checked. The archive retains all 27 files. |
| Rust | 17 Linux tests passed with the real upstream CLI enabled for setup validation. Clippy passed for Linux and Windows targets. |
| Setup validation | Eight native plans passed the official 0.0.11 Linux CLI and all eight passed on Windows, including capture-card audio, ducking, facecam corners, window selection and separate files. Validation checks the setup format only. |
| Browser rehearsal | Chromium captured synthetic camera and mic inputs with a simulated screen picker. A 30-second portrait take contained 901 encoded frames and decoded audio. The browser can emit an extra frame at start or stop. The WebM frame counter matched ffprobe. |
| Local relay | The developer-only FFmpeg relay sent synthetic 720p video and sound over loopback. An earlier run had 899 local frames and 896 received. Preserving input timestamps corrected the mismatch. Subsequent runs matched at 900, 901, 902 and 897 frames respectively. Times include the stop click after the 30-second threshold. The last run also verified strictly increasing audio and video packet timestamps. This measures the local relay only. |
| MP4 writer | Compiled Isocast's unmodified mux and protocol crates. A 30-second test pattern with silent AAC yielded 900 frames at 1280 × 720. FFmpeg decoded the file and the decoded frame hash matched the original. Chromium loaded this MP4 through the local playback handler, including a byte-range read. |
| Native desktop controls | A simulated CLI exercised 61 calls and ten confirmations through the real Rust server and Chromium. Tested ambiguous window rejection, cancellation, card and facecam routing, voice priority, separate files, collection switching, one service, scene fades, cuts, replay and markers. This did not start an actual broadcast. |
| Review | The browser switched between three synthetic MP4 outputs with the playback position preserved. Report reading, saving a summary without labels, selecting lighter settings, delayed device grants and loss of sound or picture were tested separately. |
| AI | A local JSON-RPC test verified the read-only MCP tool against the CLI summary. Private source labels were absent. No external model was invoked. |
| Comparison helper | PowerShell syntax and simulated counter groupings checked. Real hardware counters and gameplay frame times remain unknown. |

## What still needs real devices

The Linux sandbox disallowed Unix socket creation. Windows recording was tested independently with synthetic inputs. Software rendering on a hosted Windows machine cannot predict performance on a gaming GPU.

First run the private pattern capture, then try a moving game window, mic, facecam and game sound. Check playback and the report. Compare GPU selection on integrated and hybrid PCs. Repeat with an HDMI card, headset and mirrored phone. Finally verify end-to-end service streaming, disconnect recovery and stopping on an authorized private channel. Do not use this preview as the sole recorder for an irreplaceable event.

No measured advantage over OBS or standalone Isocast is claimed.
