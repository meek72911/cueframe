use isocast_mux::{AudioConfig, Config, Framing, VideoCodec, VideoConfig, VideoPacket, Writer};
use isocast_protocol::Container;
use std::{fs, path::Path, time::SystemTime};
fn main() -> anyhow::Result<()> {
    let raw = fs::read("pattern.h264")?;
    let mut starts = vec![];
    let mut sps = None;
    let mut pps = None;
    let mut key = false;
    let mut au = None;
    let mut frames = vec![];
    for i in 0..raw.len() - 3 {
        if raw[i..i + 3] == [0, 0, 1] {
            starts.push(i);
        }
    }
    starts.push(raw.len());
    for off in starts.windows(2) {
        let mut end = off[1];
        while raw[end - 1] == 0 {
            end -= 1
        }
        let n = &raw[off[0] + 3..end];
        match n[0] & 31 {
            7 => sps = Some(n),
            8 => pps = Some(n),
            5 => key = true,
            9 => {
                if let Some(a) = au {
                    frames.push((a, off[0] - 1, key));
                }
                au = Some(off[0] - 1);
                key = false
            }
            _ => {}
        }
    }
    frames.push((au.unwrap(), raw.len(), key));
    assert_eq!(frames.len(), 900);
    let sps = sps.unwrap();
    let pps = pps.unwrap();
    let mut avcc = vec![1, sps[1], sps[2], sps[3], 255, 225];
    avcc.extend_from_slice(&(sps.len() as u16).to_be_bytes());
    avcc.extend_from_slice(sps);
    avcc.push(1);
    avcc.extend_from_slice(&(pps.len() as u16).to_be_bytes());
    avcc.extend_from_slice(pps);
    let video = VideoConfig {
        codec: VideoCodec::H264,
        width: 1280,
        height: 720,
        timescale: 60000,
        frame_duration: 2000,
        decoder_config: avcc,
    };
    let mut w = Writer::create(
        Path::new("isocast-mux-synthetic.mp4"),
        Container::Mp4,
        SystemTime::now(),
        video,
        &[AudioConfig {
            channels: 2,
            priming: 1024,
        }],
        Config::default(),
    )?;
    let audio = fs::read("silence.aac")?;
    let mut ptr = 0;
    let mut at = 0u64;
    for (index, (a, b, sync)) in frames.into_iter().enumerate() {
        let pts = index as u64 * 2000;
        w.video(VideoPacket {
            data: raw[a..b].to_vec(),
            pts,
            dts: pts,
            sync,
            framing: Framing::AnnexB,
        })?;
        while at < ((index + 1) as u64 * 1600 + 1024) && ptr < audio.len() {
            let adts = &audio[ptr..ptr + 7];
            assert_eq!(adts[0], 0xff);
            let n = usize::from(adts[3] & 3) * 2048
                + usize::from(adts[4]) * 8
                + usize::from(adts[5] >> 5);
            let samples = (1441024 - at).min(1024) as u32;
            w.audio(0, audio[ptr + 7..ptr + n].to_vec(), at, samples)?;
            at += samples as u64;
            ptr += n;
        }
    }
    let stats = w.finish()?;
    println!("{stats:?}");
    assert_eq!(stats.video_frames, 900);
    assert_eq!(at, 1441024);
    Ok(())
}
