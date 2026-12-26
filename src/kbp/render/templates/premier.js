// What the season would look like if a club finished, or stopped shots, better or worse. PREMIER holds the cases.
(() => {
  const { cases: DATA, top: FEW } = PREMIER;
  const box = document.getElementById('plWhatIf');
  const club = document.getElementById('plClub');
  const picked = { finishing: 'average', stopping: 'own' };
  const WORDS = { own: 'as it does now', average: 'like the average club', best: 'like the best' };
  const TOLD = { finishing: 'scored', stopping: 'let in' };
  const pct = v => (v > 0 && v < 0.01 ? 'under 1%' : `${Math.round(v * 100)}%`);
  const nth = n => {
    const t = n % 100;
    return n + (t > 10 && t < 14 ? 'th' : { 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] || 'th');
  };
  const orBetter = n => nth(n) + (n > 1 ? ' or better' : '');
  const make = (tag, words = '') => Object.assign(document.createElement(tag), { textContent: words });

  // The buttons, each with the rate it stands for.
  function drawChoices(r) {
    box.querySelectorAll('[data-pick]').forEach(row => {
      const kind = row.dataset.pick;
      const rates = { own: r[kind], average: DATA.usual[kind], best: DATA.best[kind].rate };
      row.querySelectorAll('.chip-btn').forEach(b => {
        const { level } = b.dataset;
        const on = picked[kind] === level;
        const whose = level === 'best' ? `, ${DATA.best[kind].name}` : '';
        b.textContent = `${WORDS[level]}${whose} (${pct(rates[level])} ${TOLD[kind]})`;
        b.classList.toggle('on', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    });
  }
  function drawWords(r, was, now) {
    const points = Math.round(now.points);
    const from = `${r.name} would go from ${Math.round(was.points)} points to ${points}`;
    const top = make('b', was === now ? `${r.name}: ${points} points` : from);
    const range = `In 1 season in 10 it is ${orBetter(now.good)}, in 1 in 100 ${orBetter(now.great)}.`;
    const place = ` and finish ${nth(Math.round(now.place))} on average.`;
    document.getElementById('plSays').replaceChildren(top, `${place} ${range}`);
  }
  // [what, how it reads in a case]
  const LINES = [
    ['Final points', c => Math.round(c.points)],
    ['Four seasons in five', c => `${Math.round(c.low)}\u2013${Math.round(c.high)}`],
    ['Average place', c => nth(Math.round(c.place))],
    ['1 season in 10', c => orBetter(c.good)],
    ['1 season in 100', c => orBetter(c.great)],
    ['Champion', c => pct(c.champion)],
    [`Top ${FEW}`, c => pct(c.top)],
    ['Relegated', c => pct(c.down)],
  ];
  function drawTable(was, now) {
    const rows = LINES.map(([name, read]) => {
      const [before, after] = [make('td', read(was)), make('td', read(now))];
      before.className = after.className = 'num';
      after.style.fontWeight = 700;
      const tr = make('tr');
      tr.append(make('td', name), before, after);
      return tr;
    });
    document.getElementById('plCase').replaceChildren(...rows);
  }
  function drawPlaces(was, now) {
    const most = Math.max(...was.places, ...now.places);
    const bar = (v, name) => {
      const i = make('i');
      i.className = name;
      i.style.height = `${((v / most) * 100).toFixed(1)}%`;
      return i;
    };
    const columns = now.places.map((v, k) => {
      const col = make('div');
      col.dataset.tip = `${nth(k + 1)}: ${pct(v)} with your changes, ${pct(was.places[k])} as things stand`;
      col.append(bar(was.places[k], 'was'), bar(v, 'now'), make('span', k + 1));
      return col;
    });
    document.getElementById('plPlaces').replaceChildren(...columns);
  }
  function draw() {
    const r = DATA.clubs.find(c => c.club === club.value);
    const was = r.cases['own-own'];
    const now = r.cases[`${picked.finishing}-${picked.stopping}`];
    drawChoices(r);
    drawWords(r, was, now);
    drawTable(was, now);
    drawPlaces(was, now);
  }
  club.addEventListener('change', draw);
  box.addEventListener('click', e => {
    const btn = e.target.closest('[data-pick] .chip-btn');
    if (!btn) return;
    picked[btn.closest('[data-pick]').dataset.pick] = btn.dataset.level;
    draw();
  });
  draw();
})();
