// The room: a column for each manager, their squad by line and the dearest first.
const NO_RECORD = 'Unknown: no games in the league on file, or next to none';
const TOO_LIGHT = ['doubt', 'warning']; // the colours white words cannot be read on

// The phase a sale was made in, for a tooltip; a sale kept by an older page has none.
const saleIn = s => only(s.phase, ` (${(PLAN.stages.find(x => x.key === s.phase) || {}).tag})`);

function boughtCard(s) {
  const v = priced(s.id);
  const key = v ? level(v, s.price) : 'note';
  const known = v && `${PLAN.levels[key]}: ${usd(s.price)}, cost ${usd(s.going)} then, ${worth(v)}`;
  const about = `#${s.n}${saleIn(s)} ${text(s.player)}, ${s.pos[0]}. ${known || NO_RECORD}`;
  const style = `background:var(--lv);color:${TOO_LIGHT.includes(key) ? '#2c2a00' : '#fff'};`;
  const name = `<span><i>${s.pos[0]}</i> ${text(last(s.player))}</span>`;
  return `<div class="got lv-${key}" style="${style}" title="${about}">${name}<b>${Math.round(s.price)}</b></div>`;
}
function stillNeeds(need) {
  const lines = LINES.map(q => [q, need.filter(x => x === q).length]).filter(([, n]) => n);
  return lines.map(([q, n]) => only(n > 1, n) + q).join(' ');
}
function chanceToBuy(r, odds) {
  if (r.m === USER) return '';
  if (!odds) return 'cannot pay';
  const why = text(odds.why.join(', '));
  return `<span title="${why}"><b>${Math.round(100 * odds.chance)}%</b> ${text(odds.why[0] || '')}</span>`;
}
function byLine(rows) {
  return LINES.flatMap(q => rows.filter(s => s.pos[0] === q).sort((a, b) => b.price - a.price));
}

// [heading, what it means, what it says of a manager]
const ROOM = [
  [
    'Left / can pay',
    'Money left, and the most they can pay for one player with $1 for every other place',
    r => `<b>${usd(money(r.m))}</b> / ${usd(most(r.m))}`,
  ],
  [
    'Places / needs',
    'Places left, and the starters they still have to find',
    r => places(r.m) + only(r.need.length, ` / ${stillNeeds(r.need)}`),
  ],
  [
    'Over cost',
    'Paid over (+) or under what such players cost at the time',
    r => (r.pay.n ? signed(r.pay.over) : '&mdash;'),
  ],
  [
    'Past worth',
    'Paid past what their players are worth, and for how many of them',
    r => (r.pay.past ? `${usd(r.pay.by)} (${r.pay.past} of ${r.pay.n})` : r.pay.n ? '$0' : '&mdash;'),
  ],
  [
    'Eleven / all',
    'Points a week to expect of the best eleven so far, and of everybody bought',
    r =>
      squad(r.m).length ? `<b>${r.xi.toFixed(0)}</b> / ${sum(squad(r.m).map(s => gives(s))).toFixed(0)}` : '&mdash;',
  ],
];

function drawSquads() {
  const up = block();
  const odds = up ? Object.fromEntries(bidders(up).map(r => [r.m, r])) : {};
  const buyer = STATE.log[0] && STATE.log[0].winner;
  const all = inRoom().map(m => ({ m, pay: paying(squad(m)), need: missing(m), xi: eleven(squad(m)) }));
  const look = r => (r.m === USER ? 'you' : only(r.m === buyer, 'last'));
  const line = ([name, title, cell]) =>
    `<tr><td title="${title}">${name}</td>${html(all, r => `<td class="${look(r)}">${cell(r)}</td>`)}</tr>`;
  const pass = [
    'If you pass',
    'The chance that they buy the player on the block if you do not',
    r => chanceToBuy(r, odds[r.m]),
  ];
  const bought = [
    'Squad',
    'By line, the dearest first, each in the colour he has at the price paid',
    r => html(byLine(squad(r.m)), boughtCard),
  ];
  const names = html(all, r => `<th class="${look(r)}" title="${text(r.m)}">${text(r.m)}</th>`);
  const rows = html([...ROOM, ...(up ? [pass] : []), bought], line);
  el('squads').innerHTML =
    `<table class="fixed"><thead><tr><th>The room</th>${names}</tr></thead><tbody>${rows}</tbody></table>`;
}
