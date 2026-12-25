  // Inside the live coach's script (auction_coach.html.j2): the live room, whom to name, and the last real auction
  // played again. It uses the coach's own prices and limits; nothing here is a finding of its own.
  const signed = n => (Math.round(n) < 0 ? '\u2212$' : '+$') + Math.abs(Math.round(n));
  const sum = rows => rows.reduce((s, x) => s + x, 0);
  // Fantrax's long names, short enough for a squad list: "Bruno Miguel Borges Fernandes" is Bruno Fernandes.
  const brief = name => { const w = String(name).split(' '); return name.length < 20 || w.length < 3 ? name : w[0] + ' ' + (/^(Pedro|Felix)$/.test(w[1]) ? w[1] : w[w.length - 1]); };

  // The points of the best legal eleven, as auction_sim.eleven has it: a keeper and ten outfielders.
  function eleven(rows) {
    const most = {D: 5, M: 5, F: 3}, used = {D: 0, M: 0, F: 0}, best = [...rows].sort((a, b) => b.points - a.points);
    let total = 0, places = 10;
    best.forEach(r => { const at = r.pos[0]; if (at in most && used[at] < most[at] && places) { used[at]++; places--; total += r.points; } });
    return total + ((best.find(r => r.pos[0] === 'G') || {}).points || 0);
  }

  // What a set of sales cost against what such players were going for at the time, and against what they are good for.
  function paying(sales) {
    const told = sales.filter(l => Number.isFinite(l.going)), past = told.filter(l => l.price > Math.max(l.good, 1));
    return {n: told.length, over: sum(told.map(l => l.price - l.going)), going: sum(told.map(l => l.going)), past: past.length, by: sum(past.map(l => l.price - Math.max(l.good, 1)))};
  }
  const buys = m => STATE.log.filter(l => l.winner === m);
  const chip = l => {
    const v = priced(l.id), key = v ? level(v, l.price) : 'note';
    const why = v ? `${PLAN.levels[key]}: ${usd(l.price)}, going for about ${usd(l.going)} then, good up to ${usd(l.good)}` : `${usd(l.price)}, no record of him in the data`;
    return `<span class="lv lv-${key}${l === STATE.log[0] ? ' at' : ''}" title="${text(l.player)}. ${why}">${text(brief(l.player))} ${usd(l.price)}</span>`;
  };
  const needs = m => { const gone = missing(m); return POS_ORDER.map(p => [p, gone.filter(x => x === p).length]).filter(([, n]) => n).map(([p, n]) => (n > 1 ? n + ' ' : '') + p).join(', ') || 'full side'; };

  // A table that is drawn again after a sale keeps the heading it was sorted by.
  function redraw(box, html) {
    const sorted = box.querySelector('th[aria-sort]'), was = sorted && [sorted.cellIndex, sorted.getAttribute('aria-sort')], at = box.scrollTop;
    box.innerHTML = html;
    const th = was && box.querySelectorAll('thead th')[was[0]];
    for (let turn = 0; th && turn < 3 && th.getAttribute('aria-sort') !== was[1]; turn++) th.click();
    box.scrollTop = at;
  }

  renderSquads = () => {
    const all = paying(STATE.log), left = sum(MGR_ORDER.map(remainingBudget)), places = sum(MGR_ORDER.map(m => Math.max(open(m), 0)));
    el('roomNow').innerHTML = (all.n ? `The room has paid <b>${usd(all.going + all.over)}</b> for players going for ${usd(all.going)} at the time: <b>${signed(all.over)}</b>. ` : '')
      + (places ? `${usd(left)} is left for ${many(places, 'place')}, ${usd(left / places)} each (${usd(PLAN.budget / STATE.rosterSize)} at the start).` : 'Every squad is full.');
    redraw(el('squadGrid'), `<table class="data-table"><thead><tr><th>Manager</th><th class="num">Money<br>left</th><th class="num">Most for<br>one player</th><th class="num">Places<br>left</th><th>Still<br>needs</th><th class="num">Against the<br>going price</th><th class="num">Past his<br>limit by</th><th class="num">Best eleven,<br>points a week</th><th style="min-width:420px;">Squad, dearest first</th></tr></thead><tbody>${MGR_ORDER.map(m => {
      const mine = buys(m), p = paying(mine), last = STATE.log[0] && STATE.log[0].winner === m;
      const xi = eleven(mine.filter(l => priced(l.id)).map(l => ({pos: l.pos, points: priced(l.id).week})));
      const squad = POS_ORDER.map(q => [q, mine.filter(l => l.pos[0] === q).sort((a, b) => b.price - a.price)]).filter(([, r]) => r.length);
      return `<tr class="${m === USER_MGR ? 'eu-row' : ''}"><td><b>${text(m)}</b>${m === USER_MGR ? ' (you)' : ''}${last ? '<br><span class="gd-meta">bought last</span>' : ''}</td>
        <td class="num"><b>${usd(remainingBudget(m))}</b><div class="purse"><i style="width:${100 * remainingBudget(m) / PLAN.budget}%"></i></div></td><td class="num">${usd(most(m))}</td><td class="num">${Math.max(open(m), 0)}</td><td>${needs(m)}</td>
        <td class="num">${p.n ? signed(p.over) : '&mdash;'}</td><td class="num">${p.past ? `${usd(p.by)} (${p.past} of ${p.n})` : p.n ? '$0' : '&mdash;'}</td><td class="num">${mine.length ? xi.toFixed(1) : '&mdash;'}</td>
        <td>${squad.map(([q, r]) => `<div class="line"><b>${q}</b> ${r.map(chip).join(' ')}</div>`).join('') || '<span class="gd-meta">Nobody yet</span>'}</td></tr>`;
    }).join('')}</tbody></table>`);
  };

  // What the rivals' squads and purses say, as facts: who can outbid you, and who has been paying over the odds.
  function readings() {
    if (open(USER_MGR) <= 0) return [];
    const all = rivals().filter(r => open(r.m) > 0), above = all.filter(r => r.most > most(USER_MGR)), out = [];
    if (!all.length) return ['Every rival is full: whoever is named is yours for $1.'];
    out.push(above.length ? `<b>${above.length === 1 ? '1 rival' : many(above.length, 'rival')} can outbid you</b> on anybody: ${above.map(r => `${text(r.m)} (${usd(r.most)})`).join(', ')}.` : `<b>Nobody can outbid you.</b> ${text(all[0].m)} comes closest, with ${usd(all[0].most)}.`);
    const free = MGR_ORDER.filter(m => m !== USER_MGR).map(m => ({m, ...paying(buys(m))})).filter(r => Math.round(r.over) > 0).sort((a, b) => b.over - a.over)[0];
    if (free) out.push(`<b>${text(free.m)}</b> has gone furthest over the going price: ${usd(free.over)} in ${many(free.n, 'buy')}.`);
    return out;
  }

  // Whom to name. For you: good for more than he goes for, and no cheaper if you wait. Against them: going for more than
  // he is good for, with two rivals or more who can pay it, so the money leaves their purses and not yours.
  renderStrategy = () => {
    if (STATE.replay) return;
    const free = availablePlayers().filter(p => priced(p.id)).map(p => ({p, v: priced(p.id), now: goingPrice(p)}));
    const need = missing(USER_MGR), able = x => MGR_ORDER.filter(m => m !== USER_MGR && most(m) >= x.now).length;
    const list = (rows, heads, cells) => `<table class="data-table"><thead><tr><th>Player</th><th class="num">Good<br>up to</th><th class="num">Going<br>now</th>${heads.map(h => `<th>${h}</th>`).join('')}<th></th></tr></thead><tbody>${rows.map(x => `<tr><td>${text(brief(x.p.player))} <span class="gd-meta">${text(x.p.pos)}</span><br>${badge(level(x.v, x.now))}</td><td class="num">${usd(limit(x.v))}</td><td class="num">${usd(x.now)}</td>${cells(x).map(c => `<td>${c}</td>`).join('')}<td><button class="btn small coachNom" type="button" data-id="${text(x.p.id)}">Name</button></td></tr>`).join('')}</tbody></table>`;
    const good = free.filter(x => limit(x.v) >= x.now && x.now <= most(USER_MGR));
    const ours = good.filter(x => Math.round(goingPrice(x.p, 30)) >= Math.round(x.now)).sort((a, b) => need.includes(b.p.pos[0]) - need.includes(a.p.pos[0]) || b.v.week - a.v.week).slice(0, 5);
    const theirs = free.filter(x => x.now > limit(x.v) && able(x) > 1).sort((a, b) => (b.now - limit(b.v)) - (a.now - limit(a.v))).slice(0, 5);
    const drawn = x => bidders(x.p).slice(0, 2).map(r => `<b>${text(r.m)}</b>${r.why.length ? ` (${text(r.why.join(', '))})` : ''}: ${usd(remainingBudget(r.m) - x.now)} left for ${many(open(r.m) - 1, 'place')}`).join('<br>');
    el('suggestNom').innerHTML = `<h3>For you</h3>${ours.length ? list(ours, ['Rivals who<br>can pay', 'You need one'], x => [able(x), need.includes(x.p.pos[0]) ? 'yes' : '']) : '<div class="empty-state">No ideas right now: everybody going within his limit should get cheaper by waiting.</div>'}
      <h3>Against them</h3>${theirs.length ? list(theirs, ['Over it by', 'Who is likeliest to pay, and what it leaves them'], x => [usd(x.now - limit(x.v)), drawn(x)]) : '<div class="empty-state">Nobody left whom two rivals would overpay for.</div>'}`;
    const wait = good.filter(x => limit(x.v) > x.now && Math.round(goingPrice(x.p, 30)) < Math.round(x.now)).sort((a, b) => (limit(b.v) - b.now) - (limit(a.v) - a.now)).slice(0, 8);
    el('suggestHold').innerHTML = wait.length ? list(wait, ['In 30<br>picks'], x => [usd(goingPrice(x.p, 30))]) : '<div class="empty-state">Nobody going within his limit should get cheaper by waiting.</div>';
    ['suggestNom', 'suggestHold'].forEach(id => el(id).querySelectorAll('.coachNom').forEach(b => b.addEventListener('click', () => { nominate(b.dataset.id); el('currentPlayerCard').scrollIntoView({behavior: 'smooth', block: 'nearest'}); })));
  };

  // The last real auction again: the same players in the same order, with what was known that day. You take each at
  // his real price or let him go; the others pay what they paid.
  const PAST = LIVE.replay, AGAIN = PAST && `Play the ${PAST.season} auction again`;
  let mine = null;  // your own auction, put aside while the old one is played
  const sale = () => STATE.replay && PAST.sales[STATE.replay.at];
  const next = () => { STATE.current = sale() ? sale().id : null; };
  function startReplay() {
    if (!STATE.replay) mine = STATE;
    initState();
    STATE.replay = {at: 0};
    STATE.pool = poolFromPlayers(PAST.pool.map(p => ({...p, proj_points: Math.round((PAST.coach.players[p.id] || {week: 0}).week * 38), traits: [], history: []})));
    next();
    renderAll();
    el('coachToast').hidden = true;
    el('sec-nominate').scrollIntoView({block: 'start'});
  }
  function leaveReplay() {
    STATE = mine;
    if (!STATE) initState();
    mine = null;
    renderAll();
    el('coachToast').hidden = true;
  }
  // Only the real price is on file, not who else was bidding: you take him at that price, or he goes as he went. A player
  // you bought that day and now let go leaves the auction, because nobody knows who would have had him.
  const canTake = s => open(USER_MGR) > 0 && most(USER_MGR) >= s.bid;
  function leaves(p) {
    p.status = 'gone';
    STATE.pickNo += 1;
    STATE.log.unshift({n: STATE.pickNo, id: p.id, player: p.player, pos: p.pos, team: p.team, winner: 'Nobody: you let him go', price: 0});
    STATE.notes = [`<b>#${STATE.pickNo} ${text(p.player)}</b>: you let him go. Who else wanted him is not on file, so he leaves the auction.`, ...(STATE.notes || [])];
  }
  function decide(take) {
    const s = sale(), was = quiet;
    STATE.current = s.id;
    STATE.replay.at += 1;
    quiet = true;  // drawn once the next player is up
    if (take || s.manager !== USER_MGR) book(take ? USER_MGR : s.manager, s.bid);
    else leaves(STATE.pool[s.id]);
    quiet = was;
    next();
  }
  const asThen = () => decide(sale().manager === USER_MGR && canTake(sale()));
  // Several sales as they really went, drawn once: up to your next buy of that day, or to the end.
  function skip(stop) {
    quiet = true;
    do asThen(); while (sale() && !stop(sale()));
    quiet = false;
    renderAll();
    el('coachToast').hidden = true;
  }

  // Your squad now against the one you bought that day, after the same sales.
  const came = id => PAST.came[id] || 0;
  function verdict() {
    const upTo = PAST.sales.slice(0, STATE.replay.at), at = id => STATE.pool[id];
    const then = m => upTo.filter(s => s.manager === m).map(s => ({id: s.id, price: s.bid, pos: at(s.id).pos}));
    const now = m => buys(m).map(l => ({id: l.id, price: l.price, pos: l.pos}));
    const week = id => priced(id) ? priced(id).week : 0, xi = (rows, points) => eleven(rows.map(r => ({pos: r.pos, points: points(r.id)}))).toFixed(1);
    const good = r => priced(r.id) ? Math.max(limit(priced(r.id)), 1) : r.price, past = rows => rows.filter(r => r.price > good(r));
    const row = (name, rows) => `<tr><td><b>${name}</b></td><td class="num">${rows.length}</td><td class="num">${usd(sum(rows.map(r => r.price)))}</td><td class="num">${past(rows).length}</td><td class="num">${usd(sum(past(rows).map(r => r.price - good(r))))}</td><td class="num">${xi(rows, week)}</td></tr>`;
    const a = now(USER_MGR), b = then(USER_MGR), has = (rows, id) => rows.some(r => r.id === id);
    const names = rows => rows.sort((x, y) => came(y.id) - came(x.id)).map(r => `${text(brief(at(r.id).player))} ${usd(r.price)} (${r.id in PAST.came ? came(r.id).toFixed(1) : 'has left the league'})`).join(', ') || 'nobody';
    const missed = STATE.log.filter(l => l.winner !== USER_MGR && l.could && l.good > 0 && l.price <= l.good).sort((x, y) => came(y.id) - came(x.id));
    const table = MGR_ORDER.map(m => ({m, now: +xi(now(m), came), then: +xi(then(m), came)})).sort((x, y) => y.now - x.now);
    const rank = key => 1 + table.filter(r => r[key] > table.find(x => x.m === USER_MGR)[key]).length;
    const steady = missed.filter(l => came(l.id) >= PLAN.steady).length;
    el('replayBody').innerHTML = `<table class="data-table"><thead><tr><th>After ${many(STATE.replay.at, 'sale')} of ${PAST.sales.length}</th><th class="num">Players</th><th class="num">Spent</th><th class="num">Past<br>his limit</th><th class="num">By<br>in all</th><th class="num">Best eleven, points a week<br>as expected that day</th></tr></thead><tbody>${row('You, this time', a)}${row('You, that day', b)}</tbody></table>
      <details id="replayCame"${sale() ? '' : ' open'}><summary style="cursor:pointer;font-weight:700;margin:10px 0;">What they have given since, over ${PAST.weeks} gameweeks (tells you who came good)</summary>
      <p class="card-sub"><b>Your best eleven</b> would average <b>${xi(a, came)}</b> points a week, ${rank('now')} of ${MGR_ORDER.length} in the league. The one you bought that day: <b>${xi(b, came)}</b>, ${rank('then')} of ${MGR_ORDER.length}. A week a player missed counts as nothing, and moves made since the auction are left out.</p>
      <p class="card-sub"><b>In this time:</b> ${names(a.filter(r => !has(b, r.id)))}.<br><b>Not this time:</b> ${names(b.filter(r => !has(a, r.id)))}. <span class="gd-meta">Price, and points a week since.</span></p>
      <h3>Went for no more than they were good for, when you could have paid it</h3>
      <p class="card-sub">${many(missed.length, 'player')}; ${steady} of them ${steady === 1 ? 'has' : 'have'} given a steady starter's ${PLAN.steady} points a week or more. The best since come first, which nobody knew that day.</p>
      <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Player</th><th class="num">Pick</th><th>Bought by</th><th class="num">Price</th><th class="num">Good<br>up to</th><th class="num">Points a week<br>since</th></tr></thead><tbody>${missed.slice(0, 10).map(l => `<tr><td>${text(brief(l.player))} <span class="gd-meta">${text(l.pos)}</span></td><td class="num">${l.n}</td><td>${text(l.winner)}</td><td class="num">${usd(l.price)}</td><td class="num">${usd(l.good)}</td><td class="num">${came(l.id).toFixed(1)}</td></tr>`).join('') || '<tr><td colspan="6">Nobody yet.</td></tr>'}</tbody></table></div>
      <h3>Every squad's best eleven, on points since</h3>
      <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Manager</th><th class="num">This time</th><th class="num">That day</th></tr></thead><tbody>${table.map(r => `<tr class="${r.m === USER_MGR ? 'eu-row' : ''}"><td>${text(r.m)}${r.m === USER_MGR ? ' (you)' : ''}</td><td class="num">${r.now.toFixed(1)}</td><td class="num">${r.then.toFixed(1)}</td></tr>`).join('')}</tbody></table></div></details>`;
  }

  function drawReplay() {
    const on = !!STATE.replay, wasOpen = el('replayCame') && el('replayCame').open;
    document.body.classList.toggle('replaying', on);
    el('replayBtn').textContent = on ? 'Back to your own auction' : AGAIN;
    if (!on) return;
    verdict();
    if (wasOpen) el('replayCame').open = true;
    const block = el('currentPlayerBody');
    if (!sale()) { block.innerHTML = `<div class="empty-state">All ${PAST.sales.length} are sold. How you did is under the room, below.</div>`; return; }
    const s = sale(), yours = s.manager === USER_MGR, able = canTake(s);
    block.querySelectorAll('h3').forEach(h => { if (h.textContent === 'Record the sale') h.innerHTML = `Sale ${STATE.replay.at + 1} of ${PAST.sales.length}: ${yours ? 'you' : text(s.manager)} bought him for ${usd(s.bid)}`; });
    el('priceInput').value = s.bid;
    updateVerdict();
    el('priceInput').closest('.flex-row').insertAdjacentHTML('beforeend', `<button class="btn primary" type="button" data-play="take"${able ? '' : ' disabled'}>Take him for ${usd(s.bid)}</button><button class="btn" type="button" data-play="pass">Let him go</button>${able ? '' : `<span class="gd-meta">${open(USER_MGR) > 0 ? `You can pay ${usd(most(USER_MGR))} at most.` : 'Your squad is full.'}</span>`}`);
    block.insertAdjacentHTML('beforeend', '<div class="flex-row" style="margin-top:8px;"><button class="btn small" type="button" data-play="mine">Skip to my next buy that day</button><button class="btn small" type="button" data-play="end">The rest as it went</button></div>' + `<p style="font-size:12.5px;line-height:1.6;margin:10px 0 0;">${blockTip() || ''}</p>`);
  }

  if (PAST) {
    document.querySelector('.top-actions').insertAdjacentHTML('afterbegin', `<button class="btn primary" id="replayBtn" type="button">${AGAIN}</button>`);
    el('sec-squads').insertAdjacentHTML('afterend', `<section class="card" id="sec-replay"><h2>Your replay against the real ${PAST.season} auction</h2><p class="card-sub">The same players in the same order, and the coach knows only what was on file that day. Take a player and you pay his real price, the only one on file; in the room his buyer might have bid higher. Let go of one you bought and he leaves the auction. Everybody else goes as he went.</p><div id="replayBody" style="overflow-x:auto;"></div></section>`);
    el('replayBtn').addEventListener('click', () => STATE.replay ? leaveReplay() : startReplay());
    document.addEventListener('click', e => {
      if (STATE.replay && e.target.id === 'resetBtn') {
        e.stopImmediatePropagation();
        if (confirm('Start the replay again from the first sale?')) startReplay();
        return;
      }
      const play = e.target.dataset && e.target.dataset.play;
      if (!play || !sale()) return;
      if (play === 'take') decide(true);
      if (play === 'pass') decide(false);
      if (play === 'mine') skip(s => s.manager === USER_MGR);
      if (play === 'end') skip(() => false);
      renderAll();
    }, true);
  }
  // Enter in the price box records the sale.
  document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.target.id !== 'priceInput') return;
    e.preventDefault();
    el('sellBtn').click();
  });
  const nameHim = nominate;
  nominate = id => { if (STATE.replay) toast('The players come up in the order they did that day.'); else nameHim(id); };
