#!/bin/sh
# From the test directory, pass a verified upstream v0.0.11 source path.
# A fresh temp directory ensures no recordings are overwritten.
set -eu
engine=$(realpath "${1:?Path to Isocast v0.0.11 source tree}")
testdir=$(mktemp -d)
echo "Working in $testdir"
mkdir -p "$testdir/src"
cp mux/src/main.rs "$testdir/src/"
cp mux/Cargo.lock "$testdir/"
sed "s|../../upstream/isocast|$engine|g" mux/Cargo.toml > "$testdir/Cargo.toml"
cd "$testdir"
ffmpeg -loglevel error -f lavfi -i 'testsrc2=size=1280x720:rate=30:duration=30' -an -pix_fmt yuv420p -c:v libx264 -g 60 -preset ultrafast -tune zerolatency -x264-params 'aud=1:repeat-headers=1:bframes=0:scenecut=0' -f h264 pattern.h264
ffmpeg -loglevel error -f lavfi -i 'anullsrc=sample_rate=48000:channel_layout=stereo' -t 30 -c:a aac -b:a 128k -f adts silence.aac
cargo run --locked
ffprobe -v error -count_frames -show_entries stream=codec_name,width,height,avg_frame_rate,duration,nb_read_frames,sample_rate -of json isocast-mux-synthetic.mp4
ffmpeg -v error -xerror -i isocast-mux-synthetic.mp4 -f null -
ffmpeg -v error -xerror -i pattern.h264 -map 0:v -f hash -hash sha256 - > input-hash.txt
ffmpeg -v error -xerror -i isocast-mux-synthetic.mp4 -map 0:v -f hash -hash sha256 - > output-hash.txt
cmp input-hash.txt output-hash.txt
echo "All decoded frames matched the original encoded input."
