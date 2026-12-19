// Companion for the bundled Isocast engine. Never route the quick preview to a service.
(() => {
  const $ = (id) => document.getElementById(id),
    studio = window.cueframeStudio;
  $('brandTag').hidden = true;
  $('tabs').hidden = false;
  $('quickPanel').insertAdjacentHTML(
    'afterend',
    `
 <main id="nativePanel" class="engine" hidden>
 <div class="top"><h1>Windows capture</h1><span class="tag">PRIVATE</span><div class="grow"></div>
 <button id="playNative" hidden>Play last take</button><button id="folder">Recordings</button><button id="scan">Find devices</button></div>
 <div class="nativeGrid">
 <section class="panel"><h2>1 &nbsp; Choose the picture</h2><p>Record the full display, a window, or a connected camera. Start with a test pattern to keep your desktop private.</p>
 <div id="sourceTypes" class="choices"></div>
 <button id="findWindows" hidden>List open windows</button><label id="mainChoice" hidden>Source <select id="picture"></select></label>
 <p id="sourceHelp"></p>
 <div class="pair"><label>Facecam<select id="face"><option value="">Off</option></select></label><label>Position<select id="corner"><option value="br">Bottom right</option><option value="bl">Bottom left</option><option value="tr">Top right</option><option value="tl">Top left</option></select></label></div>
 <hr><h2>2 &nbsp; Set the sound</h2>
 <div class="pair"><label>Game or card audio<select id="gameIn"></select></label><label>Microphone<select id="voiceIn"></select></label></div>
 <label class="switch"><input type="checkbox" checked id="reduce">Lower game sound while I speak</label>
 <label class="row delay">Mic timing <input id="offset" type="range" min="-500" max="500" step="10" value="0"><output id="offsetLabel">0 ms</output></label>
 <p>Move right if your voice comes before your lips move.</p>
 </section>
 <section class="panel"><h2>3 &nbsp; Review your layout</h2>
 <div id="layout"><b id="frameLabel"></b><span id="camBadge">Facecam</span></div>
 <div class="row"><small>Layout guide</small><div class="grow"></div><span id="nativeInfo"></span></div>
 <div class="pair"><label>Quality<select id="height"><option value="720">720p • lighter</option><option value="1080">1080p • sharper</option></select></label>
 <label>Duration<select id="duration"><option value="30">30 seconds</option><option value="10">10 seconds</option><option value="60">1 minute</option><option value="120">2 minutes</option><option value="300">5 minutes</option></select></label></div>
 <label class="switch"><input id="separate" type="checkbox">Also save each video source separately</label>
 <div class="actions"><button class="accent" id="runNative">Record private check</button><button id="validate">Check settings</button><button id="diagnose">Check PC</button></div>
 <p id="recHint">The recording ends automatically. Keep this window open.</p>
 </section></div>
 <section class="check"><div class="pulse">${icon('pulse')}</div><div class="grow"><h2 id="nativeHeading">Ready for a private check</h2><div id="nativeMessage" role="status">The Windows engine saves MP4 files in Videos / Cueframe. This never goes live.</div></div>
 <div class="actions"><button id="saveSetup">Save setup</button><button id="useSetup">Use in Isocast</button></div></section>
 <footer><span>Powered by Isocast 0.0.11</span><span>Quick studio has its own sources and layout.</span></footer>
 </main>
 <main id="livePanel" class="engine" hidden>
 <div class="top"><h1>Live desk</h1><div class="grow"></div><button id="openNative">Open Isocast</button><button class="accent" id="loadLive">Refresh desk</button></div>
 <section class="check"><div class="pulse">${icon('wave')}</div><div><h2>Control the Isocast program</h2><p>Open Isocast to preview your picture, mix your audio and connect a destination. Quick studio stays private.</p></div></section>
 <div class="nativeGrid"><section class="panel"><h2>Destinations</h2><p>Refresh to see your current main stream. Each service starts separately.</p><div id="targets" class="stack">No status loaded.</div></section>
 <section class="panel"><h2>On air scenes</h2><p>Switch what your viewers see on the main output.</p>
 <select aria-label="Scene transition" id="transition"><option value="cut">Instant cut</option><option value="fade">Short fade</option></select><div class="actions" id="cuts"></div>
 <hr><h2>Highlights</h2><p id="buffer">Turn on replay to keep the last moments in memory.</p>
 <div class="actions"><button id="roll" disabled>Start replay</button><button id="clip" disabled>Save highlight</button></div>
 <div class="actions"><input id="label" type="text" maxlength="60" aria-label="Marker name" placeholder="Highlight name"><button id="mark" disabled>Add marker</button></div>
 <p>Markers go into a running Isocast recording.</p></section></div>
 <section class="check"><div id="liveMessage" role="status">Refresh the desk to connect. Closing this page does not stop a broadcast.</div></section>
 </main>`,
  );
  let tab = 'quick',
    loading = false,
    type = 'pattern',
    devices = { cameras: [], microphones: [], displays: [], windows: [] },
    running = false,
    live = false;
  function msg(t) {
    $(tab === 'live' ? 'liveMessage' : 'nativeMessage').textContent = t;
  }
  function nav(k) {
    if (loading || tab === k) return;
    if (tab === 'quick' && !studio.reserve()) {
      note('Finish recording and disconnect all sources before opening the native controls.');
      return;
    }
    if (k === 'quick') studio.release();
    tab = k;
    for (const t of ['quick', 'native', 'live']) {
      $(t + 'Panel').hidden = k !== t;
      $(t + 'Tab').setAttribute('aria-pressed', t === k);
    }
    for (const id of ['record', 'library', 'help']) $(id).hidden = k !== 'quick';
    if (tab === 'native') layout();
  }
  for (const t of ['quick', 'native', 'live']) $(t + 'Tab').onclick = () => nav(t);
  document.addEventListener(
    'keydown',
    (e) => {
      if (tab !== 'quick' && /^[1-4mM]$/.test(e.key) && !e.target.matches('input,select'))
        e.stopImmediatePropagation();
    },
    true,
  );
  async function call(action, data = {}) {
    const response = await fetch('./native/' + action, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Cueframe': '1' },
      body: JSON.stringify(data),
    });
    const body = await response.json();
    if (!response.ok) throw Error(body.error || 'Check the local engine.');
    return body;
  }
  async function task(title, fn) {
    if (loading) return;
    loading = true;
    const panel = $(tab + 'Panel');
    panel.inert = true;
    for (const b of $('tabs').children) b.disabled = true;
    if (tab === 'native') $('nativeHeading').textContent = title;
    msg(title + '…');
    $(tab + 'Panel')
      .querySelector('[role=status]')
      .scrollIntoView({ block: 'nearest' });
    try {
      await fn();
    } catch (e) {
      $('nativeHeading').textContent = 'Check the setup';
      msg(
        e.message === 'Failed to fetch'
          ? 'Local connection lost. Reopen Cueframe and verify the program in Isocast.'
          : e.message,
      );
    } finally {
      panel.inert = false;
      loading = false;
      for (const b of $('tabs').children) b.disabled = false;
    }
  }
  function button(label, fn) {
    const b = document.createElement('button');
    b.textContent = label;
    b.onclick = fn;
    return b;
  }
  function choices(id, items) {
    const el = $(id),
      prev = el.value;
    el.replaceChildren();
    for (const [label, value] of items) el.add(new Option(label, value));
    if (items.some((row) => row[1] === prev)) el.value = prev;
  }
  const kinds = {
    pattern: [
      'Test pattern',
      'pulse',
      'Synthetic picture. No desktop or camera is captured unless you add a facecam.',
    ],
    screen: [
      'PC display',
      'screen',
      'Everything on this display is recorded. Hide notifications and move this window aside.',
    ],
    window: [
      'App / phone',
      'phone',
      'Mirror your phone first, or open a game window. Keep its title unique and check the picture before going live. All PC sound includes other apps.',
    ],
    card: [
      'PS5 / camera',
      'card',
      'Connect the PS5 through an HDMI capture card. Choose its video and matching sound input below.',
    ],
  };
  for (const [k, [name, ico]] of Object.entries(kinds)) {
    const b = button(name, () => {
      type = k;
      $('picture').replaceChildren();
      sources();
    });
    b.dataset.source = k;
    b.insertAdjacentHTML('afterbegin', icon(ico));
    $('sourceTypes').append(b);
  }
  function sources() {
    for (const b of $('sourceTypes').children) b.setAttribute('aria-pressed', b.dataset.source === type);
    const list = (key) => devices[key].map((d) => [d.name || d.id, d.id]);
    $('mainChoice').hidden = type === 'pattern';
    $('findWindows').hidden = type !== 'window';
    const options =
      type === 'window'
        ? devices.windows.map((w) => [w.title + ' • ' + w.app, String(w.id)])
        : type === 'screen'
          ? [['Main display', ''], ...list('displays')]
          : list('cameras');
    choices(
      'picture',
      options.length
        ? options
        : [[type === 'window' ? 'List open windows first' : 'Find devices first', '']],
    );
    choices('face', [['Off', ''], ...list('cameras')]);
    choices('voiceIn', [['Off', ''], ['Default microphone', '@default'], ...list('microphones')]);
    choices('gameIn', [['Off', ''], ['All PC sound', '@system'], ...list('microphones')]);
    $('sourceHelp').textContent = kinds[type][2];
    layout();
  }
  function layout() {
    const cam = !!$('face').value;
    $('camBadge').hidden = !cam;
    $('camBadge').className = $('corner').value;
    $('frameLabel').textContent =
      type === 'pattern' ? kinds[type][0] : $('picture').selectedOptions[0]?.text;
    $('layout').dataset.kind = type;
    $('corner').disabled = !cam;
    $('reduce').disabled = !$('voiceIn').value || !$('gameIn').value;
    $('offset').disabled = !$('voiceIn').value;
    $('offsetLabel').textContent = $('offset').value + ' ms';
    $('nativeInfo').textContent =
      $('height').value +
      'p  ·  30 fps  ·  ' +
      ($('separate').checked ? (cam ? '3 files' : '2 files') : '1 file');
    $('runNative').disabled = ['card', 'window'].includes(type) && !$('picture').value;
    $('runNative').textContent = 'Record ' + $('duration').value + 's privately';
    $('recHint').textContent =
      'Fixed time recording. It stops automatically after ' +
      $('duration').value +
      ' seconds. Keep this window open.';
  }
  $('nativePanel').oninput = layout;
  sources();
  function settings() {
    const v = $('voiceIn').value,
      g = $('gameIn').value,
      main = $('picture').value;
    if (type === 'card' && !main) throw Error('Choose Find devices, then pick the capture card.');
    const selected = devices.windows.find((w) => String(w.id) === main);
    if (type === 'window' && !selected) throw Error('List open windows and select the one to capture.');
    return {
      ...(type === 'window'
        ? { window_id: selected.id, window_app: selected.app, window_title: selected.title }
        : {}),
      test_pattern: type === 'pattern',
      display: type === 'screen' ? main : '',
      primary_camera: type === 'card' ? main : '',
      camera: $('face').value,
      corner: $('corner').value,
      composite: true,
      iso: $('separate').checked,
      mic: !!v,
      mic_id: v === '@default' ? '' : v,
      system_audio: g === '@system',
      audio_input: g === '@system' ? '' : g,
      mic_offset_ms: +$('offset').value,
      duck: $('reduce').checked,
      height: +$('height').value,
      duration_seconds: +$('duration').value,
    };
  }
  function result(title, text) {
    $('nativeHeading').textContent = title;
    msg(text);
  }
  $('findWindows').onclick = () =>
    task('Reading window titles locally', async () => {
      const r = await call('windows');
      devices.windows = r.windows;
      sources();
      result(
        'Windows found',
        r.windows.length +
          ' available. Pick your app or phone mirror. Window titles may be saved in a setup file.',
      );
    });
  $('scan').onclick = () =>
    task('Finding devices', async () => {
      devices = { ...devices, ...(await call('devices')) };
      sources();
      result(
        'Devices found',
        devices.displays.length +
          ' displays, ' +
          devices.cameras.length +
          ' cameras or cards and ' +
          devices.microphones.length +
          ' audio inputs. Choose the devices to include.',
      );
    });
  $('folder').onclick = () => task('Recordings', async () => msg((await call('folder')).folder));
  $('diagnose').onclick = () =>
    task('Checking this PC', async () => {
      const d = await call('doctor');
      const rows = [
        d.chip,
        d.memory_gb ? d.memory_gb + ' GB RAM' : '',
        d.graphics_adapter ? 'Studio GPU ' + d.graphics_adapter : 'Studio GPU unknown',
        d.render_adapter ? 'Renderer ' + d.render_adapter : '',
        ...d.hardware_encoders,
      ].filter(Boolean);
      result(
        'Isocast diagnostics',
        rows.join(' · ') +
          '\n' +
          d.checks.map((c) => c.name + ' — ' + c.status + ' ' + c.fix).join('\n') +
          '\nThis describes the main engine. A private recording can use a different GPU.',
      );
    });
  $('validate').onclick = () =>
    task('Checking settings', async () => {
      const r = await call('validate', settings());
      result(
        r.valid ? 'Settings accepted' : 'Check settings',
        r.valid
          ? 'The layout is valid. Run a private recording to check your hardware.'
          : r.issues.join(', '),
      );
    });
  $('saveSetup').onclick = () =>
    task('Saving setup', async () => {
      const r = await call('preset', settings());
      result('Setup saved', r.path);
    });
  $('useSetup').onclick = () => {
    if (live) {
      alert('Stop the broadcast and refresh the desk before switching the collection.');
      return;
    }
    if (
      confirm(
        'Create a new Isocast collection and switch to it? This changes your active picture and profile. Review the destination again in Isocast before going live.',
      )
    )
      task('Adding collection', async () => {
        await call('use', { ...settings(), confirm: true });
        result(
          'Collection selected',
          'Open Live desk, then open Isocast to review the new picture and destination.',
        );
      });
  };
  $('runNative').onclick = () => {
    if (live) {
      alert(
        'An active destination was detected. Refresh Live desk and stop broadcasting before a private check.',
      );
      return;
    }
    const what = type === 'pattern' ? 'a test pattern' : $('picture').selectedOptions[0].text;
    const audio = [$('voiceIn'), $('gameIn')]
      .filter((el) => el.value)
      .map((el) => el.selectedOptions[0].text);
    if (
      !confirm(
        'Record ' +
          what +
          ($('face').value ? ' and your facecam' : '') +
          ' for ' +
          $('duration').value +
          ' seconds?\nAudio • ' +
          (audio.join(' + ') || 'Off') +
          '\nThis timed recording runs to the end, even if you close the window.',
      )
    )
      return;
    task('Private recording', async () => {
      const opts = settings(),
        start = performance.now();
      running = true;
      const timer = setInterval(() => {
        const elapsed = Math.floor((performance.now() - start) / 1000);
        msg(
          'Requested ' +
            opts.duration_seconds +
            's • ' +
            elapsed +
            's since launch, including setup and saving. Keep this window open.',
        );
      }, 500);
      try {
        const r = await call('check', opts);
        const playable = r.files.findIndex((f) => f.exists && f.source === 'program');
        const idx = playable < 0 ? r.files.findIndex((f) => f.exists) : playable;
        $('playNative').hidden = idx < 0;
        $('playNative').onclick = () => {
          show(
            'Windows recording',
            '<video id="nativeVideo" playsinline controls></video><p>Watch for smooth motion and listen for speech timing. If playback is unavailable, open Recordings and play the MP4 in a desktop player.</p>',
          );
          $('nativeVideo').src = './play/' + idx;
        };
        result(
          r.ok ? 'Recording saved' : 'Review your recording',
          r.duration_seconds.toFixed(1) +
            's • ' +
            r.dropped_frames +
            ' missed frames across outputs • ' +
            r.audio_dropouts +
            ' audio gaps\n' +
            r.files
              .map(
                (f) =>
                  f.source +
                  ' • ' +
                  f.frames +
                  ' frames • ' +
                  f.audio_tracks +
                  ' audio tracks' +
                  (!f.exists ? ' • missing file' : ''),
              )
              .join('\n') +
            '\n' +
            r.tips.join(' ') +
            '\n' +
            r.folder,
        );
      } finally {
        clearInterval(timer);
        running = false;
      }
    });
  };
  function destinations(data) {
    const parent = $('targets');
    parent.replaceChildren();
    live = false;
    for (const d of data.destinations) {
      const on = ['live', 'connecting', 'reconnecting'].includes(d.state);
      live = live || on;
      const el = document.createElement('div');
      el.className = 'target';
      const title = document.createElement('strong');
      title.textContent = d.name + ' / ' + d.id + '  •  ' + d.state;
      const line = document.createElement('p');
      line.textContent = on
        ? Math.round(d.total_kbps) +
          ' kbps  ·  ' +
          d.dropped_frames +
          ' dropped  ·  ' +
          d.reconnects +
          ' reconnects'
        : d.ready
          ? 'Configured. Check your program in Isocast first.'
          : 'Check the destination and stream key in Isocast.';
      const b = button(on ? 'Stop stream' : 'Go live', () => {
        if (
          !confirm(
            (on ? 'Stop streaming to ' : 'Broadcast your current Isocast program to ') +
              d.name +
              ' (' +
              d.id +
              ')?' +
              (on
                ? ''
                : '\nCheck the picture, sound and channel in Isocast first. This can make your stream public.'),
          )
        )
          return;
        task('Checking destination', async () => {
          destinations(
            await call(on ? 'stream_stop' : 'stream_start', { id: d.id, name: d.name, confirm: true }),
          );
          msg('Check the updated destination status. Refresh for the latest counters.');
        });
      });
      b.disabled = !on && !d.ready;
      b.className = on ? 'record stop' : 'accent';
      el.append(title, line, b);
      parent.append(el);
    }
    if (!parent.children.length) parent.textContent = 'Add a destination in Isocast, then refresh.';
    $('liveTab').classList.toggle('onAir', live);
  }
  async function scenes() {
    const s = await call('scenes'),
      area = $('cuts');
    area.replaceChildren();
    for (const sc of s.scenes) {
      const b = button(sc.name || sc.id, () =>
        task('Switching scene', async () => {
          const r = await call('scene', { id: sc.id, transition: $('transition').value });
          for (const e of area.children) e.setAttribute('aria-pressed', e.dataset.key === r.active);
          msg('Scene selected in Isocast.');
        }),
      );
      b.dataset.key = sc.id;
      b.setAttribute('aria-pressed', s.active === sc.id);
      area.append(b);
    }
    if (!area.children.length) area.textContent = 'Create a scene in Isocast to begin.';
  }
  function replay(r) {
    const active = r.state === 'running';
    $('buffer').textContent = active
      ? Math.floor(r.buffered_seconds) + 's buffered · ' + r.dropped_frames + ' frames dropped'
      : 'Replay is ' + r.state + '. Start it to keep recent moments in memory.';
    $('roll').disabled = false;
    $('clip').disabled = !active;
    $('roll').textContent = active ? 'Stop replay' : 'Start replay';
    $('roll').onclick = () => {
      if (active && !confirm('Discard the unsaved replay buffer and stop replay?')) return;
      task('Updating replay', async () => {
        replay(await call(active ? 'replay_stop' : 'replay_start'));
        msg('Replay status updated.');
      });
    };
  }
  $('openNative').onclick = () =>
    task('Opening Isocast', async () => {
      await call('open');
      msg('Review the program in Isocast. Return here and refresh the desk.');
    });
  $('loadLive').onclick = () =>
    task('Checking the main engine', async () => {
      const problems = [];
      $('mark').disabled = true;
      $('clip').disabled = true;
      $('roll').disabled = true;
      $('cuts').replaceChildren();
      $('targets').textContent = 'Status unknown. Check Isocast.';
      for (const run of [
        async () => destinations(await call('stream_status')),
        scenes,
        async () => replay(await call('replay_status')),
        async () => {
          const r = await call('status');
          $('mark').disabled = r.state !== 'recording';
        },
      ]) {
        try {
          await run();
        } catch (e) {
          problems.push(e.message);
        }
      }
      msg(
        'Snapshot at ' +
          new Date().toLocaleTimeString() +
          '. Refresh for current readings. ' +
          [...new Set(problems)].join(' '),
      );
    });
  $('clip').onclick = () =>
    task('Saving replay', async () => {
      const r = await call('replay_save');
      msg('Saved ' + Math.round(r.seconds) + 's in the Isocast recordings folder.');
    });
  $('mark').onclick = () =>
    task('Adding marker', async () => {
      await call('marker', { label: $('label').value.trim() || 'Highlight' });
      msg('Marker saved to your current take.');
    });
  window.addEventListener('beforeunload', (e) => {
    if (running || live) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
})();
