# Cueframe

A Windows streaming preview built on the Isocast 0.0.11 Rust engine. Rehearse privately, fix sound and layout issues, then move your setup into Isocast and run the show.

## Start

Extract the entire portable package and launch **Cueframe.exe**. A small local Rust server opens a window in Microsoft Edge or Chrome. The Windows package includes the upstream engine and desktop unchanged. Both are unsigned previews. The upstream installer targets Windows x64 build 19045 or later. Physical Windows testing is outstanding.

| Workspace | What it does | Where your work goes |
| --- | --- | --- |
| Quick studio | Mix one main source, facecam, microphone and game audio. Switch between four scenes, wide or portrait. | Save the last WebM manually. Keep the window visible. Short takes stop after five minutes or about 200 MB. |
| Windows capture | Make a timed H.264 MP4 with a full display, one window, a compatible camera, or a test pattern. Add a facecam, separate audio input, voice priority and optional separate video files. | Private Isocast recorder. The default folder is Videos/Cueframe in the user profile. |
| Live desk | Refresh active scenes and services, cut or fade, start and stop a selected main destination, switch replay on or off, save clips and mark a native recording. | Controls the local Isocast program. Review your program and credentials in its desktop window. |

**The two recording workflows are separate.** Quick studio keeps the preview local, even when a native broadcast is running. Disconnect active browser inputs before switching. The four scene buttons and keyboard shortcuts apply only to Quick studio. Use Windows capture to build a native collection.

## First show

1. Start with **Windows capture → Test pattern → Record 30s privately**. Read the results and play the take. Then test your own inputs. Timing runs from the engine start. Allow extra time to open devices and finish saving.
2. Use **Find devices** for cameras, cards and sound inputs. A PS5 needs compatible capture hardware. For a phone, mirror its screen on Windows first, then pick **App / phone → List open windows**. Window matching uses the app and title. Keep a unique, stable title. Check the result if the title or window changes.
3. Select the mic and game sound separately. All PC sound can include other apps. For HDMI audio select the card's audio input if one is exposed. Do a clap test. Adjust mic timing and try again. Use headphones to avoid echo. Voice priority lowers game volume as you speak.
4. **Save setup** creates a new file. **Use in Isocast** asks before creating and switching to a new collection and profile. With a facecam the setup includes combined, gameplay and camera scenes. Check active settings and destinations after switching. The original collection is still available in Isocast.
5. In **Live desk**, open Isocast and verify the actual program, microphone and service. Configure destinations and keys there. Refresh the desk for a snapshot of counters. Start only your chosen destination and confirm it. Stop explicitly and verify the service has ended. Replay and recording run independently of streaming.

## Scope

- A local rehearsal cannot predict upload capacity. Network outages, preview timing and encoder losses are different counters. The report shows native losses per file, summed across outputs. A track can exist but contain silence.
- The **Check PC** GPU refers to the main Isocast engine. The private recorder has its own process and may choose another adapter. No automatic GPU switching or Windows speed advantage is claimed.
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
