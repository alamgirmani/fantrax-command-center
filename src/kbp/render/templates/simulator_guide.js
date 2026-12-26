// The player guide: as many as there are places left to fill, the dearest first; a search or a position shows
// everybody.
const show = { words: '', pos: '', colour: '' };
const DASH = '&mdash;';

function career(v) {
  const c = v.career || {};
  const games = (c.a_game || []).map(g => g.toFixed(1)).join(' &rarr; ');
  const stage = c.stage || '<span class="meta">too few seasons</span>';
  return `${stage}${only(c.said, ' (you said)')} <span class="meta">${games}</span>`;
}
// Everybody the search and the position leave, with what each should go for when he is likely to be named.
function found() {
  const words = plain(show.words).split(' ').filter(Boolean);
  const turns = coming();
  const named = p => {
    const name = plain(p.player + ' ' + p.team);
    return words.every(w => name.includes(w));
  };
  const told = p => {
    const v = priced(p.id);
    const now = v ? likelyPrice(p, turns[p.id]) : 0;
    return { p, v, now, key: v ? level(v, now) : 'new' };
  };
  const week = x => (x.v ? x.v.week : 0);
  return free()
    .filter(p => p.pos.startsWith(show.pos) && named(p))
    .map(told)
    .sort((a, b) => b.now - a.now || week(b) - week(a) || a.p.player.localeCompare(b.p.player));
}
// The likeliest to be sold, as many as there are places, and the unknown behind their own button.
function likeliest(all) {
  const unknown = show.colour === 'new' ? all.filter(x => !x.v) : [];
  return [...all.filter(x => x.v).slice(0, seatsLeft()), ...unknown];
}

function chip(on, data, name) {
  return `<button type="button" class="chip-btn${only(on, ' on')}" ${data} aria-pressed="${on}">${name}</button>`;
}
function drawChips(all, shown, narrowed) {
  const lines = [['', 'All'], ...LINES.map(q => [q, q])];
  const colours = [['', 'All'], ...PLAN.order.map(key => [key, badge(key)]), ['new', badge('note', 'Unknown')]];
  const count = key => {
    if (key === 'new') return all.filter(x => !x.v).length;
    return shown.filter(x => (key ? x.key === key : narrowed || x.v)).length;
  };
  el('positions').innerHTML = html(lines, ([q, name]) => chip(show.pos === q, `data-pos="${q}"`, name));
  el('colours').innerHTML = html(colours, ([key, name]) =>
    chip(show.colour === key, `data-colour="${key}"`, `${name} ${count(key)}`),
  );
}

// [heading, the cell of a player]; a heading with # is a column of numbers.
function columns() {
  const later = PLAN.picks.filter(n => n > picks());
  const toKnow = x => [everyTime(x.v, x.now), ...x.v.avoid, ...x.v.check].filter(Boolean).join('; ');
  return [
    ['#Likeliest', x => pill(x.v, x.now)],
    ['#Now', x => pill(x.v, goingPrice(x.p))],
    ['#Went for', x => went(x.p.id) || DASH],
    ...later.map(n => [`#Pick ${n}`, x => pill(x.v, namedAt(x.p, n))]),
    ['Worth up to', x => ladder(x.v, x.now)],
    ['#Points', x => x.v.week.toFixed(1)],
    ['Grade', x => text(x.v.grade)],
    ['Career', x => career(x.v)],
    ['Seasons', x => text(x.v.seasons)],
    ['To know', x => text(toKnow(x))],
  ];
}
function unknownCells(x, heads) {
  const range = only(newRange, `<span class="meta">if bought</span> ${newRange}`) || DASH;
  const told = [range, DASH, went(x.p.id) || DASH];
  return [...told, ...Array(heads.length - told.length - 1).fill(DASH), NO_RECORD];
}
function guideRow(x, cols) {
  const { id, player, pos, team } = x.p;
  const heads = cols.map(([head]) => head);
  const cells = x.v ? cols.map(([, cell]) => cell(x)) : unknownCells(x, heads);
  const label = `title="Put him on the block" aria-label="Put ${text(player)} on the block"`;
  const about = `<b>${text(brief(player))}</b> <span class="meta">${text(pos)} ${text(team)}</span>`;
  return [
    `<tr data-id="${text(id)}">`,
    `<td><button class="btn primary put put-up" data-id="${text(id)}" type="button" ${label}>+</button></td>`,
    `<td class="name" title="${text(player)}">${about}</td>`,
    ...cells.map((c, i) => `<td${only(heads[i][0] === '#', ' class="num"')}>${c}</td>`),
    '</tr>',
  ].join('');
}
function guideTable(rows) {
  if (!rows.length) return '<p class="meta">Nobody like that is left.</p>';
  const cols = columns();
  const heads = html(['', 'Player', ...cols.map(([head]) => head)], h => {
    return `<th data-head="${h}"${only(h[0] === '#', ' class="num"')}>${h.replace('#', '')}</th>`;
  });
  const body = html(rows, x => guideRow(x, cols));
  return `<table class="data-table"><thead><tr>${heads}</tr></thead><tbody>${body}</tbody></table>`;
}
// Puts a new list in, sorted by the heading the old one was sorted by, and at the same place.
function replaceList(list, content) {
  const sorted = list.querySelector('th[aria-sort]');
  const was = sorted && [sorted.dataset.head, sorted.getAttribute('aria-sort')];
  const at = [list.scrollLeft, list.scrollTop];
  list.innerHTML = content;
  const th = was && list.querySelector(`th[data-head="${was[0]}"]`);
  for (let turn = 0; th && turn < 3 && th.getAttribute('aria-sort') !== was[1]; turn++) th.click();
  [list.scrollLeft, list.scrollTop] = at;
}
function drawGuide() {
  const all = found();
  const narrowed = Boolean(plain(show.words).trim() || show.pos);
  const shown = narrowed ? all : likeliest(all);
  drawChips(all, shown, narrowed);
  replaceList(el('browseList'), guideTable(shown.filter(x => !show.colour || x.key === show.colour)));
}
