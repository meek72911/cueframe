# What makes a better Windows studio?

A streamer should be able to answer three questions before going live. What can viewers see? Can they hear my voice? Will the game stay smooth?

## One line per feature

| In this preview | What it does |
| --- | --- |
| Private rehearsal | Try the picture and sound for 30 seconds without contacting a streaming service. |
| Screen or window | Show the full monitor or just one game or app. |
| Direct recording | Save one source without composing a scene, or try 360p if you need a combined layout. |
| Console setup | Select the HDMI capture card and its audio input separately. |
| Phone screen | Add an Android or iPhone mirror window that is already running on the PC. |
| Facecam | Place yourself in a corner, then switch to a close-up. |
| Voice priority | Lower the game automatically while you speak. |
| Mic timing | Move the voice earlier or later in the Windows setup after a clap test. |
| Quiet break | Press 4 in Quick studio to hide the picture and mute the outgoing mix. |
| Portrait recording | Stack a landscape game and camera vertically in Quick studio. |
| Separate recordings | Keep clean camera and game footage alongside the combined native video. |
| Save a setup | Build a reusable Isocast collection from the Windows capture choices. |
| Live desk | Choose a configured service, switch scenes, check counters and stop that stream. |
| Replay and markers | Save recent native footage or flag an event in a running recording. |
| Mark a clip | Press K during a quick recording, then add notes and export the times. |
| Local report reader | Open a saved check and get advice without an AI account. |
| AI report reader | Let a compatible assistant explain one selected report without access to the controls. |
| Benchmark helper | Compare system load across recording tools on the same Windows computer. |

## Engineering priorities

1. **Prove the capture path.** Start with a silent pattern, then record a moving window, a mic and game sound. Require playback, a saved report and no unexplained interruptions. Test unplugging a camera, switching displays, filling a small test disk, sleep and recovery. Compare the GPU sample from each private capture with the actual routes in the engine logs.
2. **Protect gameplay.** Compare game-only, OBS, standalone Isocast and Cueframe on integrated graphics and Intel plus NVIDIA. Use the same game replay, encoder, bitrate, resolution, frame rate and preview state. Alternate run order. Log frame times, one-percent lows, CPU, GPU, RAM, missed output frames, audio gaps and sync. Repeat with hidden overlays and extra source files. Prioritize the first reproducible bottleneck. Choose 720p over a missed-frame 1080p setup only after measuring both.
3. **Make hardware setup predictable.** Test a PS5 with USB capture, headset routing and passthrough. Test the iQOO mirror in both orientations, USB reconnect, notifications and audio sharing. Add a guided sound check for USB and HDMI delay. Avoid a dedicated phone pairing feature until these work reliably.
4. **Qualify streaming.** With the account owner's approval use a private service test, disconnect the network briefly, confirm replay and recording integrity, then stop at the service. Check automatic live readings and early stop under load before longer unattended sessions.
5. **Earn the next features.** Test native dual horizontal and vertical canvases with a shared game and independent facecam placement. Add a one-click combined export only where the GPU handles it. Test signed installation, clean uninstall, update rollback and recovery before public distribution.

## Why reuse the engine?

Reviewed on 20 December 2026, India time. [Isocast v0.0.11](https://github.com/anomalyco/isocast/releases/tag/v0.0.11) ships an unsigned Windows preview with native encoding, separate recordings, hotkeys, diagnostics and an updated desktop. The [release commit](https://github.com/anomalyco/isocast/commit/e2b4f98f16521af163c8bbb1a74068e1f086d6f9) includes transitions, temporal effects and idle browser suspension. Reusing those avoids a second implementation.

- [GPU selection #334](https://github.com/anomalyco/isocast/pull/334) and [Media Foundation camera #350](https://github.com/anomalyco/isocast/pull/350) were open at review. Neither is assumed in the package. The virtual camera output differs from plugging in a webcam.
- [Live GPU recovery #329](https://github.com/anomalyco/isocast/pull/329) describes opt-in behavior. Cueframe leaves experimental switches unchanged.
- [The official benchmarks](https://github.com/anomalyco/isocast/blob/v0.0.11/docs/benchmarks.md) describe Apple hardware and synthetic workloads. They cannot establish a Windows lead.
- [OBS Quick Start](https://obsproject.com/kb/quick-start-guide) already includes automatic configuration and a mixer. Cueframe focuses on guided rehearsal, reviewable output counts and transferring a checked setup.
- [OBS performance guide](https://obsproject.com/kb/encoding-performance-troubleshooting/), [Android mirroring](https://github.com/Genymobile/scrcpy), [capture-card guidance](https://help.elgato.com/hc/en-us/articles/360040482032-HDCP-and-Elgato-Capture-devices) and [YouTube dual streaming](https://support.google.com/youtube/answer/2474026) informed the test cases.

This project leaves the private performance lab and upstream repository unchanged.
