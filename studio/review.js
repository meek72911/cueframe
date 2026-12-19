// Keep the local report inspector separate from both capture and broadcasting.
(() => {
  const byId = (id) => document.getElementById(id);
  const action = (caption, fn) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = caption;
    b.onclick = fn;
    return b;
  };
  const reportBtn = action('Read a report', () => {
    show(
      'Check a previous recording',
      `
      <p>Select an exported check report. Cueframe reads it on this PC and suggests what to check next. No account or AI service is needed.</p>
      <input id="reportFile" type="file" accept=".json,application/json" aria-label="Choose a check report">
      <div id="advice" role="status"></div><div id="fixButtons" class="actions"></div>`,
    );
    const file = byId('reportFile'),
      advice = byId('advice'),
      controls = byId('fixButtons');
    let ticket = 0;
    file.onchange = async () => {
      const chosen = file.files[0],
        latest = ++ticket;
      advice.replaceChildren();
      controls.replaceChildren();
      if (!chosen) return;
      try {
        if (chosen.size > 2097152) throw Error('Choose a report under 2 MB.');
        if (!chosen.name.toLowerCase().endsWith('.json')) throw Error('Choose a JSON check report.');
        const body = await chosen.text();
        const res = await fetch('./native/review', {
          method: 'POST',
          headers: { 'X-Cueframe': '1', 'Content-Type': 'application/json' },
          body,
        });
        const r = await res.json();
        if (latest !== ticket) return;
        if (!res.ok) throw Error(r.error || 'Please select a valid recording report.');
        const lines = r.summary.split('\n');
        for (const [i, line] of lines.entries()) {
          const item = document.createElement(i ? 'p' : 'strong');
          item.textContent = line;
          advice.append(item);
        }
        const save = action('Save plain summary', () => {
          const a = document.createElement('a');
          a.download = 'Cueframe-summary.txt';
          a.href = URL.createObjectURL(new Blob([r.summary + '\n'], { type: 'text/plain' }));
          a.click();
          setTimeout(() => URL.revokeObjectURL(a.href), 15000);
        });
        controls.append(save);
        if (r.summary.includes('720p')) {
          controls.append(
            action('Use 720p for next Windows check', () => {
              byId('direct').checked = false;
              byId('height').value = '720';
              byId('separate').checked = false;
              byId('height').dispatchEvent(new Event('input', { bubbles: true }));
              byId('modal').close();
              byId('nativeHeading').textContent = 'Lighter recording settings selected';
              byId('nativeMessage').textContent =
                '720p with separate files off. Review your sources and run a new check when ready.';
            }),
          );
        }
      } catch (e) {
        if (latest === ticket) advice.textContent = e.message;
      }
    };
  });
  reportBtn.id = 'readReport';
  byId('folder').before(reportBtn);
  window.addEventListener('cueframe:recorded', (event) => {
    const files = event.detail.files;
    const choices = files.map((file, i) => ({ file, i })).filter(({ file, i }) => i < 4 && file.exists);
    if (!choices.length) return;
    byId('playNative').onclick = () => {
      show(
        'Review recording',
        `<div id="outputs" class="actions"></div>
        <video id="nativeVideo" playsinline controls></video>
        <div id="takeInfo" role="status"></div>
        <p id="playHelp">Check the sound against a clap or your lip movements. Switch angles to compare them at the same playback time.</p>`,
      );
      const player = byId('nativeVideo'),
        list = byId('outputs'),
        info = byId('takeInfo'),
        help = byId('playHelp');
      let seekTo = 0,
        selected = -1;
      const names = { program: 'Combined', 'main-video': 'Main picture', facecam: 'Facecam' };
      function switchTo(entry) {
        const { file, i } = entry;
        if (selected === i) return;
        const resume = selected !== -1 && !player.paused;
        if (player.readyState > 0) seekTo = player.currentTime;
        selected = i;
        for (const b of list.children) b.setAttribute('aria-pressed', String(i) === b.dataset.index);
        player.pause();
        player.onloadedmetadata = () => {
          if (Number.isFinite(player.duration))
            player.currentTime = Math.min(seekTo, Math.max(0, player.duration - 0.1));
          if (resume) player.play().catch(() => {});
        };
        player.onerror = () => {
          help.textContent =
            'This file could not play here. Open Recordings and try a desktop MP4 player.';
        };
        help.textContent =
          choices.length === 1
            ? 'Check motion and sound. If you recorded yourself, watch for lip sync.'
            : 'Switch angles to compare them at the same playback time. Separate files can have different start times.';
        info.textContent = event.detail.metrics_incomplete
          ? 'Partial counters. Check the file by playing it.'
          : [
              file.frames + ' frames',
              file.audio_tracks + ' audio tracks',
              file.dropped_frames == null
                ? 'Frame loss unknown'
                : file.dropped_frames + ' missed frames',
              file.audio_dropouts == null ? 'Audio gaps unknown' : file.audio_dropouts + ' audio gaps',
            ].join(' · ');
        player.src = './play/' + i;
      }
      for (const entry of choices) {
        const b = action(
          Object.hasOwn(names, entry.file.source) ? names[entry.file.source] : 'Output ' + (entry.i + 1),
          () => switchTo(entry),
        );
        b.dataset.index = String(entry.i);
        list.append(b);
      }
      switchTo(choices.find((e) => e.file.source === 'program') || choices[0]);
    };
  });
})();
