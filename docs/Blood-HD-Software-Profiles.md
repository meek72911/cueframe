# Controlled offline HD software encoder/decoder tuning

Private development slice from exact HD source SHA `d5d00403d1eaa0b3a6621387b6dff5908a5a3293e6e909afc10333eeda15ec6a`. Same native Blood executable, same 30-frame 720p/1080p generated chart, fixed 30fps timestamps, FFV1 level3 BGRA/MKV, no audio, same complete frame-by-frame native oracle and post-encode verification. Codec/format/resolution/quality unchanged; only fixed encoder and decoder thread counts differ. No physical Windows device or actual live capture/streaming. Shared Linux cloud, not GPU/OBS benchmark.

## Tested fixed profiles
- `baseline`: encoder2 threads, decoder automatic; prior behavior.
- `balanced`: encoder2, verification decoder2.
- `memory`: encoder2, verification decoder1.
- `throughput`: encoder4, verification decoder2. Chosen as default **only for the explicit offline HD synthetic fixture**. All remain optional `--software=...`. Lower-resolution synthetic recorder and original Rust/Isocast runtime are unchanged. No live encoder recommendation from chart timings.

## Measured results (all exact independent decode)

Four profiles × two presets × three rotated paired trials; one unscored baseline warmup per resolution. Then focused five alternating baseline/throughput paired trials per resolution. Every one of 44 completed recordings independently decoded all expected bytes and frames, FFV1 only, timestamps within 0.334ms. Final 8-pair pooled medians:

| Resolution | Profile | End-to-end offline ms | Sampled peak tree RSS | Sampled CPU seconds lower bound | Median pipe p95 ms |
|---|---|---:|---:|---:|---:|
| 720p | baseline | 1434.90 | 263,768,064 B | 3.16 | 16.94 |
| 720p | throughput | 1204.44 | 260,276,224 B | 3.07 | 13.23 |
| 1080p | baseline | 2613.29 | 583,561,216 B | 6.26 | 47.05 |
| 1080p | throughput | 1942.43 | 529,719,296 B | 5.67 | 44.34 |

Throughput profile pooled elapsed medians are 16.1% lower at 720p and 25.7% lower at 1080p. RSS is ~1.3% and 9.2% lower; sampled CPU lower bounds 2.8% and 9.4% lower. Focused-only experiment had 720p just 3.9% elapsed improvement, higher sampled CPU and same RSS; 1080p 29.4% elapsed improvement but higher median pipe p95. Some individual runs were slower, shared runtime variability is visible in full receipts; do not claim guaranteed speedup or cherry-pick timing. Baseline initial 1080 range 1962–4445ms. Throughput initial range 1717–1823ms; focused range 1660–2346ms. These are one-second-timestamp clips; even throughput end-to-end offline medians exceed 1000ms at both resolutions including decode verification. No real-time software capture proof.

Resource sampling uses 20ms process-tree measurements on owned descendants; sum RSS may double-count shared pages and CPU observations are lower bounds. Timing contains process startup, native generated frame, fixture oracle validation, software encode, full decode verification, output close. Independent test decode is outside measured run. All frame hashes match native independent oracle SHA720p `f488313ee034a3beca042a99b61b316b6dba170813b3a9e584ccac31461e4ffe`, SHA1080p `0293ac82cc3880367b90be1639b2748ca249badf31f8bff7bbc7dfb735316c09`; container bytes may differ due timestamps/metadata.

Run from source checkout with official Blood/Clang/Rust, trusted FFmpeg/FFprobe and `psutil`:

```sh
export CUEFRAME_CORE_BIN="$PWD/cueframe-core"
python tests/hd_software_profiles.py
CUEFRAME_PROFILE_COMPARE=focused python tests/hd_software_profiles.py
```

This profile benchmark is intentionally private Linux software measurement. The Windows fixture CI acceptance uses actual codec/pixel correctness rather than timing thresholds. Future WGC/D3D11 + Media Foundation hardware encoder plan remains in [capture boundary](Blood-Program-Recording.md#next-native-windows-capture-boundary-design-only); no hardware path implemented or runtime-tested in this slice.

`memory` is a name for the decoder's one-thread bound, not a promise of minimum total RAM. Invalid or duplicate profile/cancel flags reject before any output file is created. The final no-flag default was rebuilt and passed the full 15-check HD acceptance, exact output/PTS preserved at both resolutions; one subsequent run during other cloud work took 1.243s/2.654s, illustrating timing variability rather than a universal frame-rate promise.
