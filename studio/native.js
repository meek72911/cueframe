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
 <div class="pair"><label>Quality<select id="height"><option value="720">720p • lighter</option><option value="1080">1080p • sharper</option><option value="360">360p • low load</option></select><span id="directSize" hidden>Source size</span></label>
 <label>Duration<select id="duration"><option value="30">30 seconds</option><option value="10">10 seconds</option><option value="60">1 minute</option><option value="120">2 minutes</option><option value="300">5 minutes</option></select></label></div>
 <label class="switch"><input id="direct" type="checkbox" aria-describedby="directHint">Direct recording</label>
 <p id="directHint"></p>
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
 <div class="nativeGrid"><section class="panel"><h2>Destinations</h2><p>Each service starts separately. Closing this page leaves a stream running.</p>
 <label class="switch"><input type="checkbox" checked id="follow">Update every 5 seconds while live</label>
 <p id="deskHealth" role="status">Refresh the desk to check connections.</p><div id="targets" class="stack">No status loaded.</div></section>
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
    live = false,
    uncertain = false,
    polling = false,
    revision = 0,
    snapshot = 0,
    startingTarget = null;
  const stopping = new Set();

  function msg(t) {
    $(tab === 'live' ? 'liveMessage' : 'nativeMessage').textContent = t;
  }
  function nav(k) {
    if (loading || tab === k || stopping.size || startingTarget) return;
    if (tab === 'quick' && !studio.reserve()) {
      note('Finish recording and disconnect all sources before opening the native controls.');
      return;
    }
    if (k === 'quick' && live) {
      alert('Check Live desk and stop your broadcast before starting a separate preview.');
      return;
    }
    if (
      k === 'quick' &&
      uncertain &&
      !confirm(
        'Stream status is unknown. Check Isocast before using other devices. Return to Quick studio?',
      )
    )
      return;
    if (k === 'quick') studio.release();
    tab = k;
    for (const t of ['quick', 'native', 'live']) {
      $(t + 'Panel').hidden = k !== t;
      $(t + 'Tab').setAttribute('aria-pressed', t === k);
    }
    for (const id of ['record', 'library', 'help']) $(id).hidden = k !== 'quick';
    if (tab === 'native') layout();
    if (tab === 'live' && (snapshot || uncertain)) refreshHealth();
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
    if (loading || stopping.size || startingTarget) return;
    loading = true;
    const panel = $(tab + 'Panel');
    panel.setAttribute('aria-busy', 'true');
    // Keep stop controls reachable even if a different process is slow.
    if (tab === 'live') {
      $('livePanel')
        .querySelectorAll('button:not(.stop):not(#openNative)')
        .forEach((b) => (b.inert = true));
    } else panel.inert = true;
    for (const b of $('tabs').children) b.disabled = true;
    if (tab === 'native') $('nativeHeading').textContent = title;
    msg(title + '…');
    if (tab === 'native') $('nativeMessage').scrollIntoView({ block: 'nearest' });
    try {
      await fn();
    } catch (e) {
      if (tab === 'native') $('nativeHeading').textContent = 'Check the setup';
      msg(
        e.message === 'Failed to fetch'
          ? 'Local connection lost. Reopen Cueframe and verify the program in Isocast.'
          : e.message,
      );
    } finally {
      panel.inert = false;
      if (!stopping.size && !startingTarget) panel.removeAttribute('aria-busy');
      if (tab === 'live')
        $('livePanel')
          .querySelectorAll('button[inert]')
          .forEach((b) => (b.inert = false));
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
  // Retain explicit selections across scans and source-tab changes. A reused
  // window handle with a different title does not identify the same window.
  const saved = new Map();
  const choiceKey = (id) => (id === 'picture' ? 'picture-' + type : id);
  function remember(el) {
    const option = el.selectedOptions[0];
    if (option && !option.disabled) saved.set(choiceKey(el.id), [option.text, option.value]);
  }
  function choices(id, items) {
    const el = $(id),
      prev = saved.get(choiceKey(id));
    el.replaceChildren();
    for (const [label, value] of items) el.add(new Option(label, value));
    if (prev && prev[1] && !items.some(([label, value]) => value === prev[1] && label === prev[0])) {
      const option = new Option('Unavailable • ' + prev[0], '');
      option.disabled = true;
      el.add(option, 0);
      el.selectedIndex = 0;
    } else {
      if (prev && items.some((row) => row[1] === prev[1])) el.value = prev[1];
      if (el.value) remember(el);
    }
  }
  function unavailable() {
    const source = ['card', 'window'].includes(type) && !$('picture').value;
    return (
      source || ['picture', 'face', 'voiceIn', 'gameIn'].some((id) => $(id).selectedOptions[0]?.disabled)
    );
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
      if (type === k) return;
      type = k;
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
    if (['card', 'window'].includes(type) && options.length > 1)
      options.unshift(['Choose a source…', '']);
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
    const direct = $('direct');
    direct.disabled =
      cam ||
      $('separate').checked ||
      !!($('voiceIn').value && $('gameIn').value) ||
      (!!$('voiceIn').value && +$('offset').value !== 0);
    if (direct.disabled) direct.checked = false;
    const original = direct.checked && type !== 'pattern';
    $('height').hidden = $('height').disabled = original;
    $('directSize').hidden = !original;
    $('directHint').textContent = direct.disabled
      ? 'Direct needs one picture, no extra files, at most one sound input and zero mic delay.'
      : direct.checked
        ? 'Skips the layout. ' +
          (original
            ? 'Records at the source size.'
            : 'The test pattern uses ' + $('height').value + 'p.') +
          ' Turn off Direct to save or share a setup.'
        : 'Record one picture at source size without combining layers.';
    $('nativeInfo').textContent =
      (original ? 'Source size' : $('height').value + 'p') +
      '  ·  30 fps  ·  ' +
      ($('separate').checked ? (cam ? '3 files' : '2 files') : '1 file');
    const missing = unavailable();
    for (const id of ['runNative', 'validate']) $(id).disabled = missing;
    for (const id of ['saveSetup', 'useSetup']) $(id).disabled = missing || direct.checked;
    $('recHint').classList.toggle('warn', missing);
    $('runNative').textContent = 'Record ' + $('duration').value + 's privately';
    $('recHint').textContent = missing
      ? 'A source is missing. Refresh the list and select the device or window you want.'
      : 'The recording stops automatically after ' +
        $('duration').value +
        ' seconds. Keep this window open.';
  }
  $('nativePanel').oninput = (e) => {
    if (['picture', 'face', 'voiceIn', 'gameIn'].includes(e.target.id)) remember(e.target);
    layout();
  };
  sources();
  function settings(allowDirect = false) {
    const direct = allowDirect && $('direct').checked && !$('direct').disabled;
    if (unavailable()) throw Error('A selected source is missing. Refresh the list and pick a source.');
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
      composite: !direct,
      iso: direct || $('separate').checked,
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
      const r = await call('validate', settings(true));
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
    if (live || uncertain) {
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
  const canFinish = /* OWNED */ false;
  const finishBar = document.createElement('div');
  finishBar.id = 'finishBar';
  finishBar.hidden = true;
  finishBar.innerHTML =
    '<span id="privateElapsed" aria-live="off">Opening private recorder…</span><button class="record stop" id="endPrivate">Stop and save</button>';
  document.body.append(finishBar);
  $('runNative').onclick = () => {
    if (live || uncertain) {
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
          ' seconds?' +
          ($('direct').checked
            ? '\nDirect recording • ' + (type === 'pattern' ? $('height').value + 'p' : 'Source size')
            : '') +
          '\nAudio • ' +
          (audio.join(' + ') || 'Off') +
          '\nThis is a private take. Closing the window does not stop it.',
      )
    )
      return;
    task('Private recording', async () => {
      const opts = settings(true),
        start = performance.now();
      running = true;
      let ending = false;
      if (canFinish) {
        opts.request_id = crypto.randomUUID();
        $('privateElapsed').textContent = 'Opening private recorder…';
        const finish = $('endPrivate');
        finishBar.hidden = false;
        finish.textContent = 'Stop and save';
        finish.disabled = false;
        finish.onclick = async () => {
          finish.disabled = true;
          ending = true;
          try {
            await call('finish_take', { request_id: opts.request_id });
            if (running) finish.textContent = 'Saving…';
          } catch {
            ending = false;
            finish.disabled = false;
            finish.textContent = 'Retry stop';
          }
        };
      }
      const timer = setInterval(() => {
        const elapsed = Math.floor((performance.now() - start) / 1000);
        if (canFinish)
          $('privateElapsed').textContent = ending
            ? 'Finishing the recording…'
            : 'Private take · ' + elapsed + 's since launch';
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
        const route = r.recording_gpu;
        const routeText = route
          ? [
              route.graphics_adapter && 'Graphics • ' + route.graphics_adapter,
              route.render_adapter && 'Rendering • ' + route.render_adapter,
              ...(route.encoders || []).map(
                (e) => 'Encoder • ' + e.provider + (e.adapter ? ' on ' + e.adapter : ''),
              ),
            ]
              .filter(Boolean)
              .join('  /  ')
          : '';
        const software = route?.encoders?.some((e) => /software/i.test(e.provider));
        const warning =
          software && r.dropped_frames > 0
            ? 'Software encoding is active. Check your GPU driver, use 360p for a combined picture, or try Direct recording for a single source.'
            : '';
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
        window.dispatchEvent(new CustomEvent('cueframe:recorded', { detail: r }));
        const count = (n) => (r.metrics_incomplete ? (n > 0 ? 'at least ' + n : 'unknown') : n);
        result(
          r.ok ? (r.stopped_by_user ? 'Stopped and saved' : 'Recording saved') : 'Review your recording',
          (r.metrics_incomplete ? 'Partial metrics • ' : '') +
            (r.duration_seconds > 0 ? r.duration_seconds.toFixed(1) + 's' : 'Duration unknown') +
            ' • ' +
            count(r.dropped_frames) +
            ' missed frames across outputs • ' +
            count(r.audio_dropouts) +
            ' audio gaps • ' +
            count(r.audio_stops) +
            (r.audio_stops === 1 ? ' audio stop\n' : ' audio stops\n') +
            r.files
              .map(
                (f) =>
                  f.source +
                  ' • ' +
                  count(f.frames) +
                  ' frames • ' +
                  count(f.audio_tracks) +
                  ' audio tracks' +
                  (!f.exists ? ' • missing file' : f.mp4_headers_ok === false ? ' • MP4 header check failed' : ''),
              )
              .join('\n') +
            '\n' +
            (routeText ? routeText + '\n' : '') +
            (warning ? warning + '\n' : '') +
            r.tips.join(' ') +
            '\n' +
            (r.report_path || r.folder),
        );
      } finally {
        clearInterval(timer);
        finishBar.hidden = true;
        $('endPrivate').onclick = null;
        running = false;
      }
    });
  };
  const onAir = (d) => ['live', 'connecting', 'reconnecting'].includes(d.state);
  const stale = () => snapshot && Date.now() - snapshot > (live ? 15000 : 60000);
  function health() {
    const stamp = snapshot ? 'Last checked ' + new Date(snapshot).toLocaleTimeString() + '. ' : '';
    const status = $('deskHealth');
    status.textContent =
      stamp +
      (uncertain
        ? 'Status unknown. Your stream may still be live. Verify it in Isocast.'
        : startingTarget
          ? 'Connecting. Verify the stream in Isocast before closing.'
          : stale()
            ? 'Reading is old. Refresh before taking action.'
            : live
              ? 'Streaming or connecting. Stop each destination before closing.'
              : snapshot
                ? 'No active main stream at that time.'
                : 'Refresh to check the main stream.');
    status.classList.toggle('warn', !!(uncertain || stale() || startingTarget));
    $('liveTab').classList.toggle('onAir', !!(live || uncertain || startingTarget));
    $('liveTab').textContent = uncertain
      ? 'Live desk • Check'
      : live || startingTarget
        ? 'Live desk • On air'
        : 'Live desk';
    for (const b of $('targets').querySelectorAll('button[data-start]')) {
      b.disabled =
        b.dataset.start !== 'ready' || !!(uncertain || stale() || startingTarget || stopping.size);
    }
  }
  function unknown() {
    uncertain = true;
    health();
  }
  function destinations(data) {
    const parent = $('targets');
    const rows = data.destinations;
    snapshot = Date.now();
    uncertain = false;
    live = rows.some(onAir);
    // Keep a focused stop button mounted between background readings.
    if (!rows.length) parent.textContent = 'Add a destination in Isocast, then refresh.';
    else if (!parent.children.length) parent.replaceChildren();
    const old = new Set(parent.children);
    for (const d of rows) {
      const on = onAir(d);
      let el = [...old].find((row) => row.dataset.id === d.id);
      if (!el) {
        el = document.createElement('div');
        el.className = 'target';
        el.dataset.id = d.id;
        el.append(
          document.createElement('strong'),
          document.createElement('p'),
          document.createElement('button'),
        );
        parent.append(el);
      }
      old.delete(el);
      const [title, line, b] = el.children;
      title.textContent = d.name + ' / ' + d.id + '  •  ' + d.state;
      const seconds = Math.floor(d.elapsed_seconds);
      const time = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
      line.textContent = on
        ? [
            time,
            Math.round(d.total_kbps) + ' kbps',
            d.dropped_frames + ' dropped',
            d.reconnects + ' reconnects',
            d.outage_frames ? d.outage_frames + ' lost offline' : '',
            d.audio_dropouts ? d.audio_dropouts + ' audio gaps' : '',
            d.congestion >= 0.7 ? 'Network backing up' : '',
            d.bitrate_warning ? 'Bitrate above target' : '',
          ]
            .filter(Boolean)
            .join('  ·  ')
        : d.ready
          ? 'Check the linked channel in Isocast first.'
          : !d.enabled
            ? 'Disabled in Isocast.'
            : 'Check your destination and stream key in Isocast.';
      if (on) delete b.dataset.start;
      else b.dataset.start = d.ready ? 'ready' : 'blocked';
      b.textContent = on ? (stopping.has(d.id) ? 'Stopping…' : 'Stop stream') : 'Go live';
      b.className = on ? 'record stop' : 'accent';
      if (on) b.inert = false;
      b.disabled = stopping.has(d.id);
      b.onclick = () => streamAction(d, on);
    }
    for (const el of old) el.remove();
    health();
  }
  async function refreshHealth() {
    if (polling || stopping.size || startingTarget) return;
    polling = true;
    const epoch = revision;
    try {
      const data = await call('stream_status');
      if (epoch === revision) destinations(data);
    } catch {
      if (epoch === revision) unknown();
    } finally {
      polling = false;
    }
  }
  let nextPoll = 0;
  function tick() {
    if (tab !== 'live' || document.hidden || loading || stopping.size || startingTarget) return;
    if (stale()) health();
    if ((live || uncertain) && $('follow').checked && Date.now() >= nextPoll) {
      nextPoll = Date.now() + 5000;
      refreshHealth();
    }
  }
  setInterval(tick, 1000);
  $('follow').onchange = () => {
    nextPoll = 0;
    tick();
  };
  document.addEventListener('visibilitychange', () => {
    nextPoll = 0;
    tick();
  });
  async function streamAction(d, stop) {
    if (stopping.has(d.id)) return;
    if (!stop && (loading || stopping.size || uncertain || stale() || startingTarget)) {
      health();
      return;
    }
    const name = d.name + ' (' + d.id + ')';
    const question = stop
      ? 'Stop only ' + name + ' on the main canvas?'
      : 'Broadcast the current Isocast program to ' +
        name +
        ' on the main canvas?\nIsocast does not share the channel name with this desk. Confirm the linked channel and check your picture and sound first. Your stream may become public.';
    if (!confirm(question)) return;
    const epoch = ++revision;
    const target = [...$('targets').children]
      .find((row) => row.dataset.id === d.id)
      ?.querySelector('button');
    if (stop) {
      stopping.add(d.id);
      if (target) {
        target.disabled = true;
        target.textContent = 'Stopping…';
      }
    } else {
      startingTarget = d.id;
      if (target) {
        delete target.dataset.start;
        target.className = 'record stop';
        target.textContent = 'Stop stream';
        target.onclick = () => streamAction(d, true);
      }
    }
    $('livePanel').setAttribute('aria-busy', 'true');
    $('liveMessage').textContent = (stop ? 'Stopping ' : 'Starting ') + name + '…';
    health();
    try {
      const data = await call(stop ? 'stream_stop' : 'stream_start', {
        id: d.id,
        name: d.name,
        endpoint: d.endpoint,
        confirm: true,
      });
      if (epoch === revision) {
        destinations(data);
        $('liveMessage').textContent =
          (stop ? 'Stopped ' : 'Started ') + name + '. Check all active destinations before closing.';
      }
    } catch (e) {
      if (epoch === revision) {
        // A failed response does not prove the service stayed offline.
        // Keep Stop accessible but require a fresh reading before another start.
        if (target) {
          target.disabled = false;
          target.textContent = 'Stop stream';
        }
        unknown();
        $('liveMessage').textContent = e.message + ' Verify the stream directly in Isocast now.';
      }
    } finally {
      if (stop) stopping.delete(d.id);
      else startingTarget = null;
      if (!startingTarget && !stopping.size) {
        if (!loading) $('livePanel').removeAttribute('aria-busy');
        if (epoch !== revision) refreshHealth();
      }
      health();
    }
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
  $('openNative').onclick = async () => {
    try {
      await call('open');
      msg('Check the program and destination in Isocast, then refresh.');
    } catch (e) {
      msg(e.message + ' Open Isocast directly if needed.');
    }
  };
  $('loadLive').onclick = () =>
    task('Checking the main engine', async () => {
      const problems = [],
        before = revision;
      $('mark').disabled = true;
      $('clip').disabled = true;
      $('roll').disabled = true;
      $('cuts').replaceChildren();

      for (const run of [
        refreshHealth,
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
      if (before === revision)
        msg(
          'Use Refresh desk for current scenes and replay status. ' + [...new Set(problems)].join(' '),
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
    if (running || live || uncertain || startingTarget || stopping.size) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
})();
