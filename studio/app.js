'use strict';
const $ = (id) => document.getElementById(id);
const paths = {
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3v1m0 4h.01',
  film: 'M3 4h18v16H3zM7 4v16M17 4v16M3 9h4m10 0h4M3 15h4m10 0h4',
  record: 'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
  wide: 'M2 5h20v14H2z',
  screen: 'M2 3h20v14H2zM12 17v4m-5 0h10',
  card: 'M4 7h16l2 11-5-3H7l-5 3zM7 10v3m-1.5-1.5h3M16 11h.1m2 2h.1',
  cam: 'M2 5h13v14H2zM15 10l7-4v12l-7-4',
  phone: 'M6 2h12v20H6zM11 18h2',
  mic: 'M9 6a3 3 0 1 1 6 0v5a3 3 0 1 1-6 0zM5 11a7 7 0 0 0 14 0M12 18v4',
  wave: 'M2 10v4m5-9v14m5-17v20m5-17v14m5-9v4',
  off: 'M12 2v10M7 5a9 9 0 1 0 10 0',
  play: 'M6 3l14 9-14 9z',
  pulse: 'M1 12h6l3-9 4 18 4-9h5',
  type: 'M4 7V4h16v3M12 4v16M8 20h8',
  expand: 'M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6',
  x: 'M5 5l14 14M19 5 5 19',
  audio: 'M2 9h5l5-5v16l-5-5H2zM16 8q4 4 0 8m3-11q7 7 0 14',
  mute: 'M2 9h5l5-5v16l-5-5H2zM16 9l6 6m0-6-6 6',
};
const icon = (name, d = paths[name]) =>
  '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
  d +
  '"/></svg>';
document
  .querySelectorAll('[data-icon]')
  .forEach((el) => el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)));
const canvas = $('view'),
  ctx = canvas.getContext('2d', { alpha: false });
let titles = ['Starting soon', 'Game screen', 'Camera', 'Be right back'],
  cards = [],
  scene = 0,
  pos = 3,
  portrait = false;
let ac,
  dest,
  master,
  main = null,
  cam = null,
  mic = null,
  session = null,
  last = null,
  pending = false;
let reserved = false,
  starting = false;
// The native engine and the browser must not race for the same devices.
window.cueframeStudio = Object.freeze({
  get busy() {
    return !!session || pending || starting;
  },
  get devices() {
    return [main, cam, mic].filter(Boolean).length;
  },
  reserve() {
    if (reserved || this.busy || this.devices) return false;
    reserved = true;
    // Give the native compositor the memory used by the private preview.
    releaseCards();
    canvas.width = canvas.height = 1;
    refresh();
    return true;
  },
  release() {
    if (reserved) {
      reserved = false;
      redraw();
      refresh();
    }
  },
});
const names = {
  screen: 'PC or window',
  card: 'PS5 / HDMI',
  phone: 'Phone screen',
  cam: 'Facecam',
  mic: 'Microphone',
};
const channels = {
  game: { label: 'Game', volume: 70 },
  voice: { label: 'Mic', volume: 90 },
  mix: { label: 'Output', volume: 90 },
};
const note = (t) => ($('tip').textContent = t);
const close = () => {
  $('modal').close();
};
$('close').onclick = close;
$('modal').onclose = () => {
  $('inside').replaceChildren();
};
function show(title, html) {
  $('heading').textContent = title;
  $('inside').innerHTML = html;
  if (!$('modal').open) $('modal').showModal();
}
$('help').onclick = () =>
  show(
    'Your first recording',
    '<ol><li>Choose a screen, capture card or mirrored phone window. Connect a mic and a facecam if you like.</li><li>Select Gameplay to see your picture. Click a corner to move your facecam. Camera shows only your face and mic.</li><li>Run Stream Check, speak and move for 30 seconds, then play it back. Save your take before closing.</li></ol><p>Press 1–4 to switch scenes while this window has focus. Press 4 for a silent break. Press M to mute your mic. Press K while recording to mark a moment. Name your highlights in Last take and save the markers beside your video. A landscape game and a facecam stack in portrait mode. Choose a top or bottom corner to move the camera.</p><p>If you hear speech before the lips move, add a little mic delay and test again.</p><p>Preview does not play your sound back to avoid echo. Use headphones. Keep the studio visible during recording. Short takes stop at 5 minutes or about 200 MB. Only the last take is kept in memory.</p>',
  );
function releaseCards() {
  for (const card of cards) if (card) card.width = card.height = 1;
  cards = [];
}
function redraw() {
  const y = Number($('size').value),
    x = (y * 16) / 9;
  canvas.width = portrait ? y : x;
  canvas.height = portrait ? x : y;
  releaseCards();
  $('scenes').innerHTML = ['Intro', 'Gameplay', 'Camera', 'Break']
    .map(
      (s, i) =>
        '<button aria-pressed="' +
        (scene === i) +
        '"><img alt="" class="thumb" src="' +
        artwork(280, 158, i, '').toDataURL('image/jpeg', 0.85) +
        '">' +
        s +
        '</button>',
    )
    .join('');
  Array.from($('scenes').children).forEach((btn, i) => (btn.onclick = () => choose(i)));
  draw();
}
function choose(i) {
  scene = i;
  Array.from($('scenes').children).forEach((btn, k) => btn.setAttribute('aria-pressed', i === k));
  if (i === 3) note('Break hides all video feeds and silences the output. Devices stay connected.');
  else if (i === 1 && !main)
    note('Add a screen, capture card or mirrored phone. The title card is showing for now.');
  else if (i === 2 && !cam) note('Add a facecam to replace the camera title card.');
  else
    note(
      i === 0
        ? 'Intro hides video feeds. Your microphone stays in the mix.'
        : 'Run a private check and listen to your recording.',
    );
  mix();
  draw();
  wake();
}
$('titleBtn').onclick = () => {
  show(
    'Scene title',
    '<p>Shown on this scene when there is no video feed.</p><input type="text" maxlength="35" id="titleText" aria-label="Scene title"><button id="saveTitle" class="accent">Apply</button>',
  );
  $('titleText').value = titles[scene];
  $('saveTitle').onclick = () => {
    titles[scene] = $('titleText').value.trim();
    cards[scene] = artwork(canvas.width, canvas.height, scene, titles[scene]);
    draw();
    close();
  };
};
function deviceResolution() {
  const height = Number($('size').value);
  return { width: { ideal: (height * 16) / 9 }, height: { ideal: height }, frameRate: { ideal: 30 } };
}
$('size').onchange = () => {
  redraw();
  for (const source of [main, cam]) {
    if (source?.key !== 'card' && source?.key !== 'cam') continue;
    source.stream
      .getVideoTracks()[0]
      .applyConstraints(deviceResolution())
      .catch(() => {
        note('Device resolution stayed unchanged. The studio will scale it to your selected size.');
      });
  }
};
$('format').onclick = () => {
  portrait = !portrait;
  $('format').innerHTML = icon('wide') + (portrait ? '9:16' : '16:9');
  redraw();
};
$('full').onclick = () => canvas.requestFullscreen?.();
for (let i = 0; i < 4; i++) {
  const b = document.createElement('button');
  b.setAttribute('aria-label', ['Top left', 'Top right', 'Bottom left', 'Bottom right'][i]);
  b.innerHTML = icon('', paths.wide + 'M' + (i % 2 ? 14 : 5) + ' ' + (i > 1 ? 13 : 8) + 'h5v3h-5z');
  b.onclick = () => {
    pos = i;
    Array.from($('positions').children).forEach((el, k) => el.setAttribute('aria-pressed', i === k));
    draw();
  };
  b.setAttribute('aria-pressed', i === pos);
  $('positions').append(b);
}
function draw() {
  if (reserved) return;
  const w = canvas.width,
    h = canvas.height,
    feed = scene === 1 ? main : scene === 2 ? cam : null;
  const visible = (source) =>
    source?.video?.readyState >= 2 &&
    source.video.videoWidth &&
    source.video.videoHeight &&
    !source.videoPaused;
  function fit(v, x, y, bw, bh) {
    const k = Math.min(bw / v.videoWidth, bh / v.videoHeight),
      vw = v.videoWidth * k,
      vh = v.videoHeight * k;
    ctx.drawImage(v, x + (bw - vw) / 2, y + (bh - vh) / 2, vw, vh);
  }
  // A landscape game and facecam share the vertical frame without covering game UI.
  if (
    portrait &&
    scene === 1 &&
    visible(feed) &&
    visible(cam) &&
    feed.video.videoWidth > feed.video.videoHeight
  ) {
    const vh = (w * feed.video.videoHeight) / feed.video.videoWidth;
    const ch = Math.min(h - vh, (w * cam.video.videoHeight) / cam.video.videoWidth);
    const top = (h - vh - ch) / 2;
    ctx.fillStyle = '#090a0d';
    ctx.fillRect(0, 0, w, h);
    fit(feed.video, 0, top + (pos > 1 ? 0 : ch), w, vh);
    fit(cam.video, 0, top + (pos > 1 ? vh : 0), w, ch);
    return;
  }
  if (visible(feed)) {
    ctx.fillStyle = '#090a0d';
    ctx.fillRect(0, 0, w, h);
    fit(feed.video, 0, 0, w, h);
  } else {
    cards[scene] ??= artwork(w, h, scene, titles[scene]);
    ctx.drawImage(cards[scene], 0, 0);
  }
  if (scene === 1 && visible(cam)) {
    const bw = w * (portrait ? 0.38 : 0.235),
      bh = (bw * 9) / 16,
      pad = w * 0.025,
      x = pos % 2 ? w - pad - bw : pad,
      y = pos > 1 ? h - pad - bh : pad;
    ctx.save();
    ctx.beginPath();
    ctx.roundRect(x, y, bw, bh, 12);
    ctx.strokeStyle = '#fff';
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.clip();
    ctx.fillStyle = '#000';
    ctx.fillRect(x, y, bw, bh);
    fit(cam.video, x, y, bw, bh);
    ctx.restore();
  }
}
function analyser(input) {
  const a = ac.createAnalyser();
  a.fftSize = 1024;
  input.connect(a);
  const data = new Float32Array(a.fftSize);
  return () => {
    a.getFloatTimeDomainData(data);
    let peak = 0;
    for (const v of data) peak = Math.max(peak, Math.abs(v));
    return peak;
  };
}
function audio() {
  if (!ac) {
    ac = new AudioContext();
    dest = ac.createMediaStreamDestination();
    master = ac.createGain();
    const limiter = ac.createDynamicsCompressor();
    limiter.threshold.value = -5;
    limiter.ratio.value = 12;
    limiter.knee.value = 3;
    master.connect(limiter);
    limiter.connect(dest);
    channels.mix.read = analyser(limiter);
  }
  return ac.resume();
}
for (const [key, ch] of Object.entries(channels)) {
  const row = document.createElement('div');
  row.className = 'channel';
  row.innerHTML =
    '<div class="row"><h3>' +
    ch.label +
    '</h3><span></span><button class="bare" aria-label="Mute ' +
    ch.label +
    '"></button></div><div class="meter"><div></div></div><input aria-label="' +
    ch.label +
    ' volume" type="range" min="0" max="120" value="' +
    ch.volume +
    '">';
  $('channels').append(row);
  ch.meter = row.querySelector('.meter div');
  ch.status = row.querySelector('span');
  ch.btn = row.querySelector('button');
  ch.btn.onclick = () => {
    ch.muted = !ch.muted;
    mix();
  };
  row.querySelector('input').oninput = (e) => {
    ch.volume = Number(e.target.value);
    mix();
  };
}
const syncControl = document.createElement('label');
syncControl.className = 'channel';
syncControl.style.display = 'block';
syncControl.innerHTML =
  '<span class="row">Mic delay <output id="delayLabel">0 ms</output></span><input id="micDelay" aria-label="Mic delay in milliseconds" type="range" min="0" max="1000" step="10" value="0">';
syncControl.title = 'If you hear your voice before you see your lips move, add a little delay.';
$('channels').after(syncControl);
$('micDelay').oninput = () => {
  const ms = Number($('micDelay').value);
  $('delayLabel').value = ms + ' ms';
  if (channels.voice.delay)
    channels.voice.delay.delayTime.setTargetAtTime(ms / 1000, ac.currentTime, 0.015);
};
let talkingUntil = 0,
  ducking = false;
// Recreate the delay buffer at private boundaries so delayed preview speech
// cannot emerge when the operator starts a take or unmutes the microphone.
function clearMicBuffer(ch) {
  if (!ch.gate) return;
  ch.gate.disconnect();
  ch.delay?.disconnect();
  ch.delay = ac.createDelay(1.1);
  ch.delay.delayTime.value = Number($('micDelay').value) / 1000;
  ch.gate.connect(ch.delay).connect(ch.gain);
}
function mix() {
  for (const [k, ch] of Object.entries(channels)) {
    const silent = scene === 3 || (k === 'game' && scene !== 1) || ch.paused,
      gain = ch.muted || silent ? 0 : ch.volume / 100;
    ch.btn.innerHTML = icon(ch.muted ? 'mute' : 'audio');
    ch.btn.setAttribute('aria-pressed', !!ch.muted);
    ch.status.textContent = !ch.read
      ? 'Off'
      : ch.muted
        ? 'Muted'
        : silent
          ? 'Hidden'
          : k === 'game' && ducking
            ? 'Lowered'
            : ch.volume + '%';
    const node = k === 'mix' ? master : ch.gain;
    if (node) {
      const value = gain * (k === 'game' && ducking ? 0.27 : 1);
      node.gain.cancelScheduledValues(ac.currentTime);
      if (!gain) node.gain.setValueAtTime(0, ac.currentTime);
      else node.gain.setTargetAtTime(value, ac.currentTime, 0.025);
    }
    // Mute before and after the delay line to keep private speech out of it.
    if (ch.gate) {
      const open = !!gain && !channels.mix.muted && channels.mix.volume > 0;
      if (!open && ch.gate.gain.value) {
        talkingUntil = 0;
        clearMicBuffer(ch);
      }
      ch.gate.gain.value = open ? 1 : 0;
    }
  }
}
$('duck').onchange = mix;
$('noise').onchange = async () => {
  try {
    await mic?.stream.getAudioTracks()[0].applyConstraints({ noiseSuppression: $('noise').checked });
  } catch {
    note('This mic does not support noise reduction.');
  }
};
function meters() {
  const now = performance.now();
  for (const [key, ch] of Object.entries(channels)) {
    const v = ch.read?.() || 0;
    ch.meter.style.marginLeft = Math.min(100, Math.max(0, 100 + 40 * Math.log10(v || 0.001))) + '%';
    if (key === 'voice' && ch.gate?.gain.value && v > 0.04) talkingUntil = now + 450;
    if (session && !session.stopping) session.peaks[key] = Math.max(session.peaks[key] || 0, v);
  }
  const next = $('duck').checked && !!channels.voice.gate?.gain.value && now < talkingUntil;
  if (next !== ducking) {
    ducking = next;
    mix();
  }
}
function active(key) {
  return key === 'mic' ? mic : key === 'cam' ? cam : main?.key === key ? main : null;
}
function refresh() {
  for (const [k, label] of Object.entries(names)) {
    const b = $('src-' + k),
      on = !!active(k);
    b.classList.toggle('on', on);
    b.innerHTML = icon(k) + '<span>' + label + '</span><b>' + (on ? '−' : '+') + '</b>';
    b.title = on ? 'Remove ' + label : 'Add ' + label;
    b.disabled = pending || reserved || starting || !!session?.stopping;
  }
  const n = [main, cam, mic].filter(Boolean).length;
  $('count').textContent = n;
  $('clear').disabled = !n && !pending;
  const block = pending || reserved || starting;
  $('record').disabled = !!session?.stopping || (!session && block);
  $('test').disabled = $('relay').disabled = block || !!session;
  mix();
  wake();
}
function detachAudio(f) {
  if (f.ch) {
    if (f.ch === channels.voice) talkingUntil = 0;
    f.ch.paused = false;
    f.ch.input?.disconnect();
    f.ch.delay?.disconnect();
    f.ch.gate?.disconnect();
    f.ch.delay = f.ch.gate = null;
    f.ch.gain?.disconnect();
    f.ch.read = null;
    f.ch.gain = null;
    f.ch.input = null;
    f.ch = null;
  }
}
function watchTrack(f, track) {
  const isVideo = track.kind === 'video';
  const name = f.key === 'mic' ? 'Microphone' : names[f.key] + (isVideo ? ' video' : ' sound');
  const available = () => active(f.key) === f && (isVideo || !!f.ch);
  function warn(message) {
    if (session && !session.stopping) {
      session.changed = true;
      if (session.incidents.length < 12)
        session.incidents.push(clock((performance.now() - session.began) / 1000) + ' · ' + message);
    }
    note(message);
  }
  track.onmute = () => {
    if (!available()) return;
    if (isVideo) f.videoPaused = true;
    else f.ch.paused = true;
    mix();
    draw();
    warn(name + ' paused. Check the source.');
  };
  track.onunmute = () => {
    if (!available()) return;
    if (isVideo) f.videoPaused = false;
    else f.ch.paused = false;
    mix();
    draw();
    wake();
    note(name + ' is back.');
  };
  track.onended = () => {
    if (!available()) return;
    if (!isVideo && f.video) {
      // Some capture cards and screen pickers lose only the audio endpoint.
      detachAudio(f);
      refresh();
      warn(name + ' disconnected. Video is still on. Reconnect the source to restore sound.');
      return;
    }
    const onAir = isVideo && session && ((f === main && scene === 1) || (f === cam && scene === 2));
    if (onAir) choose(3);
    disconnect(f);
    warn(
      name +
        ' disconnected.' +
        (onAir
          ? ' Switched to silent Break. Reconnect and choose a scene.'
          : ' Reconnect it to continue.'),
    );
  };
  if (track.readyState === 'ended') track.onended();
  else if (track.muted) track.onmute();
}
function disconnect(f) {
  if (!f) return;
  detachAudio(f);
  if (f.video) {
    f.video.pause();
    f.video.srcObject = null;
  }
  f.stream.getTracks().forEach((t) => t.stop());
  if (f === main) main = null;
  if (f === cam) cam = null;
  if (f === mic) mic = null;
  if (session) session.changed = true;
  refresh();
  draw();
}
let connectionEpoch = 0;
$('clear').onclick = () => {
  // A pending permission prompt may resolve after disconnect. Ignore its tracks.
  connectionEpoch++;
  choose(3);
  [main, cam, mic].forEach(disconnect);
};
async function connect(key, id, aid) {
  if (reserved || pending || starting || session?.stopping) return;
  pending = true;
  const requestedAt = connectionEpoch, requestedBy = session;
  const cancelled = () => requestedAt !== connectionEpoch || requestedBy !== session || session?.stopping;
  refresh();
  let stream;
  try {
    const resume = audio();
    const opts = {
      ...deviceResolution(),
      ...(id ? { deviceId: { exact: id } } : {}),
    };
    if (key === 'screen' || key === 'phone')
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 30 },
        audio: true,
        selfBrowserSurface: 'exclude',
        systemAudio: 'include',
      });
    else
      stream = await navigator.mediaDevices.getUserMedia({
        video: key === 'mic' ? false : opts,
        audio:
          key === 'mic'
            ? {
                noiseSuppression: $('noise').checked,
                echoCancellation: true,
                ...(id ? { deviceId: { exact: id } } : {}),
              }
            : key === 'card' && aid
              ? { deviceId: { exact: aid } }
              : false,
      });
    await resume;
    if (cancelled()) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    // Avoid an active mic leaking through a second channel when its own fader is muted.
    const other = key === 'mic' ? main : mic;
    const inputId = stream.getAudioTracks()[0]?.getSettings().deviceId;
    if (
      (key === 'card' || (key === 'mic' && other?.key === 'card')) &&
      inputId &&
      inputId === other?.stream.getAudioTracks()[0]?.getSettings().deviceId
    ) {
      stream.getTracks().forEach((track) => track.stop());
      note(
        'That audio input is already in use. Pick a different mic or connect the card with video only.',
      );
      return;
    }
    const f = { key, stream };
    if (key !== 'mic') {
      f.video = document.createElement('video');
      f.video.muted = true;
      f.video.playsInline = true;
      f.video.srcObject = stream;
      // An unplugged USB camera can leave play() waiting forever for its first frame.
      let deadline;
      try {
        await Promise.race([
          f.video.play(),
          new Promise((_, reject) => {
            deadline = setTimeout(() => reject(new Error('No preview frame')), 10000);
          }),
        ]);
      } finally {
        clearTimeout(deadline);
      }
      if (cancelled() || stream.getVideoTracks()[0]?.readyState !== 'live') {
        f.video.pause();
        f.video.srcObject = null;
        stream.getTracks().forEach((track) => track.stop());
        if (!cancelled()) note('No live picture. Reconnect your video device.');
        return;
      }
    }
    if (!['cam', 'mic'].includes(key)) disconnect(main);
    if (stream.getAudioTracks().length) {
      const ch = (f.ch = key === 'mic' ? channels.voice : channels.game);
      ch.input = ac.createMediaStreamSource(stream);
      ch.gain = ac.createGain();
      ch.gain.gain.value = 0;
      if (key === 'mic') {
        ch.gate = ac.createGain();
        ch.gate.gain.value = 0;
        ch.input.connect(ch.gate);
        clearMicBuffer(ch);
      } else ch.input.connect(ch.gain);
      ch.gain.connect(master);
      ch.read = analyser(ch.gain);
    }
    if (key === 'mic') mic = f;
    else if (key === 'cam') cam = f;
    else main = f;
    if (session) session.changed = true;
    for (const track of stream.getTracks()) watchTrack(f, track);
    if (active(key) !== f) return;
    if (key !== 'mic' && scene !== 3) choose(main ? 1 : 2);
    if (scene === 3) {
      note('Connected privately. Choose Gameplay or Camera to leave Break.');
      return;
    }
    note(
      f === main && !f.ch
        ? 'Video connected without game sound. Share audio in the picker or connect the card’s audio input.'
        : names[key] + ' connected. Check your mix, then run a rehearsal.',
    );
  } catch (e) {
    stream?.getTracks().forEach((t) => t.stop());
    note(
      e.name === 'NotAllowedError'
        ? 'Sharing cancelled or blocked. Allow access and try again.'
        : 'Device unavailable. Check the connection and permissions in desktop Edge or Chrome.',
    );
  } finally {
    pending = false;
    refresh();
  }
}
async function device(key) {
  const video = key !== 'mic',
    card = key === 'card';
  show(
    names[key],
    '<p>' +
      (card
        ? 'Connect PS5 HDMI to a USB capture card. Select its video and matching audio. A headset may change where your console sends sound.'
        : 'Choose your device. Device names may appear only after you grant access.') +
      '</p><select id="pick" aria-label="Device"></select>' +
      (card
        ? '<select id="pickAudio" aria-label="Capture card audio"><option value="">Video only</option></select>'
        : '') +
      '<button id="attach" class="accent" disabled>Connect</button>',
  );
  const pick = $('pick'),
    add = $('attach'),
    a = $('pickAudio');
  try {
    let n = 0,
      j = 0;
    for (const d of await navigator.mediaDevices.enumerateDevices()) {
      if (d.kind === (video ? 'videoinput' : 'audioinput')) {
        n++;
        pick.add(new Option(d.label || 'Device ' + n, d.deviceId));
      }
      if (card && d.kind === 'audioinput' && d.deviceId) {
        j++;
        a.add(new Option(d.label || 'Audio input ' + j, d.deviceId));
      }
    }
  } catch {}
  if (!pick.length) pick.add(new Option('Default device', ''));
  add.disabled = false;
  add.onclick = () => {
    close();
    connect(key, pick.value, a?.value);
  };
}
for (const [key, label] of Object.entries(names)) {
  const b = document.createElement('button');
  b.className = 'source';
  b.id = 'src-' + key;
  $('sources').append(b);
  b.onclick = () => {
    if (active(key)) {
      disconnect(active(key));
      note(label + ' removed.');
      return;
    }
    if (key === 'screen') connect(key);
    else if (key === 'phone') {
      show(
        'Show your phone',
        '<p>Mirror your phone on the PC first, for example with scrcpy on Android. Turn on Do Not Disturb, then pick just the mirror window. Audio depends on what you share.</p><button class="accent" id="phonePick">Choose mirror window</button>',
      );
      $('phonePick').onclick = () => {
        close();
        connect(key);
      };
    } else device(key);
  };
}
document.addEventListener('keydown', (e) => {
  if (
    reserved ||
    $('modal').open ||
    e.repeat ||
    e.ctrlKey ||
    e.altKey ||
    e.metaKey ||
    e.target.matches('textarea,select,input:not([type=range]):not([type=checkbox])') ||
    e.target.isContentEditable
  )
    return;
  if (/^[1-4]$/.test(e.key)) choose(Number(e.key) - 1);
  if (e.key.toLowerCase() === 'm') channels.voice.btn.click();
  if (e.key.toLowerCase() === 'k') addQuickMarker();
});

const relayEnabled = /* RELAY */false;
$('relay').hidden = !relayEnabled;
const clock = (s) =>
  [Math.floor(s / 60), Math.floor(s % 60)].map((i) => String(i).padStart(2, '0')).join(':');
const quickMark = document.createElement('button');
quickMark.id = 'quickMark';
quickMark.className = 'bare';
quickMark.title = 'Mark this moment (K). Add notes after recording.';
quickMark.setAttribute('aria-keyshortcuts', 'K');
quickMark.hidden = true;
quickMark.onclick = addQuickMarker;
$('time').after(quickMark);
function addQuickMarker() {
  if (!session || session.stopping) return;
  const markers = session.markers;
  const ms = Math.round(performance.now() - session.began);
  const label = ['Intro', 'Gameplay', 'Camera', 'Break'][scene];
  markers.push({ ms, scene: label, note: '' });
  quickMark.textContent = 'Mark · K (' + markers.length + ')';
  note('Marked ' + markerTime(ms) + ' · Add a note in Last take.');
}
function markerTime(ms) {
  return clock(ms / 1000) + '.' + String(ms % 1000).padStart(3, '0');
}
function unsavedTake() {
  return last && (!last.saved || (last.markers.length && !last.markersSaved));
}
function busy(mode) {
  const b = !!mode;
  quickMark.hidden = !b;
  quickMark.textContent = 'Mark · K';
  $('format').disabled = $('size').disabled = $('library').disabled = b;
  $('library').disabled = b || !last;
  $('test').disabled = b;
  $('relay').disabled = b;
  $('record').innerHTML = icon(b ? 'x' : 'record') + (b ? 'Stop' : 'Record');
  $('record').classList.toggle('stop', b);
  $('state').innerHTML =
    '<i></i>' +
    ({ test: 'Private check', record: 'Recording', relay: 'Local RTMP' }[mode] || 'Local preview');
  $('state').classList.toggle('busy', b);
}
function send(s, path, body) {
  s.queue = s.queue
    .then(async () => {
      if (s.failure) return;
      const res = await fetch('./' + path, {
        method: 'POST',
        headers: { 'X-Cueframe': '1' },
        signal: AbortSignal.timeout(10000),
        body,
      });
      if (!res.ok) throw Error();
      if (path === 'start') s.ownsRelay = true;
    })
    .catch(() => {
      s.failure = true;
      if (session === s) stop();
    });
}
async function start(mode) {
  if (session || pending || reserved || starting) return;
  if (
    unsavedTake() &&
    !confirm('Replace unsaved video or clip markers? Use Last take to save them first.')
  )
    return;
  let stream;
  starting = true;
  refresh();
  try {
    await audio();
    if (session) return;
    clearMicBuffer(channels.voice);
    mix();
    draw();
    const type = ['video/webm;codecs=vp8,opus', 'video/webm;codecs=vp9,opus', 'video/webm'].find((t) =>
      MediaRecorder.isTypeSupported(t),
    );
    if (!type) throw Error();
    // Explicitly request one frame per draw, avoiding two competing clocks.
    stream = canvas.captureStream(
      typeof CanvasCaptureMediaStreamTrack !== 'undefined' &&
        CanvasCaptureMediaStreamTrack.prototype.requestFrame
        ? 0
        : 30,
    );
    stream.addTrack(dest.stream.getAudioTracks()[0].clone());
    const r = new MediaRecorder(stream, {
      mimeType: type,
      videoBitsPerSecond: $('size').value === '1080' ? 6000000 : 3500000,
      audioBitsPerSecond: 128000,
    });
    const s = {
      mode,
      r,
      stream,
      chunks: [],
      markers: [],
      incidents: [],
      base: 'Cueframe-' + Date.now(),
      bytes: 0,
      peaks: {},
      draws: 0,
      queue: Promise.resolve(),
      began: performance.now(),
      hadMic: !!mic,
      hadGame: !!main,
      hadAudio: !!main?.ch,
      cardOnly: !((scene === 1 && main) || (scene === 2 && cam)),
      width: canvas.width,
      height: canvas.height,
    };
    r.ondataavailable = (e) => {
      if (!e.data.size) return;
      s.bytes += e.data.size;
      s.chunks.push(e.data);
      if (mode === 'relay') {
        s.backlog = (s.backlog || 0) + e.data.size;
        if (s.backlog > 8000000) {
          s.failure = true;
          stop();
          return;
        }
        send(s, 'chunk', e.data);
        s.queue = s.queue.then(() => (s.backlog -= e.data.size));
      }
      if (s.bytes >= 200e6) stop();
    };
    r.onerror = () => {
      s.failure = true;
      stop();
    };
    r.onstop = () => finish(s);
    r.start(500);
    session = s;
    busy(mode);
    due = 0;
    wake();
    if (mode === 'relay') send(s, 'start', '');
    if (last) URL.revokeObjectURL(last.url);
    last = null;
    note(
      mode === 'test'
        ? 'Move and speak for 30 seconds. Keep this window visible.'
        : 'Keep this window visible. Recording stops after 5 minutes or about 200 MB.',
    );
    s.timer = setTimeout(stop, mode === 'test' ? 30000 : 300000);
  } catch {
    stream?.getTracks().forEach((t) => t.stop());
    note('Could not start. Open the studio in desktop Edge or Chrome and allow recording.');
  } finally {
    starting = false;
    refresh();
  }
}
function stop() {
  if (!session || session.stopping) return;
  const s = session;
  s.stopping = true;
  s.end = performance.now();
  clearTimeout(s.timer);
  refresh();
  if (s.r.state !== 'inactive') s.r.stop();
}
async function finish(s) {
  clearTimeout(s.timer);
  s.stream.getTracks().forEach((t) => t.stop());
  s.end ??= performance.now();
  s.stopping = true;
  refresh();
  if (s.mode === 'relay') {
    await s.queue;
    // A rejected start can mean another tab owns the relay. Leave that relay alone.
    if (s.ownsRelay) {
      s.ownsRelay = false;
      try {
        const r = await fetch('./stop', {
          method: 'POST',
          headers: { 'X-Cueframe': '1' },
          signal: AbortSignal.timeout(12000),
        });
        if (!r.ok) s.failure = true;
      } catch {
        s.failure = true;
      }
    }
  }
  $('time').textContent = '00:00';
  if (!s.bytes) {
    session = null;
    busy(null);
    refresh();
    note(
      s.mode === 'relay' && s.failure
        ? 'Relay did not start. Check the receiver and close any other relay session before retrying.'
        : 'No file was produced. Retry with 720p and keep the preview visible.',
    );
    return;
  }
  const duration = ((s.end || performance.now()) - s.began) / 1000;
  const blob = new Blob(s.chunks, { type: 'video/webm' });
  const report = {
    schema: 1,
    seconds: +duration.toFixed(2),
    width: s.width,
    height: s.height,
    draws: s.draws,
    estimated_missed: Math.max(0, Math.round(duration * 30) - s.draws),
    mic_present: s.hadMic,
    game_present: s.hadGame,
    game_audio: s.hadAudio,
    mic_peak: s.peaks.voice || 0,
    output_peak: s.peaks.mix || 0,
    title_only_at_start: s.cardOnly,
    changed: !!s.changed,
    source_events: s.incidents,
    hidden: !!s.hidden,
    interrupted: !!s.failure,
    check: s.mode === 'test',
  };
  if (report.check && blob.size < 48000000) {
    try {
      report.encoded_frames = webmFrames(new Uint8Array(await blob.arrayBuffer()));
    } catch {
      report.encoded_frames = null;
    }
  }
  last = { report, url: URL.createObjectURL(blob), mode: s.mode, markers: s.markers, base: s.base };
  session = null;
  busy(null);
  refresh();
  note('Take ready. Watch it back and save it before closing.');
  review();
}
function review() {
  const r = last.report,
    tips = [];
  if (r.hidden)
    tips.push('The studio was hidden. Keep the window visible so the picture keeps updating.');
  if (r.interrupted)
    tips.push(
      last.mode === 'relay'
        ? 'Local stream interrupted. Save the copy, then check FFmpeg and the local receiver on port 1935.'
        : 'Recording interrupted. Check playback before retrying.',
    );
  if (r.check && r.seconds < 29.5)
    tips.push('Stopped early. Run the full 30 seconds for a complete rehearsal.');
  if (r.title_only_at_start)
    tips.push('You started on a title card. Choose Gameplay or Camera to test a live picture.');
  if (r.source_events.length) tips.push(...r.source_events);
  else if (r.changed)
    tips.push('A source changed. Check that the right picture and sound stayed connected.');
  if (!r.mic_present) tips.push('No microphone at the start. Add one for commentary.');
  else if (r.mic_peak < 0.012) tips.push('Mic was very quiet. Check mute, input and mic level.');
  if (r.game_present && !r.game_audio)
    tips.push('No game audio input at the start. Enable audio sharing or pick the card’s audio device.');
  if (r.output_peak < 0.01) tips.push('No clear sound detected. Check Output and play the clip.');
  if (r.output_peak >= 0.99) tips.push('Loud peaks detected. Turn Output down to avoid distortion.');
  const counted = Number.isInteger(r.encoded_frames);
  if (r.estimated_missed > r.seconds * 0.6 || (counted && r.encoded_frames < r.seconds * 28.5))
    tips.push('Try 720p, keep the window visible and close heavy apps.');
  show(
    last.mode === 'test' ? 'Stream Check results' : 'Your recording',
    '<video id="take" playsinline controls></video><strong>' +
      r.width +
      ' × ' +
      r.height +
      ' &nbsp; · &nbsp; ' +
      r.seconds +
      's &nbsp; · &nbsp; ~' +
      r.estimated_missed +
      ' missed preview frames</strong><p>' +
      (counted ? r.encoded_frames + ' video frames in the file. ' : '') +
      'Preview misses are estimated at 30 fps. Network drops are not measured.</p><ul>' +
      tips.map((t) => '<li>' + t + '</li>').join('') +
      '</ul><p>Watch for smooth motion and check that speech lines up with the picture.</p><div class="row"><a class="accent" id="download">Save video</a><button id="report">Save check report</button></div>',
  );
  $('take').src = last.url;
  $('take').onerror = () => note('Playback failed. Retry with another browser.');
  $('download').href = last.url;
  $('download').download = last.base + '.webm';
  if (last.markers.length) reviewMarkers(last);
  $('download').onclick = () => (last.saved = true);
  $('report').onclick = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' }));
    a.download = last.base + '-check.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  };
}
// Notes are local to the take and excluded from diagnostics sent to AI tools.
function reviewMarkers(take) {
  const section = document.createElement('section');
  section.id = 'clipMarkers';
  section.innerHTML =
    '<h3>Clip markers</h3><p>Jump to a time and add a note. Save the list alongside your video.</p><div id="markerList"></div><button id="saveMarkers">Save markers (CSV)</button>';
  $('take').after(section);
  for (const item of take.markers) {
    const line = document.createElement('div');
    line.className = 'markerRow';
    const jump = document.createElement('button');
    jump.textContent = markerTime(item.ms);
    jump.onclick = () => {
      const video = $('take');
      video.currentTime = item.ms / 1000;
      video.play().catch(() => note('Press play to review this moment.'));
    };
    const field = document.createElement('input');
    field.type = 'text';
    field.maxLength = 160;
    field.placeholder = item.scene + ' note';
    field.setAttribute('aria-label', 'Note at ' + jump.textContent);
    field.value = item.note;
    field.oninput = () => {
      item.note = field.value;
      take.markersSaved = false;
    };
    const remove = document.createElement('button');
    remove.setAttribute('aria-label', 'Remove marker at ' + jump.textContent);
    remove.innerHTML = icon('x');
    remove.onclick = () => {
      take.markers.splice(take.markers.indexOf(item), 1);
      take.markersSaved = false;
      line.remove();
      if (!take.markers.length) section.remove();
    };
    line.append(jump, field, remove);
    $('markerList').append(line);
  }
  $('saveMarkers').onclick = () => {
    // Quote commas and quotes and prevent formula interpretation in spreadsheets.
    const csvCell = (value) => {
      const text = /^[\s\u0000-\u001f]*[=+@-]/.test(value) ? "'" + value : value;
      return '"' + text.replaceAll('"', '""') + '"';
    };
    const lines = [
      'Timecode,Milliseconds,Scene,Note',
      ...take.markers.map((m) => [markerTime(m.ms), m.ms, m.scene, csvCell(m.note)].join(',')),
    ];
    const link = document.createElement('a');
    link.href = URL.createObjectURL(
      new Blob(['\ufeff' + lines.join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' }),
    );
    link.download = take.base + '-markers.csv';
    link.click();
    take.markersSaved = true;
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  };
}
$('library').onclick = review;
$('record').onclick = () => (session ? stop() : start('record'));
$('test').onclick = () => start('test');
$('relay').onclick = () => {
  if (
    relayEnabled &&
    confirm('Send this scene to the local test receiver on this PC and record a copy?')
  )
    start('relay');
};
let due = 0,
  levelDue = 0,
  scheduled = false;
function wake() {
  if (!scheduled) {
    scheduled = true;
    requestAnimationFrame(loop);
  }
}
function loop(now) {
  scheduled = false;
  const recording = session && !session.stopping;
  const liveVideo = (scene === 1 && (main || cam)) || (scene === 2 && cam);
  const liveAudio = !!(mic || main?.ch);
  if (now >= due - 0.75 && (recording || liveVideo)) {
    draw();
    if (recording) {
      session.stream.getVideoTracks()[0]?.requestFrame?.();
      session.draws++;
      const time = clock((performance.now() - session.began) / 1000);
      if ($('time').textContent !== time) $('time').textContent = time;
    }
    due = due === 0 || now - due >= 1000 / 30 ? now + 1000 / 30 : due + 1000 / 30;
  }
  if (ac && now > levelDue) {
    meters();
    levelDue = now + 50;
  }
  if (recording || liveAudio || liveVideo) wake();
  else if (!pending && !starting && !session && ac?.state === 'running') {
    ac.suspend().catch(() => {});
    for (const ch of Object.values(channels)) ch.meter.style.marginLeft = '0%';
  }
}
redraw();
refresh();
document.addEventListener('visibilitychange', () => {
  if (session && document.hidden) session.hidden = true;
  if (!document.hidden) wake();
});
window.addEventListener('beforeunload', (e) => {
  if (session || unsavedTake()) {
    e.preventDefault();
    e.returnValue = true;
  }
});
window.addEventListener('pagehide', () => {
  if (session?.ownsRelay) {
    session.ownsRelay = false;
    fetch('./stop', { method: 'POST', headers: { 'X-Cueframe': '1' }, keepalive: true }).catch(() => {});
  }
  [main, cam, mic].forEach(disconnect);
  ac?.close();
});
if (location.protocol === 'http:' && location.hostname === '127.0.0.1')
  setInterval(() => fetch('./ping').catch(() => {}), 15000);
// Count encoded WebM video blocks, never scan compressed payloads for byte patterns.
// Only one video track and unlaced video are supported. Unknown totals stay unknown.
function webmFrames(bytes) {
  let p = 0,
    video = 0,
    count = 0,
    tracks = false,
    segment = false;
  const ids = new Set(),
    siblings = new Set([
      0x1f43b675, 0x1c53bb6b, 0x1254c367, 0x114d9b74, 0x1549a966, 0x1654ae6b, 0x1941a469, 0x1043a770,
    ]);
  function check(ok) {
    if (!ok) throw Error();
  }
  function vint(end, id = false) {
    const b = bytes[p++],
      n = 1 + Math.clz32(b) - 24;
    check(b && p + n - 1 <= end && n <= (id ? 4 : 8));
    let v = id ? b : b & (255 >> n),
      unknown = !id && v === 255 >> n;
    for (let i = 1; i < n; i++) {
      unknown = unknown && bytes[p] === 255;
      v = v * 256 + bytes[p++];
    }
    if (unknown) return -1;
    check(Number.isSafeInteger(v));
    return v;
  }
  function uint(end) {
    check(end > p && end - p <= 8);
    let v = 0;
    while (p < end) v = v * 256 + bytes[p++];
    check(Number.isSafeInteger(v));
    return v;
  }
  function elements(end, level, open = false) {
    let number = 0,
      type = 0;
    while (p < end) {
      const start = p,
        id = vint(end, true);
      if (open && level === 'cluster' && siblings.has(id)) {
        p = start;
        return;
      }
      const size = vint(end),
        limit = size < 0 ? end : p + size;
      check(limit <= end);
      if (level === 'root' && id === 0x18538067) {
        check(!segment);
        segment = true;
        elements(limit, 'segment');
        continue;
      }
      if (level === 'segment' && id === 0x1f43b675) {
        check(video);
        elements(limit, 'cluster', size < 0);
        continue;
      }
      check(size >= 0);
      if (level === 'segment' && id === 0x1654ae6b) {
        check(!tracks);
        tracks = true;
        elements(limit, 'tracks');
      } else if (level === 'tracks' && id === 0xae) elements(limit, 'track');
      else if (level === 'track' && id === 0xd7) number = uint(limit);
      else if (level === 'track' && id === 0x83) type = uint(limit);
      else if (level === 'cluster' && id === 0xa0) elements(limit, 'group');
      else if ((level === 'cluster' && id === 0xa3) || (level === 'group' && id === 0xa1)) {
        const track = vint(limit);
        check(ids.has(track) && p + 3 < limit);
        if (track === video) {
          check(!(bytes[p + 2] & 6));
          count++;
        }
      }
      p = limit;
    }
    if (level === 'track') {
      check(number && type && !ids.has(number));
      ids.add(number);
      if (type === 1) {
        check(!video);
        video = number;
      }
    }
  }
  try {
    elements(bytes.length, 'root');
    return count || null;
  } catch {
    return null;
  }
}
