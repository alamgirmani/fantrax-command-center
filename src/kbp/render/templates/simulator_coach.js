// The live coach: what past auctions and the rivals' purses say, as facts, and ideas for whom to name.
const onOffer = () =>
  free()
    .filter(p => priced(p.id))
    .map(p => ({ p, v: priced(p.id), now: goingPrice(p) }))
    .map(x => ({ ...x, week: gives(x.p) }));

function starsLeft() {
  const picked = Object.values(PLAN.last_big);
  if (!picked.length || squad(USER).some(s => s.price >= PLAN.big)) return null;
  const big = `${usd(PLAN.big)} or more`;
  if (picks() >= Math.max(...picked)) return `No past auction sold a player at ${big} this late. You have none.`;
  const range = `between pick ${Math.min(...picked)} and ${Math.max(...picked)}`;
  return `<b>Stars go early:</b> the last player at ${big} was sold ${range}. You have none yet.`;
}
function keepers() {
  const K = PLAN.keepers;
  const good = goodNow()
    .filter(x => x.p.pos[0] === 'G')
    .sort((a, b) => b.week - a.week)
    .slice(0, 3);
  if (!good.length || !missing(USER).includes('G')) return null;
  const names = good.map(x => `${text(brief(x.p.player))} ${usd(x.now)} (${worth(x.v)})`).join(', ');
  const counts = K.counts.map(c => `${c.squads} bought ${c.keepers || 'none'}`).join(', ');
  return `<b>Keepers:</b> ${names}. Of ${K.squads} past squads, ${counts}.`;
}
function whoCanOutbid(all) {
  const above = all.filter(r => r.most > most(USER));
  if (!above.length) {
    return `<b>Nobody can outbid you.</b> ${text(all[0].m)} comes closest, with ${usd(all[0].most)}.`;
  }
  const named = above.slice(0, 3).map(r => `${text(r.m)} (${usd(r.most)})`);
  const names = named.join(', ') + only(above.length > 3, ' and others');
  return `<b>${many(above.length, 'rival')} can outbid you</b> on anybody: ${names}.`;
}
function readings() {
  const all = rivals().filter(r => places(r.m) > 0);
  if (!all.length) return ['Every rival is full: whoever is named is yours for $1.'];
  const [dear] = others()
    .map(m => ({ m, ...paying(squad(m)) }))
    .filter(r => Math.round(r.over) > 0)
    .sort((a, b) => b.over - a.over);
  if (!dear) return [whoCanOutbid(all)];
  const over = `${usd(dear.over)} in ${many(dear.n, 'buy')}`;
  return [whoCanOutbid(all), `<b>${text(dear.m)}</b> has gone furthest over the going price: ${over}.`];
}
function tips() {
  const left = places(USER);
  const need = missing(USER);
  const waivers = usd(money(USER));
  if (left <= 0) {
    return [`<b>Your squad is full.</b>${only(money(USER) > 0, ` ${waivers} goes to your waiver money.`)}`];
  }
  const full = squad(USER).length >= PLAN.xi && !need.length;
  return [
    need.length &&
      need.length >= left - 1 &&
      `<b>Fill your lineup first:</b> you still need ${need.join(', ')} and have ${many(left, 'place')}.`,
    full &&
      'You have a full side, so you can ask the commissioner to stop here: ' +
        `${waivers} would go to your waiver money.`,
    starsLeft(),
    keepers(),
    ...readings(),
  ].filter(Boolean);
}
function drawTips() {
  el('tips').innerHTML = html(tips(), t => `<li>${t}</li>`);
}

// Ideas for whom to name, not rules. For you: whoever goes for no more than he is worth now, and you can pay. Good
// later: whoever is too dear now and comes within his worth when the bargains start, so nobody is on both lists.
// Against them: going for more than he is good for, with two rivals or more who can pay it.
const ideas = () => (innerHeight > 700 ? 5 : innerHeight > 600 ? 3 : 2); // as many as the window holds
const canPay = x => others().filter(m => most(m) >= x.now).length;
const whole = price => Math.max(Math.round(price), 1); // as the colours read a price
const spare = x => (anyPrice(x.v) ? 0 : goodTo(x.v) - whole(x.now));
const goodNow = () => onOffer().filter(x => spare(x) >= 0);

function ideaList(name, title, rows, more) {
  const idea = x => {
    const put = `data-id="${text(x.p.id)}" title="Put ${text(x.p.player)} on the block"`;
    const who = `${text(short(x.p.player))} ${usd(x.now)}`;
    const button = `<button type="button" class="lv lv-${level(x.v, x.now)} put-up" ${put}>${who}</button>`;
    return `<div>${button} <span class="meta">${x.p.pos[0]}</span> ${more(x)}</div>`;
  };
  const shown = html(rows.slice(0, ideas()), idea) || '<span class="meta">Nobody right now.</span>';
  return `<h3 title="${title}">${name}</h3>${shown}`;
}
function drawIdeas() {
  const need = missing(USER);
  const wants = x => need.includes(x.p.pos[0]);
  const start = bargainsStart();
  const next = start || PLAN.late; // the moment the later price is told for: a late pick once the bargains are on
  const then = x => namedAt(x.p, next);
  const best = (a, b) => b.week - a.week;
  const forYou = goodNow()
    .filter(x => x.now <= most(USER))
    .sort((a, b) => wants(b) - wants(a) || best(a, b));
  const against = onOffer().filter(x => spare(x) < 0 && canPay(x) > 1);
  const cheaper = x => then(x) !== null && whole(then(x)) <= goodTo(x.v);
  const goodLater = onOffer()
    .filter(x => spare(x) < 0 && cheaper(x))
    .sort(best);
  const when = start ? 'when the bargains start' : `at pick ${PLAN.late}`;
  const nextPrice = x => only(then(x) !== null, `, ${usd(then(x))} ${when}`);
  el('ideas').innerHTML = [
    ideaList(
      'Name for you',
      'Goes for no more than he is worth now, and you can pay it: the positions you still need first, then the most ' +
        'points a week. Ideas, not rules: buy whoever you want, past his limit too.',
      forYou,
      x => `${worth(x.v)}${nextPrice(x)}, ${many(canPay(x), 'rival')} can pay${only(wants(x), ', you need one')}`,
    ),
    ideaList(
      'Name against them',
      'Rivals would pay more than he is good for, and the money leaves their purses. Whoever is named is always ' +
        'sold: if nobody raises, he can end up yours.',
      against.sort((a, b) => spare(a) - spare(b)),
      x => `${usd(-spare(x))} over, likeliest ${text(bidders(x.p)[0].m)}`,
    ),
    only(
      start,
      ideaList(
        'Too dear now, good later',
        'Goes for more than he is worth now, and should come within it when the bargains start, about pick ' +
          `${start}: the most points a week first. If you cannot do without one, there is no need to wait.`,
        goodLater,
        x => `${worth(x.v)}${nextPrice(x)}`,
      ),
    ),
  ].join('');
}
