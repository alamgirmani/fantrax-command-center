// The report on the auction just played: every squad side by side, then one by one. It opens after the last sale, or by
// its button when managers stop early. Everything in it was known at the time of each sale.
const WHERE = { G: 'in goal', D: 'in defence', M: 'in midfield', F: 'up front' };
const NAMED = 3;
const past = s => ('good' in s ? Math.max(s.price - Math.max(s.good, 1), 0) : 0);
const bargain = s => s.good - s.price;
const upTo = s => `${text(brief(s.player))} ${usd(s.price)} (good up to ${usd(s.good)})`;
const range = c => `${c.low.toFixed(0)}\u2013${c.high.toFixed(0)}`;
const against = n => (n < 0 ? '\u2212' : '+') + Math.abs(n).toFixed(1);
const you = m => only(m === USER, ' (you)');

// Points a starter gives in each line of an eleven.
function lineStrength(xi) {
  const average = rows => (rows.length ? sum(rows.map(s => gives(s))) / rows.length : 0);
  return Object.fromEntries(LINES.map(q => [q, average(xi.filter(s => s.pos[0] === q))]));
}
function judgedSquad(m) {
  const mine = squad(m);
  const xi = side(mine);
  const prices = mine.map(s => s.price).sort((a, b) => b - a);
  const spent = sum(prices);
  const first = (rows, by) => rows.sort((a, b) => by(b) - by(a)).slice(0, NAMED);
  return {
    m,
    mine,
    xi,
    spent,
    line: lineStrength(xi),
    pay: paying(mine),
    top: spent ? sum(prices.slice(0, NAMED)) / spent : 0,
    need: missing(m),
    fresh: mine.filter(s => !priced(s.id)).length,
    best: first(
      mine.filter(s => bargain(s) > 0),
      bargain,
    ),
    dearest: first(
      mine.filter(s => past(s) > 0),
      past,
    ),
  };
}
// Every squad, the best first, with its chances and its lines against the league's.
function judged() {
  const all = inRoom().map(judgedSquad);
  chances(all.map(r => r.mine)).forEach((c, i) => {
    all[i].chance = c;
  });
  all.sort((a, b) => b.chance.all.said - a.chance.all.said);
  const usual = Object.fromEntries(LINES.map(q => [q, sum(all.map(r => r.line[q])) / all.length]));
  return all.map(r => {
    const line = Object.fromEntries(LINES.map(q => [q, r.line[q] - usual[q]]));
    const strong = LINES.reduce((a, b) => (line[b] > line[a] ? b : a));
    const weak = LINES.reduce((a, b) => (line[b] < line[a] ? b : a));
    return { ...r, line, strong, weak };
  });
}

// An auction is the start: how many of the players they bought each manager still had at the end of past seasons.
function after(m) {
  const r = PLAN.kept && PLAN.kept.managers.find(k => k.manager === m);
  if (!r) return '';
  const season = ([y, d]) => {
    const at = y === PLAN.kept.going ? 'so far in' : 'at the end of';
    return `${d.kept} of ${d.bought} ${at} ${y} (${many(d.claims, 'claim')})`;
  };
  const seasons = Object.entries(r.by).map(season).join(', ');
  return `<li><b>After past auctions</b> ${m === USER ? 'you' : 'they'} still had ${seasons}.</li>`;
}
function boughtChip(s, xi) {
  const v = priced(s.id);
  const then = v && `Going for about ${usd(s.going)} then, good up to ${usd(s.good)}`;
  const about = `#${s.n}. ${then || 'No record of him'}. ${gives(s).toFixed(1)} points a week`;
  const look = `lv lv-${v ? level(v, s.price) : 'note'}${only(xi.includes(s), ' at')}`;
  return `<span class="${look}" title="${about}">${text(brief(s.player))} ${usd(s.price)}</span>`;
}
function squadCard(r) {
  const { all, eleven } = r.chance;
  const lines =
    `Strongest ${WHERE[r.strong]} (${against(r.line[r.strong])} a starter against the league), ` +
    `weakest ${WHERE[r.weak]} (${against(r.line[r.weak])}).`;
  const says = [
    `<li>All ${r.mine.length}: <b>${range(all)}</b> points a week, ${share(all.top)} for a top ${BEST} squad. `,
    `Best eleven: <b>${range(eleven)}</b>, ${share(eleven.top)}. ${lines}`,
    `${only(r.need.length, ` <b>No full side:</b> short of ${r.need.join(', ')}.`)}</li>\n    `,
    `<li>Spent ${usd(r.spent)}, ${signed(r.pay.over)} against the going price; ${share(r.top)} of it on the `,
    `${NAMED} dearest. ${usd(money(r.m))} goes to waivers.</li>\n    `,
    only(r.best.length, `<li><b>Best buys:</b> ${r.best.map(upTo).join(', ')}.</li>`),
    only(r.dearest.length, `<li><b>Furthest past their limit:</b> ${r.dearest.map(upTo).join(', ')}.</li>`),
    only(r.fresh, `<li>${many(r.fresh, 'player')} without a record.</li>`),
    after(r.m),
  ].join('');
  const line = q => {
    const rows = byLine(r.mine).filter(s => s.pos[0] === q);
    const names = rows.map(s => boughtChip(s, r.xi)).join(' ') || '<span class="meta">nobody</span>';
    return `<div class="line"><span class="meta">${q}</span> ${names}</div>`;
  };
  return `<section class="panel squad${only(r.m === USER, ' mine')}"><h2>${text(r.m)}${you(r.m)}</h2><ul>
    ${says}</ul>
    ${html(LINES, line)}</section>`;
}

// Any report, over the auction: the one on screen, or a past one the build has written into the page.
let title = '';
function showReport(name, about, body) {
  title = `${name} report`;
  const bar = [
    `<h1>${text(title)}</h1><span class="meta" style="flex:1;">${about}</span>`,
    '<button class="btn" id="report-print" type="button">Print or save as PDF</button>',
    '<button class="btn primary" id="report-close" type="button">Back to the auction</button>',
  ].join('');
  el('report').innerHTML = `<div class="row">${bar}</div>${body}`;
  el('toast').hidden = true;
  el('report').hidden = false;
  el('report').scrollTop = 0;
}
function analyse(season) {
  if (season) showReport(`${season} auction`, '', el('past-' + season).innerHTML);
  else openReport();
}
// The file is offered under the page's title, and paper is light.
function printReport() {
  const page = window.frameElement ? parent.document : document;
  const was = page.title;
  page.title = document.title = title;
  document.documentElement.setAttribute('data-theme', 'light');
  print();
  page.title = was;
  document.documentElement.removeAttribute('data-theme');
  settle();
}

// [heading, what it says of a squad]
const COMPARED = [
  ['All they bought: points a week', r => range(r.chance.all)],
  [`Top ${BEST} squad`, r => `<b>${share(r.chance.all.top)}</b>`],
  ['Best squad', r => share(r.chance.all.best)],
  ['Best eleven: points a week', r => range(r.chance.eleven)],
  [`Top ${BEST} eleven`, r => `<b>${share(r.chance.eleven.top)}</b>`],
  ['Best eleven of all', r => share(r.chance.eleven.best)],
  ['Players', r => r.mine.length],
  ['Spent', r => usd(r.spent)],
  ['Left for waivers', r => usd(money(r.m))],
  ['Against the going price', r => signed(r.pay.over)],
  ['Past their limits by', r => `${usd(r.pay.by)} (${r.pay.past})`],
  [`On the ${NAMED} dearest`, r => share(r.top)],
  ['No record', r => r.fresh],
];
function comparison(all) {
  const heads = html(COMPARED, ([head]) => `<th class="num">${head}</th>`);
  const row = r => {
    const cells = html(COMPARED, ([, says]) => `<td class="num">${says(r)}</td>`);
    return `<tr class="${only(r.m === USER, 'eu-row')}"><td>${text(r.m)}${you(r.m)}</td>${cells}</tr>`;
  };
  return `<table class="data-table"><thead><tr><th>Manager</th>${heads}</tr></thead><tbody>
      ${html(all, row)}</tbody></table>`;
}
function howClose(all) {
  const close = all.filter(r => r.chance.all.best > 0.05).length;
  return [
    `<b>${close > 1 ? 'Too close to call' : 'One squad stands out'}:</b> ${close} of ${all.length} have more than a `,
    '1 in 20 chance of the best squad. Eight seasons in ten should fall in a range. ',
    "One squad's luck is larger than the gaps between them, so these are chances and not places. ",
    'An outlined player is in the best eleven; colours are at the price paid.',
  ].join('');
}
function couldHaveBeenYours() {
  const could = s => Array.isArray(s.could) && s.could.includes(USER); // a sale kept by an older page says only true
  const rows = STATE.log
    .filter(s => s.winner !== USER && could(s) && bargain(s) > 0)
    .sort((a, b) => bargain(b) - bargain(a))
    .slice(0, 10);
  if (!rows.length) return '<p class="meta">Nobody.</p>';
  const why =
    'Went to somebody else for less than they were good for, when you could have paid more. The other manager might ' +
    'have gone further.';
  return `<p class="meta">${why}</p><ul>${html(rows, s => `<li>#${s.n} ${upTo(s)}, to ${text(s.winner)}</li>`)}</ul>`;
}
function leftUnsold() {
  const rows = free()
    .filter(p => priced(p.id))
    .map(p => ({ p, week: gives(p, 1) }))
    .sort((a, b) => b.week - a.week)
    .slice(0, 10);
  const row = ({ p, week }) => {
    const about = `<span class="meta">${text(p.pos)} ${text(p.team)}</span>`;
    return `<li>${text(brief(p.player))} ${about} ${week.toFixed(1)} a week</li>`;
  };
  return `<p class="meta">Whom to look at on waivers.</p><ul>${html(rows, row)}</ul>`;
}
function openReport() {
  const all = judged();
  const about = `${picks()} of ${PLAN.total} sold, ${signed(paying(STATE.log).over)} against the going price.`;
  const cards = html([...all.filter(r => r.m === USER), ...all.filter(r => r.m !== USER)], squadCard);
  showReport(
    'Auction on screen',
    about,
    `
    <section class="panel"><h2>Every squad side by side</h2>${comparison(all)}
      <p class="meta" style="margin-top:5px;">${howClose(all)}</p></section>
    <div class="pair"><section class="panel"><h2>Could have been yours</h2>${couldHaveBeenYours()}</section>
    <section class="panel"><h2>Left unsold, best first</h2>${leftUnsold()}</section></div>
    <div class="pair">${cards}</div>`,
  );
}
