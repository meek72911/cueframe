# Cueframe Studio

A Windows streaming preview built on the Isocast 0.0.11 Rust engine. Rehearse privately, fix sound and layout issues, then move your setup into Isocast and run the show.

## Available previews

- **Windows v0.2:** unsigned portable preview, verified with a synthetic Windows recording. Extract it and open `Cueframe.exe`.
- **Android Recorder Lab v0.1:** separately built 720p screen recorder with no audio or live streaming. A real-phone run is not yet verified. It is not Cueframe Studio for Android.
- **MCP:** a [separate adapter](https://github.com/meek72911/cueframe-mcp), not included in either binary.

See [release checks and artifact hashes](docs/Release-previews.md).

## Start

Extract the entire portable package and launch **Cueframe.exe**. A small local Rust server opens a window in Microsoft Edge or Chrome. The Windows package includes the upstream engine and desktop unchanged. Both are unsigned previews. The upstream installer targets Windows x64 build 19045 or later. A hosted Windows machine produced a synthetic recording. Physical Windows gaming and public broadcasts remain unverified.

## New in 0.2

- **Direct recording** writes one video source at its original size without combining layers. It works with at most one sound input and no mic offset. A high-resolution source can still be demanding. For a combined layout on a slow PC, try 360p with extra files off.
- Stop a timed private take early. A matching session ID prevents an old button from stopping the next recording.
- Switch between your combined video and the separately recorded game and facecam. Review keeps the same playback time when possible.
- Press **K** in Quick studio to mark a moment, add notes in Last take and export timestamps as CSV. The notes stay separate from check reports.
- Review a previous report in Windows capture. The local report reader can suggest 720p and offer to apply lighter settings to the next check.
- Quick studio switches to a silent break if the active picture is lost. Losing the game sound keeps the video visible. Neither action controls an external broadcast.
- Live desk checks a visible active or uncertain stream every five seconds by default. It flags old readings and keeps the stop action available during a slow refresh.
- Run the optional ten-second silent pattern check from bench/Check-Windows.cmd. See the guide for results and limitations.

| Workspace | What it does | Where your work goes |
| --- | --- | --- |
| Quick studio | Mix one main source, facecam, microphone and game audio. Switch between four scenes, wide or portrait. | Save the last WebM manually. Keep the window visible. Short takes stop after five minutes or about 200 MB. |
| Windows capture | Make a timed H.264 MP4 with a full display, one window, a compatible camera, or a test pattern. Add a facecam, separate audio input, voice priority and optional separate video files. | Private Isocast recorder. The default folder is Videos/Cueframe in the user profile. |
| Live desk | Refresh active scenes and services, cut or fade, start and stop a selected main destination, switch replay on or off, save clips and mark a native recording. | Controls the local Isocast program. Review your program and credentials in its desktop window. |

**The two recording workflows are separate.** Quick studio keeps the preview local, even when a native broadcast is running. Disconnect active browser inputs before switching. The four scene buttons and keyboard shortcuts apply only to Quick studio. Use Windows capture to build a native collection.

## Choosing the recording mode

A [hosted Windows test](https://github.com/meek72911/cueframe/actions/runs/50543635791) used a software renderer and a silent 720p test pattern. Direct recording saved 900 frames in 30 seconds. The regular combined layout saved 106 frames in the same time. Both files decoded. Start with Direct for a single picture. If you need a combined scene, run a private check on your PC before using the recording. These results do not predict performance in a game or on a dedicated GPU.

## First show

1. Start with **Windows capture → Test pattern → Direct recording → Record 30s privately**. Read the results and play the take. Then test your own inputs. Timing runs from the engine start. Allow extra time to open devices and finish saving.
2. Use **Find devices** for cameras, cards and sound inputs. A PS5 needs compatible capture hardware. For a phone, mirror its screen on Windows first, then pick **App / phone → List open windows**. Window matching uses the app and title. Keep a unique, stable title. Check the result if the title or window changes.
3. Select the mic and game sound separately. All PC sound can include other apps. For HDMI audio select the card's audio input if one is exposed. Do a clap test. Adjust mic timing and try again. Use headphones to avoid echo. Voice priority lowers game volume as you speak.
4. **Save setup** creates a new file. **Use in Isocast** asks before creating and switching to a new collection and profile. With a facecam the setup includes combined, gameplay and camera scenes. Check active settings and destinations after switching. The original collection is still available in Isocast.
5. In **Live desk**, open Isocast and verify the actual program, microphone and service. Configure destinations and keys there. Refresh the desk for a snapshot of counters. Start only your chosen destination and confirm it. Stop explicitly and verify the service has ended. Replay and recording run independently of streaming.

## Scope

- A local rehearsal cannot predict upload capacity. Network outages, preview timing and encoder losses are different counters. The report shows native losses per file, summed across outputs. A track can exist but contain silence.
- The **Check PC** GPU refers to the main Isocast engine. The private recorder samples its own renderer and encoder during a take when available. A software encoder may have no adapter. No automatic GPU switching or Windows speed advantage is claimed.
- The Windows layout guide is schematic. Preview the actual show in the included Isocast desktop. Separate video files and higher resolutions cost GPU time and disk space.
- Direct USB phone pairing, phone camera transport, automatic two-aspect live output in Cueframe, automated lip-sync correction and a signed installer are outside this preview.
- Local checks, the UI and the optional AI report reader need no account. Isocast and any streaming service you choose have their own network and update behavior.
- Setup files and raw reports can include device IDs, titles and local paths. Keep them private. The local server binds to a random loopback port and uses a per-launch URL. It exits after ten minutes without requests or an active job. Do not share that URL.

## Blood migration (experimental, separate)
The new capability-free Blood control core and stdio agent preview are not the existing Windows recorder. They currently provide verified recording policy, ephemeral scene transaction, bounded PCM mixer and local CLI/MCP behavior; actual Windows capture/composition/encoding remain in the reference Isocast path and have not been replaced. Read [Blood architecture](docs/Blood-Architecture.md), [OBS capability roadmap](docs/OBS-Capability-Roadmap.md), [local agent setup](blood-agent/README.md) and [verification scope](docs/Blood-Migration-Receipts.md).

## More

- [What was tested](docs/Tests.md)
- [Product plan and upstream review](docs/Plan.md)
- [Build, automation and AI diagnostics](docs/Development.md)
- [Same-PC comparison](bench/Guide.txt)

This is an independent build. The portable package retains the original Isocast desktop, engine and license notices. The version, source and packaging checks are documented in the developer guide.

### Optional Blood recording policy integration (phase two)
Use `cueframe isocast-blood ENGINE OUTPUT_FOLDER BLOOD_CORE --headless` for the isolated local policy-enabled reference adapter. Typed Blood preflight and receipt evaluation are active; the original `isocast` command is unchanged. See [Blood policy integration](docs/Blood-Policy-Integration.md) for precise boundaries and test commands.

### Local Blood Studio workspace (private development slice)
The optional `cueframe blood-preview /absolute/path/cueframe-core --headless` has distinct Preview and frozen Program monitors, layer selection, drag/resize and precise geometry/opacity/visibility controls, typed gain/mute metadata, and validated portable project JSON. `Take locally` requests a separate native Blood immutable Program render from the latest accepted Preview; it refuses on pixel mismatch and it does not drive any external program, encoder, recording or broadcast. Actual input remains synthetic and no real camera, desktop, file or account access is available. See [competitive roadmap](docs/Competitive-Studio-Roadmap.md) and [Windows readiness](docs/Blood-Windows-Native-CI.md). Original Quick Studio, Windows capture and live desk remain separate and unchanged.

### Private synthetic local Program recording (offline CLI)
With trusted local `cueframe-core` and `ffmpeg` executables, use `cueframe blood-record-fixture /path/to/cueframe-core /path/to/ffmpeg /path/to/new.mkv 120`. This records a deterministic original moving color chart, 128×72 at 30 fps, 1–300 synthetic frames, silent, through the native Blood Program renderer and a trusted FFmpeg FFV1 lossless encoder. No camera, microphone, screen, account, streaming or device access. It is separate from the existing reference Isocast recorder. Before marking complete, the host independently decodes all generated frames and compares their pixels with the native Program output, then publishes only to a new file without replacing an existing one. An optional `--cancel-stdin` mode listens for the exact local line `cancel` and finalizes a partial recording without publishing the requested filename; cancel/failure may leave an exclusively named `.partial.mkv` in the selected folder. Do not mistake this fixture proof for 720p/1080p, physical FPS or production capture/encoding performance. See [recording proof](docs/Blood-Program-Recording.md).

`cueframe blood-record-hd-fixture CORE FFMPEG NEW_FILE.mkv 720|1080 FRAMES [--cancel-stdin]` extends the explicit synthetic test recorder to actual 1280×720/1920×1080 silent lossless local clip output (1–120 frames). Raw pixels originate in native Blood, not Rust or the encoder. The trusted software FFV1 encoder stores the actual buffers; product verifies all decoded pixels with an independent deterministic chart oracle before exclusive publication. This is an offline generated fixture and remains separate from physical Windows capture. See [HD evidence and limits](docs/Blood-HD-Fixture.md).

The offline HD synthetic test recorder now defaults to measured `--software=throughput` (FFV1 encoder4, verification decoder2), with `--software=baseline` (encoder2/default decoder), `balanced` (2/2), and `memory` (2/1) available. This does not configure the reference Isocast or any real capture/live path. Same-workload independent decode and repeated resource comparison are in [software profile evidence](docs/Blood-HD-Software-Profiles.md); no realtime/OBS superiority claim.

### Windows capture preparation (capability-free contract)
New native Blood source-selection and capture-lease models can be tested locally with `simulate-source-selection-stdin` and `simulate-capture-leases-stdin` (offline JSON traces only). They do not enumerate devices, prompt for actual permission, capture or stream. The standalone Windows C++/WinRT WGC fixture source and compile-only script are unverified Windows candidates; they target only their own synthetic window behind an explicit disposable-CI guard, never arbitrary HWND/monitor or real devices. No automatic capture CI step is enabled. See [capture lease and WGC fixture scope](docs/Blood-Capture-Lease-Contract.md).

### Four-source PCM mixer lab (private experimental checkpoint)
Actual native Blood gain, balance, mute, solo, post-fader per-side peaks and master clipping. Use `mix-four-pcm16-stream` for bounded offline blocks, or the Studio Audio bus lab. Generated diagnostic PCM only, not live input, playback, recording audio or Program routing. See [offline audio](docs/Blood-Offline-Audio-Bridge.md).

### Synthetic sample-clock / A/V sync
Native rational 44.1→48 kHz stereo resampling and 48 kHz identity, continuous PTS, explicit finish, bounded gain automation and immediate mute. Private synthetic A/V file decoded exact audio and video with matching one-second endpoints; no Windows device/audio driver integration or live capture. [Details and tests](docs/Blood-Offline-Audio-Bridge.md).

The offline `simulate-source-controller-stream` connects explicit confirmed selection to the bounded lease queue, with automatic retirement/draining on invalidated source, no direct arbitrary capture open, and explicit completion. [Contract](docs/Blood-Capture-Lease-Contract.md).

`blood-record-av-fixture` adds an explicit private 128×72 synthetic Program recorder using one native Blood snapshot for both video and four-source audio, verified lossless local FFV1/PCM with independent decode before create-only output. [Recorder contract](docs/Blood-Program-Recording.md).

`simulate-stream-packets` adds strict persistent two-destination keyframe-aware packet ownership dry-run, bounded by 8 opaque packets/4 MiB declared per target with exact retirement and stale-generation guards. No endpoints, credentials, sockets or real broadcasting. [Contract](docs/Blood-Destination-Policy.md).

Studio Destination profiles: up to four session drafts, native validation and explicit metadata-only rehearsal, independent of Program. YouTube/Kick public H.264 guidance displayed as advisory, account and compatibility unverified. Scoped offline MCP `local_delivery_validate`; no credentials or Go Live. [Details](docs/Blood-Destination-Policy.md).

Local software codec rehearsal `blood-encode-h264-rehearsal`: actual generated 720/1080 H.264/AAC, no dropped frames on 90-frame fixtures, independent lossy PSNR/correlation/PTS quality and bounded create-only output; AAC priming explicitly measured. No live provider or hardware path. [Details](docs/Blood-Program-Recording.md).

Actual owned local RTMP protocol smoke: generated H.264/AAC source, real two simultaneous verified literal-loopback listeners, deliberate one-side failure and generation2 reconnect while fast completes generation1; both decoded payloads/PTS verified. No credentials/external endpoints, RTMPS/TLS/account integration or live external action. [Details](docs/Blood-Destination-Policy.md).

`simulate-audio-capture-stream` adds bounded audio sample-clock/lease continuity distinct from video (drain on gaps or pressure). Windows owned-process WASAPI fixture is source-only with compile-only script, no actual device access or Windows proof. [Contract](docs/Blood-Capture-Lease-Contract.md).

Actual local recording UI opt-in `blood-preview CORE --headless --fixture-ffmpeg FFMPEG`: choose fixed generated format/duration, native confirmation, real encode+verification, cancel, verified download, stale-token guards and explicit owned temp cleanup. Default UI disabled; this is generated chart only, not current Program or device capture. [Details](docs/Blood-Program-Recording.md).

Opt-in recording lab now also supports the actual accepted native Program as a silent FFV1 still clip. Exact generation/consent, frozen pixels even across later Take, decoded frame verification, stale/cancel guards. This is supported generated native Program content only, not live OS/device/audio capture. [Details](docs/Blood-Program-Recording.md).

Actual local native Program crossfade: 200/500/1000 ms with exact Blood-generated premultiplied RGBA8 frames and generation-bound finish/cancel, reduced-motion support. Generated 128×72 fixture Program only; no live media or audio fade. See [Studio workspace](docs/Blood-Studio-Workspace.md).

The local layer inspector supports exact four-sided crop, visible size, clear and guarded resize; existing typed Blood crop semantics are preserved (clip, not rescale). See [Studio workspace](docs/Blood-Studio-Workspace.md).

Typed native source saturation, contrast and lift (portable v2 optional upgrade, v1 neutral retained), source-specific real CPU preview composition, explicit local take/frozen grade, typed MCP edit. [Source color proof](docs/Blood-Studio-Workspace.md). No live/HDR or GPU claim.

One explicit optional local PNG thumbnail source (40×40 maximum, portable workspace v1 embedded RGBA), actual native render/grade/crop, private loopback only, no original path or filename. Explicit frozen Program may record a silent still with this thumbnail; workspace and recording can contain its pixels. [Workspace image proof](docs/Blood-Studio-Workspace.md).

Direct local project/workspace JSON Open and Save accepted (native generation-gated, exact validated imported UTF8 preserved, no original overwrite), including embedded private local image. [File proof](docs/Blood-Studio-Workspace.md).

Compact Studio navigation with dedicated Audio, Output, Project and All details panels, keyboard controls and always visible actual local recording status/cancel. See [actual Studio proof](docs/Blood-Studio-Workspace.md). This remains an offline local reference workspace, not live capture.

Actual typed native Text source with original 5×7 uppercase ASCII reference lettering, scale/color, same geometry/crop/grade and explicit frozen Take; local workspace v2 carries one text source and optional image. [Text proof and limitations](docs/Blood-Studio-Workspace.md), not production text shaping or live output.

Native offline stereo gate/compressor, bounded sample clock and strict stateful PCM stream, actual Audio view measurement/waveform; peer-refined mobile quick scene switching and contextual text editing. [DSP proof and limitations](docs/Blood-Audio-Dynamics.md).

Actual native 3-band complementary PCM EQ, measured frequency response, unity exact, clipping counts and real Audio view waveform; typed explicit local MCP EQ/dynamics measurements. [EQ proof and limits](docs/Blood-Audio-EQ.md). No live/device audio or production parametric claim.

Actual last-recording review: explicit play/pause/seek of bounded decoded frames from the completed verified local MKV, 128×72 silent preview, stale jobs refused and original downloaded files preserved. [Review evidence](docs/Blood-Program-Recording.md).

Actual selected excerpt export from the owned completed recording: explicit silent video-only consent, 1–30 frames, original-resolution verified FFV1 MKV with exact decoded source pixels and relative timestamps. Actual 128×72 and 720p outputs tested, originals unchanged. [Excerpt evidence](docs/Blood-Program-Recording.md).

Completed private generated recording jobs now seal SHA-256 after verified encoding and recheck exact bounded file bytes before download, review or excerpt. Changed content fails closed without overwriting the original; private directory trust still applies. See [integrity scope](docs/Blood-Program-Recording.md).

Native scalable Cueframe Sans outline overlay (workspace v3): original OFL-licensed derived regular/bold data, actual Blood 4×4 nonzero-winding antialias coverage, editable ASCII text size/weight/color/box/alignment, legacy pixel source and frozen local Program retained. Actual 128×72 source limitations visible; [font source license/provenance](third_party/font-source/README.md), [scope and proof](docs/Blood-Studio-Workspace.md).

Optional **640×360 native still** monitors render actual scaled typed logical geometry and rerasterize outline text directly at target resolution through bounded binary RGBA transport. Current frozen Program is generation-bound; the reference recorder/fade remain 128×72. [Actual scope and protocol](docs/Blood-Studio-Workspace.md).

Native active-edge scanline raster avoids repeated edge work while preserving all pixels: two actual alternating paired Linux runs verified 288 exact complete outputs across 128×72 / 640×360, with substantially faster measured still composition; no realtime/hardware claim. See [measured native optimization](docs/Blood-Studio-Workspace.md).

Actual separate opt-in **640×360 frozen native Program still recording**: typed local confirmation and generation-bound native high-resolution RGBA snapshot, FFV1 lossless silent recording, independent exact decoded pixels and PTS; no capture, motion or live stream. Original-resolution 640 excerpt and bounded reference review available. [Exact scope](docs/Blood-Program-Recording.md).

Actual 640×360 native fade now operates on both exact native high-resolution endpoints, returns bounded premultiplied-alpha Blood frames, displays actual intermediate/cancel/commit with generation binding and reduced-motion endpoint. [Proof and scope](docs/Blood-Studio-Workspace.md). No browser interpolation or live capture.

Actual committed high native fade → verified silent FFV1 motion clip: explicit current generation and confirmation, native sequence digest binding, exact independently decoded 640×360 moving frames, native review/excerpt, stale/cancel cleanup. [Motion export scope](docs/Blood-Program-Recording.md). No live/OS capture.

High native media v4: actual local PNG/JPEG up to320-edge /57,600-pixel compact RGBA source retained in portable workspace, strict native canonical base64 decode and actual 128 /640 composition, frozen Program and high still/fade support. Existing legacy thumbnail cap explicit. [Scope and proof](docs/Blood-Studio-Workspace.md), no external upload/capture.

High-media photo sampling is explicit portable v4: native Blood premultiplied Q16 linear for smooth photos or nearest for pixel-sharp sources, exact source RGBA retained, prior Program frozen. Verified actual low/high pixels and 30-frame lossless frozen replay; [scope and tests](docs/Blood-Studio-Workspace.md).

Native still-photo chroma key (green/blue source dominance, adjustable threshold/softness/spill and context Inspector) preserves original local pixels in strict portable v4, explicit Take, real native foreground/background composition and independent exact frozen recording. [Scope / proof](docs/Blood-Studio-Workspace.md); not yet live capture.

Native local-image orientation: non-destructive quarter-turns, flips, explicit centered aspect contain with original crop intersection, strict portable source, verified whole-frame outputs and frozen replay. [Exact scope](docs/Blood-Studio-Workspace.md).

Native four-direction wipe transition, explicit typed selector alongside Cut/Crossfade, actual intermediate frames and cancel/commit/reduced-motion, verified frozen high-motion recording and excerpt. [Protocol and proof](docs/Blood-Studio-Workspace.md).

Native layer lock/unlock and one-step undo: revision-checked geometry/removal/reorder guards (visibility remains independent), portable project schema v3 and typed MCP, actual contextual Studio controls with frozen Program. [Scope and tests](docs/Blood-Studio-Workspace.md).

Named private scene collections: up to four exact accepted local project/workspace capsules, native structural and full per-member render admission, revision-checked atomic list, explicit Preview activation with frozen Program, confirmed portable download/reopen. Verified actual fresh host and read-only MCP structural tool. [Scope and tests](docs/Blood-Studio-Workspace.md).
