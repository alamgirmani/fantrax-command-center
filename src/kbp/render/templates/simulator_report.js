// The report on the auction just played: every squad side by side, then one by one. It opens after the last sale, or by its
// button when managers stop early. Everything in it was known at the time of each sale.
const WHERE = {G: 'in goal', D: 'in defence', M: 'in midfield', F: 'up front'}, NAMED = 3;
const past = s => 'good' in s ? Math.max(s.price - Math.max(s.good, 1), 0) : 0;
const upTo = s => `${text(brief(s.player))} ${usd(s.price)} (good up to ${usd(s.good)})`;

// How the squads might come out: 1,000 seasons in which every player lands as far from what is expected of him as such
// players do (analytics.auction_report has the same, and how it held in past seasons). One squad's luck is larger than
// the gaps between squads, so they get a range and chances instead of a place.
const SEASONS = 1000, BEST = 3;
function dice(seed) {  // the same auction gives the same report
  const even = () => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  return () => Math.sqrt(-2 * Math.log(1 - even())) * Math.cos(2 * Math.PI * even());
}
function elevenOf(rows) {  // the points of `side`, for rows of [line, points]
  const line = Object.fromEntries(LINES.map(q => [q, rows.filter(r => r[0] === q).map(r => r[1]).sort((a, b) => b - a)]));
  const field = LINES.filter(q => q !== 'G'), first = LINES.flatMap(q => line[q].slice(0, XI[q][0])), men = sum(field.map(q => Math.min(line[q].length, XI[q][0])));
  return sum(first) + sum(field.flatMap(q => line[q].slice(XI[q][0], XI[q][1])).sort((a, b) => b - a).slice(0, PLAN.xi - 1 - men));
}
function chances(squads) {
  const throwOne = dice(18), told = squads.map(() => ({eleven: [], all: []}));
  const men = squads.map(rows => rows.map(s => [s.pos[0], gives(s), misses(s)]));
  for (let k = 0; k < SEASONS; k++) men.forEach((rows, i) => {
    const played = rows.map(([q, week, miss]) => [q, week + miss * throwOne()]);
    told[i].eleven.push(elevenOf(played));
    told[i].all.push(sum(played.map(r => r[1])));
  });
  const read = key => {
    const best = told.map(() => 0), top = told.map(() => 0);
    for (let k = 0; k < SEASONS; k++) told.map((r, i) => [r[key][k], i]).sort((a, b) => b[0] - a[0]).slice(0, BEST).forEach(([, i], place) => { top[i]++; if (!place) best[i]++; });
    return told.map((r, i) => { const all = [...r[key]].sort((a, b) => a - b); return {said: sum(all) / SEASONS, low: all[SEASONS / 10], high: all[SEASONS * 9 / 10], best: best[i] / SEASONS, top: top[i] / SEASONS}; });
  };
  const eleven = read('eleven'), all = read('all');
  return told.map((_, i) => ({eleven: eleven[i], all: all[i]}));
}
const range = c => `${c.low.toFixed(0)}\u2013${c.high.toFixed(0)}`;

function judged() {
  const all = MANAGERS.map(m => {
    const mine = squad(m), xi = side(mine), spent = sum(mine.map(s => s.price)), dear = mine.map(s => s.price).sort((a, b) => b - a);
    const line = Object.fromEntries(LINES.map(q => { const on = xi.filter(s => s.pos[0] === q); return [q, on.length ? sum(on.map(s => gives(s))) / on.length : 0]; }));
    return {m, mine, xi, spent, line, pay: paying(mine), top: spent ? sum(dear.slice(0, NAMED)) / spent : 0, need: missing(m),
      fresh: mine.filter(s => !priced(s.id)).length, 
      best: mine.filter(s => s.good > s.price).sort((a, b) => (b.good - b.price) - (a.good - a.price)).slice(0, NAMED),
      dearest: mine.filter(s => past(s) > 0).sort((a, b) => past(b) - past(a)).slice(0, NAMED)};
  });
  chances(all.map(r => r.mine)).forEach((c, i) => { all[i].chance = c; });
  all.sort((a, b) => b.chance.all.said - a.chance.all.said);
  LINES.forEach(q => { const usual = sum(all.map(r => r.line[q])) / all.length; all.forEach(r => { r.line[q] -= usual; }); });
  return all.map(r => ({...r, strong: LINES.reduce((a, b) => r.line[b] > r.line[a] ? b : a), weak: LINES.reduce((a, b) => r.line[b] < r.line[a] ? b : a)}));
}

const against = n => (n < 0 ? '\u2212' : '+') + Math.abs(n).toFixed(1);
// An auction is the start: how many of the players they bought each manager still had at the end of past seasons.
const after = m => { const r = PLAN.kept && PLAN.kept.managers.find(k => k.manager === m); return r ? `<li><b>After past auctions</b> ${m === USER ? 'you' : 'they'} still had ${Object.entries(r.by).map(([y, d]) => `${d.kept} of ${d.bought} ${y === PLAN.kept.going ? 'so far in' : 'at the end of'} ${y} (${many(d.claims, 'claim')})`).join(', ')}.</li>` : ''; };
function squadCard(r) {
  const chip = s => { const v = priced(s.id); return `<span class="lv lv-${v ? level(v, s.price) : 'note'}${r.xi.includes(s) ? ' at' : ''}" title="#${s.n}. ${v ? `Going for about ${usd(s.going)} then, good up to ${usd(s.good)}` : 'No record of him'}. ${gives(s).toFixed(1)} points a week">${text(brief(s.player))} ${usd(s.price)}</span>`; };
  return `<section class="panel squad${r.m === USER ? ' mine' : ''}"><h2>${text(r.m)}${r.m === USER ? ' (you)' : ''}</h2><ul>
    <li>All ${r.mine.length}: <b>${range(r.chance.all)}</b> points a week, ${share(r.chance.all.top)} for a top ${BEST} squad. Best eleven: <b>${range(r.chance.eleven)}</b>, ${share(r.chance.eleven.top)}. Strongest ${WHERE[r.strong]} (${against(r.line[r.strong])} a starter against the league), weakest ${WHERE[r.weak]} (${against(r.line[r.weak])}).${r.need.length ? ` <b>No full side:</b> short of ${r.need.join(', ')}.` : ''}</li>
    <li>Spent ${usd(r.spent)}, ${signed(r.pay.over)} against the going price; ${share(r.top)} of it on the ${NAMED} dearest. ${usd(money(r.m))} goes to waivers.</li>
    ${r.best.length ? `<li><b>Best buys:</b> ${r.best.map(upTo).join(', ')}.</li>` : ''}${r.dearest.length ? `<li><b>Furthest past their limit:</b> ${r.dearest.map(upTo).join(', ')}.</li>` : ''}${r.fresh ? `<li>${many(r.fresh, 'player')} without a record.</li>` : ''}${after(r.m)}</ul>
    ${LINES.map(q => `<div class="line"><span class="meta">${q}</span> ${r.mine.filter(s => s.pos[0] === q).sort((a, b) => b.price - a.price).map(chip).join(' ') || '<span class="meta">nobody</span>'}</div>`).join('')}</section>`;
}

// Any report, over the auction: the one on screen, or a past one the build has written into the page.
let title = '';
function showReport(name, about, body) {
  title = `${name} report`;
  el('report').innerHTML = `<div class="row"><h1>${text(title)}</h1><span class="meta" style="flex:1;">${about}</span><button class="btn" id="report-print" type="button">Print or save as PDF</button><button class="btn primary" id="report-close" type="button">Back to the auction</button></div>${body}`;
  el('toast').hidden = true;
  el('report').hidden = false;
  el('report').scrollTop = 0;
}
function analyse(season) {
  if (season) showReport(`${season} auction`, '', el('past-' + season).innerHTML); else openReport();
}
function printReport() {  // the file is offered under the page's title, and paper is light
  const page = window.frameElement ? parent.document : document, was = page.title;
  page.title = document.title = title;
  document.documentElement.setAttribute('data-theme', 'light');
  print();
  page.title = was;
  document.documentElement.removeAttribute('data-theme');
  settle();
}

function openReport() {
  const all = judged(), close = all.filter(r => r.chance.all.best > 0.05).length, pay = paying(STATE.log), cell = (x, n = true) => `<td${n ? ' class="num"' : ''}>${x}</td>`;
  const yours = STATE.log.filter(s => s.winner !== USER && s.could && s.good > s.price).sort((a, b) => (b.good - b.price) - (a.good - a.price)).slice(0, 10);
  const left = free().filter(p => priced(p.id)).map(p => ({p, week: gives(p, 1)})).sort((a, b) => b.week - a.week).slice(0, 10);
  showReport('Auction on screen', `${picks()} of ${PLAN.total} sold, ${signed(pay.over)} against the going price.`, `
    <section class="panel"><h2>Every squad side by side</h2><table class="data-table"><thead><tr><th>Manager</th>${['All they bought: points a week', `Top ${BEST} squad`, 'Best squad', 'Best eleven: points a week', `Top ${BEST} eleven`, 'Best eleven of all', 'Players', 'Spent', 'Left for waivers', 'Against the going price', 'Past their limits by', `On the ${NAMED} dearest`, 'No record'].map(h => `<th class="num">${h}</th>`).join('')}</tr></thead><tbody>
      ${all.map(r => `<tr class="${r.m === USER ? 'eu-row' : ''}">${cell(text(r.m) + (r.m === USER ? ' (you)' : ''), false)}${[...['all', 'eleven'].flatMap(k => [range(r.chance[k]), `<b>${share(r.chance[k].top)}</b>`, share(r.chance[k].best)]), r.mine.length, usd(r.spent), usd(money(r.m)), signed(r.pay.over), `${usd(r.pay.by)} (${r.pay.past})`, share(r.top), r.fresh].map(x => cell(x)).join('')}</tr>`).join('')}</tbody></table>
      <p class="meta" style="margin-top:5px;"><b>${close > 1 ? 'Too close to call' : 'One squad stands out'}:</b> ${close} of ${all.length} have more than a 1 in 20 chance of the best squad. Eight seasons in ten should fall in a range. One squad's luck is larger than the gaps between them, so these are chances and not places. An outlined player is in the best eleven; colours are at the price paid.</p></section>
    <div class="pair"><section class="panel"><h2>Could have been yours</h2>${yours.length ? `<p class="meta">Went to somebody else for less than they were good for, when you could have paid more. The other manager might have gone further.</p><ul>${yours.map(s => `<li>#${s.n} ${upTo(s)}, to ${text(s.winner)}</li>`).join('')}</ul>` : '<p class="meta">Nobody.</p>'}</section>
    <section class="panel"><h2>Left unsold, best first</h2><p class="meta">Whom to look at on waivers.</p><ul>${left.map(({p, week}) => `<li>${text(brief(p.player))} <span class="meta">${text(p.pos)} ${text(p.team)}</span> ${week.toFixed(1)} a week</li>`).join('')}</ul></section></div>
    <div class="pair">${[...all.filter(r => r.m === USER), ...all.filter(r => r.m !== USER)].map(squadCard).join('')}</div>`);
}
