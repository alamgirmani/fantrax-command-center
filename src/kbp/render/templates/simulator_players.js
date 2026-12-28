// What a player is worth at a price, who else wants him, and what a squad is worth (kbp.analytics.auction_ladder,
// auction_room and auction_report).

// Who will bid against you: each rival's pull towards the player and what they have left, as past sales weigh them.
function bidders(p, price = goingPrice(p)) {
  const club = String(p.team || '').split('/')[0];
  const R = PLAN.rivals;
  const able = others().filter(m => most(m) >= price);
  if (!R) return able.map(m => ({ m, chance: 1 / able.length, why: [] }));
  const scored = able.map(m => {
    const pull = R.pulls[m] || { club: {}, pos: {} };
    const mine = R.owners[p.id] === m;
    const x = [
      pull.club[club] || 0,
      pull.pos[p.pos[0]] || 0,
      +mine,
      Math.log(most(m) / Math.max(price, 1)) / 3,
      places(m) / PLACES,
      (Math.log(Math.max(money(m), 1) / PLAN.budget) * Math.log(Math.max(price, 1) / R.middling)) / 3,
    ];
    const why = [
      mine && 'had him last season',
      x[0] >= 0.25 && `leans towards ${club}`,
      x[1] >= 0.25 && 'spends on his position',
      most(m) >= 3 * price && 'plenty of money',
    ].filter(Boolean);
    return { m, u: sum(x.map((v, i) => v * R.beta[i])), why };
  });
  const all = sum(scored.map(r => Math.exp(r.u)));
  return scored.map(r => ({ ...r, chance: Math.exp(r.u) / all })).sort((a, b) => b.chance - a.chance);
}

// The colour he has at a price: the first step of his ladder that still holds, as auction_ladder.level has it.
const level = (v, price) =>
  v ? v.bands.find(([, upTo]) => upTo === null || Math.max(Math.round(price), 1) <= upTo)[0] : 'risk';
function ladder(v, price) {
  const now = level(v, price);
  return html(v.bands, ([key, upTo], i) => {
    const from = (i ? v.bands[i - 1][1] : 0) + 1;
    const amount = usd(upTo || from) + only(!upTo, '+');
    return `<span class="lv step lv-${key}${only(now === key, ' at')}" title="${PLAN.levels[key]}">${amount}</span>`;
  });
}
// The most he is worth, 0 for a player at your risk at any price, and that in words, as auction_ladder has them.
const goodTo = v =>
  Math.max(0, ...v.bands.filter(([key]) => ['steal', 'right'].includes(key)).map(([, upTo]) => upTo || 0));
const worthOf = v => Math.floor(v.price);
const anyPrice = v => v.bands.at(-1)[0] === 'right';
function worth(v) {
  if (!v) return 'no record of him';
  if (anyPrice(v)) return `good at any price, worth ${usd(worthOf(v))}`;
  return goodTo(v) ? `worth ${usd(goodTo(v))}` : 'at your risk at any price';
}
// How far a price is past that: nothing for an epic player, or for one without a record.
const pastLimit = (v, price) => (v && !anyPrice(v) ? Math.max(price - Math.max(goodTo(v), 1), 0) : 0);
// What to be careful about at a price: a thin record matters when he costs more than he is worth.
const careful = (v, price) => [...v.avoid, ...(v.weak && pastLimit(v, price) > 0 ? [v.weak] : [])];
// Whoever has gone without a game for weeks; the files do not say why.
const outNow = v => only(v.out, `no game for ${v.out} gameweeks`);
// What kind of player his record makes him (kbp.analytics.auction_type); without one, unknown.
const typeOf = v => {
  const type = v ? v.type : 'unknown';
  return `<span class="type type-${type}" title="${text(PLAN.type_says[type])}">${PLAN.types[type]}</span>`;
};
const badge = (key, words) => `<span class="lv lv-${key}">${words || PLAN.levels[key]}</span>`;
// What he went for in each past auction, the latest first; told of everybody ever bought, a colour or not.
function went(id) {
  const buys = PLAN.bought[id];
  if (!buys) return '';
  const when = x => {
    const s = PLAN.stages.find(s => s.key === x.phase);
    return x.season + only(s, `, the room ${s && s.name}`);
  };
  return `<span class="went">${buys.map(x => `<span title="${when(x)}">${usd(x.bid)}</span>`).join(', ')}</span>`;
}
// ADP, theirs <> ours: where Fantrax's other leagues draft him on average, and his place when our players are ranked by
// cost before the first sale. The pill says whether our room rates him costlier, cheaper or the same.
const costOrder = Object.values(PLAN.players).map(v => v.exp);
const ROOM_RATES = { costlier: 'costlier here', cheaper: 'cheaper here', same: 'the same here' };
const inOrder = n => Math.min(n, PLAN.total + 1); // past the last sale nobody has a place: all are the same
const byCost = v => inOrder(v.exp > 1 ? 1 + costOrder.filter(c => c > v.exp).length : Infinity); // nor has a $1 player
const asPlace = n => (n > PLAN.total ? `${PLAN.total}+` : n);
function adpOf({ id, player }) {
  if (!PLAN.drafted.places[id]) return '';
  const theirs = inOrder(PLAN.drafted.places[id]);
  const v = priced(id);
  const ours = v ? byCost(v) : theirs;
  const key = { '-1': 'costlier', 0: 'same', 1: 'cheaper' }[Math.sign(ours - theirs)];
  const here = v ? `${asPlace(ours)} by cost in our room: ${ROOM_RATES[key]}` : 'no record to rank him by here';
  const title = `${text(brief(player))}: ${asPlace(theirs)} in other Fantrax leagues, ${here}`;
  const pair = `${asPlace(theirs)} &lt;&gt; ${v ? asPlace(ours) : DASH}`;
  return `<span class="adp adp-${key}" title="${title}">${pair}</span>`;
}
// What he gave a week in each season, the latest first, and what you say of his career, if you do.
function seasonsOf(v) {
  const named = v.seasons.map(([season, gave]) => `${season} ${gave === null ? 'not in the league' : gave.toFixed(1)}`);
  const points = v.seasons.map(([, gave]) => (gave === null ? '&ndash;' : gave.toFixed(1))).join(', ');
  const about = only(v.career, ` <span class="meta">${v.career} (you said)</span>`);
  return `<span title="${named.join(', ')}">${points}</span>${about}`;
}
function gradeOf(v) {
  const [key, says] = PLAN.grades[v.grade];
  return `<span class="lv lv-${key}" title="${says}">${v.grade}</span>`;
}
// A price in the colour he has at it, or a dash where nobody as dear as him has been named or the moment has passed.
function pill(v, price) {
  if (price === null) return '&mdash;';
  const key = level(v, price);
  return `<span class="lv lv-${key}" title="${PLAN.levels[key]}">${usd(Math.max(price, 1))}</span>`;
}
const namedAt = (p, pick) =>
  pick <= picks() || pick / PLAN.total > latest(priced(p.id).rung) ? null : likelyPrice(p, pick - picks() - 1);

// What to expect a week of a player, and how far such players land from it (auction_value.settled). Without a record,
// what past newcomers gave.
const gives = s => (priced(s.id) ? priced(s.id).week : PLAN.newcomer.average);
const misses = s => (priced(s.id) ? priced(s.id).miss : PLAN.newcomer.spread);
// The best legal eleven of a squad: the fewest of each line first, then the best of the rest within the caps. Without a
// keeper it is ten men.
function side(rows) {
  const best = [...rows].sort((a, b) => gives(b) - gives(a));
  const chosen = LINES.flatMap(q => best.filter(s => s.pos[0] === q).slice(0, XI[q][0]));
  best.forEach(s => {
    const q = s.pos[0];
    if (
      !chosen.includes(s) &&
      q !== 'G' &&
      chosen.filter(c => c.pos[0] !== 'G').length < PLAN.xi - 1 &&
      chosen.filter(c => c.pos[0] === q).length < XI[q][1]
    ) {
      chosen.push(s);
    }
  });
  return chosen;
}
const eleven = rows => sum(side(rows).map(s => gives(s)));
// What a set of sales cost against what such players cost at the time, and against their worth.
function paying(sales) {
  const told = sales.filter(s => 'going' in s);
  const past = told.map(s => pastLimit(priced(s.id), s.price)).filter(x => x > 0);
  return { n: told.length, over: sum(told.map(s => s.price - s.going)), past: past.length, by: sum(past) };
}
