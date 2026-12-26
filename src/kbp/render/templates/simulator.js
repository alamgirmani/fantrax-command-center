// The draft-day simulator (simulator.html.j2): the auction sale by sale, and a coach that is redrawn after each. PLAN
// holds the boards' findings; nothing here is a finding of its own.
const XI = {G: [1, 1], D: [3, 5], M: [3, 5], F: [1, 3]}, LINES = Object.keys(XI), PLACES = PLAN.total / MANAGERS.length;
const el = id => document.getElementById(id);
const usd = n => '$' + Math.max(0, Math.round(n));
const signed = n => (Math.round(n) < 0 ? '\u2212$' : '+$') + Math.abs(Math.round(n));
const many = (n, one) => n + ' ' + one + (n === 1 ? '' : 's');
const sum = rows => rows.reduce((s, x) => s + x, 0);
const text = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const plain = s => String(s || '').toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9 ]/g, ' ');
// Fantrax's long names, short enough for a list: "Bruno Miguel Borges Fernandes" is Bruno Fernandes, or B. Fernandes.
const brief = name => { const w = String(name).split(' '); return name.length < 20 || w.length < 3 ? name : w[0] + ' ' + (/^(Pedro|Felix)$/.test(w[1]) ? w[1] : w[w.length - 1]); };
const short = name => { const w = brief(name).split(' '); return w.length > 1 ? `${w[0][0]}. ${w.slice(1).join(' ')}` : w[0]; };
const last = name => { const w = brief(name).split(' '); return w.length > 1 && w[1] !== 'Pedro' ? w.slice(1).join(' ') : w.join(' '); };

let STATE = null;
function fresh() {
  STATE = {
    managers: Object.fromEntries(MANAGERS.map(m => [m, {money: PLAN.budget, squad: []}])),
    pool: Object.fromEntries(POOL.map(p => [p.id, {...p, sold: false}])), log: [], current: null,
  };
}

// The sales are kept in this browser after every one, so a closed page or a crash loses nothing. `kept` is false where the
// browser does not allow it, and then the page asks before it is closed.
const KEY = 'kbp-auction-' + PLAN.season;
let kept = false, resumed = false;
function save() {
  resumed = false;
  try { localStorage.setItem(KEY, JSON.stringify({log: STATE.log, current: STATE.current})); kept = true; } catch { kept = false; }
}
function resume() {
  try {
    const was = JSON.parse(localStorage.getItem(KEY));
    if (!was || !was.log.length || was.log.some(s => !STATE.managers[s.winner])) return;
    [...was.log].reverse().forEach(s => {  // as they were sold; somebody off the list since then is still sold
      STATE.pool[s.id] = {id: s.id, player: s.player, pos: s.pos, team: '', ...STATE.pool[s.id], sold: true};
      STATE.managers[s.winner].money -= s.price;
      STATE.managers[s.winner].squad.push(s);
      STATE.log.unshift(s);
    });
    STATE.current = was.current && STATE.pool[was.current] && !STATE.pool[was.current].sold ? was.current : null;
    kept = resumed = true;
  } catch { /* nothing kept, or not readable: a new auction */ }
}

// A player without a ladder is unknown: no games in the league on file, or next to none. What past ones cost and gave is
// all there is to go by, and it is told as it is, without a colour.
const priced = id => PLAN.players[id] || null, NEW = PLAN.unknown;
const newRange = NEW ? `${usd(NEW.low)}\u2013${Math.round(NEW.high)}` : '';
const newBuys = (rows, at) => `${rows.beat} of ${rows.n}${at} beat their price`;
const money = m => STATE.managers[m].money;
const squad = m => STATE.managers[m].squad;
const places = m => PLACES - squad(m).length;
const picks = () => STATE.log.length;
const free = () => Object.values(STATE.pool).filter(p => !p.sold);
const block = () => STATE.current && STATE.pool[STATE.current];
const others = MANAGERS.filter(m => m !== USER);
// The starters a manager still has to find: a keeper, and the fewest of each line a side may field.
const missing = m => LINES.flatMap(q => Array(Math.max(0, XI[q][0] - squad(m).filter(s => s.pos[0] === q).length)).fill(q));
// A bid must leave $1 for every other place, even if a manager means to ask to stop with a full side.
const most = m => places(m) > 0 ? money(m) - (places(m) - 1) : 0;
const rivals = () => others.map(m => ({m, most: most(m)})).sort((a, b) => b.most - a.most);

// Keepers, defenders and attackers stand in for their own kind. The rungs still on the board, kept per sale.
const kind = pos => 'GD'.includes(pos[0]) ? pos[0] : 'A';
let board = {at: -1};
function rungs(pos) {
  if (board.at !== picks()) {
    board = {at: picks(), G: [], D: [], A: []};
    free().forEach(q => { if (priced(q.id)) board[kind(q.pos)].push(priced(q.id).rung); });
  }
  return board[kind(pos)];
}

// How far into an auction players as dear as this have been named, as auction_going.latest has it.
const latest = rung => {
  if (!PLAN.going) return 1;
  const all = PLAN.going.named_at, dear = all.filter(([r]) => r >= rung);
  return all.length ? Math.max(...(dear.length ? dear : all.slice(0, 1)).map(([, stage]) => stage)) : 1;
};
const tier = value => PLAN.tiers.filter(t => value > t).length;

// What he should fetch `later` picks from now: his rung on the price ladder, how far in, and how many better are left.
const betters = p => Math.max(0, rungs(p.pos).filter(r => r >= priced(p.id).rung).length - 1);
// The players without a record still to come: as many as a past auction had, less those already sold.
const newcomers = () => Math.max(PLAN.going.fresh[0] - STATE.log.filter(s => !priced(s.id)).length, 0);
const seatsLeft = () => sum(MANAGERS.map(m => Math.max(places(m), 0)));
// What he is worth if an auction started now with the money, places and players that are left, as auction_going.anew has it.
function anew(rung) {
  rungs('G');
  const seats = seatsLeft(), fresh = newcomers(), kept = fresh * PLAN.going.fresh[1];
  board.all = board.all || [...board.G, ...board.D, ...board.A].sort((a, b) => b - a);
  const dear = sum(board.all.slice(0, Math.max(Math.round(seats - fresh), 1)));
  return {price: 1 + Math.max(sum(MANAGERS.map(money)) - seats - kept, 1) * rung / dear, rank: 1 + board.all.filter(r => r > rung).length};
}
// auction_going.price, sale by sale the same (tests/test_simulator.py), but never over the dearest price on file or what the
// richest rival can pay.
function goingPrice(p, later = 0, better = null) {
  const v = priced(p.id);
  if (!v || !PLAN.going) return v ? v.exp : NEW ? NEW.middle : 1;
  const [base, late, ahead, lead] = PLAN.going.beta;
  if (better === null) better = betters(p);
  const moved = v.rung ** (1 + lead) * Math.exp(base + late * Math.min(1, (picks() + 1 + later) / PLAN.total, latest(v.rung)) + ahead * Math.log1p(better));
  // Whoever missed out on a star of his position still wants one, so the next is chased (auction_going._chase).
  const gone = !later && STATE.log.find(s => s.pos[0] === p.pos[0]), chased = gone && gone.price >= PLAN.going.star ? PLAN.going.chase : 1;
  const now = Math.min(moved, v.rung + PLAN.going.caps[tier(v.rung)]) * chased;
  // Whoever can no longer pay is one bidder fewer, and the price falls with each, as auction_going.price has it.
  const said = Math.max(1, now), still = MANAGERS.filter(m => most(m) >= said).length;
  const seen = Math.max(1, said * ((still + 1) / (MANAGERS.length + 1)) ** PLAN.going.crowd), from = anew(v.rung), weight = PLAN.going.anew * Math.min(1, PLAN.going.stars / from.rank);
  return Math.max(1, Math.min(seen ** (1 - weight) * Math.max(from.price, 1) ** weight, PLAN.going.top, rivals()[0].most));
}

// Where half the sales at this part of an auction land around a price: in the middle managers are choosy, and as many are
// splurged on as go for next to nothing.
const between = price => { const stage = (picks() + 1) / PLAN.total, [, low, high] = PLAN.going.phases.find(([end]) => stage < end) || PLAN.going.phases.at(-1); return `${usd(Math.max(price * low, 1))}\u2013${Math.max(Math.round(price * high), 1)}`; };

// The share of a player's betters still to come at a stage of the auction, as past ones ran.
function still(stage) {
  const at = PLAN.going.parts, share = PLAN.going.still, k = at.findIndex(x => x >= stage);
  return k < 0 ? share[share.length - 1] : k === 0 ? share[0] : share[k - 1] + (share[k] - share[k - 1]) * (stage - at[k - 1]) / (at[k] - at[k - 1]);
}
// What he should go for when he is likely to be named: the highest on the ladder come first, `turn` of them before him.
function likelyPrice(p, turn) {
  if (!PLAN.going) return goingPrice(p);
  const now = (picks() + 1) / PLAN.total, then = Math.min((picks() + 1 + turn) / PLAN.total, Math.max(now, latest(priced(p.id).rung)));
  return goingPrice(p, turn, betters(p) * Math.min(1, still(then) / still(now)));
}

// In how many picks each player should come up: the dearest first, but never in perfect order. How far the rest come up
// later than their place is what makes the list cost the money the room has left to spend, as auction_going.coming has it.
function coming() {
  const list = free().filter(p => priced(p.id)).sort((a, b) => priced(b.id).rung - priced(a.id).rung), G = PLAN.going;
  const left = Math.max(PLAN.total - picks(), 1), turn = (i, late) => left * Math.min(1, (i + 1) / left) ** late - 1;
  if (!G) return Object.fromEntries(list.map((p, i) => [p.id, i]));
  // newcomers take their places and their money out of it, no more of either than their share of the places left
  const seats = seatsLeft(), fresh = Math.min(newcomers(), G.fresh[0] * seats / PLAN.total);
  const cash = Math.max(sum(MANAGERS.filter(m => places(m) > 0).map(money)) - G.unspent * left / PLAN.total - fresh * G.fresh[1], seats), near = list.slice(0, Math.round(1.5 * left) + 20), sold = Math.max(Math.round(seats - fresh), 1);
  const total = late => sum(near.map((p, i) => likelyPrice(p, turn(i, late))).sort((a, b) => b - a).slice(0, sold));
  let [low, high] = G.late;
  for (let k = 0; k < 12; k++) { const middle = (low + high) / 2; if (total(middle) < cash) low = middle; else high = middle; }
  return Object.fromEntries(list.map((p, i) => [p.id, turn(i, (low + high) / 2)]));
}

// Who will bid against you: each rival's pull towards the player and what they have left, as past sales weigh them.
function bidders(p, price = goingPrice(p)) {
  const club = String(p.team || '').split('/')[0], R = PLAN.rivals, able = others.filter(m => most(m) >= price);
  if (!R) return able.map(m => ({m, chance: 1 / able.length, why: []}));
  const scored = able.map(m => {
    const pull = R.pulls[m] || {club: {}, pos: {}}, mine = R.owners[p.id] === m;
    const x = [pull.club[club] || 0, pull.pos[p.pos[0]] || 0, +mine, Math.log(most(m) / Math.max(price, 1)) / 3, places(m) / PLACES,
      Math.log(Math.max(money(m), 1) / PLAN.budget) * Math.log(Math.max(price, 1) / R.middling) / 3];
    const why = [mine && 'had him last season', x[0] >= 0.25 && `leans towards ${club}`, x[1] >= 0.25 && 'spends on his position', most(m) >= 3 * price && 'plenty of money'].filter(Boolean);
    return {m, u: sum(x.map((v, i) => v * R.beta[i])), why};
  });
  const all = sum(scored.map(r => Math.exp(r.u)));
  return scored.map(r => ({...r, chance: Math.exp(r.u) / all})).sort((a, b) => b.chance - a.chance);
}

// The colour he has at a price: the first step of his ladder that still holds, as auction_ladder.level has it.
const level = (v, price) => v ? v.bands.find(([, upTo]) => upTo === null || Math.max(Math.round(price), 1) <= upTo)[0] : 'risk';
const ladder = (v, price) => v.bands.map(([key, upTo], i) => `<span class="lv step lv-${key}${level(v, price) === key ? ' at' : ''}" title="${PLAN.levels[key]}">${usd(upTo || (i ? v.bands[i - 1][1] : 0) + 1)}${upTo ? '' : '+'}</span>`).join('');
// The most to pay before the odds turn against you.
const limit = v => Math.max(0, ...v.bands.filter(([key]) => ['epic', 'right'].includes(key)).map(([, upTo]) => upTo || 0));
const badge = (key, words) => `<span class="lv lv-${key}">${words || PLAN.levels[key]}</span>`;
// A price in the colour he has at it, or a dash where nobody as dear as him has been named or the moment has passed.
// What he went for in each past auction, the latest first; told of everybody ever bought, a colour or not.
const went = id => { const b = PLAN.bought[id]; return b ? `<span class="went" title="${b.map(x => `${x.season} ${usd(x.bid)}`).join(', ')}">${b.map(x => usd(x.bid)).join(', ')}</span>` : ''; };
const pill = (v, price) => price === null ? '&mdash;' : `<span class="lv lv-${level(v, price)}" title="${PLAN.levels[level(v, price)]}">${usd(Math.max(price, 1))}</span>`;
const namedAt = (p, pick) => pick <= picks() || pick / PLAN.total > latest(priced(p.id).rung) ? null : likelyPrice(p, pick - picks() - 1);

// What to expect a week of a player at the price he fetched, as auction_ladder.expected has it, and how far such players
// land from it (auction_ladder.miss). Without a record, what past newcomers gave.
const E = PLAN.expects;
const gives = (s, price = s.price) => { const v = priced(s.id); return !v ? PLAN.newcomer.average : E ? E.base + E.record * v.record + E.lines[v.pos] + E.price * (price / 100) ** E.buys.bend : v.week; };
const misses = s => { const v = priced(s.id); return v && E ? Math.exp(E.miss[0] + E.miss[1] * Math.log1p(v.games)) : PLAN.newcomer.spread; };
// The best legal eleven of a squad: the fewest of each line first, then the best of the rest within the caps. Without a
// keeper it is ten men.
function side(rows) {
  const best = [...rows].sort((a, b) => gives(b) - gives(a)), chosen = LINES.flatMap(q => best.filter(s => s.pos[0] === q).slice(0, XI[q][0]));
  best.forEach(s => { const q = s.pos[0]; if (!chosen.includes(s) && q !== 'G' && chosen.filter(c => c.pos[0] !== 'G').length < PLAN.xi - 1 && chosen.filter(c => c.pos[0] === q).length < XI[q][1]) chosen.push(s); });
  return chosen;
}
const eleven = rows => sum(side(rows).map(s => gives(s)));
// What a set of sales cost against what such players were going for at the time, and against what they are good for.
function paying(sales) {
  const told = sales.filter(s => 'going' in s), past = told.filter(s => s.price > Math.max(s.good, 1));
  return {n: told.length, over: sum(told.map(s => s.price - s.going)), past: past.length, by: sum(past.map(s => s.price - Math.max(s.good, 1)))};
}

// The room: a column for each manager, their squad by line and the dearest first.
function drawSquads() {
  const up = block(), odds = up ? Object.fromEntries(bidders(up).map(r => [r.m, r])) : {}, buyer = STATE.log[0] && STATE.log[0].winner;
  const all = MANAGERS.map(m => ({m, pay: paying(squad(m)), need: missing(m), xi: eleven(squad(m))}));
  const line = (name, title, cell) => `<tr><td title="${title}">${name}</td>${all.map(r => `<td class="${r.m === USER ? 'you' : r.m === buyer ? 'last' : ''}">${cell(r)}</td>`).join('')}</tr>`;
  const got = s => { const v = priced(s.id), key = v ? level(v, s.price) : 'note'; return `<div class="got lv-${key}" style="background:var(--lv);color:${['doubt', 'warning'].includes(key) ? '#2c2a00' : '#fff'};" title="#${s.n} ${text(s.player)}, ${s.pos[0]}. ${v ? `${PLAN.levels[key]}: ${usd(s.price)}, going for about ${usd(s.going)} then, good up to ${usd(s.good)}` : 'Unknown: no games in the league on file, or next to none'}"><span><i>${s.pos[0]}</i> ${text(last(s.player))}</span><b>${Math.round(s.price)}</b></div>`; };
  el('squads').innerHTML = `<table class="fixed"><thead><tr><th>The room</th>${all.map(r => `<th class="${r.m === USER ? 'you' : r.m === buyer ? 'last' : ''}" title="${text(r.m)}">${text(r.m)}</th>`).join('')}</tr></thead><tbody>${[
    line('Left / can pay', 'Money left, and the most they can pay for one player with $1 for every other place', r => `<b>${usd(money(r.m))}</b> / ${usd(most(r.m))}`),
    line('Places / needs', 'Places left, and the starters they still have to find', r => `${places(r.m)}${r.need.length ? ' / ' + LINES.map(q => [q, r.need.filter(x => x === q).length]).filter(([, n]) => n).map(([q, n]) => (n > 1 ? n : '') + q).join(' ') : ''}`),
    line('Over price', 'Paid over (+) or under what such players were going for at the time', r => r.pay.n ? signed(r.pay.over) : '&mdash;'),
    line('Past limits', 'Paid past what their players are good for, and for how many of them', r => r.pay.past ? `${usd(r.pay.by)} (${r.pay.past} of ${r.pay.n})` : r.pay.n ? '$0' : '&mdash;'),
    line('Eleven / all', 'Points a week to expect of the best eleven so far, and of everybody bought', r => squad(r.m).length ? `<b>${r.xi.toFixed(0)}</b> / ${sum(squad(r.m).map(s => gives(s))).toFixed(0)}` : '&mdash;'),
    up ? line('If you pass', 'The chance that they buy the player on the block if you do not', r => r.m === USER ? '' : odds[r.m] ? `<span title="${text(odds[r.m].why.join(', '))}"><b>${Math.round(100 * odds[r.m].chance)}%</b> ${text(odds[r.m].why[0] || '')}</span>` : 'cannot pay') : '',
    line('Squad', 'By line, the dearest first, each in the colour he has at the price paid', r => LINES.flatMap(q => squad(r.m).filter(s => s.pos[0] === q).sort((a, b) => b.price - a.price)).map(got).join('')),
  ].join('')}</tbody></table>`;
}

const said = why => { const s = text(why.join('; ')); return s[0].toUpperCase() + s.slice(1) + '.'; };
const share = x => `${Math.round(x * 100)}%`;
// What the league has paid for him every time, when he was bought in three auctions or more and the price told is outside
// it. Told, not enforced: last summer those told below their old range went for less than it too.
function everyTime(v, price) {
  const low = Math.min(...v.paid), high = Math.max(...v.paid), n = v.paid.length;
  if (n < 3 || (price >= low && price <= high)) return '';
  return `the league paid ${usd(low)}${high > low ? ` to ${usd(high)}` : ''} in all ${n} auctions, so he may well cost ${price < low ? 'more' : 'less'}`;
}
function pastBuys(price) {
  const z = PLAN.zones.find(z => price >= z.from && (z.to === null || price < z.to));
  return z ? `Past buys at ${usd(z.from)}${z.to === null ? ' or more' : '\u2013' + (z.to - 1)}: ${share(z.star)} gave ${PLAN.star}+ a week, ${share(z.poor)} under ${PLAN.steady} (${z.n} buys).` : '';
}

// The player up for sale: what he is good for, what to know, and the sale. It informs; the choice is the manager's.
function drawBlock() {
  const p = block(), v = p && priced(p.id), was = el('winner') && el('winner').value;
  if (!p) { el('block').innerHTML = '<h2>On the block</h2><p class="meta">Nobody yet. Press + beside a player in the guide, or an idea of the coach.</p>'; return; }
  const about = v ? `<p>Good up to <b class="big">${usd(limit(v))}</b> &nbsp;Should go for <b class="big">${usd(goingPrice(p))}</b>${PLAN.going ? ` <span class="meta" title="Half the players sold at this part of past auctions landed in this range around the price">half land at ${between(goingPrice(p))}</span>` : ''}</p><p class="meta">30 picks on ${usd(goingPrice(p, 30))}</p><p id="verdict"></p>` : `<p>${badge('note', 'Unknown')} No games in the league on file, or next to none.</p><p id="verdict"></p>`;
  const facts = v ? [`${v.week.toFixed(1)} points a week. ${text(v.seasons)}.`, v.avoid.length && `<b>Be careful:</b> ${said(v.avoid)}`, v.check.length && `<b>Worth checking:</b> ${said(v.check)}`, everyTime(v, goingPrice(p)) && `<b>His price before:</b> ${everyTime(v, goingPrice(p))}.`, pastBuys(goingPrice(p))].filter(Boolean)
    : NEW ? [`<b>${NEW.n} players new to the league</b> were bought in past drafts: half of them for ${newRange.replace('\u2013', ' to $')}, the dearest for ${usd(NEW.most)}.`,
      `${NEW.steady} gave ${PLAN.steady}+ points a week and ${NEW.star} gave ${PLAN.star}+. ${newBuys(NEW.cheap, ` for ${usd(PLAN.cheap)} or less`)}, ${newBuys(NEW.dear, ' for more')}.`, 'He gets no colour: so few buys do not tell good from bad.'] : [];
  el('block').innerHTML = `<div><span class="who">${text(brief(p.player))}</span> <span class="meta">${text(p.pos)} &middot; ${text(p.team)}${v ? ` &middot; ${text(v.grade)}${v.career && v.career.stage ? ', ' + v.career.stage : ''}` : ''}</span></div>${went(p.id) && `<p><span class="meta">Went for</span> ${went(p.id)}</p>`}${about}
    <div class="row" style="margin:5px 0;"><select class="sel" id="winner" aria-label="Who won him" style="flex:1;min-width:0;">${MANAGERS.map(m => `<option value="${text(m)}"${m === was ? ' selected' : ''}>${text(m)}</option>`).join('')}</select>
    <input class="text-input" id="price" type="number" min="1" placeholder="Price $" aria-label="Price" style="width:72px;"><button class="btn primary" id="sell" type="button">Sold</button><button class="btn" id="clear" type="button" title="Take him off the block" aria-label="Take him off the block">&times;</button></div>
    ${facts.map(f => `<p>${f}</p>`).join('')}`;
  judge();
}
// The colour of the price being typed, or of what he should go for.
function judge() {
  const p = block(), v = p && priced(p.id), bid = parseFloat(el('price').value) || 0;
  if (!v) {
    const like = NEW && (bid > PLAN.cheap ? NEW.dear : NEW.cheap);
    el('verdict').innerHTML = bid && like && like.n ? `At ${usd(bid)}: ${newBuys(like, bid > PLAN.cheap ? ` new players over ${usd(PLAN.cheap)}` : ` new players for ${usd(PLAN.cheap)} or less`)}.` : '';
    return;
  }
  const at = bid || goingPrice(p), over = bid - limit(v);
  el('verdict').innerHTML = `${ladder(v, at)} ${badge(level(v, at))}${bid ? ` ${over > 0 ? `${usd(over)} past his limit` : 'within his limit'}` : ''}`;
}

// What past auctions and the rivals' purses say, as facts.
const goodNow = () => free().filter(p => priced(p.id)).map(p => ({p, v: priced(p.id), now: goingPrice(p)})).filter(x => limit(x.v) >= x.now);
function starsLeft() {
  const when = Object.values(PLAN.last_big);
  if (!when.length || squad(USER).some(s => s.price >= PLAN.big)) return null;
  return picks() < Math.max(...when) ? `<b>Stars go early:</b> the last player at ${usd(PLAN.big)} or more was sold between pick ${Math.min(...when)} and ${Math.max(...when)}. You have none yet.`
    : `No past auction sold a player at ${usd(PLAN.big)} or more this late. You have none.`;
}
function keepers() {
  const K = PLAN.keepers, good = goodNow().filter(x => x.p.pos[0] === 'G').sort((a, b) => b.v.week - a.v.week).slice(0, 3);
  if (!good.length || !missing(USER).includes('G')) return null;
  return `<b>Keepers:</b> ${good.map(x => `${text(brief(x.p.player))} ${usd(x.now)} (up to ${usd(limit(x.v))})`).join(', ')}. Of ${K.squads} past squads, ${K.counts.map(c => `${c.squads} bought ${c.keepers || 'none'}`).join(', ')}.`;
}
function readings() {
  const all = rivals().filter(r => places(r.m) > 0), above = all.filter(r => r.most > most(USER));
  if (!all.length) return ['Every rival is full: whoever is named is yours for $1.'];
  const out = [above.length ? `<b>${many(above.length, 'rival')} can outbid you</b> on anybody: ${above.slice(0, 3).map(r => `${text(r.m)} (${usd(r.most)})`).join(', ')}${above.length > 3 ? ' and others' : ''}.` : `<b>Nobody can outbid you.</b> ${text(all[0].m)} comes closest, with ${usd(all[0].most)}.`];
  const dear = others.map(m => ({m, ...paying(squad(m))})).filter(r => Math.round(r.over) > 0).sort((a, b) => b.over - a.over)[0];
  if (dear) out.push(`<b>${text(dear.m)}</b> has gone furthest over the going price: ${usd(dear.over)} in ${many(dear.n, 'buy')}.`);
  return out;
}
function drawTips() {
  const left = places(USER), need = missing(USER), out = [];
  if (left <= 0) out.push(`<b>Your squad is full.</b>${money(USER) > 0 ? ` ${usd(money(USER))} goes to your waiver money.` : ''}`);
  else {
    if (need.length && need.length >= left - 1) out.push(`<b>Fill your lineup first:</b> you still need ${need.join(', ')} and have ${many(left, 'place')}.`);
    if (squad(USER).length >= PLAN.xi && !need.length) out.push(`You have a full side, so you can ask the commissioner to stop here: ${usd(money(USER))} would go to your waiver money.`);
    out.push(...[starsLeft(), keepers()].filter(Boolean), ...readings());
  }
  el('tips').innerHTML = out.map(t => `<li>${t}</li>`).join('');
}

// Ideas for whom to name, not rules. For you: good for at least what he goes for, and no cheaper if you wait. Against
// them: going for more than he is good for, with two rivals or more who can pay it.
const ideas = () => innerHeight > 700 ? 5 : innerHeight > 600 ? 3 : 2;  // as many as the window holds
function drawIdeas() {
  const need = missing(USER), room = ideas(), able = x => others.filter(m => most(m) >= x.now).length;
  const later = x => goingPrice(x.p, 30), waits = x => Math.round(later(x)) < Math.round(x.now), wants = x => need.includes(x.p.pos[0]);
  const good = goodNow().filter(x => x.now <= most(USER));
  const list = (name, title, rows, more) => `<h3 title="${title}">${name}</h3>${rows.slice(0, room).map(x => `<div><button type="button" class="lv lv-${level(x.v, x.now)} put-up" data-id="${text(x.p.id)}" title="Put ${text(x.p.player)} on the block">${text(short(x.p.player))} ${usd(x.now)}</button> <span class="meta">${x.p.pos[0]}</span> ${more(x)}</div>`).join('') || '<span class="meta">Nobody right now.</span>'}`;
  el('ideas').innerHTML = list('Name for you', 'Good for at least what he goes for, and no cheaper by waiting. Ideas, not rules: buy whoever you want, past his limit too.',
    good.filter(x => !waits(x)).sort((a, b) => wants(b) - wants(a) || b.v.week - a.v.week), x => `up to ${usd(limit(x.v))}, ${many(able(x), 'rival')} can pay${wants(x) ? ', you need one' : ''}`)
    + list('Name against them', 'Rivals would pay more than he is good for, and the money leaves their purses. Whoever is named is always sold: if nobody raises, he can end up yours.',
      free().filter(p => priced(p.id)).map(p => ({p, v: priced(p.id), now: goingPrice(p)})).filter(x => x.now > limit(x.v) && able(x) > 1).sort((a, b) => (b.now - limit(b.v)) - (a.now - limit(a.v))), x => `${usd(x.now - limit(x.v))} over, likeliest ${text(bidders(x.p)[0].m)}`)
    + list('Likely cheaper if you wait', 'Going for less than they are good for, and likely to get cheaper later. If you cannot do without one, there is no need to wait.',
      good.filter(x => limit(x.v) > x.now && waits(x)).sort((a, b) => (limit(b.v) - b.now) - (limit(a.v) - a.now)), x => `up to ${usd(limit(x.v))}, in 30 picks ${usd(later(x))}`);
}

// The player guide: as many as there are places left to fill, the dearest first; a search or a position shows everybody.
const show = {words: '', pos: '', colour: ''};
function career(v) {
  const c = v.career || {}, games = (c.a_game || []).map(g => g.toFixed(1)).join(' &rarr; ');
  return `${c.stage || '<span class="meta">too few seasons</span>'}${c.said ? ' (you said)' : ''} <span class="meta">${games}</span>`;
}
function drawGuide() {
  const words = plain(show.words).split(' ').filter(Boolean), left = sum(MANAGERS.map(m => Math.max(places(m), 0)));
  const turns = coming();
  const found = free().filter(p => p.pos.startsWith(show.pos)).filter(p => { const name = plain(p.player + ' ' + p.team); return words.every(w => name.includes(w)); })
    .map(p => { const v = priced(p.id), now = v ? likelyPrice(p, turns[p.id]) : 0; return {p, v, now, key: v ? level(v, now) : 'new'}; })
    .sort((a, b) => b.now - a.now || (b.v ? b.v.week : 0) - (a.v ? a.v.week : 0) || a.p.player.localeCompare(b.p.player))
  // the likeliest to be sold, as many as there are places, and the unknown behind their own button
  const shown = words.length || show.pos ? found : [...found.filter(x => x.v).slice(0, left), ...(show.colour === 'new' ? found.filter(x => !x.v) : [])];
  const chip = (on, data, name) => `<button type="button" class="chip-btn${on ? ' on' : ''}" ${data} aria-pressed="${on}">${name}</button>`;
  el('positions').innerHTML = [['', 'All'], ...LINES.map(q => [q, q])].map(([q, name]) => chip(show.pos === q, `data-pos="${q}"`, name)).join('');
  el('colours').innerHTML = [['', 'All'], ...PLAN.order.map(key => [key, badge(key)]), ['new', badge('note', 'Unknown')]].map(([key, name]) => chip(show.colour === key, `data-colour="${key}"`, `${name} ${key === 'new' ? found.filter(x => !x.v).length : shown.filter(x => key ? x.key === key : words.length || show.pos || x.v).length}`)).join('');
  const later = PLAN.picks.filter(n => n > picks());
  const heads = ['', 'Player', '#Likeliest', '#Now', '#Went for', ...later.map(n => `#Pick ${n}`), 'Worth up to', '#Points', 'Grade', 'Career', 'Seasons', 'To know'];
  const cells = ({p, v, now}) => v ? [pill(v, now), pill(v, goingPrice(p)), went(p.id) || '&mdash;', ...later.map(n => pill(v, namedAt(p, n))), ladder(v, now), v.week.toFixed(1), text(v.grade), career(v), text(v.seasons), text([everyTime(v, now), ...v.avoid, ...v.check].filter(Boolean).join('; '))]
    : [newRange ? `<span class="meta">if bought</span> ${newRange}` : '&mdash;', '&mdash;', went(p.id) || '&mdash;', ...Array(heads.length - 6).fill('&mdash;'), 'Unknown: no games in the league on file, or next to none'];
  const list = el('browseList'), rows = shown.filter(x => !show.colour || x.key === show.colour);
  const sorted = list.querySelector('th[aria-sort]'), was = sorted && [sorted.dataset.head, sorted.getAttribute('aria-sort')], at = [list.scrollLeft, list.scrollTop];
  list.innerHTML = rows.length ? `<table class="data-table"><thead><tr>${heads.map(h => `<th data-head="${h}"${h[0] === '#' ? ' class="num"' : ''}>${h.replace('#', '')}</th>`).join('')}</tr></thead><tbody>${rows.map(x => `<tr data-id="${text(x.p.id)}"><td><button class="btn primary put put-up" data-id="${text(x.p.id)}" type="button" title="Put him on the block" aria-label="Put ${text(x.p.player)} on the block">+</button></td><td class="name" title="${text(x.p.player)}"><b>${text(brief(x.p.player))}</b> <span class="meta">${text(x.p.pos)} ${text(x.p.team)}</span></td>${cells(x).map((c, i) => `<td${heads[i + 2][0] === '#' ? ' class="num"' : ''}>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>` : '<p class="meta">Nobody like that is left.</p>';
  if (was && rows.length) {  // the heading he was sorted by, the way it was
    const th = list.querySelector(`th[data-head="${was[0]}"]`);
    for (let turn = 0; th && turn < 3 && th.getAttribute('aria-sort') !== was[1]; turn++) th.click();
  }
  [list.scrollLeft, list.scrollTop] = at;
}

function draw() {
  board.at = -1;
  const pay = paying(STATE.log), left = sum(MANAGERS.map(money)), open = sum(MANAGERS.map(m => Math.max(places(m), 0)));
  el('where').innerHTML = `<b>${picks()} of ${PLAN.total} sold.</b> ${resumed ? '<b>Picked up where you left off.</b> ' : ''}You: <b>${usd(money(USER))}</b>, ${many(places(USER), 'place')}, up to <b>${usd(most(USER))}</b> for one player. <span class="meta">The room: ${pay.n ? `${signed(pay.over)} against the going price, ` : ''}${open ? `${usd(left / open)} left for each place` : 'full'}.</span>`;
  el('undo').disabled = !picks();
  el('report-open').disabled = !el('which').value && !picks();
  el('feed').innerHTML = STATE.log.slice(0, 3).map(s => `<li>#${s.n} ${text(short(s.player))} to ${s.winner === USER ? 'you' : text(s.winner)}, <b>${usd(s.price)}</b>${'going' in s ? ` <span class="meta">(going for ${usd(s.going)}, good up to ${usd(s.good)})</span>` : ''}</li>`).join('') || '<li class="meta">Nothing sold yet.</li>';
  drawBlock(); drawSquads(); drawTips(); drawIdeas(); drawGuide();
}

{% include "simulator_report.js" %}

let timer = null;
function toast(html) {
  el('toast').innerHTML = html;
  el('toast').hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => { el('toast').hidden = true; }, 6000);
}
function putUp(id) { STATE.current = id; save(); draw(); el('price').focus(); }
// Records the sale, with what he was going for and good for at that moment. Nothing is recorded that was not typed.
function sell() {
  const p = block(), winner = el('winner').value, price = Math.round(parseFloat(el('price').value)), v = priced(p.id);
  if (!(price >= 1)) { toast('<b>Not recorded.</b> Type the price he went for first.'); el('price').focus(); return; }
  if (places(winner) <= 0) { toast(`<b>Not recorded.</b> ${text(winner)} already has ${PLACES} players. Check the winner.`); return; }
  if (price > most(winner)) { toast(`<b>Not recorded.</b> ${text(winner)} can pay ${usd(most(winner))} at most, with $1 for every other place. Check the price and the winner.`); return; }
  const sale = {n: picks() + 1, id: p.id, player: p.player, pos: p.pos, winner, price, could: places(USER) > 0 && most(USER) > price, ...(v ? {going: goingPrice(p), good: limit(v)} : {})};
  p.sold = true;
  STATE.managers[winner].money -= price;
  squad(winner).push(sale);
  STATE.log.unshift(sale);
  STATE.current = null;
  save();
  draw();
  if (MANAGERS.every(m => places(m) <= 0)) { openReport(); return; }
  toast(`<b>${text(brief(p.player))}</b> to ${winner === USER ? 'you' : text(winner)} for ${usd(price)}. ${winner !== USER ? (places(winner) ? `They can now pay ${usd(most(winner))} at most.` : 'Their squad is full: one bidder fewer.') : v && price > limit(v) ? `That is ${usd(price - limit(v))} past his limit.` : ''}`);
}
function undo() {
  const last = STATE.log.shift();
  if (!last) return;
  STATE.managers[last.winner].money += last.price;
  squad(last.winner).pop();
  STATE.pool[last.id].sold = false;
  STATE.current = last.id;
  save();
  el('toast').hidden = true;
  draw();
}

document.addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.classList.contains('put-up')) putUp(b.dataset.id);
  else if (b.id === 'sell') sell();
  else if (b.id === 'clear') { STATE.current = null; save(); draw(); }
  else if (b.id === 'undo') undo();
  else if (b.id === 'report-open') analyse(el('which').value);
  else if (b.id === 'report-close') el('report').hidden = true;
  else if (b.id === 'report-print') printReport();
  else if (b.id === 'reset') { if (confirm('Start the auction again? Every sale so far is lost.')) { fresh(); save(); draw(); } }
  else if ('pos' in b.dataset) { show.pos = b.dataset.pos; drawGuide(); }
  else if ('colour' in b.dataset) { show.colour = b.dataset.colour; drawGuide(); }
});
document.addEventListener('input', e => { if (e.target.id === 'price') judge(); if (e.target.id === 'search') { show.words = e.target.value; drawGuide(); } });
el('which').addEventListener('change', draw);
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'price') sell(); });
addEventListener('beforeunload', e => { if (picks() && !kept) e.preventDefault(); });

// In the command center it takes the app's light or dark, and the height the window has left.
function settle() {
  const frame = window.frameElement;
  if (!frame) return;
  const app = parent.document.documentElement, theme = app.getAttribute('data-theme');
  if (theme) document.documentElement.setAttribute('data-theme', theme); else document.documentElement.removeAttribute('data-theme');
  if (frame.offsetParent) frame.style.height = Math.max(540, parent.innerHeight - frame.getBoundingClientRect().top - parent.scrollY - 6) + 'px';
}
if (window.frameElement) {
  new MutationObserver(settle).observe(parent.document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
  parent.addEventListener('resize', settle);
}
addEventListener('resize', () => { settle(); drawIdeas(); });
settle();
fresh();
resume();
draw();
