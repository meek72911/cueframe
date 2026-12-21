# Cueframe Studio preview releases

Cueframe Studio is independent and built on Isocast. Isocast Windows Lab is a separate benchmark project, not an app release.

| Platform | Existing artifact | Tested | Not verified |
| --- | --- | --- | --- |
| Windows x64 v0.2 | `Cueframe-Windows-x64-v0.2.zip` (unsigned portable preview) | Hosted Windows synthetic H.264 recording and playback; Direct mode decoded 900 frames in 30 seconds at 720p. | Real device and mic, game performance and live broadcast. |
| Android Recorder Lab v0.1 | `Isocast-Mobile-Lab-0.1.apk` (signed test build) and its separately packaged source | Package and archive inspection. Silent local 720p screen recording prototype. | Install, record, play and consent revocation on a physical phone. No audio, live streaming, desktop pairing or mobile Studio parity. |
| MCP adapter preview | Separate [MCP adapter](https://github.com/meek72911/cueframe-mcp) | Local MCP client fixture from the adapter's release scope. | Actual Codex on Windows. Not bundled in either app above. |

## Provenance

- Windows binary built at `3a8fc34a02b291c9418b8734a7cb4d4ebcf84c53`. The branding updates are later source-only changes, not part of this ZIP. Keep the actual launcher filename `Cueframe.exe` and the upstream license notices.
- Windows ZIP SHA-256: `09eb4c5ece1b93a698abfdb31a546586c8961ff8cb98c235dbfc45cec38c8fa6`.
- Windows launcher SHA-256: `5283062bb93486294a8cf21518113fabc4449e8d6b8c2e4d89f2fb323df65bc7`.
- Android APK SHA-256: `8779b5ce9fb7e069ffe550c0234c374ab80c9120be6c317992a63e4382fcacdf`. Source ZIP SHA-256: `33c4665c97fa2448d3e472d794b7d3b94c85597aa4d3980b3385c3db38e5007e`. Keep the existing package ID and signing identity for upgrades. Do not claim the original test APK contains any new branding.

Put the Windows package under a Windows prerelease and the Android prototype under a separately labeled Android prerelease when publishing. These notes do not indicate that a GitHub Release has already been published.
