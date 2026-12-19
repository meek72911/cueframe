// Original, deterministic scene cards. Draw once at output size.
function artwork(w, h, kind, title) {
  const sheet = document.createElement('canvas');
  sheet.width = w;
  sheet.height = h;
  const c = sheet.getContext('2d'),
    vertical = h > w;
  c.scale(w / 1280, h / 720);
  let seed = 931;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const sky = c.createLinearGradient(0, 0, 0, 720);
  const palettes = [
    ['#282055', '#ce4e74', '#ff9162', '#ffcc78'],
    ['#0a1631', '#243975', '#3581a6', '#a5d9d9'],
    ['#151629', '#443072', '#9655b0', '#f69f9c'],
    ['#08272e', '#106269', '#31a997', '#c0e3a6'],
  ];
  palettes[kind].forEach((v, i) => sky.addColorStop([0, 0.33, 0.53, 0.69][i], v));
  c.fillStyle = sky;
  c.fillRect(0, 0, 1280, 720);
  for (let i = 0; i < 130; i++) {
    c.fillStyle = 'rgba(255,242,209,' + rnd() * 0.62 + ')';
    c.fillRect(rnd() * 1280, rnd() * 240, rnd() * 3, 2);
  }
  c.save();
  c.translate(908, 278);
  if (vertical) c.scale(1, 0.317);
  c.shadowBlur = 65;
  c.shadowColor = '#ffe68699';
  c.fillStyle = kind ? '#fff7db' : '#fff2ac';
  c.beginPath();
  c.arc(0, 0, 145, 0, Math.PI * 2);
  c.fill();
  c.restore();
  for (let i = 0; i < 48; i++) {
    c.fillStyle = 'rgba(255,211,169,' + rnd() * 0.25 + ')';
    c.fillRect(1280 * rnd(), 130 + rnd() * 258, 10 + rnd() * 220, 1 + 6 * rnd());
  }
  const ridge = (base, amp, col, trees) => {
    let points = [],
      drift = 0;
    for (let x = 0; x <= 1280; x += 4) {
      drift = drift * 0.92 + (rnd() - 0.5) * 12;
      points.push([
        x,
        base +
          amp * (Math.sin(x / 145 + base) * 0.45 - Math.abs(x - 790) / 730 + 0.15 * Math.sin(x / 41)) +
          drift,
      ]);
    }
    c.fillStyle = col;
    c.beginPath();
    c.moveTo(0, 720);
    for (let p of points) c.lineTo(...p);
    c.lineTo(1280, 720);
    c.fill();
    if (trees)
      for (let [x, y] of points) {
        let t = trees * rnd() * (0.23 + Math.abs(x - 720) / 640);
        c.beginPath();
        c.moveTo(x, y - t);
        c.lineTo(x - t / 6, y + 3);
        c.lineTo(x + t / 6, y + 3);
        c.fill();
      }
  };
  ridge(441, 115, kind ? '#415175' : '#b55265');
  ridge(500, 135, kind ? '#272d53' : '#723658', 14);
  ridge(564, 121, '#302548', 34);
  const water = c.createLinearGradient(0, 502, 0, 720);
  water.addColorStop(0, kind ? '#6186aa' : '#ee8b83');
  water.addColorStop(1, '#332652');
  c.fillStyle = water;
  c.fillRect(0, 502, 1280, 220);
  for (let i = 0; i < 680; i++) {
    let x = rnd() * 1280,
      y = rnd() * 218;
    c.fillStyle = Math.abs(x - 900) < 20 + rnd() * (y + 40) ? '#ffe99996' : '#2919454d';
    c.fillRect(x, 502 + y, rnd() * 78, rnd() * 3);
  }
  ridge(725, 139, '#191931', 55);
  ridge(805, 232, '#101325', 104);
  c.fillStyle = '#fff9ef';
  c.textAlign = 'left';
  c.save();
  c.translate(84, vertical ? 455 : 306);
  if (vertical) c.scale(1, 0.317);
  c.shadowColor = '#130e29a0';
  c.shadowBlur = 18;
  c.font = 'bold 21px Arial';
  c.letterSpacing = '6px';
  c.fillText('C U E F R A M E    /    0' + (kind + 1), 0, -84);
  c.letterSpacing = '-4px';
  c.font = 'bold 96px Arial';
  c.fillText(title, 0, 12, vertical ? 1110 : 765);
  c.restore();
  return sheet;
}
