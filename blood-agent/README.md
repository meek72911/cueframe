# Cueframe Blood agent interface — v0.1.0
This is a local native control-plane preview, not a recording engine.
Requires Blood 0.0.23 and Clang ≥16. Build from repository root:
```sh
blood check
blood test --release --engine native
blood lint
BLOOD_CPU=generic blood build cueframe_agent.main -o cueframe-core
./cueframe-core info
./cueframe-core schema
./cueframe-core validate-recording '{"height":720,"fps":30,"seconds":30,"direct":false,"facecam":false,"separate":false,"audio_inputs":0,"mic_delay_ms":0}'
```
`mcp` exposes only `inspect_capabilities`, `validate_recording` (dry run, strict typed arguments). No capture/stream/file writes. Explicit `mcp-draft` also exposes isolated `draft_status`, `draft_apply`, `draft_undo`; process memory only, never persisted or applied to a live program. Revision increments on successful atomic batch or undo; stale revision/invalid input leaves original unchanged. No take/Go Live method. No keys, network or device permissions.

Example client config (adjust absolute binary path; no tools are silently installed):
```toml
[mcp_servers.cueframe-blood]
command = "/absolute/path/cueframe-core"
args = ["mcp"]
```
If an operator requests a disposable editable draft, explicitly use args `["mcp-draft"]`. Clients like Codex/OpenCode/Antigravity can use standard stdio transport where supported; only official Python MCP SDK was independently tested, not actual client/model installation. Test via `CUEFRAME_CORE_BIN=/absolute/path/cueframe-core python tests/blood_core_mcp.py` with official Python MCP SDK installed. No external model calls.

Scene tool discovery describes typed operations; a draft starts revision zero with no sources/scenes/layers. Add source and scene and stage within a single batch, then read revision; no broad device selection. Rebase rejected proposals deliberately. `draft_undo` restores one last committed batch and increments revision. Separate working drafts are not one shared editor; future authenticated local IPC uses one writer and same revision contract.

`compose-project-reference-stdin` accepts exactly one UTF-8 JSON request framed by EOF, at most 65,536 bytes. Native reference output and strict validation are identical to the existing argv command. The Windows preview host uses stdin so longer valid requests need not fit the CreateProcess command-line limit. No additional capability is granted. Run `CUEFRAME_CORE_BIN=/absolute/path/cueframe-core python tests/preview_stdin.py` to check the boundary and output parity.

### Explicit local synthetic Studio mode
`mcp-local-studio` is a separate opt-in local process. It adds `local_program_take(expected_revision,confirm_local)`, `local_program_undo(expected_revision,confirm_local)` and `local_studio_render(target,canvas,bindings)`. Only `confirm_local=true` can perform an in-memory Program take or a Program-changing undo. The typed native store freezes scene layers and global source/audio descriptors independently of the mutable preview; same-scene retake is distinct. The local renderer accepts caller-supplied synthetic RGBA bindings only; not a recording engine or live effect. Inputs remain bounded by JSON-RPC 16 KiB, fixture pixels 16,384 input RGBA bytes and 128×128 output, at most 16 visible layers. A Preview-only portable project may be exported after a local take, without Program state. Ordinary `mcp` and `mcp-draft` do not expose take/render or confirmed Program undo. None of these modes can capture hardware, write files, encode, stream or control the Rust reference engine. `compose-program-reference-stdin` renders an explicit one-request local snapshot using the same typed input as Preview; input bounded at 65,536 bytes.

New revision-checked draft ops: remove_layer, remove_source, remove_scene, swap_order. Remove dependent layers explicitly before removing a shared source or empty scene; stage away before removing the previous Preview scene. No cascade, no program scene removal. Painter order swaps are same-scene atomic. Existing one-batch undo remains.

`compose-program-stream` is a persistent offline native Program reference process: one compact JSON request per newline, maximum 65,536 bytes; one JSON receipt/line. Rejects malformed, oversized or unterminated requests, recovers on the next valid request. It has no encoder/file/network permissions. The MCP input cap is separately 16 KiB for the entire JSON-RPC line, so compact small bindings only (the per-binding schema maximum does not override the outer cap).

`compose-hd-fixture-binary 720|1080 FRAMES` is a fixed-stride original generated chart stream (1–120 frames), each contiguous RGBA8 frame from native Blood immutable Program and compositing, no JSON pixel expansion. Exact preset/count bounds; no external input, media, capture or output permission. Use a trusted local reader that checks exact byte length.

### Native source color grades

`draft_apply` accepts `{"kind":"source_grade","id":10,"grade":{"saturation":0,"contrast":1000,"lift":1000}}` (each integer 0–2000, 1000 neutral). Visual source only, revision checked, atomic with other edits. Native source grade affects the actual bound RGBA source before compositing; the current Program retains its copied descriptors until local Take, undo is explicit. The portable capsule is v1 for neutral exports, v2 if any nonneutral source, requiring a grade field on every source in v2; legacy v1 input strictly retains neutral defaults. A standalone exact fixture binary grade is `color-grade-rgba8-binary SAT CONTRAST LIFT` with exactly 36,864 bytes RGBA8 on stdin and same size output. No real capture, external data or GPU/HDR support.

### Explicit local workspace thumbnail (native CLI)

`compose-workspace-reference-stdin` and `compose-workspace-program-stdin` accept exact EOF JSON `{canvas,bindings,workspace:{workspace_version:1,import:{expected_revision:0,project:<v1/v2>},assets:[{id:100,size:{width,height},rgba:[...]}]}}`. One static Image source at ID100, width/height 1..40, exact integer RGBA bytes and all existing typed project rules; other supplied bindings remain explicit bounded reference pixels, duplicate ID100 forbidden. This outer workspace is not an MCP project capsule; MCP project tools still accept only strict v1/v2 project metadata and separate local reference bindings. No file decode/path/URL/device/provider action exists in native workspace parser.

Workspace v2 additionally accepts exactly one explicit typed text source ID101: `texts:[{"id":101,"codes":[65,49],"scale":2,"rgba":[243,246,248,255]}]`. `assets` may be empty or one image100. Inner project source101 must be `text`; byte list limited to original uppercase ASCII block glyphs, max20 and width120, alpha nonzero. Native source-grade/compose and exact Program commands apply as before, no external font, device, filesystem or live capture. Workspace v1 image-only remains strict.

Native local `dynamics-pcm16-stream` (strict config reset then 512-frame maximum PCM blocks, exact stateful gate/compressor) and `measure-dynamics-stdin` (one-shot bounded JSON config+samples) return actual processed samples and metrics. See [DSP contract](../docs/Blood-Audio-Dynamics.md). Generated/offline data only; no microphone, playback, live or device actions.

`eq-pcm16-stream` and `measure-eq-stdin` use exact `config:{bass_q15,mid_q15,treble_q15}` (0..65536) and explicit interleaved PCM16 samples, max512 stereo frames. Explicit `mcp-local-studio` additionally provides `local_audio_eq_measure` and `local_audio_dynamics_measure` stateless native processing tools; ordinary `mcp`/`mcp-draft` hide and refuse them. No device, file, playback, stream or recording effects. See [EQ contract](../docs/Blood-Audio-EQ.md).
