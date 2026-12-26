# Cueframe Studio: OBS capability roadmap
## Snapshot and boundaries (2026-12-26 IST)

Reference: OBS Studio official product/knowledge base, reviewed against Cueframe own public main **447048ee561f0f1c648ef9dd1c37a623c31adf85**. Its library is Isocast **0.0.11** source pin **e2b4f98f16521af163c8bbb1a74068e1f086d6f9**, unmodified Rust engine MIT/Apache-2.0 notices retained. Cueframe is a separate Rust launcher and browser-based studio. Existing functionality is not equivalent to production OBS, and the engine is not Blood. No OBS implementation, assets, brand or license derived code is copied. No upstream PR or external service operation authorized here.

**Status key**: V = verified with specific existing reproducible proof (not universal hardware test); P = implemented or bridged, partial scope or unverified physical hardware; N = not implemented; B = blocked on native Windows or actual approved device/service evidence. Source references indicate which layer owns a behavior:
- Quick Studio: `studio/app.js`, `studio/index.html`, browser MediaRecorder/Web Audio. Separate from the native recorder and live desk.
- Native capture: `src/native.rs`, `src/owned.rs`, `studio/native.js`, Isocast process with private isolated state.
- Live desk: `src/live.rs` and local upstream CLI; fake-only control verification, not actual broadcast.
- Review/metrics: `src/report.rs`, `src/playback.rs`, `studio/review.js`; separate read-only MCP adapter `cueframe-mcp`.

## Full feature matrix

| OBS capability | Cueframe actual status | Desired independently-testable work |
|---|---|---|
| Monitor/display capture | P: browser screen picker; native display source. Actual physical capture unverified. | Windows source-specific permissions, stable device IDs, display resize/DPI, disconnect recovery; never fallback to broader display without explicit user action. |
| Window/application capture | P: native exact picker IDs and ambiguity rejection; mocked Windows/phone selection. | Windows WGC/DXGI behavior, title change/minimize/occlusion, exact identity/reconnect, keep selected-window boundaries. |
| Game capture | N/B: display/window capture only, no dedicated graphics hook. | Prefer OS supported capture; evaluate actual game capture separately. No injection/anti-cheat bypass. Test FPS/frametime impact in benign games with supported mode. |
| Camera & capture card | P: browser getUserMedia, native camera source and facecam; fake and setup validation only. | USB/HDMI device modes and unplug/replug, card audio and lipsync, user picker; physical test. |
| Phone capture | P: mirrored window selection, no direct device transport. | Maintain mirror path; later explicit paired phone transport with authentication and permissions. |
| Image/text/overlays | P: local title/card artwork and facecam overlay; no arbitrary source graph or image import. | Local images/SVG/text, positioning/crop/opacity/z-order, safe asset loader, bounded animated overlays. |
| Browser source | N: app itself runs in browser, not an embedded scene browser source. | Optional sandboxed browser source, private blank default; throttle inactive views; no remote page content/permissions by default. |
| Audio/video media source, slideshow | N. | Local media import/play/pause/loop, bounded decode/release; asset paths resolved safely. |
| Scenes and arbitrary sources | P: four fixed Quick Studio scenes; native plan generates 1–3 scenes; live desk controls upstream scenes. | Shared typed source graph, editable arbitrary scenes, reuse sources, grouping, transforms/crop/snap; backwards-compatible migration. |
| Scene collection/profile import/export | P: new local setup JSON, explicit import/switch; upstream collections accessible separately. | Named profiles (720p low/1080p), saved collections, atomic backup/rollback, portable media, no credentials in exports. |
| Cut/fade/custom stinger | P: explicit Cut and actual native Blood premultiplied crossfade on fixed 128×72 local fixture Program; generation-bound commit/cancel. No live/audio fade, custom stinger or hardware timing proof. | Fully local preview/program switching, opacity transitions, configurable durations; optional stinger offline, no live action by default. |
| Audio mixer per-source level/mute/meter | V (browser synthetic): mic/game/master gain, mute gate, meters; V scoped native four-source PCM offline fixtures, explicit gain/balance/mute/solo, independent stereo peaks/master/clip. No WASAPI/device playback. | Connect verified fixture controls to actual explicit device selection, native sample-clock capture, dB/RMS meters, ramp/limiter and sync with Program; verify no leakage or duplicate source. |
| Audio filters | P: browser suppression constraint, echo cancellation, limiter, mic delay, speech ducking; native sidechain setup. | Verified native limiter/gain, expander/noise gate, noise suppression, compressor, EQ and monitoring; VST optional isolated later (plugin cost, crash isolation and licenses). |
| Audio sync/multi-track | P: native individual ISO audio routing/setup validation and browser consolidated track; verified Blood synthetic 44.1→48 kHz continuity, ramp, local one-second exact A/V mux; physical timing/drift not verified. | Sample-clock resampling/drift detection/PTS monotonicity and per-track selection/names; claps/synthetic synchronized impulses and decoded A/V latency. |
| Replay buffer | P: CLI enable/status/save/stop bridge, mock only. | Bounded duration/memory/disk budgets, dedicated encoder sharing, correct saved clip timestamps and cancellation; actual local capture proof. |
| Hotkeys and markers | V browser-focused 1–4 scenes, M mute, K marker & CSV; P native job stop; no global configurable hotkeys. | Configurable local hotkeys and optional global via OS API (rebind/conflict), visible emergency stop, no click/grab during typing. |
| Studio mode Preview/Program | P: browser scene selection vs native live desk independent; preview-only MCP bridge. | True preview/program separation, local take/transition, program stays unchanged until deliberate action. |
| Multiview/projectors | N: one browser preview, actual upstream desktop separate. | Lightweight thumbnail grid on demand, optional local projector, no redundant full-rate encoders, disabled by default. |
| Reconfigurable docks/modular UI | N: fixed workspace tabs. | Accessible resizable/reorderable panes, persist layout, hide expensive previews; keyboard/touch. |
| Local recording MP4/WebM | V previous synthetic 720p30 Windows Direct (900/900), composed MP4 decodes but large losses; browser WebM 30 s synthetic. | P0 current slice: MP4 header checks and output identity; full decode independent, robust emergency finalization; MKV or recoverable/container remux later. |
| Quality, codecs, container controls | P: 360/720/1080p preset, 30 fps, H.264/MP4 native and browser WebM. Direct physical source original size, not guaranteed selected resolution. | Supported encoder/container capabilities (H.264, HEVC/AV1 if upstream and hardware), bitrate/CQP, 30/60fps, separate record vs stream quality; refuse unsupported combinations. |
| GPU acceleration/fallback | P/B: upstream selects route; diagnostic name/encoder sample only, no automatic Cueframe fallback. Hosted software render lost most composed frames. | Measure exact adapter/encoder and status, GPU fast path vs CPU fallback, refuse or offer explicit lower workload; avoid GPU hardcoding/vendor lock, real Windows RX6600+Intel iGPU tests. |
| Local recording controls | P: timed 1–300s native; session-scoped early stop Windows verified, stale stop rejected; browser last-take cap. | Clear active recording state, stop/reconnect/retry semantics, elapsed/runtime size, actual file path and finalization, no overwrite, disk reserve, bounded stop timeout. |
| RTMP streaming platform profile | P/B: existing local native Isocast service bridge and optional localhost FFmpeg relay. No real external broadcast tested. | Keep credentials only in user-approved OS credential storage/native settings; explicit selected destination and confirmation, dry run/private receiver first, never silently go live. |
| SRT/RIST/other transports | N/B in Cueframe-facing control. | Evaluate actual upstream transport capabilities and auth; optional local synthetic network lab for packet loss, reconnect/backoff/telemetry; no remote contact until requested. |
| Connection stats / reconnect | P: active/stale counters, mock status/stop; no actual network recovery proof. | Measure bitrate, dropped frames, reconnect count, backoff, audio continuity; fail closed if state uncertain; verify against local simulated endpoint. |
| Plugin/script ecosystem | N: no plugin runtime in Cueframe. Isocast plugin surfaces not automatically a Cueframe feature. | Typed lightweight extension contracts first, opt-in sandbox/access permissions, plugin resource/time budgets, native plugins only after isolation and license review. |
| Websocket/API/MCP | P: local same-origin random-path HTTP bridge, separate MCP read-only/report and source-only companion. No arbitrary command/Go Live via MCP. | Authenticated loopback-only typed control API with request IDs/revision/confirmations, read-only default, explicit user-granted local recording scope, no remote listener; evaluate OBS websocket compatibility only if useful. |
| Accessibility and diagnostics | P: keyboard/focused controls, guidance, playback, redacted reports. | Screen reader labels, high contrast/reduced motion, transparent error classes, per-stage latency/CPU/RAM/GPU metrics, safe private log export, local consent. |

## Blood migration update

Separate `blood-core` and `blood-agent` now contain tested native session/queue, transactional scene/source model, isolated PCM16 mixer, default read-only MCP and opt-in ephemeral draft edit/undo contracts. No capture/rendering/encoding or persistent editor is wired to that core. See [Blood Architecture](Blood-Architecture.md) and [checkpoint receipts](Blood-Migration-Receipts.md). Existing Isocast 0.0.11 advertises richer native desktop/engine features (studio mode, shader transitions, audio routing, OBS WebSocket, replay); these are upstream capabilities, not automatically Cueframe UI/native Blood coverage. See https://github.com/anomalyco/isocast/releases/tag/v0.0.11. Preserve baseline and adapt only tested functions.

## Phases and gates

**P0 — reliable recorder before feature count:** Current private recording correctness and actual decode validation, unique expected output IDs and bounded finalization, stale-stop/failed-engine behavior, preserve partial clips, explicit early stop. Default 720p30 without extra outputs; 1080p30 only an explicit preset. For single source prefer Direct where user accepts original source dimensions; combined layout costs GPU/CPU. Use small bounded frame/audio queues, reuse buffers/textures, drop stale frames rather than queue unbounded; no extra encoder or preview at full rate when hidden. Compare 720p30 and 1080p30 direct plus one composed scene after user authorizes Windows runner/test PC. Record exact hardware/driver, actual encoder, 30 s output count/decoded frame count, A/V PTS, file hash, CPU process/core usage, working set, GPU engine/VRAM, startup and stop finalize p95. Synthetic 720p30 target 900 frames for 30 s and correct timestamps; 1080 target same (hardware-dependent; failure is a result, not permission to silently degrade). No claim of performance superiority from hosted software renderer.

**P1 — capture/audio foundation:** Stable display/window/camera/card pickers, permissions/recovery, independent mic/system/card audio, gain/mute/meters/filters, timestamp drift, safe low-resolution fallback choice; 30s and 5min dry-run fixtures, unplug/source-loss tests on real authorized device. Reject ambiguous source, preserve camera loss and ensure silent break/no speech leak. Compare exact expected tracks, no A/V drift threshold claim without measurements.

**P2 — scene graph and editor:** Arbitrary reusable scenes, local text/image/media overlays, transforms/crop, collections/profiles, atomic save/reopen, preview vs program/transition/hotkeys. Keep preview adaptive and inactive sources suspended. Test deterministic layout roundtrip, transitions, source lifecycle and undo. Keep browser source off unless explicit.

**P3 — replay and professional local outputs:** Bounded replay/markers, multi-track and output format/quality, remux/recovery (where engine supports), optional multiview/projectors and resizable docks. Test interrupted recording recovery, max duration/size/memory, complete A/V decode, no overwritten originals. Heavy features off by default.

**P4 — authorized streaming & integrations:** Start only explicitly chosen destination with confirmation; typed settings/state, local RTMP/SRT test receiver with fake credentials, intentional disconnect/backoff, stale state and reliable stop. No network or app account contact in present work. Last add scoped local MCP controls/extension APIs; no arbitrary commands, keys, or automatic external actions. Release gate: independent review, secret/license scan, reproducible Windows package and artifact hash, signed installer as separate approval.

## Source and evidence links
- OBS product and KB: https://obsproject.com/ ; https://obsproject.com/kb/
- Explicit source types and transforms: https://obsproject.com/kb/sources-guide
- Config, hotkeys, studio mode and outputs: https://obsproject.com/kb/obs-studio-overview
- Collections/profiles: https://obsproject.com/kb/scene-collections ; https://obsproject.com/kb/profiles
- Audio capture/echo risks: https://obsproject.com/kb/audio-sources
- Recording/remux/tracks: https://obsproject.com/kb/standard-recording-output-guide/
- Cost and performance: https://obsproject.com/kb/Encoding-Performance-Troubleshooting
- Multiview/projectors: https://obsproject.com/kb/power-of-projectors
- Cueframe repo and prior verified Windows tests: https://github.com/meek72911/cueframe/tree/447048ee561f0f1c648ef9dd1c37a623c31adf85 ; https://github.com/meek72911/cueframe/actions/runs/50543635791 ; https://github.com/meek72911/cueframe/actions/runs/50543826552
- Upstream engine: https://github.com/anomalyco/isocast/tree/e2b4f98f16521af163c8bbb1a74068e1f086d6f9 ; https://github.com/anomalyco/isocast/blob/e2b4f98f16521af163c8bbb1a74068e1f086d6f9/LICENSE-MIT ; https://github.com/anomalyco/isocast/blob/e2b4f98f16521af163c8bbb1a74068e1f086d6f9/LICENSE-APACHE
- Companion: https://github.com/meek72911/cueframe-mcp
