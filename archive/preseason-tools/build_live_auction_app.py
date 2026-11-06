import json
import os

with open('app_data_bundle.json') as f:
    bundle = json.load(f)
data_json = json.dumps(bundle, ensure_ascii=False)

MGR_ORDER = ['Emperors United', 'Feviquick 11', "Goal Digger's XI", 'Grey Wardens', 'Masters xi',
             'Pontifex ⚜️', 'Red Pichu1117', 'Sutta_Vada_London', 'TrustTheProcessFC', 'Building Contrect']
mgr_order_json = json.dumps(MGR_ORDER, ensure_ascii=False)

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'design_system.css')) as _f:
    _DESIGN_SYSTEM_CSS = _f.read()

HTML_HEAD_PRE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — Live Auction Assistant</title>
<style>
"""

HTML_HEAD_POST = r"""</style>
</head>
<body>
<div class="app-root" id="root">
  <header class="top">
    <div>
      <div class="eyebrow">Kappa Beta Phi &middot; Live Auction Assistant &middot; v1</div>
      <h1>Emperors United — draft room co-pilot</h1>
    </div>
    <div class="top-actions">
      <button class="btn" id="themeToggle" type="button">Dark mode</button>
      <button class="btn" id="exportBtn" type="button">Export state</button>
      <label class="btn" style="margin:0;">Import state<input type="file" id="importState" accept=".json" style="display:none;"></label>
      <button class="btn" id="loadCsvBtn" type="button">Load new-season CSV</button>
      <input type="file" id="csvFile" accept=".csv" style="display:none;">
      <button class="btn danger" id="resetBtn" type="button">Reset auction</button>
    </div>
  </header>

  <nav class="quick-nav">
    <a href="#sec-strategy">Strategy</a>
    <a href="#sec-nominate">Browse &amp; Nominate</a>
    <a href="#sec-squads">Squad Tracker</a>
    <a href="#sec-managers">Managers</a>
    <a href="#sec-log">Auction Log</a>
    <a href="#sec-help">Methodology</a>
  </nav>

  <div class="kpi-row" id="kpiRow"></div>

  <div class="grid2" id="sec-strategy">
    <section class="card">
      <h2>Suggested nominations</h2>
      <p class="card-sub">Players worth putting on the block now &mdash; either good value for your own needs, or "bait": names that force rivals into a bidding war against each other while you watch.</p>
      <div id="suggestNom"></div>
    </section>
    <section class="card">
      <h2>Hold these back</h2>
      <p class="card-sub">Players likely to go cheaper later, once budgets tighten or the positions they fill stop being urgent for other managers. Don't nominate these yet.</p>
      <div id="suggestHold"></div>
    </section>
  </div>

  <div class="grid2" id="sec-nominate">
    <section class="card">
      <h2>Browse players — click + to nominate</h2>
      <p class="card-sub">Search or filter by position; sorted by projected points by default. Traits and fair value shown inline.</p>
      <div class="flex-row" style="margin-bottom:6px;">
        <input class="search-box" id="browseSearch" type="text" placeholder="Filter by player or team..." style="flex:1; min-width:160px;">
        <select class="sel" id="browseSort" style="max-width:190px;">
          <option value="points_desc">Sort: Proj. points (high&rarr;low)</option>
          <option value="fv_desc">Sort: Fair value (high&rarr;low)</option>
          <option value="fv_asc">Sort: Fair value (low&rarr;high)</option>
          <option value="ev_desc">Sort: Expected value (high&rarr;low)</option>
          <option value="ev_asc">Sort: Expected value (low&rarr;high)</option>
          <option value="name">Sort: Name (A&rarr;Z)</option>
        </select>
      </div>
      <div class="chip-row" id="posFilterChips" style="margin-bottom:4px;">
        <button class="chip-btn on" data-pos="ALL" type="button">All positions</button>
        <button class="chip-btn" data-pos="G" type="button">GK</button>
        <button class="chip-btn" data-pos="D" type="button">DEF</button>
        <button class="chip-btn" data-pos="M" type="button">MID</button>
        <button class="chip-btn" data-pos="F" type="button">FWD</button>
      </div>
      <div id="browseList"></div>
      <div style="text-align:center; margin-top:10px;"><button class="btn small" id="browseMoreBtn" type="button">Show more</button></div>
    </section>
    <div>
      <section class="card" id="currentPlayerCard">
        <h2>On the block</h2>
        <div id="currentPlayerBody"></div>
      </section>
      <section class="card" id="marketCard">
        <h2>Predicted market</h2>
        <p class="card-sub">Modeled max bid per manager, from fair value + their bias profile + live budget/need constraints. The predicted price is the "Expected value" shown above &mdash; fair value run through every rival's own behavior.</p>
        <div id="marketBody"></div>
      </section>
    </div>
  </div>

  <section class="card" id="sec-squads">
    <h2>Squad vulnerability radar</h2>
    <p class="card-sub">Live roster fill, remaining budget, and flagged needs for all 10 managers. Positions where many managers are urgently short will get bid up; positions nobody needs are where you find cheap value.</p>
    <div id="marketGapsNote"></div>
    <div class="mgr-grid" id="squadGrid"></div>
  </section>

  <section class="card" id="sec-managers">
    <h2>Manager bias &amp; profile editor</h2>
    <p class="card-sub">Pre-seeded from this project's full behavioral analysis (draft/waiver/trade history, club concentration, repeat targets). Add your own read below &mdash; free text like "will overpay for Bruno/Haaland/Saka" or "underpays on defenders" is folded directly into the bid-prediction engine as a keyword bias.</p>
    <div id="managerEditors"></div>
  </section>

  <section class="card" id="sec-log">
    <h2>Auction log</h2>
    <div id="logTable"></div>
  </section>

  <details class="card" id="sec-help">
    <summary>Methodology &amp; how to use this</summary>
    <div id="methodBody"></div>
  </details>

  <footer class="src">Kappa Beta Phi &middot; built on this project's full draft/waiver/trade history, fair-value v3 model, and manager behavioral profiles. State lives in this browser tab only &mdash; export before closing.</footer>
</div>
<script>
const DATA = """ + data_json + r""";
const MGR_ORDER = """ + mgr_order_json + r""";
const USER_MGR = "Emperors United";
"""

HTML_HEAD = HTML_HEAD_PRE + _DESIGN_SYSTEM_CSS + HTML_HEAD_POST

with open('live_auction_app.html', 'w') as f:
    f.write(HTML_HEAD)
print('Wrote HTML head + data, size so far:', len(HTML_HEAD))

JS_ENGINE = r"""
// ============================================================================
// League rules
// ============================================================================
const ROSTER_SIZE = 18;
const STARTING_XI = {G:[1,1], D:[3,5], M:[3,5], F:[1,3]};
const START_BUDGET = 1000;
const POS_ORDER = ['G','D','M','F'];

// ============================================================================
// State
// ============================================================================
let STATE = null;

function freshManagers() {
  const m = {};
  MGR_ORDER.forEach(name => {
    const prof = DATA.manager_profiles[name] || {};
    m[name] = {
      budgetRemaining: START_BUDGET,
      roster: [],
      bias: {
        customNotes: prof.custom_notes || '',
        extraFavClubs: [],
        extraFavPlayers: [],
        starOverride: null,
        valueOverride: null,
      },
    };
  });
  return m;
}

function poolFromPlayers(players) {
  const pool = {};
  players.forEach(p => { pool[p.id] = Object.assign({}, p, {status:'available', soldTo:null, soldPrice:null}); });
  return pool;
}

function initState() {
  STATE = {
    budgetStart: START_BUDGET,
    rosterSize: ROSTER_SIZE,
    managers: freshManagers(),
    pool: poolFromPlayers(DATA.players),
    log: [],
    current: null,
    pickNo: 0,
  };
}
initState();

// ============================================================================
// Name / text matching helpers
// ============================================================================
function normName(s) {
  return (s||'').toString().toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g,'').replace(/[^a-z0-9 ]/g,' ').replace(/\s+/g,' ').trim();
}
function namesMatch(a,b) {
  const na = normName(a), nb = normName(b);
  if (!na || !nb) return false;
  if (na===nb) return true;
  const pa = na.split(' ').filter(w=>w.length>3);
  const pb = nb.split(' ').filter(w=>w.length>3);
  return pa.some(w => pb.includes(w));
}
function textMentionsPlayer(playerName, text) {
  const parts = normName(playerName).split(' ').filter(w=>w.length>3);
  const nt = normName(text);
  return parts.length>0 && parts.some(w => nt.includes(w));
}
function textMentionsClub(club, text) {
  if (!club) return false;
  return normName(text).includes(normName(club));
}

// ============================================================================
// Roster / budget accessors
// ============================================================================
function picksMade(mgr) { return STATE.managers[mgr].roster.length; }
function picksLeft(mgr) { return Math.max(1, STATE.rosterSize - picksMade(mgr)); }
function remainingBudget(mgr) { return STATE.managers[mgr].budgetRemaining; }
function maxLegalBid(mgr) {
  const slotsAfterThis = Math.max(0, picksLeft(mgr) - 1);
  return Math.max(1, remainingBudget(mgr) - slotsAfterThis);
}
function posCounts(mgr) {
  const c = {G:0,D:0,M:0,F:0};
  STATE.managers[mgr].roster.forEach(r => {
    const p = (r.pos||'').split(',')[0].trim()[0];
    if (c[p] !== undefined) c[p]++;
  });
  return c;
}
function positionNeed(mgr) {
  const counts = posCounts(mgr);
  const left = picksLeft(mgr);
  const need = {};
  POS_ORDER.forEach(p => {
    const min = STARTING_XI[p][0], max = STARTING_XI[p][1];
    const short = Math.max(0, min - counts[p]);
    // Buffer of 8 (not 2) picks-left-vs-shortfall: a 2-pick buffer means "urgent" only
    // triggers in the last ~2-3 rounds, which real disciplined drafters almost never
    // reach while still missing a starter slot (they self-correct earlier) — so with a
    // tight buffer this flag, and everything downstream of it (bait suggestions, the
    // squad vulnerability radar, the Expected Value need-multiplier), stayed essentially
    // silent for an entire 180-pick replay. A wider buffer flags a manager as "worth
    // watching" for a position earlier — while they still have room to react, which is
    // also when a bait nomination is actually useful to you.
    need[p] = {count: counts[p], min, max, short, urgent: short > 0 && left <= (short + 6), full: counts[p] >= max};
  });
  return need;
}

// ============================================================================
// Preseason bait/hold-back signal — used ONLY before any pick has been logged
// this auction, when the live picks-left urgency signal above is structurally
// silent (every manager starts at 0/18 with a full budget, so nothing can look
// "urgent" or "full" yet). Rather than showing an empty Strategy panel until
// the draft is well underway, fall back to each rival's REAL career position
// spend mix (pos_mix_career, from this project's full multi-season behavioral
// analysis) as a grounded proxy for what they'll chase early vs. leave late —
// a manager who has historically put 60%+ of their spend into midfielders is
// realistically going to prioritize midfielders again, independent of this
// specific draft's live state. Falls back to "no signal" (excluded from both
// buckets) for a manager with no career position-mix on file, rather than an
// arbitrary rank from an empty object.
// ============================================================================
function totalPicksMadeLeague() { return MGR_ORDER.reduce((s,m) => s + picksMade(m), 0); }
// The career-history fallback below isn't just a pick-0 special case — it stays the
// better signal for as long as the LIVE picks-left urgency it's standing in for is
// itself known to be silent. That window was independently tuned against the real
// 180-pick 2026-27 backtest (see "Strategy panel was structurally dead..." further
// down): live urgency/full essentially never fires before ~pick 40, and becomes the
// stronger, more specific signal from roughly pick 50 onward. Cutting the fallback
// off at literally the first pick (totalPicksMadeLeague()===0) meant the panel would
// populate once on load, then go back to sparse/empty for the entire pick 1-49
// stretch the moment a single real pick was logged — indistinguishable from the
// feature "turning off" from the user's seat. Extending the window to match the
// live signal's own known dead zone means there's no gap between the two.
const PRESEASON_WINDOW_PICKS = 50;
function inPreseasonWindow() { return totalPicksMadeLeague() < PRESEASON_WINDOW_PICKS; }
function posMixRank(mgr) {
  const prof = DATA.manager_profiles[mgr];
  const mix = prof && prof.pos_mix_career;
  if (!mix || Object.keys(mix).length === 0) return null; // no career signal on file
  const order = POS_ORDER.slice().sort((a,b) => (mix[b]||0) - (mix[a]||0));
  const rank = {};
  order.forEach((p,i) => rank[p] = i+1); // 1 = highest historical spend share
  return rank;
}
function preseasonHotCount(posKey, excludeMgr) {
  return MGR_ORDER.filter(m => m !== excludeMgr).filter(m => {
    const r = posMixRank(m);
    return r && r[posKey] <= 2; // historically a top-2 spend priority for them
  }).length;
}
function preseasonColdCount(posKey, excludeMgr) {
  return MGR_ORDER.filter(m => m !== excludeMgr).filter(m => {
    const r = posMixRank(m);
    return r && r[posKey] === POS_ORDER.length; // historically their lowest spend priority
  }).length;
}

// ============================================================================
// Fair value engine (ports fair_value_v3's anchor + hedonic hybrid to JS,
// live-recomputed against whatever the CURRENT auction's remaining budgets
// and picks-left look like, instead of the post-hoc 2026-27 fit)
// ============================================================================
function hedonicPrice(player, remainingBefore, picksLeftCtx) {
  const posKey = (player.pos||'M')[0];
  const fit = DATA.hedonic_fits[posKey] || DATA.hedonic_fits['M'];
  const pts = Math.max(5, player.proj_points || 5);
  const rb = Math.max(1, remainingBefore);
  const pl = Math.max(1, picksLeftCtx);
  const val = fit.b_points*Math.log(pts) + fit.b_remaining*Math.log(rb) + fit.b_picksleft*Math.log(pl) + fit.const;
  return Math.exp(val);
}
function anchorPrice(player) { return player.anchor_price || null; }

// League-wide inflation index: the classic auction-analyst signal — total dollars
// still in the room divided by total roster slots still to fill, compared against
// the season-opening $/slot ratio. This is DIFFERENT from what predictedMaxBid's
// own rb/pl terms already capture: those reflect each RIVAL's own individual
// liquidity (a rich rival bids more because THEY have room to), whereas this
// reflects the AGGREGATE competitive pressure in the room (if the whole league
// collectively has more money chasing fewer remaining slots than average, bids
// trend up across the board, independent of any one bidder's own stash — and
// vice versa once a few teams blow their budgets early and everyone left is
// squeezed). Dampened (raised to a fractional power, tuned against the real
// 180-pick backtest) rather than applied at full strength, since the individual
// rb/pl terms already carry some of this signal — full-strength double-counts it.
const INFLATION_DAMPEN = 0.2; // tuned: 0.2 held winner accuracy exactly at baseline
                               // (44/180) while cutting mean price-prediction error
                               // from $23.6 to $20.9 and median from $11 to $9;
                               // stronger values (0.3-1.0) traded away winner
                               // accuracy for a bit more price accuracy — not worth it.
function leagueInflationIndex() {
  const totalMoney = MGR_ORDER.reduce((s,m) => s + remainingBudget(m), 0);
  const totalSlots = MGR_ORDER.reduce((s,m) => s + picksLeft(m), 0);
  const baseline = STATE.budgetStart / STATE.rosterSize; // $/slot at season start
  const raw = (totalMoney / Math.max(1, totalSlots)) / baseline;
  const clamped = Math.max(0.2, Math.min(4, raw)); // guard against wild early/late-draft noise
  return Math.pow(clamped, INFLATION_DAMPEN);
}

function fairValue(player) {
  const activeMgrs = MGR_ORDER.filter(m => remainingBudget(m) > 0);
  const mgrs = activeMgrs.length ? activeMgrs : MGR_ORDER;
  const avgRb = mgrs.reduce((s,m)=>s+remainingBudget(m),0) / mgrs.length;
  const avgPl = mgrs.reduce((s,m)=>s+picksLeft(m),0) / mgrs.length;
  const hed = hedonicPrice(player, avgRb, avgPl);
  const anc = anchorPrice(player);
  const fv = anc ? Math.sqrt(anc*hed) : hed;
  return Math.max(1, fv * leagueInflationIndex());
}

function biasMultiplier(mgr, player) {
  const prof = DATA.manager_profiles[mgr] || {bias_sliders:{star_premium:0.3,value_hunter:0.1}, favorite_clubs:[], favorite_players:[]};
  const st = STATE.managers[mgr];
  const sliders = prof.bias_sliders || {star_premium:0.3, value_hunter:0.1};
  const starPremium = st.bias.starOverride !== null ? st.bias.starOverride : sliders.star_premium;
  const valueHunter = st.bias.valueOverride !== null ? st.bias.valueOverride : sliders.value_hunter;
  let mult = 1.0;

  const isStarTier = (player.traits||[]).some(t => t.label && (t.label.includes('Positional Scarcity') || t.label.includes('Elite Scoring Threat')));
  if (isStarTier) mult += starPremium * 0.55;
  mult -= valueHunter * 0.25;

  const favClubs = (prof.favorite_clubs||[]).map(c=>c.club).concat(st.bias.extraFavClubs||[]);
  if (favClubs.includes(player.team)) mult += 0.15;

  const favPlayers = (prof.favorite_players||[]).concat(st.bias.extraFavPlayers||[]);
  if (favPlayers.some(fp => namesMatch(fp, player.player))) mult += 0.30;

  const notes = (st.bias.customNotes || '').toLowerCase();
  if (notes) {
    if (textMentionsPlayer(player.player, notes) || textMentionsClub(player.team, notes)) mult += 0.30;
    if (/underpay|value|frugal|cheap|bargain/.test(notes)) mult -= 0.15;
    if (/overpay|splash|aggressive|big name|star/.test(notes)) mult += 0.15;
  }
  return Math.max(0.25, mult);
}

function predictedMaxBid(mgr, player) {
  const posKey = (player.pos||'M')[0];
  const need = positionNeed(mgr)[posKey];
  let needMult = 1.0;
  if (need) {
    if (need.urgent) needMult = 1.55;
    else if (need.full) needMult = 0.12;
    else if (need.short > 0) needMult = 1.2;
  }
  const rb = remainingBudget(mgr), pl = picksLeft(mgr);
  const hed = hedonicPrice(player, rb, pl);
  const anc = anchorPrice(player);
  const base = anc ? Math.sqrt(anc*hed) : hed;
  const bias = biasMultiplier(mgr, player);
  let predicted = base * bias * needMult * leagueInflationIndex();
  predicted = Math.min(predicted, maxLegalBid(mgr));
  return Math.max(1, Math.round(predicted));
}

function predictedMarket(player) {
  const preds = MGR_ORDER.filter(m => m!==USER_MGR && remainingBudget(m) > 0 && picksMade(m) < STATE.rosterSize)
    .map(m => ({mgr: m, maxBid: predictedMaxBid(m, player)}))
    .sort((a,b) => b.maxBid - a.maxBid);
  const winner = preds[0] || null;
  const second = preds[1] || null;
  let predictedPrice = winner ? Math.max(1, Math.round(winner.maxBid * 0.55)) : 1;
  if (winner && second) {
    predictedPrice = Math.min(winner.maxBid, second.maxBid + Math.max(1, Math.round(second.maxBid*0.04) + 1));
  }
  return {preds, winner, second, predictedPrice};
}

// ============================================================================
// Preseason-only pricing variant, used EXCLUSIVELY by the Strategy panel
// (nominationSuggestions/holdBackSuggestions) before any pick has been logged.
// predictedMaxBid()'s needMult uses a flat 1.2x for "hasn't filled this position
// yet" — true of literally everyone at 0/18, so it inflates every position
// equally and washes out the very historical-priority signal the preseason bait/
// hold logic above is built on (e.g. it made every rival's modeled goalkeeper bid
// come out ABOVE fair value at pick 0, even though 8 of 9 rivals have never
// meaningfully spent on a keeper — see preseasonColdCount). This variant swaps
// that flat multiplier for one scaled by the SAME career pos_mix_career rank
// (1 = historically their top spend priority, 4 = their least), so the Strategy
// panel's own price/gap numbers are consistent with the bait/hold reasoning
// driving it. Deliberately kept separate from predictedMaxBid()/predictedMarket()
// — those stay untouched so the validated 180-pick backtest and the live
// Expected Value/Predicted market numbers shown everywhere else in the app are
// unaffected; this variant is never called once a real pick exists.
// ============================================================================
function preseasonNeedMult(mgr, posKey) {
  const rank = (posMixRank(mgr) || {})[posKey];
  if (!rank) return 1.0; // no career signal on file — neutral
  const table = {1: 1.35, 2: 1.15, 3: 0.95, 4: 0.65};
  return table[rank] !== undefined ? table[rank] : 1.0;
}
function preseasonPredictedMaxBid(mgr, player) {
  const posKey = (player.pos||'M')[0];
  const needMult = preseasonNeedMult(mgr, posKey);
  const rb = remainingBudget(mgr), pl = picksLeft(mgr);
  const hed = hedonicPrice(player, rb, pl);
  const anc = anchorPrice(player);
  const base = anc ? Math.sqrt(anc*hed) : hed;
  const bias = biasMultiplier(mgr, player);
  let predicted = base * bias * needMult * leagueInflationIndex();
  predicted = Math.min(predicted, maxLegalBid(mgr));
  return Math.max(1, Math.round(predicted));
}
function preseasonPredictedMarket(player) {
  const preds = MGR_ORDER.filter(m => m!==USER_MGR && remainingBudget(m) > 0 && picksMade(m) < STATE.rosterSize)
    .map(m => ({mgr: m, maxBid: preseasonPredictedMaxBid(m, player)}))
    .sort((a,b) => b.maxBid - a.maxBid);
  const winner = preds[0] || null;
  const second = preds[1] || null;
  let predictedPrice = winner ? Math.max(1, Math.round(winner.maxBid * 0.55)) : 1;
  if (winner && second) {
    predictedPrice = Math.min(winner.maxBid, second.maxBid + Math.max(1, Math.round(second.maxBid*0.04) + 1));
  }
  return {preds, winner, second, predictedPrice};
}

function verdict(currentBid, fv) {
  if (!currentBid) return {label:'—', cls:'v-range'};
  const ratio = currentBid / fv;
  if (ratio <= 0.85) return {label:'UNDER fair value', cls:'v-under'};
  if (ratio >= 1.20) return {label:'OVER fair value', cls:'v-over'};
  return {label:'IN RANGE', cls:'v-range'};
}

// ============================================================================
// Nomination strategy
// ============================================================================
function availablePlayers() { return Object.values(STATE.pool).filter(p=>p.status==='available'); }

// Expected Value runs ~1.4-1.5x fair value on a typical mid-draft board (bias multipliers
// push most modeled bids up, not down — see the Fair value vs. Expected value writeup in
// Methodology). A FIXED "predicted price <= fair value * 1.1" bar for "value-for-you" was
// set below where the market actually trades almost all the time, so it essentially never
// fired. Comparing against the CURRENT median ratio for that position instead — "cheaper
// than the going rate right now" — makes the signal adaptive to however inflated (or not)
// the room is behaving at this point in the draft, rather than a static number that assumed
// a calmer market than this bias model actually produces.
function positionMarketRatio() {
  const preseason = inPreseasonWindow();
  const byPos = {};
  availablePlayers().forEach(p => {
    const posKey = (p.pos||'M')[0];
    const fv = fairValue(p);
    if (fv < 15) return;
    const mkt = preseason ? preseasonPredictedMarket(p) : predictedMarket(p);
    (byPos[posKey] = byPos[posKey] || []).push(mkt.predictedPrice / fv);
  });
  const median = {};
  POS_ORDER.forEach(k => {
    const arr = (byPos[k] || []).slice().sort((a,b) => a - b);
    median[k] = arr.length ? arr[Math.floor(arr.length / 2)] : 1.2;
  });
  return median;
}

function nominationSuggestions() {
  const euNeed = positionNeed(USER_MGR);
  const posMedianRatio = positionMarketRatio();
  const preseason = inPreseasonWindow();
  const scored = [];
  availablePlayers().forEach(p => {
    const posKey = (p.pos||'M')[0];
    const fv = fairValue(p);
    const mkt = preseason ? preseasonPredictedMarket(p) : predictedMarket(p);
    const ratio = fv > 0 ? mkt.predictedPrice / fv : 1;
    // Before any pick is logged, live picks-left urgency can't fire for anyone
    // (everyone's at 0/18 with a full budget) — use each rival's real career
    // position-spend mix as the "who's going to chase this early" signal instead.
    const urgentRivals = preseason
      ? preseasonHotCount(posKey, USER_MGR)
      : MGR_ORDER.filter(m=>m!==USER_MGR).filter(m => positionNeed(m)[posKey] && positionNeed(m)[posKey].urgent).length;
    const en = euNeed[posKey];
    const euWants = en && !en.full;
    const marketRatio = posMedianRatio[posKey] || 1.2;
    const isValue = ratio <= Math.max(1.1, marketRatio * 0.82);
    if (urgentRivals >= 3 && !(euWants && en.urgent)) {
      scored.push({p, fv, mkt, urgentRivals, tag:'bait', preseason, score: urgentRivals*10 + (fv<60?5:0)});
    } else if (euWants && isValue && fv >= 15) {
      scored.push({p, fv, mkt, urgentRivals, tag:'value-for-you', preseason, score: (marketRatio-ratio)*fv + (en.urgent?20:0)});
    }
  });
  scored.sort((a,b)=>b.score-a.score);
  // Preseason bait scores are FLAT within a position (urgentRivals is a per-manager
  // career-history count, not a live per-player signal, so every forward scores the
  // same as every other forward) — without a cap, one or two "hot" positions would
  // fill the entire list and crowd out everything else. Cap each tag+position combo
  // to its best 4 so the list actually reflects positional spread, live mode is
  // unaffected (its urgentRivals genuinely varies pick-to-pick, so this rarely binds).
  if (preseason) {
    const perGroup = {};
    const capped = [];
    for (const item of scored) {
      const key = item.tag + ':' + (item.p.pos||'M')[0];
      perGroup[key] = (perGroup[key]||0) + 1;
      if (perGroup[key] <= 4) capped.push(item);
    }
    return capped.slice(0,12);
  }
  return scored.slice(0,12);
}

function holdBackSuggestions() {
  const preseason = inPreseasonWindow();
  const scored = [];
  availablePlayers().forEach(p => {
    const posKey = (p.pos||'M')[0];
    const fv = fairValue(p);
    const mkt = preseason ? preseasonPredictedMarket(p) : predictedMarket(p);
    // Same preseason fallback as nominationSuggestions() above: "full" can't be
    // true for anyone before any pick is logged, so use each rival's historically
    // LEAST-prioritized position (their career pos_mix low point) as the signal
    // for "this is realistically going to go cheap early."
    const filledElsewhere = preseason
      ? preseasonColdCount(posKey, USER_MGR)
      : MGR_ORDER.filter(m=>m!==USER_MGR).filter(m => { const n=positionNeed(m)[posKey]; return n && n.full; }).length;
    const gap = fv - mkt.predictedPrice;
    // Preseason fair values/predictions run much smaller in absolute dollars than
    // mid-draft ones (full budgets, no live scarcity pressure yet), so the live
    // mode's fixed $12 gap bar is too strict to ever clear here — use a relative
    // 15%-of-fair-value bar instead, which scales correctly at any price level.
    const gapBar = preseason ? fv * 0.15 : 12;
    if (filledElsewhere >= 5 && gap > gapBar && fv >= 15) scored.push({p, fv, mkt, filledElsewhere, preseason, gap});
  });
  scored.sort((a,b)=>b.gap-a.gap);
  return scored.slice(0,10);
}

// ============================================================================
// Auction actions
// ============================================================================
function nominate(id) {
  const p = STATE.pool[id];
  if (!p || p.status !== 'available') return;
  STATE.current = id;
  renderAll();
}

function sellCurrent(winnerMgr, price) {
  const p = STATE.pool[STATE.current];
  if (!p) return;
  price = Math.max(1, Math.round(price));
  price = Math.min(price, maxLegalBid(winnerMgr));
  p.status = 'sold'; p.soldTo = winnerMgr; p.soldPrice = price;
  STATE.managers[winnerMgr].budgetRemaining -= price;
  STATE.managers[winnerMgr].roster.push({id: p.id, player: p.player, pos: p.pos, price});
  STATE.pickNo += 1;
  STATE.log.unshift({n: STATE.pickNo, id: p.id, player: p.player, pos: p.pos, team: p.team, winner: winnerMgr, price});
  STATE.current = null;
  renderAll();
}

function markUnsold() {
  const p = STATE.pool[STATE.current];
  if (!p) return;
  STATE.current = null;
  renderAll();
}
"""

JS_RENDER = r"""
// ============================================================================
// Rendering
// ============================================================================
function fmtMoney(n) { return '$' + Math.round(n).toLocaleString(); }

// Short-label trait chips with the full explanation as a hover tooltip.
function esc(s) { return (s||'').replace(/"/g,'&quot;'); }
function traitChipsHtml(traits, limit) {
  const list = traits || [];
  const shown = limit ? list.slice(0, limit) : list;
  const html = shown.map(t => `<span class="trait-chip" title="${esc(t.detail)}">${t.label}</span>`).join('');
  const remaining = limit ? list.length - limit : 0;
  const more = remaining > 0 ? `<span class="trait-chip" title="${esc(list.slice(limit).map(t=>t.label+': '+t.detail).join(' | '))}">+${remaining} more</span>` : '';
  return html + more;
}

function renderKpi() {
  const totalSpent = MGR_ORDER.reduce((s,m)=>s + (STATE.budgetStart - remainingBudget(m)), 0);
  const totalRemaining = MGR_ORDER.reduce((s,m)=>s + remainingBudget(m), 0);
  const sold = Object.values(STATE.pool).filter(p=>p.status==='sold').length;
  const euBudget = remainingBudget(USER_MGR);
  const euPicks = picksMade(USER_MGR);
  const tiles = [
    {label:'Picks made', value: STATE.pickNo, sub: sold + ' of ' + Object.keys(STATE.pool).length + ' pool players sold'},
    {label:'League $ spent', value: fmtMoney(totalSpent), sub: fmtMoney(totalRemaining) + ' still in the room'},
    {label:'Your budget left', value: fmtMoney(euBudget), sub: euPicks + '/' + STATE.rosterSize + ' picks made'},
    {label:'Your max legal bid', value: fmtMoney(maxLegalBid(USER_MGR)), sub: picksLeft(USER_MGR) + ' slots left'},
    {label:'On the block', value: STATE.current ? STATE.pool[STATE.current].player : '—', sub: STATE.current ? (STATE.pool[STATE.current].pos) : 'nothing nominated'},
  ];
  document.getElementById('kpiRow').innerHTML = tiles.map(t => `
    <div class="stat-tile"><div class="tile-label">${t.label}</div><div class="tile-value">${t.value}</div><div class="tile-sub">${t.sub}</div></div>
  `).join('');
}

function renderCurrentPlayer() {
  if (!STATE.current) {
    document.getElementById('currentPlayerBody').innerHTML = '<div class="empty-state">Nothing nominated yet — click the + button on a player in the browse list (or a Strategy suggestion) to put them on the block.</div>';
    document.getElementById('marketBody').innerHTML = '<div class="empty-state">Predicted market appears here once a player is on the block.</div>';
    return;
  }
  const p = STATE.pool[STATE.current];
  const fv = fairValue(p);
  const mkt = predictedMarket(p);
  const traits = traitChipsHtml(p.traits);
  const histRows = (p.history||[]).map(h => `<tr><td>${h.season}</td><td>${h.manager}</td><td class="num">$${h.bid}</td><td class="num">${h.fpts!==null?h.fpts:'—'}</td></tr>`).join('');
  document.getElementById('currentPlayerBody').innerHTML = `
    <div class="player-card">
      <div class="pc-name">${p.player}</div>
      <div class="pc-meta">${p.pos} &middot; ${p.team} &middot; proj ${p.proj_points} pts${p.is_drafted_2627 ? ' &middot; drafted 2026-27 by '+p.drafted_by_2627+' for $'+p.drafted_bid_2627 : ''}</div>
      <div>${traits}</div>
      <div style="margin-top:10px; display:flex; gap:18px; align-items:baseline; flex-wrap:wrap;">
        <div><div class="fld-label" style="margin:0;">Fair value</div><div style="font-size:22px;font-weight:700;">${fmtMoney(fv)}</div></div>
        <div><div class="fld-label" style="margin:0;" title="What the market is actually modeled to pay — fair value adjusted for every rival's own behavioral bias and live positional need.">Expected value</div><div style="font-size:22px;font-weight:700;">${fmtMoney(mkt.predictedPrice)}</div></div>
        <div id="verdictWrap"></div>
      </div>
      ${histRows ? `<h3>Auction history</h3><table class="data-table"><thead><tr><th>Season</th><th>Winner</th><th class="num">Bid</th><th class="num">FPts</th></tr></thead><tbody>${histRows}</tbody></table>` : ''}
      <h3>Record the sale</h3>
      <div class="flex-row">
        <select class="sel" id="winnerSelect" style="max-width:220px;">
          ${MGR_ORDER.map(m=>`<option value="${m}">${m}${m===USER_MGR?' (you)':''}</option>`).join('')}
        </select>
        <input class="text-input" id="priceInput" type="number" min="1" style="max-width:110px;" placeholder="Price $">
        <button class="btn primary" id="sellBtn" type="button">Sold</button>
        <button class="btn" id="unsoldBtn" type="button">Clear / unsold</button>
      </div>
    </div>
  `;
  document.getElementById('priceInput').addEventListener('input', updateVerdict);
  document.getElementById('sellBtn').addEventListener('click', () => {
    const w = document.getElementById('winnerSelect').value;
    const price = parseFloat(document.getElementById('priceInput').value) || 1;
    sellCurrent(w, price);
  });
  document.getElementById('unsoldBtn').addEventListener('click', markUnsold);
  updateVerdict();
  renderMarket(p, fv, mkt);
}

function updateVerdict() {
  if (!STATE.current) return;
  const p = STATE.pool[STATE.current];
  const fv = fairValue(p);
  const bid = parseFloat((document.getElementById('priceInput')||{}).value) || 0;
  const v = verdict(bid, fv);
  document.getElementById('verdictWrap').innerHTML = `<span class="verdict-badge ${v.cls}">${v.label}</span>`;
}

function renderMarket(p, fv, mkt) {
  mkt = mkt || predictedMarket(p);
  const rows = mkt.preds.map(pr => {
    const need = positionNeed(pr.mgr)[(p.pos||'M')[0]];
    const needTag = need ? (need.urgent ? '<span class="pos-pill urgent">urgent need</span>' : (need.full ? '<span class="pos-pill">position full</span>' : '')) : '';
    const isWinner = mkt.winner && pr.mgr === mkt.winner.mgr;
    return `<tr class="${isWinner?'eu-row':''}">
      <td>${pr.mgr}${pr.mgr===USER_MGR?' (you)':''}</td>
      <td class="num">${fmtMoney(remainingBudget(pr.mgr))}</td>
      <td>${needTag}</td>
      <td class="num" style="font-weight:${isWinner?'700':'400'}">${fmtMoney(pr.maxBid)}</td>
    </tr>`;
  }).join('');
  document.getElementById('marketBody').innerHTML = `
    <div class="stat-tile" style="margin-bottom:10px;">
      <div class="tile-label">Predicted winner &amp; price</div>
      <div class="tile-value">${mkt.winner ? mkt.winner.mgr : '—'} ${mkt.winner?('@ '+fmtMoney(mkt.predictedPrice)):''}</div>
      <div class="tile-sub">2nd-highest modeled bidder ${mkt.second ? (mkt.second.mgr+' @ '+fmtMoney(mkt.second.maxBid)) : 'n/a'}</div>
    </div>
    <table class="data-table">
      <thead><tr><th>Manager</th><th class="num">Budget left</th><th>Need</th><th class="num">Modeled max bid</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

// ============================================================================
// Browse & nominate list — replaces the old type-to-search autocomplete with an
// always-visible, filterable/sortable list of every available player, each with
// its own + button, plus inline points/fair-value/traits so you can judge a
// nomination without clicking into it first.
// ============================================================================
let browseState = {query:'', pos:'ALL', sort:'points_desc', limit:40};

function renderBrowseList() {
  let list = availablePlayers();
  if (browseState.pos !== 'ALL') list = list.filter(p => (p.pos||'').startsWith(browseState.pos));
  if (browseState.query) {
    const qWords = normName(browseState.query).split(' ').filter(Boolean);
    list = list.filter(p => { const np = normName(p.player + ' ' + (p.team||'')); return qWords.every(w => np.includes(w)); });
  }
  const withFv = list.map(p => { const fv = fairValue(p); return {p, fv, ev: predictedMarket(p).predictedPrice}; });
  withFv.sort((a,b) => {
    switch (browseState.sort) {
      case 'fv_desc': return b.fv - a.fv;
      case 'fv_asc': return a.fv - b.fv;
      case 'ev_desc': return b.ev - a.ev;
      case 'ev_asc': return a.ev - b.ev;
      case 'name': return a.p.player.localeCompare(b.p.player);
      default: return b.p.proj_points - a.p.proj_points;
    }
  });
  const total = withFv.length;
  const shown = withFv.slice(0, browseState.limit);
  const listEl = document.getElementById('browseList');
  listEl.innerHTML = shown.length ? shown.map(({p, fv, ev}) => {
    return `<div class="browse-row" data-id="${p.id}">
      <div class="browse-row-main">
        <button class="btn primary browseNomBtn" data-id="${p.id}" type="button" title="Nominate ${p.player}">+</button>
        <div class="browse-row-info">
          <div class="browse-row-name">${p.player}<span class="browse-row-meta">${p.pos} &middot; ${p.team}</span></div>
          <div class="browse-row-traits">${traitChipsHtml(p.traits)}</div>
        </div>
        <div class="browse-row-stats">
          <div><div class="fld-label">Proj pts</div><div style="font-weight:700;">${p.proj_points}</div></div>
          <div><div class="fld-label">Fair value</div><div style="font-weight:700;">${fmtMoney(fv)}</div></div>
          <div><div class="fld-label">Expected value</div><div style="font-weight:700;">${fmtMoney(ev)}</div></div>
        </div>
      </div>
    </div>`;
  }).join('') : '<div class="empty-state">No players match this filter.</div>';

  const moreBtn = document.getElementById('browseMoreBtn');
  const remaining = total - browseState.limit;
  moreBtn.style.display = remaining > 0 ? 'inline-block' : 'none';
  moreBtn.textContent = `Show more (${remaining} more match)`;

  listEl.querySelectorAll('.browseNomBtn').forEach(btn => btn.addEventListener('click', () => {
    nominate(btn.dataset.id);
    const target = document.getElementById('currentPlayerCard');
    if (target) target.scrollIntoView({behavior:'smooth', block:'nearest'});
  }));
}

function renderStrategy() {
  // Display-only cap: show the best 3 in each card so the panel keeps its original
  // compact footprint (the full scored lists — up to 12 noms / 10 holds — are still
  // computed and sorted best-first above, just not all rendered). Purely a card-height
  // fix, no change to what counts as a suggestion or how it's ranked.
  const DISPLAY_CAP = 3;
  const allNoms = nominationSuggestions();
  const allHolds = holdBackSuggestions();
  const noms = allNoms.slice(0, DISPLAY_CAP);
  const holds = allHolds.slice(0, DISPLAY_CAP);
  const preseasonActive = inPreseasonWindow();
  const picksSoFar = totalPicksMadeLeague();
  const preNote = preseasonActive ? `<div class="note" style="margin-bottom:8px;">Early in the draft (${picksSoFar} of 180 picks logged), so these are based on each rival's real career position-spend history rather than live picks-left urgency &mdash; live urgency doesn't have enough to go on until roughly pick ${PRESEASON_WINDOW_PICKS}. This switches over to live in-draft signal automatically as the board fills in, position by position.</div>` : '';
  const nomMore = allNoms.length > noms.length ? `<div class="card-sub" style="margin-top:6px;">+${allNoms.length - noms.length} more on the board &mdash; expand Browse &amp; Nominate to see the rest.</div>` : '';
  const nomHtml = noms.length ? preNote + `<table class="data-table"><thead><tr><th>Player</th><th>Pos</th><th>Tag</th><th class="num">Fair value</th><th class="num">Expected value</th><th></th></tr></thead><tbody>
    ${noms.map(x => `<tr><td>${x.p.player}</td><td>${x.p.pos}</td><td>${x.tag==='bait'?('⚔️ bait — '+x.urgentRivals+(x.preseason?' rivals have historically prioritized this position early':' rivals urgently need this position')):'✅ value for you'}</td>
      <td class="num">${fmtMoney(x.fv)}</td><td class="num">${fmtMoney(x.mkt.predictedPrice)}</td>
      <td><button class="btn small nomFromList" data-id="${x.p.id}">Nominate</button></td></tr>`).join('')}
  </tbody></table>${nomMore}` : '<div class="empty-state">No standout suggestions right now — check back as the board fills in.</div>';
  document.getElementById('suggestNom').innerHTML = nomHtml;

  const holdMore = allHolds.length > holds.length ? `<div class="card-sub" style="margin-top:6px;">+${allHolds.length - holds.length} more &mdash; check Browse &amp; Nominate for the full board.</div>` : '';
  const holdHtml = holds.length ? preNote + `<table class="data-table"><thead><tr><th>Player</th><th>Pos</th><th class="num">Fair value</th><th class="num">Expected value now</th><th>Why hold</th></tr></thead><tbody>
    ${holds.map(x => `<tr><td>${x.p.player}</td><td>${x.p.pos}</td><td class="num">${fmtMoney(x.fv)}</td><td class="num">${fmtMoney(x.mkt.predictedPrice)}</td>
      <td>${x.preseason ? (x.filledElsewhere+' of 9 rivals have historically neglected this position &mdash; expect it to go cheap early') : (x.filledElsewhere+' of 9 rivals already full at this position — little competition left')}</td></tr>`).join('')}
  </tbody></table>${holdMore}` : '<div class="empty-state">No clear "wait it out" candidates yet.</div>';
  document.getElementById('suggestHold').innerHTML = holdHtml;

  document.querySelectorAll('.nomFromList').forEach(btn => btn.addEventListener('click', () => {
    nominate(btn.dataset.id);
    const target = document.getElementById('currentPlayerCard');
    if (target) target.scrollIntoView({behavior:'smooth', block:'start'});
  }));
}

function renderSquads() {
  const posGaps = {G:0,D:0,M:0,F:0};
  MGR_ORDER.forEach(m => { const n = positionNeed(m); POS_ORDER.forEach(p => { if (n[p].urgent) posGaps[p]++; }); });
  const gapMsgs = POS_ORDER.filter(p=>posGaps[p]>0).map(p => `<b>${posGaps[p]}</b> manager${posGaps[p]>1?'s':''} urgently short at <b>${p}</b>`);
  document.getElementById('marketGapsNote').innerHTML = gapMsgs.length
    ? `<div class="note">Market pressure right now: ${gapMsgs.join(' &middot; ')}. Positions with no urgent shorts are where the bargains are.</div>`
    : '<div class="note">No urgent positional shortages league-wide yet.</div>';

  document.getElementById('squadGrid').innerHTML = MGR_ORDER.map(m => {
    const need = positionNeed(m);
    const isEU = m===USER_MGR;
    const prof = DATA.manager_profiles[m] || {};
    const pills = POS_ORDER.map(p => {
      const n = need[p];
      const cls = n.urgent ? 'urgent' : (n.short>0 ? 'short' : '');
      return `<span class="pos-pill ${cls}">${p} ${n.count}/${n.min}-${n.max}</span>`;
    }).join('');
    return `<div class="mgr-card ${isEU?'is-eu':''}">
      <div class="mgr-name"><span>${m}${isEU?' (you)':''}</span><span class="mgr-budget">${fmtMoney(remainingBudget(m))}</span></div>
      <div class="mgr-archetype">${prof.archetype||''} &middot; ${picksLeft(m)} picks left</div>
      <div class="pos-pill-row">${pills}</div>
    </div>`;
  }).join('');
}

function renderManagers() {
  document.getElementById('managerEditors').innerHTML = MGR_ORDER.map(m => {
    const prof = DATA.manager_profiles[m] || {};
    const st = STATE.managers[m];
    const isEU = m===USER_MGR;
    const starVal = (st.bias.starOverride===null || st.bias.starOverride===undefined) ? '' : String(st.bias.starOverride);
    const valVal = (st.bias.valueOverride===null || st.bias.valueOverride===undefined) ? '' : String(st.bias.valueOverride);
    const sel = (v, cur) => v===cur ? ' selected' : '';
    return `<div class="mgr-card ${isEU?'is-eu':''}" style="margin-bottom:12px;">
      <div class="mgr-name"><span>${m}${isEU?' (you)':''}</span><span class="mgr-budget">${fmtMoney(remainingBudget(m))} left</span></div>
      <div class="mgr-archetype">${prof.archetype||''} &middot; sim win rate ${prof.sim_win_pct||'—'}% &middot; fair-value net (last auction) ${prof.fair_value_v3_net!=null?fmtMoney(prof.fair_value_v3_net):'—'}</div>
      <div style="font-size:12px; color:var(--text-secondary); line-height:1.5; margin:6px 0;">${prof.bias_text||''}</div>
      <div style="font-size:11.5px; color:var(--text-muted); font-style:italic;">Bait tactic: ${prof.bait_tactic||''}</div>
      <div>${(prof.favorite_clubs||[]).map(c=>`<span class="trait-chip">${c.club} (${c.pct_of_spend}% of spend)</span>`).join('')}${(st.bias.extraFavClubs||[]).map(c=>`<span class="trait-chip">${c} (added)</span>`).join('')}</div>
      <div>${(prof.favorite_players||[]).slice(0,5).map(pl=>`<span class="trait-chip">${pl}</span>`).join('')}</div>
      ${isEU ? '<div style="font-size:11px; color:var(--text-muted); font-style:italic; margin:4px 0 6px;">Expected Value only models rivals, never you (that\'s the whole point &mdash; you decide your own bids live). These fields don\'t change any prediction; they\'re here as a scratchpad if you want to note your own tendencies or plan a strategy.</div>' : ''}
      <label class="fld-label">${isEU ? 'Your notes (reference only — see above)' : 'Your own read (free text — feeds the bid model, e.g. "will overpay for Bruno/Haaland/Saka", "underpays on defenders", "likes Man United/Chelsea")'}</label>
      <textarea class="text-area" data-mgr="${m}" data-field="customNotes">${st.bias.customNotes||''}</textarea>
      <label class="fld-label" style="margin-top:6px;">Extra club bias (comma-separated 3-letter codes, e.g. "MUN, ARS" — ${isEU ? 'reference only' : 'adds to their pre-seeded favorite clubs above, feeds the bid model the same way'})</label>
      <input type="text" class="text-input clubBiasInput" style="width:100%;" data-mgr="${m}" value="${(st.bias.extraFavClubs||[]).join(', ')}" placeholder="e.g. MUN, ARS, LIV" />
      <div class="flex-row" style="margin-top:6px;">
        <label class="fld-label" style="margin:0;">Star-chasing bias override</label>
        <select class="sel biasSel" data-mgr="${m}" data-field="starOverride" style="max-width:160px;">
          <option value=""${sel('',starVal)}>(auto: ${prof.bias_sliders.star_premium})</option>
          <option value="0"${sel('0',starVal)}>Never chases stars</option>
          <option value="0.3"${sel('0.3',starVal)}>Mild</option>
          <option value="0.6"${sel('0.6',starVal)}>Moderate</option>
          <option value="1"${sel('1',starVal)}>Always overpays for names</option>
        </select>
        <label class="fld-label" style="margin:0;">Value-hunting bias override</label>
        <select class="sel biasSel" data-mgr="${m}" data-field="valueOverride" style="max-width:160px;">
          <option value=""${sel('',valVal)}>(auto: ${prof.bias_sliders.value_hunter})</option>
          <option value="0"${sel('0',valVal)}>Never underpays</option>
          <option value="0.3"${sel('0.3',valVal)}>Mild</option>
          <option value="0.6"${sel('0.6',valVal)}>Moderate</option>
          <option value="1"${sel('1',valVal)}>Always hunts bargains</option>
        </select>
      </div>
    </div>`;
  }).join('');
  document.querySelectorAll('#managerEditors textarea').forEach(ta => ta.addEventListener('input', e => {
    STATE.managers[e.target.dataset.mgr].bias.customNotes = e.target.value;
  }));
  document.querySelectorAll('#managerEditors .clubBiasInput').forEach(inp => inp.addEventListener('input', e => {
    const clubs = e.target.value.split(',').map(s => s.trim().toUpperCase()).filter(Boolean);
    STATE.managers[e.target.dataset.mgr].bias.extraFavClubs = clubs;
  }));
  document.querySelectorAll('#managerEditors .biasSel').forEach(sel => sel.addEventListener('change', e => {
    const v = e.target.value === '' ? null : parseFloat(e.target.value);
    STATE.managers[e.target.dataset.mgr].bias[e.target.dataset.field] = v;
    renderAll();
  }));
}

function renderLog() {
  if (!STATE.log.length) { document.getElementById('logTable').innerHTML = '<div class="empty-state">No picks recorded yet.</div>'; return; }
  const rows = STATE.log.map(l => `<tr class="${l.winner===USER_MGR?'eu-row':''}"><td class="num">${l.n}</td><td>${l.player}</td><td>${l.pos}</td><td>${l.team}</td><td>${l.winner}</td><td class="num">${fmtMoney(l.price)}</td></tr>`).join('');
  document.getElementById('logTable').innerHTML = `<table class="data-table"><thead><tr><th class="num">#</th><th>Player</th><th>Pos</th><th>Team</th><th>Winner</th><th class="num">Price</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function renderMethod() {
  document.getElementById('methodBody').innerHTML = `
    <h3>What this is</h3>
    <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">A side-by-side co-pilot for the live auction &mdash; you (or someone) types in each nomination and winning price by hand as the real auction happens elsewhere; this tool has no live connection to Fantrax. It ships pre-loaded with the current 2026-27 pool (498 players &mdash; 180 drafted plus 318 free agents, after purging stale free-agent-pool entries not in the live 2026-27 Fantrax universe) so you can practice/replay before the next real auction, and can ingest a fresh raw player-list CSV (same 11-column Fantrax export format) for a future season via "Load new-season CSV".</p>
    <h3>Fair value</h3>
    <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">Same hybrid model as this project's fair-value v3 pass: a geometric-mean blend of (a) this exact player's own prior auction price in this league, adjusted for how their output has moved since, and (b) a curve fit per position directly against real historical bids as a function of projected points and how much budget/roster room a bidder has left. Re-evaluated live using the CURRENT auction's average remaining budget across active managers, not a fixed post-hoc number, then scaled by a league-wide inflation index &mdash; total dollars still in the room &divide; total roster slots still to fill, compared against the season-opening $/slot ratio. This is separate from (and on top of) each rival's own individual budget already feeding their modeled bid: it's the aggregate "how flush is the WHOLE room right now" signal, which pushes every price up when lots of managers are still sitting on cash chasing a shrinking pool, and down once budgets are mostly spent. Tuned against the real 180-pick 2026-27 backtest &mdash; cut mean price-prediction error from $23.60 to $20.90 with zero cost to winner-pick accuracy.</p>
    <h3>Fair value vs. Expected value</h3>
    <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);"><b>Fair value</b> is the neutral, model-only price &mdash; what this player is objectively worth given the anchor+hedonic blend above, with no opinion about who's bidding. <b>Expected value</b> is what the market is actually modeled to pay for him <i>in this room, with these 10 managers</i>: for each rival, a modeled max bid = fair value (using THAT manager's own live remaining budget/picks-left) &times; a bias multiplier (their historical star-chasing/value-hunting tendency, favorite-club match, favorite/repeat-player match, and any free-text notes you add) &times; a positional-need multiplier (urgent short = pay up; position already full = little interest), clamped to what they can legally bid. The predicted winner is the highest modeled bidder; expected value follows standard English-auction logic &mdash; just above the 2nd-highest modeled bid. When expected value sits well above fair value, the room's biases are inflating the price beyond what the player is objectively worth (a name to let rivals fight over); when it sits below, the room isn't pricing him up and there's room to get him for less than he's worth.</p>
    <h3>Traits</h3>
    <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">Grounded in <b>real per-player counting stats</b> (goals, assists, key passes, shots on target, tackles won, interceptions, clearances, aerials won, big chances missed, discipline, and for keepers: saves, goals against, clean sheets, high claims, penalty saves) pulled from actual Fantrax stat exports for the 2024-25 and 2025-26 seasons, recency-weighted 70/30 toward the more recent season, and expressed as within-position percentiles so "high" means high <i>relative to his position peers</i>, not just a big raw number. Each chip is a short label (e.g. "Excellent Dual Threat") &mdash; hover over one to see the full explanation and underlying numbers. This covers 160 of the 180 players actually drafted in the real 2026-27 auction (89%) and 366 of the full 498-player pool overall &mdash; where a player has no usable real-stat sample (fewer than 5 games recorded, or simply missing from the source export &mdash; e.g. Ronald Araujo, the highest-projected player in this pool with no real-stat coverage, drafted by Grey Wardens), traits fall back to the old position-based proxy and are explicitly labeled "Proxy Read" so you always know which kind of tag you're looking at. Feed a fresher stat export through the same pipeline next season to keep this current.</p>
    <h3>Squad vulnerability &amp; nomination strategy</h3>
    <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">League roster rules assumed: 18-man roster, starting XI needs 1 GK, 3-5 D, 3-5 M, 1-3 F. A manager is "urgent" at a position when they're still short of the minimum and running out of picks to fix it &mdash; that's when they overpay. "Bait" suggestions are players at a position 3+ rivals urgently need, that you don't need yourself &mdash; nominate them and let rivals bid each other up. "Hold back" suggestions are players at a position most rivals have already filled &mdash; wait, since competition (and price) should fall. <b>Before the first pick of this auction is logged</b>, the live urgency/full signal above can't fire for anyone yet (everyone starts at 0/18 with a full budget), so both suggestion lists instead fall back to each rival's real career position-spend mix from this project's full behavioral analysis &mdash; a manager who has historically put most of their money into forwards is flagged as likely to chase forwards again, and a position every rival has historically neglected (goalkeepers, almost always) is flagged to hold. The moment the first pick is logged, this switches over to the live signal automatically, and stays there for the rest of the draft.</p>
    <h3>State &amp; persistence</h3>
    <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">Everything lives in this browser tab's memory only (no cloud sync, no local storage) &mdash; use Export/Import to save progress or move between devices. Reset auction clears all picks/budgets but keeps your manager-profile edits.</p>
    <h3>v1 caveats, please read before trusting this at the table</h3>
    <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">This is a first pass. The bias multipliers, need multipliers, and "bait"/"hold" thresholds are reasoned but not statistically fit &mdash; they're tunable constants in the code, not learned parameters. Sanity-check its calls against your own read of the room, especially early in the auction when there's no live data yet to calibrate against. Use the Manager Profiles tab to correct anything that doesn't match what you're seeing live.</p>
  `;
}

function renderAll() {
  renderKpi();
  renderCurrentPlayer();
  renderBrowseList();
  renderStrategy();
  renderSquads();
  renderManagers();
  renderLog();
  renderMethod();
}
"""

JS_WIRING = r"""
// ============================================================================
// CSV import (new season raw player list, same 11-col Fantrax format)
// ============================================================================
function parseCSV(text) {
  const rows = [];
  let row = [], field = '', inQuotes = false;
  for (let i=0;i<text.length;i++) {
    const c = text[i];
    if (inQuotes) {
      if (c === '"') { if (text[i+1] === '"') { field+='"'; i++; } else inQuotes = false; }
      else field += c;
    } else {
      if (c === '"') inQuotes = true;
      else if (c === ',') { row.push(field); field=''; }
      else if (c === '\n') { row.push(field); field=''; rows.push(row); row=[]; }
      else if (c === '\r') { /* skip */ }
      else field += c;
    }
  }
  if (field.length || row.length) { row.push(field); rows.push(row); }
  return rows.filter(r => r.length>1);
}

// Short-label trait chips: a scannable label plus a longer detail sentence
// (shown on hover) — mirrors build_app_data_bundle.py's tag()/intensity().
function intensityJS(pct) {
  if (pct >= 0.93) return 'Elite ';
  if (pct >= 0.80) return 'Excellent ';
  if (pct >= 0.65) return 'Strong ';
  return '';
}
function tagJS(label, detail) { return {label, detail}; }

// Real per-player stat trait tags — same logic as the Python-side build for the
// embedded default pool, ported here so a freshly-imported future-season CSV
// (which only ever carries plain FPts, not stat splits) still gets real-stat-based
// traits by looking the player up in the embedded, PlayerID-keyed real_stats_lookup
// "market memory" (built once from a real Fantrax stat export, reused forever).
function realStatTagsJS(id, pos) {
  const prof = (DATA.real_stats_lookup || {})[id];
  if (!prof || prof.rates.gp < 5) return null;
  const r = prof.rates, p = prof.pct, tags = [];

  if (prof.kind === 'gk') {
    if ((p.sv_pg||0) >= 0.75) tags.push(tagJS(`${intensityJS(p.sv_pg)}Shot-Stopper`, `Faces and saves a high shot volume (${r.sv_pg.toFixed(1)} saves/game, top ${Math.round((1-p.sv_pg)*100)}% at his position)`));
    if ((p.cs_rate||0) >= 0.75) tags.push(tagJS('Clean Sheet Specialist', `Keeps a clean sheet in ${Math.round(r.cs_rate*100)}% of games played, well above average for a keeper`));
    if ((p.ga_pg!==undefined?p.ga_pg:1) <= 0.25) tags.push(tagJS('Concedes Sparingly', `Only ${r.ga_pg.toFixed(2)} goals against/game, among the tightest defenses to play behind`));
    if ((p.hcs_pg||0) >= 0.80) tags.push(tagJS(`${intensityJS(p.hcs_pg)}Box Command`, `High claims rate (${r.hcs_pg.toFixed(1)}/game)`));
    if ((r.pks_total||0) >= 2) tags.push(tagJS('Penalty Stopper', `Has saved ${r.pks_total} penalties across the sample`));
    if ((p.cards_pg||0) >= 0.90) tags.push(tagJS('Card Risk', 'Books at an above-average rate for a keeper'));
    if ((p.save_pct||0) >= 0.80) tags.push(tagJS(`${intensityJS(p.save_pct)}Save Rate`, `Stops ${Math.round(r.save_pct*100)}% of shots faced — high quality regardless of how busy his defense keeps him`));
    if ((p.sm_pg||0) >= 0.85) tags.push(tagJS(`${intensityJS(p.sm_pg)}Sweeper Keeper`, `Rushes out to smother/claim through-balls more than most keepers (${r.sm_pg.toFixed(1)}/game) — a proactive, high-line style`));
    if (prof.trend) {
      if (prof.trend.ratio >= 1.4) tags.push(tagJS('Trending Up', `Save rate has climbed from ${Math.round(prof.trend.prior_rate*100)}% to ${Math.round(prof.trend.recent_rate*100)}% season over season`));
      else if (prof.trend.ratio <= 0.7) tags.push(tagJS('Cooling Off', `Save rate has dropped from ${Math.round(prof.trend.prior_rate*100)}% to ${Math.round(prof.trend.recent_rate*100)}% season over season`));
    }
    return tags;
  }

  const gPct = p.goals_pg||0, aPct = p.assists_pg||0;
  const sampleNote = `${r.goals_total}g / ${r.assists_total}a over the sample`;
  if (gPct - aPct >= 0.15 && gPct >= 0.65) tags.push(tagJS(`${intensityJS(gPct)}Goal-Heavy`, `Scoring rate stands out more than his creative output (${sampleNote})`));
  else if (aPct - gPct >= 0.15 && aPct >= 0.65) tags.push(tagJS(`${intensityJS(aPct)}Playmaker`, `Creative output (assists/key passes) stands out more than his scoring rate (${sampleNote})`));
  else if (gPct >= 0.60 && aPct >= 0.60) tags.push(tagJS(`${intensityJS(Math.min(gPct,aPct))}Dual Threat`, `Goals and assists both well above average for his position (${sampleNote})`));

  if ((p.bcm_pg||0) >= 0.85) tags.push(tagJS('Wasteful Finisher', 'Misses more big chances than most at his position'));
  if ((p.sot_pg||0) >= 0.88) tags.push(tagJS(`${intensityJS(p.sot_pg)}Shot Volume`, 'One of the most shot-happy players at his position'));
  if ((p.def_actions_pg||0) >= 0.80) {
    const dactDesc = pos.startsWith('F') ? 'combined tackles/interceptions' : 'combined tackles/interceptions/clearances';
    tags.push(tagJS(`${intensityJS(p.def_actions_pg)}Defensive Actions`, `Leads his position in ${dactDesc} (${r.def_actions_pg.toFixed(1)}/game)`));
  }
  if (pos.startsWith('D') && (p.cs_rate||0) >= 0.75) tags.push(tagJS('Clean Sheet Master', `On the pitch for a clean sheet in ${Math.round(r.cs_rate*100)}% of his games`));
  if ((p.aer_pg||0) >= 0.85) tags.push(tagJS(`${intensityJS(p.aer_pg)}Aerial Threat`, 'Wins the ball in the air at an elite rate for his position'));
  if ((p.cards_pg||0) >= 0.88) tags.push(tagJS('Card Risk', 'Books at an above-average rate for his position'));

  if ((p.kp_pg||0) >= 0.85) tags.push(tagJS(`${intensityJS(p.kp_pg)}Chance Creator`, `High key-pass volume for his position (${r.kp_pg.toFixed(1)}/game), regardless of whether teammates finished them`));
  if ((p.dis_pg||0) >= 0.85) tags.push(tagJS('Turnover Prone', `Loses possession more than most at his position (${r.dis_pg.toFixed(1)} dispossessions/game) — high-usage, high-risk profile`));

  const tkwPct = p.tkw_pg||0, intPct = p.int_pg||0;
  if (tkwPct - intPct >= 0.15 && tkwPct >= 0.75) tags.push(tagJS(`${intensityJS(tkwPct)}Ball-Winner`, `Wins the ball through tackles more than reading passing lanes (${r.tkw_pg.toFixed(1)} tackles/game) — an aggressive, front-foot defensive profile`));
  else if (intPct - tkwPct >= 0.15 && intPct >= 0.75) tags.push(tagJS(`${intensityJS(intPct)}Reads The Game`, `High interception rate relative to tackles (${r.int_pg.toFixed(1)}/game) — anticipates and cuts out play rather than committing to challenges`));

  if (pos.startsWith('D') && (p.clr_pg||0) >= 0.85) tags.push(tagJS(`${intensityJS(p.clr_pg)}Last-Ditch Defender`, `Clears the ball at an elite rate for his position (${r.clr_pg.toFixed(1)}/game) — a covering, last-man profile`));

  if (prof.trend) {
    if (prof.trend.ratio >= 1.4) tags.push(tagJS('Trending Up', `Goal+assist rate has jumped from ${prof.trend.prior_rate.toFixed(2)}/game to ${prof.trend.recent_rate.toFixed(2)}/game season over season`));
    else if (prof.trend.ratio <= 0.65) tags.push(tagJS('Cooling Off', `Goal+assist rate has dropped from ${prof.trend.prior_rate.toFixed(2)}/game to ${prof.trend.recent_rate.toFixed(2)}/game season over season`));
  }
  return tags;
}

function traitsForNewPlayer(id, pos, projPoints, allSamePos, history, priced) {
  const tags = [];
  const sorted = allSamePos.slice().sort((a,b)=>a-b);
  const pct = sorted.length ? sorted.filter(v=>v<=projPoints).length / sorted.length : 0.5;

  const realTags = realStatTagsJS(id, pos);
  if (realTags !== null) {
    tags.push(...realTags);
    if (!realTags.length) tags.push(tagJS('Balanced Profile', 'Real stats on file, but no standout statistical trait for his position'));
  } else {
    tags.push(tagJS('Proxy Read', 'No real per-player stat sample on file for this player — trait inferred from position/projection instead'));
    if (pos.startsWith('G')) tags.push(tagJS('Shot-Stopper', 'Clean sheets & saves likely drive most points'));
    else if (pos.startsWith('D')) {
      if (pct>=0.75) tags.push(tagJS('Defensive Rock', 'High FP/G for the position, clean sheets/defensive actions likely doing the work'));
      else if (pct<=0.35) tags.push(tagJS('Depth Defender', 'Lower FP/G within position, likely a squad/rotation option'));
    } else if (pos.startsWith('F')) {
      tags.push(tagJS('Attacking Spearhead', 'Goal-return driven by position'));
      if (pct>=0.85) tags.push(tagJS('Elite Scoring Threat', 'Top 15% of forwards by projection'));
    }
    if (pos.includes('M')) {
      if (pct>=0.75) tags.push(tagJS('Creative Midfielder', 'Likely goal+assist driven'));
      else tags.push(tagJS('Two-Way Midfielder', 'Blended attacking/defensive profile'));
    }
  }

  if (pct>=0.90) tags.push(tagJS('Positional Scarcity', 'Top 10% of position by projection'));
  if (pos.includes(',')) tags.push(tagJS('Multi-Position', 'Qualifies at multiple positions'));
  if (priced && priced.length) {
    const last = priced[priced.length-1];
    tags.push(tagJS('Known Quantity', `Previously auctioned, delivering a ${last.fpts}-pt season (${last.season}) — not a first-time unknown`));
  } else if (history && history.length) {
    tags.push(tagJS('Unproven', 'Drafted before but never delivered a real season — price history is unreliable'));
  } else {
    tags.push(tagJS('No Auction History', 'Projection-only read'));
  }
  return tags;
}

function loadNewSeasonCSV(text) {
  const rows = parseCSV(text);
  const header = rows[0].map(h=>h.trim());
  const idx = {};
  header.forEach((h,i)=>idx[h]=i);
  const need = ['ID','Player','Team','Position','FPts'];
  if (!need.every(n => idx[n]!==undefined)) {
    alert('CSV missing expected columns (ID, Player, Team, Position, FPts). Got: ' + header.join(', '));
    return;
  }
  const parsed = rows.slice(1).map(r => ({
    id: (r[idx['ID']]||'').replace(/\*/g,'').trim(),
    player: r[idx['Player']],
    team: r[idx['Team']],
    pos: r[idx['Position']],
    proj_points: parseFloat(r[idx['FPts']]) || 0,
  })).filter(p => p.id && p.player);

  const byPos = {};
  parsed.forEach(p => { const k=(p.pos||'M')[0]; (byPos[k]=byPos[k]||[]).push(p.proj_points); });

  const players = parsed.map(p => {
    const hist = (DATA.historical_price_lookup && DATA.historical_price_lookup[p.id]) || null;
    // fall back: look up anchor via the embedded default pool's players[] history field (already keyed by id)
    const existing = DATA.players.find(x => x.id === p.id);
    const history = existing ? existing.history : [];
    const priced = history.filter(h => h.fpts && h.fpts > 10);
    let anchor = null;
    if (priced.length) {
      const recent = priced[priced.length-1];
      const prior = priced.length>1 ? priced[priced.length-2] : null;
      const baseline = prior ? 0.7*recent.fpts + 0.3*prior.fpts : recent.fpts;
      const ratio = Math.max(0.6, Math.min(1.8, baseline>0 ? p.proj_points/baseline : 1));
      anchor = Math.round(recent.bid * ratio * 10)/10;
    }
    return {
      id: p.id, player: p.player, team: p.team, pos: p.pos, proj_points: p.proj_points,
      v2_points: null, is_drafted_2627: false, drafted_by_2627: null, drafted_bid_2627: null,
      anchor_price: anchor, history: history,
      traits: traitsForNewPlayer(p.id, p.pos||'M', p.proj_points, byPos[(p.pos||'M')[0]]||[], history, priced),
      n_managers_targeted_history: 0,
    };
  });

  STATE.pool = poolFromPlayers(players);
  STATE.current = null;
  renderAll();
  alert('Loaded ' + players.length + ' players from the new CSV. Budgets/rosters were kept as-is — use Reset auction if you want a clean slate too.');
}

// ============================================================================
// Export / import / reset
// ============================================================================
function exportState() {
  const blob = new Blob([JSON.stringify(STATE, null, 0)], {type:'application/json'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = 'kbp_auction_state_' + (new Date().toISOString().slice(0,19).replace(/[:T]/g,'-')) + '.json';
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function importStateFile(file) {
  const reader = new FileReader();
  reader.onload = e => {
    try {
      const loaded = JSON.parse(e.target.result);
      STATE = loaded;
      renderAll();
    } catch (err) { alert('Could not read that file as a saved auction state: ' + err.message); }
  };
  reader.readAsText(file);
}

// ============================================================================
// Event wiring
// ============================================================================
document.getElementById('browseSearch').addEventListener('input', e => { browseState.query = e.target.value; browseState.limit = 40; renderBrowseList(); });
document.getElementById('browseSort').addEventListener('change', e => { browseState.sort = e.target.value; renderBrowseList(); });
document.getElementById('browseMoreBtn').addEventListener('click', () => { browseState.limit += 60; renderBrowseList(); });
document.getElementById('posFilterChips').addEventListener('click', e => {
  const btn = e.target.closest('.chip-btn');
  if (!btn) return;
  document.querySelectorAll('#posFilterChips .chip-btn').forEach(b => b.classList.remove('on'));
  btn.classList.add('on');
  browseState.pos = btn.dataset.pos;
  browseState.limit = 40;
  renderBrowseList();
});

document.getElementById('exportBtn').addEventListener('click', exportState);
document.getElementById('importState').addEventListener('change', e => { if (e.target.files[0]) importStateFile(e.target.files[0]); e.target.value=''; });
document.getElementById('loadCsvBtn').addEventListener('click', () => document.getElementById('csvFile').click());
document.getElementById('csvFile').addEventListener('change', e => {
  const f = e.target.files[0];
  if (!f) return;
  const reader = new FileReader();
  reader.onload = ev => loadNewSeasonCSV(ev.target.result);
  reader.readAsText(f);
  e.target.value = '';
});
document.getElementById('resetBtn').addEventListener('click', () => {
  if (!confirm('Reset the whole auction? Budgets, rosters and the log will be cleared. Manager profile edits are kept.')) return;
  const savedBias = {};
  MGR_ORDER.forEach(m => savedBias[m] = STATE.managers[m].bias);
  const savedPool = STATE.pool;
  initState();
  MGR_ORDER.forEach(m => STATE.managers[m].bias = savedBias[m]);
  Object.keys(savedPool).forEach(id => { if (STATE.pool[id]) STATE.pool[id] = Object.assign({}, savedPool[id], {status:'available', soldTo:null, soldPrice:null}); });
  renderAll();
});
document.getElementById('themeToggle').addEventListener('click', () => {
  const r = document.documentElement;
  const cur = r.getAttribute('data-theme');
  const next = cur === 'dark' ? 'light' : 'dark';
  r.setAttribute('data-theme', next);
  document.getElementById('themeToggle').textContent = next === 'dark' ? 'Light mode' : 'Dark mode';
});

renderAll();
</script>
</body>
</html>
"""

with open('live_auction_app.html', 'a') as f:
    f.write(JS_ENGINE)
    f.write(JS_RENDER)
    f.write(JS_WIRING)

import os
print('Final file size:', os.path.getsize('live_auction_app.html')/1024, 'KB')
