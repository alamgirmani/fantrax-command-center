// The report on the auction just played: every squad side by side, then one by one. It opens after the last sale, or by its
// button when managers stop early. Everything in it was known at the time of each sale.
const WHERE = {G: 'in goal', D: 'in defence', M: 'in midfield', F: 'up front'}, NAMED = 3;
const past = s => 'good' in s ? Math.max(s.price - Math.max(s.good, 1), 0) : 0;
const upTo = s => `${text(brief(s.player))} ${usd(s.price)} (good up to ${usd(s.good)})`;

function judged() {
  const all = MANAGERS.map(m => {
    const mine = squad(m), xi = side(mine), spent = sum(mine.map(s => s.price)), dear = mine.map(s => s.price).sort((a, b) => b - a);
    const line = Object.fromEntries(LINES.map(q => { const on = xi.filter(s => s.pos[0] === q); return [q, on.length ? sum(on.map(gives)) / on.length : 0]; }));
    return {m, mine, xi, spent, line, pay: paying(mine), total: sum(xi.map(gives)), top: spent ? sum(dear.slice(0, NAMED)) / spent : 0, need: missing(m),
      fresh: mine.filter(s => !priced(s.id)).length, stars: mine.filter(s => gives(s) >= PLAN.star).length,
      best: mine.filter(s => s.good > s.price).sort((a, b) => (b.good - b.price) - (a.good - a.price)).slice(0, NAMED),
      dearest: mine.filter(s => past(s) > 0).sort((a, b) => past(b) - past(a)).slice(0, NAMED)};
  }).sort((a, b) => b.total - a.total);
  LINES.forEach(q => { const usual = sum(all.map(r => r.line[q])) / all.length; all.forEach(r => { r.line[q] -= usual; }); });
  return all.map((r, i) => ({...r, rank: i + 1, strong: LINES.reduce((a, b) => r.line[b] > r.line[a] ? b : a), weak: LINES.reduce((a, b) => r.line[b] < r.line[a] ? b : a)}));
}

const against = n => (n < 0 ? '\u2212' : '+') + Math.abs(n).toFixed(1);
function squadCard(r) {
  const chip = s => { const v = priced(s.id); return `<span class="lv lv-${v ? level(v, s.price) : 'note'}${r.xi.includes(s) ? ' at' : ''}" title="#${s.n}. ${v ? `Going for about ${usd(s.going)} then, good up to ${usd(s.good)}` : 'No record of him'}. ${gives(s).toFixed(1)} points a week">${text(brief(s.player))} ${usd(s.price)}</span>`; };
  return `<section class="panel squad${r.m === USER ? ' mine' : ''}"><h2>${r.rank}. ${text(r.m)}${r.m === USER ? ' (you)' : ''}</h2><ul>
    <li>Best eleven: <b>${r.total.toFixed(1)}</b> points a week. Strongest ${WHERE[r.strong]} (${against(r.line[r.strong])} a starter against the league), weakest ${WHERE[r.weak]} (${against(r.line[r.weak])}).${r.need.length ? ` <b>No full side:</b> short of ${r.need.join(', ')}.` : ''}</li>
    <li>Spent ${usd(r.spent)}, ${signed(r.pay.over)} against the going price; ${share(r.top)} of it on the ${NAMED} dearest. ${usd(money(r.m))} goes to waivers.</li>
    ${r.best.length ? `<li><b>Best buys:</b> ${r.best.map(upTo).join(', ')}.</li>` : ''}${r.dearest.length ? `<li><b>Furthest past their limit:</b> ${r.dearest.map(upTo).join(', ')}.</li>` : ''}${r.fresh ? `<li>${many(r.fresh, 'player')} without a record.</li>` : ''}</ul>
    ${LINES.map(q => `<div class="line"><span class="meta">${q}</span> ${r.mine.filter(s => s.pos[0] === q).sort((a, b) => b.price - a.price).map(chip).join(' ') || '<span class="meta">nobody</span>'}</div>`).join('')}</section>`;
}

function openReport() {
  const all = judged(), pay = paying(STATE.log), cell = (x, n = true) => `<td${n ? ' class="num"' : ''}>${x}</td>`;
  const yours = STATE.log.filter(s => s.winner !== USER && s.could && s.good > s.price).sort((a, b) => (b.good - b.price) - (a.good - a.price)).slice(0, 10);
  const left = free().filter(p => priced(p.id)).sort((a, b) => priced(b.id).week - priced(a.id).week).slice(0, 10);
  el('report').innerHTML = `<div class="row"><h1>Auction report</h1><span class="meta" style="flex:1;">${picks()} of ${PLAN.total} sold, ${signed(pay.over)} against the going price.</span><button class="btn" id="report-print" type="button">Print or save as PDF</button><button class="btn primary" id="report-close" type="button">Back to the auction</button></div>
    <section class="panel"><h2>Every squad side by side</h2><table class="data-table"><thead><tr><th class="num">#</th><th>Manager</th>${['Best eleven, points a week', 'Players', 'Spent', 'Left for waivers', 'Against the going price', 'Past their limits by', 'On the 3 dearest', `${PLAN.star}+ a week`, 'No record'].map(h => `<th class="num">${h}</th>`).join('')}</tr></thead><tbody>
      ${all.map(r => `<tr class="${r.m === USER ? 'eu-row' : ''}">${cell(r.rank)}${cell(text(r.m) + (r.m === USER ? ' (you)' : ''), false)}${[`<b>${r.total.toFixed(1)}</b>`, r.mine.length, usd(r.spent), usd(money(r.m)), signed(r.pay.over), `${usd(r.pay.by)} (${r.pay.past})`, share(r.top), r.stars, r.fresh].map(x => cell(x)).join('')}</tr>`).join('')}</tbody></table>
      <p class="meta" style="margin-top:5px;">The best eleven is a projection, not a result: read squads a point or two apart as a tie. An outlined player is in it. Colours are at the price paid.</p></section>
    <div class="pair"><section class="panel"><h2>Could have been yours</h2>${yours.length ? `<p class="meta">Went to somebody else for less than they were good for, when you could have paid more. The other manager might have gone further.</p><ul>${yours.map(s => `<li>#${s.n} ${upTo(s)}, to ${text(s.winner)}</li>`).join('')}</ul>` : '<p class="meta">Nobody.</p>'}</section>
    <section class="panel"><h2>Left unsold, best first</h2><p class="meta">Whom to look at on waivers.</p><ul>${left.map(p => `<li>${text(brief(p.player))} <span class="meta">${text(p.pos)} ${text(p.team)}</span> ${priced(p.id).week.toFixed(1)} a week</li>`).join('')}</ul></section></div>
    <div class="pair">${[...all.filter(r => r.m === USER), ...all.filter(r => r.m !== USER)].map(squadCard).join('')}</div>`;
  el('toast').hidden = true;
  el('report').hidden = false;
  el('report').scrollTop = 0;
}
