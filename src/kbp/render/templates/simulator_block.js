// The player up for sale: what he is worth, what to know, and the sale. It informs; the choice is the manager's.
const said = why => {
  const s = text(why.join('; '));
  return s[0].toUpperCase() + s.slice(1) + '.';
};
const share = x => `${Math.round(x * 100)}%`;

// Every time he was bought himself: the price in the colour he had at it that day, and what he then gave.
function ownBuys(id) {
  const buys = PLAN.bought[id];
  if (!buys) return '<span class="meta">Not bought before.</span>';
  const one = ({ season, bid, level: key, gave, phase }) => {
    const title = PLAN.levels[key] || 'No record then';
    const price = `<span class="lv lv-${key || 'note'}" title="${title}">${usd(bid)}</span>`;
    const week = gave === null ? '' : `<b>${gave.toFixed(1)}</b> points a week`;
    return `<div>${season} ${price}${doing(phase)} ${week}</div>`;
  };
  return html(buys, one);
}

// What he should cost if he is named at a later moment; nothing where nobody as dear has been named so late.
function laterPrice(p, name, n) {
  const price = namedAt(p, n);
  return only(price !== null, `${name}${only(n !== PLAN.late, ` (pick ${n})`)}: ${usd(price)}. `);
}

// What the price is, for somebody with a record and for somebody without.
function pricesOf(p, v) {
  if (!v) {
    return `<p>${badge('note', 'Unknown')} No games in the league on file, or next to none.</p><p id="verdict"></p>`;
  }
  const now = goingPrice(p);
  const note = anyPrice(v) ? 'good at any price' : only(!goodTo(v), 'at your risk at any price');
  const title = 'Half the players sold at this part of past auctions landed in this range around the price';
  const under = only(landsUnder(), ', under what is told: late sales mostly are');
  const range = only(PLAN.going, ` <span class="meta" title="${title}">half land at ${between(now)}${under}</span>`);
  return [
    `<p>Worth <b class="big">${usd(worthOf(v))}</b>${only(note, ` ${note}`)} ` +
      `&nbsp;Cost now <b class="big">${usd(now)}</b>${range}</p>`,
    `<p class="meta">${html(ahead(), ([name, n]) => laterPrice(p, name, n))}</p><p id="verdict"></p>`,
  ].join('');
}
// A large worth and never bought: past auctions left such players unsold, and mostly for a reason.
function neverBought(p, v) {
  const past = PLAN.held && PLAN.held.passed;
  if (!past || PLAN.bought[p.id] || anyPrice(v) || goodTo(v) < PLAN.held.big) return '';
  const unsold = `${many(past.n, 'player')} worth ${usd(PLAN.held.big)} or more unsold`;
  return (
    `<b>Ask why nobody has bought him.</b> Past auctions left ${unsold}, and ${share(past.flop)} gave no more than a ` +
    'free player. The room may know what the stats do not.'
  );
}
// What the files say of how much he plays. They have games and no reasons, so nor does this.
function flopHeld() {
  const past = PLAN.held && PLAN.held.bought;
  if (!past) return '';
  return `; in past auctions it was ${share(past.said)} on average and ${share(past.flop)} came`;
}
function ownRecord(v) {
  const seasons = v.games.map(g => `<span title="${g.season}">${share(g.share)}</span>`).join(', ');
  return [
    `<b>His own record:</b> played ${seasons} of games, the latest season first`,
    only(v.steady, '; <b>steady</b>, his weeks lie close together'),
    `. <b>${share(v.flop)}</b> chance that he gives no more than a free player, if the room buys him${flopHeld()}.`,
    only(v.out, ` <b>Out now:</b> ${outNow(v)}.`),
  ].join('');
}
function known(p, v) {
  const now = goingPrice(p);
  return [
    `<b>${PLAN.types[v.type]}:</b> ${PLAN.type_says[v.type]}.`,
    `Expect <b>${gives(p).toFixed(1)} points a week</b>. His seasons, the latest first: ${seasonsOf(v)}.`,
    ownRecord(v),
    neverBought(p, v),
    careful(v, now).length && `<b>Be careful:</b> ${said(careful(v, now))}`,
    v.check.length && `<b>Worth checking:</b> ${said(v.check)}`,
  ].filter(Boolean);
}
function unknown() {
  if (!NEW) return [];
  const half = `half of them for ${newRange.replace('\u2013', ' to $')}, the dearest for ${usd(NEW.most)}`;
  const gave = `${NEW.steady} gave ${PLAN.steady}+ points a week and ${NEW.star} gave ${PLAN.star}+`;
  return [
    `<b>${NEW.n} players new to the league</b> were bought in past drafts: ${half}.`,
    `${gave}.`,
    'He gets no colour: so few buys do not tell good from bad.',
  ];
}
function whoHeIs(p, v) {
  const record = v ? ` ${gradeOf(v)}` : '';
  const about = `<span class="meta">${text(p.pos)} &middot; ${text(p.team)}${record}</span>`;
  return [
    `<div><span class="who">${text(brief(p.player))}</span> ${about} ${typeOf(v)}</div>`,
    `<div class="own">${ownBuys(p.id)}</div>`,
  ].join('');
}
// The fields for the sale, with the winner typed before still chosen.
function saleForm(was) {
  const names = html(inRoom(), m => `<option value="${text(m)}"${only(m === was, ' selected')}>${text(m)}</option>`);
  const off = 'Take him off the block';
  return `<div class="row" style="margin:5px 0;">${[
    `<select class="sel" id="winner" aria-label="Who won him" style="flex:1;min-width:0;">${names}</select>\n    `,
    '<input class="text-input" id="price" type="number" min="1" placeholder="Price $" aria-label="Price" ' +
      'style="width:72px;">',
    '<button class="btn primary" id="sell" type="button">Sold</button>',
    `<button class="btn" id="clear" type="button" title="${off}" aria-label="${off}">&times;</button>`,
  ].join('')}</div>`;
}
function drawBlock() {
  const p = block();
  const v = p && priced(p.id);
  const was = el('winner') && el('winner').value;
  if (!p) {
    const how = 'Nobody yet. Press + beside a player in the guide, or an idea of the coach.';
    el('block').innerHTML = `<h2>On the block</h2><p class="meta">${how}</p>`;
    return;
  }
  const facts = html(v ? known(p, v) : unknown(), f => `<p>${f}</p>`);
  el('block').innerHTML = `${whoHeIs(p, v)}${pricesOf(p, v)}
    ${saleForm(was)}
    ${facts}`;
  judge();
}

// The colour of the price being typed, or of what he costs now.
function judge() {
  const p = block();
  const v = p && priced(p.id);
  const bid = parseFloat(el('price').value) || 0;
  el('verdict').innerHTML = v ? verdict(v, bid, goingPrice(p)) : '';
}
function verdict(v, bid, going) {
  const at = bid || going;
  const over = pastLimit(v, bid);
  const room = over > 0 ? `${usd(over)} past his worth` : 'within his worth';
  return `${ladder(v, at)} ${badge(level(v, at))}${only(bid, ` ${room}`)}`;
}
