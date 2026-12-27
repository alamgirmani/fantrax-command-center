// The player up for sale: what he is good for, what to know, and the sale. It informs; the choice is the manager's.
const said = why => {
  const s = text(why.join('; '));
  return s[0].toUpperCase() + s.slice(1) + '.';
};
const share = x => `${Math.round(x * 100)}%`;

// What the league has paid for him every time, when he was bought in three auctions or more and the price told is
// outside it. Told, not enforced: last summer those told below their old range went for less than it too.
function everyTime(v, price) {
  const low = Math.min(...v.paid);
  const high = Math.max(...v.paid);
  const n = v.paid.length;
  if (n < 3 || (price >= low && price <= high)) return '';
  const range = usd(low) + only(high > low, ` to ${usd(high)}`);
  return `the league paid ${range} in all ${n} auctions, so he may well cost ${price < low ? 'more' : 'less'}`;
}
function pastBuys(price) {
  const z = PLAN.zones.find(z => price >= z.from && (z.to === null || price < z.to));
  if (!z) return '';
  const range = usd(z.from) + (z.to === null ? ' or more' : `\u2013${z.to - 1}`);
  const gave = `${share(z.star)} gave ${PLAN.star}+ a week, ${share(z.poor)} under ${PLAN.steady}`;
  return `Past buys at ${range}: ${gave} (${z.n} buys).`;
}

// What the price is, for somebody with a record and for somebody without.
function pricesOf(p, v) {
  if (!v) {
    return `<p>${badge('note', 'Unknown')} No games in the league on file, or next to none.</p><p id="verdict"></p>`;
  }
  const now = goingPrice(p);
  const top = `Good up to <b class="big">${usd(goodTo(v))}</b>`;
  const good = goodTo(v) && !anyPrice(v) ? top : `<b>${said([worth(v)])}</b>`;
  const title = 'Half the players sold at this part of past auctions landed in this range around the price';
  const range = only(PLAN.going, ` <span class="meta" title="${title}">half land at ${between(now)}</span>`);
  return [
    `<p>${good} &nbsp;Should go for <b class="big">${usd(now)}</b>${range}</p>`,
    `<p class="meta">30 picks on ${usd(goingPrice(p, 30))}</p><p id="verdict"></p>`,
  ].join('');
}
function known(p, v) {
  const now = goingPrice(p);
  const before = everyTime(v, now);
  return [
    `Expect <b>${gives(p).toFixed(1)} points a week</b>, with a <b>${share(v.flop)}</b> chance that he gives no more ` +
      `than a free player. His seasons, the latest first: ${seasonsOf(v)}.`,
    v.avoid.length && `<b>Be careful:</b> ${said(v.avoid)}`,
    v.check.length && `<b>Worth checking:</b> ${said(v.check)}`,
    before && `<b>His price before:</b> ${before}.`,
    pastBuys(now),
  ].filter(Boolean);
}
function unknown() {
  if (!NEW) return [];
  const half = `half of them for ${newRange.replace('\u2013', ' to $')}, the dearest for ${usd(NEW.most)}`;
  const gave = `${NEW.steady} gave ${PLAN.steady}+ points a week and ${NEW.star} gave ${PLAN.star}+`;
  const cheap = newBuys(NEW.cheap, ` for ${usd(PLAN.cheap)} or less`);
  return [
    `<b>${NEW.n} players new to the league</b> were bought in past drafts: ${half}.`,
    `${gave}. ${cheap}, ${newBuys(NEW.dear, ' for more')}.`,
    'He gets no colour: so few buys do not tell good from bad.',
  ];
}
function whoHeIs(p, v) {
  const record = v ? ` ${gradeOf(v)}` : '';
  const about = `<span class="meta">${text(p.pos)} &middot; ${text(p.team)}${record}</span>`;
  const phase = v ? ` ${phaseOf(v)}` : '';
  const paid = went(p.id);
  return [
    `<div><span class="who">${text(brief(p.player))}</span> ${about}${phase}</div>`,
    only(paid, `<p><span class="meta">Went for</span> ${paid}</p>`),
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

// The colour of the price being typed, or of what he should go for.
function judge() {
  const p = block();
  const v = p && priced(p.id);
  const bid = parseFloat(el('price').value) || 0;
  el('verdict').innerHTML = v ? verdict(v, bid, goingPrice(p)) : newVerdict(bid);
}
function verdict(v, bid, going) {
  const at = bid || going;
  const over = pastLimit(v, bid);
  const room = over > 0 ? `${usd(over)} past what he is good for` : 'within what he is good for';
  return `${ladder(v, at)} ${badge(level(v, at))}${only(bid, ` ${room}`)}`;
}
function newVerdict(bid) {
  const dear = bid > PLAN.cheap;
  const like = NEW && (dear ? NEW.dear : NEW.cheap);
  if (!bid || !like || !like.n) return '';
  const kind = ` new players ${dear ? 'over' : 'for'} ${usd(PLAN.cheap)}${only(!dear, ' or less')}`;
  return `At ${usd(bid)}: ${newBuys(like, kind)}.`;
}
