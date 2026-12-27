// The draft-day simulator (simulator.html.j2): the auction sale by sale, and a coach that is redrawn after each. PLAN
// holds the boards' findings; nothing here is a finding of its own. The parts share one script, in the order
// simulator.html.j2 puts them: this one keeps the sales and answers what every manager has and lacks.
const XI = { G: [1, 1], D: [3, 5], M: [3, 5], F: [1, 3] };
const LINES = Object.keys(XI);
let USER = SEEN_FROM; // the manager the page is seen from: the command center can turn it to another
function turnTo(who) {
  USER = who;
  document.documentElement.dataset.viewer = who;
}
const PLACES = PLAN.total / MANAGERS.length;
const el = id => document.getElementById(id);
const usd = n => '$' + Math.max(0, Math.round(n));
const signed = n => (Math.round(n) < 0 ? '\u2212$' : '+$') + Math.abs(Math.round(n));
const many = (n, one) => n + ' ' + one + (n === 1 ? '' : 's');
const sum = rows => rows.reduce((s, x) => s + x, 0);
const html = (rows, show) => rows.map(show).join(''); // a piece of the page for each row
const only = (holds, words) => (holds ? words : '');
const text = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const plain = s =>
  String(s || '')
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9 ]/g, ' ');
// Fantrax's long names, short enough for a list: "Bruno Miguel Borges Fernandes" is Bruno Fernandes, or B. Fernandes.
const brief = name => {
  const w = String(name).split(' ');
  return name.length < 20 || w.length < 3 ? name : w[0] + ' ' + (/^(Pedro|Felix)$/.test(w[1]) ? w[1] : w[w.length - 1]);
};
const short = name => {
  const w = brief(name).split(' ');
  return w.length > 1 ? `${w[0][0]}. ${w.slice(1).join(' ')}` : w[0];
};
const last = name => {
  const w = brief(name).split(' ');
  return w.length > 1 && w[1] !== 'Pedro' ? w.slice(1).join(' ') : w.join(' ');
};

let STATE = null;
function fresh() {
  STATE = {
    managers: Object.fromEntries(MANAGERS.map(m => [m, { money: PLAN.budget, squad: [] }])),
    pool: Object.fromEntries(POOL.map(p => [p.id, { ...p, sold: false }])),
    log: [],
    current: null,
  };
}

// The sales are kept in this browser after every one, so a closed page or a crash loses nothing. `kept` is false where
// the browser does not allow it, and then the page asks before it is closed.
const KEY = 'kbp-auction-' + PLAN.season;
let kept = false;
let resumed = false;
function save() {
  resumed = false;
  try {
    localStorage.setItem(KEY, JSON.stringify({ log: STATE.log, current: STATE.current }));
    kept = true;
  } catch {
    kept = false;
  }
}
function resume() {
  try {
    const was = JSON.parse(localStorage.getItem(KEY));
    if (!was || !was.log.length || was.log.some(s => !STATE.managers[s.winner])) return;
    [...was.log].reverse().forEach(s => {
      // as they were sold; somebody off the list since then is still sold
      STATE.pool[s.id] = { id: s.id, player: s.player, pos: s.pos, team: '', ...STATE.pool[s.id], sold: true };
      STATE.managers[s.winner].money -= s.price;
      STATE.managers[s.winner].squad.push(s);
      STATE.log.unshift(s);
    });
    STATE.current = was.current && STATE.pool[was.current] && !STATE.pool[was.current].sold ? was.current : null;
    kept = resumed = true;
  } catch {
    /* nothing kept, or not readable: a new auction */
  }
}

// A player without a ladder is unknown: no games in the league on file, or next to none. What past ones cost and gave
// is all there is to go by, and it is told as it is, without a colour.
const priced = id => PLAN.players[id] || null;
const NEW = PLAN.unknown;
const newRange = NEW ? `${usd(NEW.low)}\u2013${Math.round(NEW.high)}` : '';
const newBuys = (rows, at) => `${rows.beat} of ${rows.n}${at} beat their price`;
const money = m => STATE.managers[m].money;
const squad = m => STATE.managers[m].squad;
const places = m => PLACES - squad(m).length;
const picks = () => STATE.log.length;
const free = () => Object.values(STATE.pool).filter(p => !p.sold);
const block = () => STATE.current && STATE.pool[STATE.current];
const others = () => MANAGERS.filter(m => m !== USER);
const inRoom = () => [USER, ...others()]; // whoever the simulator is seen from comes first
// The starters a manager still has to find: a keeper, and the fewest of each line a side may field.
const missing = m =>
  LINES.flatMap(q => Array(Math.max(0, XI[q][0] - squad(m).filter(s => s.pos[0] === q).length)).fill(q));
// A bid must leave $1 for every other place, even if a manager means to ask to stop with a full side.
const most = m => (places(m) > 0 ? money(m) - (places(m) - 1) : 0);
const rivals = () =>
  others()
    .map(m => ({ m, most: most(m) }))
    .sort((a, b) => b.most - a.most);
