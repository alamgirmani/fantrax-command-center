// What a player should go for, sale by sale: the pricing of kbp.analytics.auction_going, which tests/test_simulator.py
// holds it to.

// Keepers, defenders and attackers stand in for their own kind. The rungs still on the board, kept per sale.
const kind = pos => ('GD'.includes(pos[0]) ? pos[0] : 'A');
let board = { at: -1 };
function rungs(pos) {
  if (board.at !== picks()) {
    board = { at: picks(), G: [], D: [], A: [] };
    free().forEach(q => {
      if (priced(q.id)) board[kind(q.pos)].push(priced(q.id).rung);
    });
  }
  return board[kind(pos)];
}

// How far into an auction players as dear as this have been named, as auction_going.latest has it.
const asked = new Map(); // it is asked for every player at every sale, and never changes
const latest = rung => {
  if (!asked.has(rung)) asked.set(rung, latestNamed(rung));
  return asked.get(rung);
};
function latestNamed(rung) {
  if (!PLAN.going) return 1;
  const all = PLAN.going.named_at;
  const dear = all.filter(([r]) => r >= rung);
  return all.length ? Math.max(...(dear.length ? dear : all.slice(0, 1)).map(([, stage]) => stage)) : 1;
}
const tier = value => PLAN.tiers.filter(t => value > t).length;

// What he should fetch `later` picks from now: his rung on the price ladder, how far in, and how many better are left.
const betters = p => Math.max(0, rungs(p.pos).filter(r => r >= priced(p.id).rung).length - 1);
// The players without a record still to come: as many as a past auction had, less those already sold.
const newcomers = () => Math.max(PLAN.going.fresh[0] - STATE.log.filter(s => !priced(s.id)).length, 0);
const seatsLeft = () => sum(MANAGERS.map(m => Math.max(places(m), 0)));
// What he is worth if an auction started now with the money, places and players that are left, as auction_going.anew
// has it.
function anew(rung) {
  rungs('G');
  const seats = seatsLeft();
  const fresh = newcomers();
  const kept = fresh * PLAN.going.fresh[1];
  board.all = board.all || [...board.G, ...board.D, ...board.A].sort((a, b) => b - a);
  const dear = sum(board.all.slice(0, Math.max(Math.round(seats - fresh), 1)));
  return {
    price: 1 + (Math.max(sum(MANAGERS.map(money)) - seats - kept, 1) * rung) / dear,
    rank: 1 + board.all.filter(r => r > rung).length,
  };
}
// A value between the points it is known at, and the nearest one's beyond them.
function along(at, known, x) {
  const k = at.findIndex(a => a >= x);
  if (k < 1) return k < 0 ? known.at(-1) : known[0];
  return known[k - 1] + ((known[k] - known[k - 1]) * (x - at[k - 1])) / (at[k] - at[k - 1]);
}
// The share of the room's money that is gone, and that will be at a later stage: what is left now goes as it did in
// past auctions.
const gone = () => 1 - sum(MANAGERS.map(money)) / (PLAN.budget * MANAGERS.length);
function goneBy(stage) {
  const now = (picks() + 1) / PLAN.total;
  if (stage <= now) return gone();
  const left = x => Math.max(1 - along(...PLAN.going.spent, x), 1e-9);
  return 1 - ((1 - gone()) * left(stage)) / left(now);
}
// auction_going.price, sale by sale the same (tests/test_simulator.py), but never over the dearest price on file or
// what the richest rival can pay.
function goingPrice(p, later = 0, better = null) {
  const v = priced(p.id);
  if (!v || !PLAN.going) return v ? v.exp : NEW ? NEW.middle : 1;
  const [base, late, ahead, lead] = PLAN.going.beta;
  if (better === null) better = betters(p);
  const stage = Math.min(1, (picks() + 1 + later) / PLAN.total, latest(v.rung));
  const moved = v.rung ** (1 + lead) * Math.exp(base + late * stage + ahead * Math.log1p(better));
  const now = Math.min(moved, v.rung + PLAN.going.caps[tier(v.rung)]);
  // Whoever can no longer pay is one bidder fewer, and the price falls with each, as auction_going.price has it.
  const said = Math.max(1, now);
  const still = MANAGERS.filter(m => most(m) >= said).length;
  const seen = Math.max(1, said * ((still + 1) / (MANAGERS.length + 1)) ** PLAN.going.crowd);
  const from = anew(v.rung);
  const weight = goneBy(stage) < PLAN.going.restart ? PLAN.going.anew * Math.min(1, PLAN.going.stars / from.rank) : 0;
  return Math.max(
    1,
    Math.min(seen ** (1 - weight) * Math.max(from.price, 1) ** weight, PLAN.going.top, rivals()[0].most),
  );
}

// Where half the sales at this part of an auction land around a price: in the middle managers are choosy, and as many
// are splurged on as go for next to nothing.
const landing = () => {
  const stage = (picks() + 1) / PLAN.total;
  return PLAN.going.phases.find(([end]) => stage < end) || PLAN.going.phases.at(-1);
};
// Whether even the upper end of that lies under the price: so it has been at the end of every auction.
const landsUnder = () => PLAN.going && landing()[2] < 1;
const between = price => {
  const [, low, high] = landing();
  return `${usd(Math.max(price * low, 1))}\u2013${Math.max(Math.round(price * high), 1)}`;
};

// The share of a player's betters still to come at a stage of the auction, as past ones ran.
const still = stage => along(PLAN.going.parts, PLAN.going.still, stage);
// How far in he comes up when `turn` others are named first, but never later than anybody as dear has been.
const turnStage = (p, turn) =>
  Math.min((picks() + 1 + turn) / PLAN.total, Math.max((picks() + 1) / PLAN.total, latest(priced(p.id).rung)));
// The phase the room should be in then.
const comesUp = (p, turn) => (PLAN.going ? phaseAt(goneBy(turnStage(p, turn))).key : null);
// What he should go for when he is likely to be named: the highest on the ladder come first, `turn` of them before him.
function likelyPrice(p, turn) {
  if (!PLAN.going) return goingPrice(p);
  const now = (picks() + 1) / PLAN.total;
  const then = turnStage(p, turn);
  return goingPrice(p, turn, betters(p) * Math.min(1, still(then) / still(now)));
}

// In how many picks each player should come up: the dearest first, but never in perfect order. How far the rest come up
// later than their place is what makes the list cost the money the room has left to spend, as auction_going.coming has
// it.
function coming() {
  const list = free()
    .filter(p => priced(p.id))
    .sort((a, b) => priced(b.id).rung - priced(a.id).rung);
  const G = PLAN.going;
  const left = Math.max(PLAN.total - picks(), 1);
  const turn = (i, late) => left * Math.min(1, (i + 1) / left) ** late - 1;
  if (!G) return Object.fromEntries(list.map((p, i) => [p.id, i]));
  // newcomers take their places and their money out of it, no more of either than their share of the places left
  const seats = seatsLeft();
  const fresh = Math.min(newcomers(), (G.fresh[0] * seats) / PLAN.total);
  const cash = Math.max(
    sum(MANAGERS.filter(m => places(m) > 0).map(money)) - (G.unspent * left) / PLAN.total - fresh * G.fresh[1],
    seats,
  );
  const near = list.slice(0, Math.round(1.5 * left) + 20);
  const sold = Math.max(Math.round(seats - fresh), 1);
  const total = late =>
    sum(
      near
        .map((p, i) => likelyPrice(p, turn(i, late)))
        .sort((a, b) => b - a)
        .slice(0, sold),
    );
  let [low, high] = G.late;
  for (let k = 0; k < 12; k++) {
    const middle = (low + high) / 2;
    if (total(middle) < cash) low = middle;
    else high = middle;
  }
  return Object.fromEntries(list.map((p, i) => [p.id, turn(i, (low + high) / 2)]));
}

// The first pick by which so much of the room's money is gone, going from here as in past auctions; null once it is.
function pickAt(share) {
  if (gone() >= share) return null;
  for (let n = picks() + 1; n <= PLAN.total; n++) {
    if (goneBy(n / PLAN.total) >= share) return n;
  }
  return null;
}
// The phase the room is in with so much of its money gone, as auction_stages.phase has it, and as a small word beside a
// price.
const phaseAt = share => PLAN.stages.find(s => share < s.until) || PLAN.stages.at(-1);
const doing = key => {
  const s = PLAN.stages.find(s => s.key === key);
  return s ? ` <span class="room-phase">${s.tag}</span>` : '';
};
const bargainsStart = () => pickAt(PLAN.stages[1].until);
// The moments still to come that later prices are told for: [what happens, the pick to expect it at].
const ahead = () =>
  [
    ['Splurge ends', pickAt(PLAN.stages[0].until)],
    ['Bargains start', bargainsStart()],
    [`Pick ${PLAN.late}`, PLAN.late > picks() ? PLAN.late : null],
  ].filter(([, pick]) => pick);
