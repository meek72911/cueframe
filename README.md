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

## More

- [What was tested](docs/Tests.md)
- [Product plan and upstream review](docs/Plan.md)
- [Build, automation and AI diagnostics](docs/Development.md)
- [Same-PC comparison](bench/Guide.txt)

This is an independent build. The portable package retains the original Isocast desktop, engine and license notices. The version, source and packaging checks are documented in the developer guide.
