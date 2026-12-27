// Draws the page after every sale and listens to it: the last part of the simulator, which starts it.
function roomNow() {
  const at = PLAN.stages.findIndex(s => gone() < s.until);
  const now = PLAN.stages.at(at);
  const says = s => `${s.name} until ${share(s.until)}: $${s.back.toFixed(2)} back for a dollar`;
  const past = PLAN.stages.filter(s => s.n).map(says);
  const title = `By the share of its money that is gone. In past auctions: ${past.join('; ')}.`;
  return `<b title="${title}">The room is ${now.name}</b>, ${share(gone())} of its money gone`;
}
function whereWeAre() {
  const pay = paying(STATE.log);
  const open = seatsLeft();
  const reach = `up to <b>${usd(most(USER))}</b> for one player.`;
  const mine = `<b>${usd(money(USER))}</b>, ${many(places(USER), 'place')}, ${reach}`;
  const over = only(pay.n, `${signed(pay.over)} against the going price, `);
  const each = open ? `${usd(sum(MANAGERS.map(money)) / open)} left for each place` : 'full';
  const again = only(resumed, '<b>Picked up where you left off.</b> ');
  const room = `<span class="meta">${roomNow()}: ${over}${each}.</span>`;
  return `<b>${picks()} of ${PLAN.total} sold.</b> ${again}You: ${mine} ${room}`;
}
function lastSale(s) {
  const then = `<span class="meta">(going for ${usd(s.going)}, ${worth(priced(s.id))})</span>`;
  const sale = `#${s.n} ${text(short(s.player))} to ${s.winner === USER ? 'you' : text(s.winner)}`;
  return `<li>${sale}, <b>${usd(s.price)}</b>${only('going' in s, ` ${then}`)}</li>`;
}
function draw() {
  board.at = -1;
  el('where').innerHTML = whereWeAre();
  el('undo').disabled = !picks();
  el('report-open').disabled = !el('which').value && !picks();
  el('feed').innerHTML = html(STATE.log.slice(0, 3), lastSale) || '<li class="meta">Nothing sold yet.</li>';
  drawBlock();
  drawSquads();
  drawTips();
  drawIdeas();
  drawGuide();
}

let timer = null;
function toast(html) {
  el('toast').innerHTML = html;
  el('toast').hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => {
    el('toast').hidden = true;
  }, 6000);
}
function putUp(id) {
  STATE.current = id;
  save();
  draw();
  el('price').focus();
}

// Why a sale cannot be recorded as it was typed, or nothing when it can.
function wrongWith(winner, price) {
  if (!(price >= 1)) return 'Type the price he went for first.';
  if (places(winner) <= 0) return `${text(winner)} already has ${PLACES} players. Check the winner.`;
  if (price <= most(winner)) return '';
  const can = `${text(winner)} can pay ${usd(most(winner))} at most, with $1 for every other place`;
  return `${can}. Check the price and the winner.`;
}
// What a sale has done: to the rival who made it, or to you.
function whatItMeans(v, winner, price) {
  const over = pastLimit(v, price);
  if (winner === USER) return over ? `That is ${usd(over)} past what he is good for.` : '';
  if (!places(winner)) return 'Their squad is full: one bidder fewer.';
  return `They can now pay ${usd(most(winner))} at most.`;
}
// Records the sale, with what he was going for and good for at that moment. Nothing is recorded that was not typed.
function sell() {
  const p = block();
  const winner = el('winner').value;
  const price = Math.round(parseFloat(el('price').value));
  const v = priced(p.id);
  const wrong = wrongWith(winner, price);
  if (wrong) {
    toast(`<b>Not recorded.</b> ${wrong}`);
    if (!(price >= 1)) el('price').focus();
    return;
  }
  const sale = {
    n: picks() + 1,
    id: p.id,
    player: p.player,
    pos: p.pos,
    winner,
    price,
    could: MANAGERS.filter(m => places(m) > 0 && most(m) > price), // everybody who could have paid more
    ...(v ? { going: goingPrice(p), good: goodTo(v) } : {}),
  };
  p.sold = true;
  STATE.managers[winner].money -= price;
  squad(winner).push(sale);
  STATE.log.unshift(sale);
  STATE.current = null;
  save();
  draw();
  if (MANAGERS.every(m => places(m) <= 0)) {
    openReport();
    return;
  }
  const to = winner === USER ? 'you' : text(winner);
  toast(`<b>${text(brief(p.player))}</b> to ${to} for ${usd(price)}. ${whatItMeans(v, winner, price)}`);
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

// What each button does, by its id.
const BUTTONS = {
  sell,
  undo,
  clear() {
    STATE.current = null;
    save();
    draw();
  },
  reset() {
    if (!confirm('Start the auction again? Every sale so far is lost.')) return;
    fresh();
    save();
    draw();
  },
  'report-open': () => analyse(el('which').value),
  'report-close': () => {
    el('report').hidden = true;
  },
  'report-print': printReport,
};
document.addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.classList.contains('put-up')) putUp(b.dataset.id);
  else if (Object.hasOwn(BUTTONS, b.id)) BUTTONS[b.id]();
  else if ('pos' in b.dataset || 'colour' in b.dataset) {
    Object.assign(show, b.dataset);
    drawGuide();
  }
});
document.addEventListener('input', e => {
  if (e.target.id === 'price') judge();
  if (e.target.id === 'search') {
    show.words = e.target.value;
    drawGuide();
  }
});
el('which').addEventListener('change', draw);
document.addEventListener('keydown', e => {
  if (e.key === 'Enter' && e.target.id === 'price') sell();
});
addEventListener('beforeunload', e => {
  if (picks() && !kept) e.preventDefault();
});

// It is seen from the team chosen in the command center; every sale stays as it was recorded.
function seenFrom(who) {
  if (!MANAGERS.includes(who) || who === USER) return;
  turnTo(who);
  draw();
  if (!el('report').hidden) analyse(el('which').value);
}
// In the command center it takes the app's light or dark, and the height the window has left.
function settle() {
  const frame = window.frameElement;
  if (!frame) return;
  const app = parent.document.documentElement;
  const theme = app.getAttribute('data-theme');
  if (theme) document.documentElement.setAttribute('data-theme', theme);
  else document.documentElement.removeAttribute('data-theme');
  if (frame.offsetParent) {
    frame.style.height =
      Math.max(540, parent.innerHeight - frame.getBoundingClientRect().top - parent.scrollY - 6) + 'px';
  }
}
function follow() {
  settle();
  seenFrom(parent.document.documentElement.dataset.viewer);
}
if (window.frameElement) {
  new MutationObserver(follow).observe(parent.document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme', 'data-viewer'],
  });
  parent.addEventListener('resize', settle);
}
addEventListener('resize', () => {
  settle();
  drawIdeas();
});
turnTo(USER);
settle();
fresh();
resume();
draw();
if (window.frameElement) follow();
