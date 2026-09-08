"""
Builds tab_manager.html — the "Manager Analysis" tab (8th tab in the Command Center),
the second half of the live in-season workflow alongside the Season Analysis tab.

Where Season Analysis tracks players, this tab tracks managers: it ingests the
Fantrax transaction exports as the season actually happens and cross-references
every move against each manager's own established 2-season behavioral baseline
(manager_profiles_v2.json / manager_txn_summary.csv, both already built and
validated elsewhere in this project) — the point being to catch a manager
deviating from (or doubling down on) their known pattern in real time, not just
narrate what already happened.

Three independent live inputs, each loaded whenever the user has it (no need to
wait for all three, and no combined weekly batch like the Season tab's two files
— transactions/trades/matchups don't arrive on the same cadence):

  1. Waiver Claims & Drops export — Fantrax's standard transaction-history CSV,
     the exact same column layout as claims_2425.csv/claims_2526.csv already in
     this project (Player,Team,Position,Type,Team,Bid,Pr,Grp/Max,Date,Gameweek).
     Claim/Drop rows are paired per manager in date order (same algorithm as
     build_transactions.py's historical waiver_pairs.csv), blank-Gameweek claims
     are split out as failed bids (a real behavioral signal per this project's
     own prior finding, not noise), and every add/drop is cross-referenced
     against that player's preseason fair value (fair_value_v3_full.csv) and,
     once the Season Analysis tab has weekly stats loaded, real season FPts.

  2. Trades export — same Fantrax format as trades_2425.csv/trades_2526.csv
     (Player,Team,Position,From,To,# Obj,Date,Gameweek). Rows are grouped into
     trade events by timestamp, "Budget Amount: $X" rows are parsed out as cash
     assets, blank-Gameweek rows are split out as failed/unexecuted proposals,
     and every player asset gets the same fair-value + live-FPts cross-reference.

  3. Team Standings export — confirmed real format as of 2026-08-25 (the user's
     first real upload, "FantraxStandingsKappaBetaPhigw1.csv"). NOT a head-to-
     head matchup/opponent-pairing file — Fantrax's own "Standings" export is a
     multi-section CSV with named section headers (blank-line separated):
     "Standings" (Rk/Team/FPts/+/-/FP-G/GP/G/OF/PBL — cumulative total, GK-vs-
     Outfielder point split, and PBL = points scored by bench players that
     didn't count, i.e. lineup-management waste), then "Standings - Points -
     Goalkeeper"/"...Outfielder" (fantasy points contributed per stat category,
     cumulative), then "Standings - Statistics - Goalkeeper"/"...Outfielder"
     (raw stat counts, same categories). ~32 more single-category leaderboard
     sections follow (Clean Sheets, Goals, etc.) but are 100% redundant with
     the five sections above, so the parser stops there. There is no opponent/
     W-D-L pairing anywhere in this export — true head-to-head schedule luck
     isn't computable from it; an "implied strength" read (all-play-all against
     the whole league's score that gameweek) is used as an honestly-labeled
     substitute. Uploaded once per gameweek (confirmed cadence: alongside the
     other files, every Tuesday), so each load is stored as its own snapshot
     (mirroring the Season tab's STATE.weeks pattern) for week-over-week PBL/
     rank/FPts-pace tracking. GW label is auto-read from the filename
     ("...gw1.csv") with a manual override field.

Player/position scoring breakdown per manager deliberately has NO separate
upload — it reads window.SEASON_TAB (exposed by tab_season.html's own script)
directly, so the same two weekly GK/outfielder files already loaded in the
Season Analysis tab cover both "player-stats-wise" and "position-stats-wise"
(derived here by summing by position) without asking for a third file.

No backend, no localStorage. State lives in the browser tab only.

Data embedded at build time:
  - fair_value_v3_full.csv    -> fairValue/verdict for name-matching against
                                   transaction rows (name, not PlayerID, since
                                   Fantrax's transaction export only has names)
  - current_rosters_v2.csv / free_agent_pool_2627.csv / players_2627_live.csv
                               -> same player universe as the Season tab, for
                                   name matching and position lookups
  - manager_profiles_v2.json  -> full behavioral profile (archetype, bias text,
                                   bias sliders, favorite clubs, threat note)
  - manager_txn_summary.csv   -> 2-season historical waiver_moves/hit_rate/
                                   trades/trade_net baseline each manager's
                                   this-season pace gets compared against

Run: python3 build_manager_tab.py   (then re-run build_command_center.py)
"""
import csv
import json
import os

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def norm_mgr(name):
    return (name or '').replace('’', "'")


def load_players():
    players = {}

    with open(os.path.join(FANTRAX_DIR, 'current_rosters_v2.csv')) as f:
        for r in csv.DictReader(f):
            pid = r['PlayerID']
            players[pid] = {
                'id': pid, 'name': r['Player'], 'team': r['Team'], 'pos': r['Pos'],
                'owned': True, 'owner': norm_mgr(r['CurrentTeam']),
                'bid': _f(r['Bid']), 'fairValue': None, 'verdict': None,
            }

    live_ids = set()
    with open(os.path.join(FANTRAX_DIR, 'players_2627_live.csv')) as f:
        for r in csv.DictReader(f):
            live_ids.add(r['PlayerID'])

    with open(os.path.join(FANTRAX_DIR, 'free_agent_pool_2627.csv')) as f:
        for r in csv.DictReader(f):
            pid = r['PlayerID']
            if pid in players or pid not in live_ids:
                continue
            players[pid] = {
                'id': pid, 'name': r['Player'], 'team': r['Team'], 'pos': r['PrimaryPos'],
                'owned': False, 'owner': None,
                'bid': 0.0, 'fairValue': None, 'verdict': None,
            }

    with open(os.path.join(FANTRAX_DIR, 'fair_value_v3_full.csv')) as f:
        for r in csv.DictReader(f):
            pid = r['PlayerID']
            if pid in players:
                players[pid]['fairValue'] = _f(r['fair_value'])
                players[pid]['verdict'] = r['verdict'] or None

    return players


def load_managers():
    mgr_order = ["Emperors United", "Feviquick 11", "Goal Digger's XI", "Grey Wardens",
                 "Masters xi", "Pontifex ⚜️", "Red Pichu1117", "Sutta_Vada_London",
                 "TrustTheProcessFC", "Building Contrect"]

    # Only the short archetype label is embedded — see the matching note in
    # build_season_tab.py's load_managers(). This tab's own JS only ever renders
    # prof.archetype; the full profile (bias text, bait tactic, favorite clubs, threat
    # note, bias sliders) already has two canonical homes (Bias Map, Live Auction
    # Assistant) and was being duplicated here with nothing in this tab actually
    # displaying it (2026-08-25 cleanup, prompted by the user's "optimize repeated
    # content, do it only once per tab" request).
    profiles = {}
    with open(os.path.join(FANTRAX_DIR, 'manager_profiles_v2.json')) as f:
        raw = json.load(f)
    for name, v in raw.items():
        profiles[name] = {'archetype': v.get('archetype') or ''}

    txn = {}
    with open(os.path.join(FANTRAX_DIR, 'manager_txn_summary.csv')) as f:
        rdr = csv.DictReader(f)
        for r in rdr:
            name = norm_mgr(r[rdr.fieldnames[0]])
            txn[name] = {
                'waiverMoves': _f(r['waiver_moves']),
                'hitRate': _f(r['hit_rate']),
                'missRate': _f(r['miss_rate']),
                'trades': _f(r['trades']),
                'tradeNet': _f(r['trade_net']),
                'totalBid': _f(r['total_bid']),
                'netDelta': _f(r['net_delta']),
            }

    return mgr_order, profiles, txn


def build():
    players = load_players()
    mgr_order, profiles, txn = load_managers()

    data_json = json.dumps({'players': players, 'mgrProfiles': profiles, 'mgrTxn': txn})
    mgr_order_json = json.dumps(mgr_order)

    style = """
<style>
  #tab-manager .flex-row { display:flex; gap:14px; flex-wrap:wrap; align-items:flex-end; }
  #tab-manager .fld-label { font-size:11.5px; color:var(--text-secondary); }
  #tab-manager .mgr-upload-card { border:1px solid var(--border); border-radius:10px; padding:10px 12px; background:var(--surface-2); flex:1; min-width:260px; }
  #tab-manager .mgr-upload-card h3 { margin:0 0 4px; font-size:13px; }
  #tab-manager .mgr-upload-card p { margin:0 0 8px; font-size:11.5px; color:var(--text-secondary); }
  #tab-manager .mgr-status { margin-top:6px; font-size:11.5px; color:var(--text-secondary); }
  #tab-manager .mgr-status.err { color: var(--neg-ink); }
  #tab-manager .mgr-status.ok { color: var(--pos-ink); }
  #tab-manager .pace-chip { display:inline-block; font-size:10.5px; font-weight:700; border-radius:8px; padding:2px 8px; }
  #tab-manager .pace-hot { background: var(--neg-band); color: var(--neg-ink); }
  #tab-manager .pace-cold { background: var(--surface-1); color: var(--text-muted); border:1px solid var(--border); }
  #tab-manager .pace-normal { background: var(--pos-band); color: var(--pos-ink); }
  #tab-manager .pace-none { background: var(--surface-1); color: var(--text-muted); border:1px solid var(--border); }
  #tab-manager .verdict-chip { display:inline-block; font-size:10.5px; font-weight:600; border-radius:8px; padding:1px 7px; background:var(--surface-1); border:1px solid var(--border); color:var(--text-secondary); }
  #tab-manager .txn-row-add { color: var(--pos-ink); }
  #tab-manager .txn-row-drop { color: var(--neg-ink); }
  #tab-manager .mgr-side-select { margin-bottom: 10px; }
  #tab-manager details.mgr-diag { font-size:11.5px; color:var(--text-secondary); margin-top:6px; }
  #tab-manager details.mgr-diag summary { cursor:pointer; color: var(--text-primary); }
</style>
"""

    section_head = """
<section id="tab-manager" class="main-tab-panel" hidden>
<div class="card">
  <h2>Manager Analysis</h2>
  <p class="card-sub">Upload live transaction/standings exports whenever you have them &mdash; each loads independently, no need to wait for all three. Every move gets cross-referenced against each manager's own established 2-season behavioral baseline from the rest of this project, so a real deviation (or a repeat of a known pattern) stands out immediately rather than waiting for a season-end writeup.</p>
  <div class="flex-row">
    <div class="mgr-upload-card">
      <h3>Waiver Claims &amp; Drops</h3>
      <p>Fantrax transaction-history export (Player, Team, Position, Type, Team, Bid, Pr, Grp/Max, Date, Gameweek).</p>
      <input type="file" id="mgrClaimsFile" accept=".csv">
      <button class="btn primary" id="mgrClaimsLoadBtn" type="button" style="margin-top:6px;">Load claims/drops</button>
      <div class="mgr-status" id="mgrClaimsStatus">Not loaded yet.</div>
    </div>
    <div class="mgr-upload-card">
      <h3>Trades</h3>
      <p>Fantrax transaction-history export (Player, Team, Position, From, To, # Obj, Date, Gameweek).</p>
      <input type="file" id="mgrTradesFile" accept=".csv">
      <button class="btn primary" id="mgrTradesLoadBtn" type="button" style="margin-top:6px;">Load trades</button>
      <div class="mgr-status" id="mgrTradesStatus">Not loaded yet.</div>
    </div>
    <div class="mgr-upload-card">
      <h3>Team Standings (weekly)</h3>
      <p>Fantrax's "Standings" export for the league &mdash; cumulative FPts, GK/Outfielder split, points left on the bench, and full category breakdowns. Confirmed real format. Uploaded once per gameweek.</p>
      <input type="file" id="mgrStandingsFile" accept=".csv">
      <input type="text" id="mgrStandingsWeekLabel" class="text-input" placeholder="GW label (auto from filename)" style="width:100%;margin-top:6px;">
      <button class="btn primary" id="mgrStandingsLoadBtn" type="button" style="margin-top:6px;">Load standings</button>
      <div class="mgr-status" id="mgrStandingsStatus">Not loaded yet.</div>
    </div>
  </div>
</div>

<div class="kpi-row" id="mgrKpiRow"></div>

<div class="grid2">
  <div class="card">
    <h2>Manager behavior board</h2>
    <p class="card-sub">This season's waiver/trade pace vs. each manager's own 2-season-average pace (from the historical baseline already established in this project), prorated by gameweeks elapsed once standings data is loaded. A manager running well above their own historical rate is worth watching &mdash; it's a real change, not assumed to be good or bad.</p>
    <div style="overflow-x:auto;"><table class="data-table" id="mgrBehaviorTable"></table></div>
  </div>
  <div class="card">
    <h2>Live standings &amp; points left on the bench</h2>
    <p class="card-sub">Cumulative FPts/rank/GK-Outfielder split from the loaded Standings export, plus PBL (points scored by bench players that didn't count) as a lineup-management efficiency signal. No opponent/W-D-L pairing exists in this export, so "implied strength" (all-play-all against the whole league's score that gameweek) stands in for real schedule luck &mdash; labeled as such, not a real head-to-head result.</p>
    <div id="mgrStandingsWrap">
      <p style="font-size:12.5px; color:var(--text-secondary);">No standings export loaded yet.</p>
    </div>
  </div>
</div>

<div class="grid2">
  <div class="card">
    <h2>Waiver ledger &mdash; this season</h2>
    <p class="card-sub">Paired add/drop moves, with each added player's preseason fair value for context and real season FPts once the Season Analysis tab has weekly stats loaded.</p>
    <div style="overflow-x:auto;"><table class="data-table" id="mgrWaiverTable"></table></div>
  </div>
  <div class="card">
    <h2>Trade ledger &mdash; this season</h2>
    <p class="card-sub">Trade events grouped by timestamp, graded by fair value exchanged on each side (budget counts $-for-$) and, once available, real FPts since the trade.</p>
    <div style="overflow-x:auto;"><table class="data-table" id="mgrTradeTable"></table></div>
  </div>
</div>

<div class="grid2">
  <div class="card">
    <h2>What didn't happen</h2>
    <p class="card-sub">Failed waiver bids and unexecuted trade proposals &mdash; this project's own prior finding is that these are as diagnostic as what actually landed.</p>
    <div id="mgrFailedWrap"></div>
  </div>
  <div class="card">
    <h2>Roster &amp; scoring profile</h2>
    <p class="card-sub">Which players/positions are driving or dragging a manager's weekly points (from the Season Analysis tab's weekly files), plus where their fantasy points actually come from by category (from the Standings export below).</p>
    <div class="mgr-side-select">
      <select id="mgrBreakdownSelect" class="text-input"></select>
    </div>
    <div id="mgrBreakdownWrap"></div>
  </div>
</div>

<div class="card">
  <h2>Methodology</h2>
  <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">Claim/drop pairing, trade-event grouping, and the failed-bid/failed-trade split all mirror the exact algorithm already validated on two full historical seasons in this project (build_transactions.py &rarr; waiver_pairs.csv/trade_ledger.csv/failed_bids.csv) &mdash; same blank-Gameweek-means-unexecuted rule, same per-manager date-order pairing. Player names in the transaction export are matched to this project's player pool with a diacritic-insensitive fallback (the same fix that caught silently-dropped accented names, e.g. "João Palhinha", in the historical analysis). Fair-value context on waiver adds/drops and trade assets comes from the preseason fair_value_v3 model &mdash; it's a valuation anchor, not a live-market read, so treat it as context rather than a verdict on a $1-$20 waiver bid the way it's used for auction prices. Historical baseline pace (waiver moves/trades per season) is the 2-season total from manager_txn_summary.csv divided by 2, prorated by gameweeks elapsed (one Standings snapshot loaded = one gameweek elapsed, since it's uploaded weekly) once at least one Standings file is loaded; flagged "hot" above 1.5&times; the prorated expectation and "quiet" below 0.5&times;. The Standings export is a multi-section CSV (Standings totals, then Points/Statistics breakdowns for Goalkeeper and Outfielder) parsed by exact section name &mdash; it has no opponent/W-D-L pairing, so "implied strength" (all-play-all against that gameweek's league-wide scores) stands in for real schedule luck rather than a fabricated head-to-head record. PBL is Fantrax's own column (label unexpanded in the export); inferred from the numbers &mdash; for every team, GK-points + Outfielder-points = the team's FPts total exactly, and PBL is a separate figure on top, consistent with it being points scored by bench/non-counting players that didn't add to the total. Treated here as a lineup-management-waste signal on that reading; worth confirming directly with Fantrax's own column definition if that reading turns out to be wrong.</p>
</div>
</section>
"""

    js = r"""
<script>
(function(){
  const DATA = __DATA_JSON__;
  const MGR_ORDER = __MGR_ORDER_JSON__;
  const USER_MGR = "Emperors United";
  const RENAME = {"BlackMamba":"TrustTheProcessFC", "LiverBird":"Goal Digger's XI"};

  const STATE = {
    claimPairs: [], claimUnmatched: [], failedBids: [],
    tradeEvents: [], failedTradeEvents: [],
    standingsWeeks: [], standingsError: null,
    selectedBreakdownMgr: USER_MGR,
  };

  function esc(s) { return (s==null?'':String(s)).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
  function fmt1(n) { return (n==null || isNaN(n)) ? '&mdash;' : n.toFixed(1); }
  function fmt0(n) { return (n==null || isNaN(n)) ? '&mdash;' : Math.round(n).toLocaleString(); }
  function money(n) { return (n==null || isNaN(n)) ? '&mdash;' : '$' + Math.round(n); }

  function canonMgr(name) {
    const n = (name || '').replace(/’/g, "'").trim();
    return RENAME[n] || n;
  }

  function normName(s) {
    return (s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
  }

  let __nameIdx = null;
  function nameIndex() {
    if (__nameIdx) return __nameIdx;
    __nameIdx = {};
    Object.keys(DATA.players).forEach(pid => { __nameIdx[normName(DATA.players[pid].name)] = pid; });
    return __nameIdx;
  }
  function findPid(name) { return nameIndex()[normName(name)] || null; }

  function seasonFPts(pid) {
    if (!pid || !window.SEASON_TAB) return null;
    const wk = window.SEASON_TAB.latestWeek();
    if (!wk || !wk.stats[pid]) return null;
    return wk.stats[pid].FPts;
  }

  // ---- CSV parsing (quote-aware, same parser used across this project) ----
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

  function parseDate(s) {
    if (!s) return null;
    const d = new Date(s.replace(/,/g, ''));
    return isNaN(d.getTime()) ? null : d;
  }

  // ---- Claims & Drops ----
  function parseClaimsFile(text) {
    const rows = parseCSV(text);
    if (!rows.length) return { ok:false, error: 'Empty file.' };
    const header = rows[0];
    if (header.length < 9) {
      return { ok:false, error: 'Expected 10 columns (Player, Team, Position, Type, Team, Bid, Pr, Grp/Max, Date, Gameweek) — got ' + header.length + ': ' + header.join(', ') };
    }
    const body = rows.slice(1).filter(r => r.length >= 9);
    const parsed = body.map((r, i) => ({
      player: r[0], playerTeam: r[1], pos: r[2], type: (r[3]||'').trim(),
      manager: canonMgr(r[4]), bid: parseFloat(r[5]) || 0,
      dateRaw: r[8], gw: (r[9]||'').trim(), dt: parseDate(r[8]), __i: i,
    }));
    return { ok:true, rows: parsed };
  }

  function pairClaims(rows) {
    const executed = rows.filter(r => r.gw !== '');
    const failedBids = rows.filter(r => r.gw === '' && r.type === 'Claim');
    const byMgr = {};
    executed.forEach(r => { (byMgr[r.manager] = byMgr[r.manager] || []).push(r); });
    const pairs = [], unmatched = [];
    Object.keys(byMgr).forEach(mgr => {
      const g = byMgr[mgr].slice().sort((a,b) => (a.dt && b.dt) ? a.dt - b.dt : a.__i - b.__i);
      const claims = g.filter(r => r.type === 'Claim');
      const drops = g.filter(r => r.type === 'Drop');
      const n = Math.min(claims.length, drops.length);
      for (let i=0;i<n;i++) {
        const c = claims[i], d = drops[i];
        const addPid = findPid(c.player), dropPid = findPid(d.player);
        const addP = addPid ? DATA.players[addPid] : null;
        const dropP = dropPid ? DATA.players[dropPid] : null;
        pairs.push({
          manager: mgr, dt: c.dt, gw: c.gw, bid: c.bid,
          addPlayer: c.player, addTeam: c.playerTeam, addPos: c.pos,
          dropPlayer: d.player, dropTeam: d.playerTeam, dropPos: d.pos,
          addFairValue: addP ? addP.fairValue : null, addVerdict: addP ? addP.verdict : null,
          dropFairValue: dropP ? dropP.fairValue : null,
          addFPts: seasonFPts(addPid), dropFPts: seasonFPts(dropPid),
        });
      }
      for (let i=n;i<claims.length;i++) unmatched.push({ manager: mgr, type:'Claim-only', player: claims[i].player, bid: claims[i].bid });
      for (let i=n;i<drops.length;i++) unmatched.push({ manager: mgr, type:'Drop-only', player: drops[i].player });
    });
    pairs.sort((a,b) => (b.dt && a.dt) ? b.dt - a.dt : 0);
    return { pairs, unmatched, failedBids };
  }

  // ---- Trades ----
  function parseTradesFile(text) {
    const rows = parseCSV(text);
    if (!rows.length) return { ok:false, error: 'Empty file.' };
    const header = rows[0];
    if (header.length < 7) {
      return { ok:false, error: 'Expected 8 columns (Player, Team, Position, From, To, # Obj, Date, Gameweek) — got ' + header.length + ': ' + header.join(', ') };
    }
    const body = rows.slice(1).filter(r => r.length >= 7);
    const parsed = body.map(r => ({
      player: r[0], playerTeam: r[1], pos: r[2], from: canonMgr(r[3]), to: canonMgr(r[4]),
      dateRaw: r[6], gw: (r[7]||'').trim(),
    }));
    return { ok:true, rows: parsed };
  }

  function buildTradeEvent(rows) {
    const teams = Array.from(new Set(rows.map(r=>r.from).concat(rows.map(r=>r.to)))).filter(t => t !== '(Drop)');
    const assets = rows.map(r => {
      const bm = /Budget Amount:?\s*\$?([\d.]+)/i.exec(r.player || '');
      if (bm) return { type:'budget', amount: parseFloat(bm[1]), from:r.from, to:r.to };
      const pid = findPid(r.player);
      const pl = pid ? DATA.players[pid] : null;
      return {
        type:'player', player:r.player, team:r.playerTeam, pos:r.pos, from:r.from, to:r.to,
        fairValue: pl ? pl.fairValue : null, fpts: seasonFPts(pid),
      };
    });
    return { dt: rows[0].dateRaw, gw: rows[0].gw, teams, assets };
  }

  function groupTrades(rows) {
    const executed = rows.filter(r => r.gw !== '');
    const failedRaw = rows.filter(r => r.gw === '');
    function byDt(list) {
      const g = {};
      list.forEach(r => { (g[r.dateRaw] = g[r.dateRaw] || []).push(r); });
      return Object.values(g);
    }
    return {
      events: byDt(executed).map(buildTradeEvent),
      failedEvents: byDt(failedRaw).map(buildTradeEvent),
    };
  }

  function tradeSideValue(evt, team) {
    // value RECEIVED by `team` = fair value / $ of assets whose `to` is this team
    let val = 0, fptsVal = 0, has = false;
    evt.assets.forEach(a => {
      if (a.to !== team) return;
      has = true;
      if (a.type === 'budget') { val += a.amount; }
      else if (a.fairValue != null) { val += a.fairValue; }
      if (a.type === 'player' && a.fpts != null) fptsVal += a.fpts;
    });
    return { val, fptsVal, has };
  }

  // ---- Team Standings export (confirmed real format, 2026-08-25) ----
  // Multi-section CSV: section title (1-field line) -> header row -> data rows -> blank
  // separator (1-field EMPTY line). Distinguished from parseCSV's flat-table parser because
  // a lone-field row means something here (title or separator), so it can't use the
  // length>1 filter parseCSV applies.
  function parseCSVRaw(text) {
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
    return rows;
  }

  const STANDINGS_REQUIRED_SECTIONS = [
    'Standings', 'Standings - Points - Goalkeeper', 'Standings - Points - Outfielder',
    'Standings - Statistics - Goalkeeper', 'Standings - Statistics - Outfielder',
  ];

  function colIdx(header, name) { return header.indexOf(name); }

  function parseStandingsSection(section) {
    const h = section.header;
    const iRk=colIdx(h,'Rk'), iTeam=colIdx(h,'Team'), iFPts=colIdx(h,'FPts'), iFPG=colIdx(h,'FP/G'),
          iGP=colIdx(h,'GP'), iG=colIdx(h,'G'), iOF=colIdx(h,'OF'), iPBL=colIdx(h,'PBL');
    const out = {};
    section.rows.forEach(r => {
      const team = canonMgr(r[iTeam]);
      out[team] = {
        rank: parseInt(r[iRk],10) || null, fpts: parseFloat(r[iFPts]) || 0,
        fpg: parseFloat(r[iFPG]) || 0, gp: parseInt(r[iGP],10) || 0,
        gPts: iG!==-1 ? (parseFloat(r[iG]) || 0) : null, ofPts: iOF!==-1 ? (parseFloat(r[iOF]) || 0) : null,
        pbl: iPBL!==-1 ? (parseFloat(r[iPBL]) || 0) : null,
      };
    });
    return out;
  }

  // Points/Statistics sections share the shape Rk,Team,FPts,<4th col>,<categories...>
  function parseCategorySection(section) {
    const h = section.header;
    const iTeam = colIdx(h,'Team'), iFPts = colIdx(h,'FPts');
    const catCols = h.slice(4);
    const out = {};
    section.rows.forEach(r => {
      const team = canonMgr(r[iTeam]);
      const cats = {};
      catCols.forEach((c, j) => { cats[c] = parseFloat(r[4+j]) || 0; });
      out[team] = { fpts: parseFloat(r[iFPts]) || 0, cats };
    });
    return out;
  }

  function parseStandingsFile(text) {
    const rawRows = parseCSVRaw(text);
    const sections = {};
    let cur = null, curHeader = null;
    rawRows.forEach(r => {
      if (r.length === 1 && (r[0]||'').trim() === '') { cur = null; curHeader = null; return; }
      if (r.length === 1) {
        cur = r[0].trim(); curHeader = null;
        if (!sections[cur]) sections[cur] = { header: null, rows: [] };
        return;
      }
      if (cur && !curHeader) { curHeader = r; sections[cur].header = r; return; }
      if (cur && curHeader) { sections[cur].rows.push(r); }
    });
    const missing = STANDINGS_REQUIRED_SECTIONS.filter(s => !sections[s] || !sections[s].header);
    if (missing.length) {
      return {
        ok:false,
        error: 'Missing expected section(s): ' + missing.join('; ') + '.',
        header: Object.keys(sections),
      };
    }
    return {
      ok: true,
      standings: parseStandingsSection(sections['Standings']),
      pointsGk: parseCategorySection(sections['Standings - Points - Goalkeeper']),
      pointsOf: parseCategorySection(sections['Standings - Points - Outfielder']),
      statsGk: parseCategorySection(sections['Standings - Statistics - Goalkeeper']),
      statsOf: parseCategorySection(sections['Standings - Statistics - Outfielder']),
    };
  }

  function guessGwLabel(filename) {
    const m = /gw\s*0*(\d+)/i.exec(filename || '');
    return m ? ('GW' + m[1]) : '';
  }

  // Weekly (non-cumulative) FPts per team, derived by diffing this snapshot's cumulative
  // FPts against the previous loaded snapshot's (first loaded snapshot = its own cumulative,
  // since there's nothing earlier to diff against).
  function weeklyDeltas() {
    return STATE.standingsWeeks.map((w, i) => {
      const prev = i>0 ? STATE.standingsWeeks[i-1] : null;
      const perTeam = {};
      Object.keys(w.standings).forEach(team => {
        const cum = w.standings[team].fpts;
        const prevCum = prev && prev.standings[team] ? prev.standings[team].fpts : 0;
        perTeam[team] = cum - prevCum;
      });
      return { label: w.label, perTeam };
    });
  }

  function impliedStrength(perTeam) {
    const teams = Object.keys(perTeam);
    return teams.map(t => {
      const beat = teams.filter(o => o !== t && perTeam[o] < perTeam[t]).length;
      return { team: t, fpts: perTeam[t], impliedWins: beat, impliedTotal: teams.length - 1 };
    }).sort((a,b) => b.fpts - a.fpts);
  }

  // ---- rendering ----
  function renderKpis() {
    const el = document.getElementById('mgrKpiRow');
    const tiles = [
      { label:'Waiver moves loaded', value: STATE.claimPairs.length, sub: STATE.failedBids.length + ' failed bids tracked' },
      { label:'Trades loaded', value: STATE.tradeEvents.length, sub: STATE.failedTradeEvents.length + ' unexecuted proposals' },
      { label:'Standings weeks loaded', value: STATE.standingsWeeks.length, sub: STATE.standingsWeeks.length ? ('through ' + STATE.standingsWeeks[STATE.standingsWeeks.length-1].label) : 'none yet' },
    ];
    el.innerHTML = tiles.map(t => `<div class="kpi-tile"><div class="kpi-label">${esc(t.label)}</div><div class="kpi-value">${esc(String(t.value))}</div><div class="kpi-sub">${esc(t.sub)}</div></div>`).join('');
  }

  function paceChip(ratio) {
    if (ratio == null) return '<span class="pace-chip pace-none">no baseline</span>';
    if (ratio >= 1.5) return '<span class="pace-chip pace-hot">running hot</span>';
    if (ratio <= 0.5) return '<span class="pace-chip pace-cold">quiet so far</span>';
    return '<span class="pace-chip pace-normal">on pace</span>';
  }

  const SEASON_GWS = 38;

  function renderBehaviorTable() {
    const claimsByMgr = {}, tradesByMgr = {};
    STATE.claimPairs.forEach(p => { claimsByMgr[p.manager] = (claimsByMgr[p.manager]||0) + 1; });
    STATE.tradeEvents.forEach(e => { e.teams.forEach(t => { tradesByMgr[t] = (tradesByMgr[t]||0) + 1; }); });
    const elapsedGw = STATE.standingsWeeks.length; // one Standings snapshot loaded = one gameweek elapsed
    const rows = MGR_ORDER.map(m => {
      const txn = DATA.mgrTxn[m] || {};
      const histWaiverAvg = txn.waiverMoves != null ? txn.waiverMoves/2 : null;
      const histTradeAvg = txn.trades != null ? txn.trades/2 : null;
      const liveWaiver = claimsByMgr[m] || 0;
      const liveTrades = tradesByMgr[m] || 0;
      // Expected-so-far = full-season historical average, prorated by gameweeks actually
      // elapsed (from loaded Standings snapshots); falls back to the full-season average
      // (a rougher comparison) if no Standings data has been loaded yet.
      const expected = histWaiverAvg != null ? histWaiverAvg * (elapsedGw ? elapsedGw/SEASON_GWS : 1) : null;
      const waiverRatio = expected ? liveWaiver/expected : null;
      const prof = DATA.mgrProfiles[m] || {};
      return `<tr${m===USER_MGR?' style="font-weight:700;"':''}>
        <td>${esc(m)}</td>
        <td>${esc(prof.archetype || '&mdash;')}</td>
        <td>${liveWaiver} <span style="color:var(--text-muted);font-size:11px;">(hist. avg/season ${histWaiverAvg!=null?histWaiverAvg.toFixed(1):'&mdash;'}${elapsedGw?', expected '+expected.toFixed(1)+' by now':''})</span></td>
        <td>${paceChip(waiverRatio)}</td>
        <td>${liveTrades} <span style="color:var(--text-muted);font-size:11px;">(hist. avg/season ${histTradeAvg!=null?histTradeAvg.toFixed(1):'&mdash;'})</span></td>
      </tr>`;
    }).join('');
    document.getElementById('mgrBehaviorTable').innerHTML =
      '<thead><tr><th>Manager</th><th>Known archetype</th><th>Waiver moves (live)</th><th>Pace</th><th>Trades (live)</th></tr></thead><tbody>' + rows + '</tbody>';
  }

  function verdictChip(v) {
    if (!v) return '';
    return `<span class="verdict-chip">${esc(v)}</span>`;
  }

  function renderWaiverTable() {
    const el = document.getElementById('mgrWaiverTable');
    if (!STATE.claimPairs.length) { el.innerHTML = '<tbody><tr><td style="color:var(--text-muted);">No waiver claims loaded yet.</td></tr></tbody>'; return; }
    const rows = STATE.claimPairs.slice(0, 60).map(p => `<tr>
      <td>${esc(p.manager)}</td>
      <td class="txn-row-add">+ ${esc(p.addPlayer)} <span style="color:var(--text-muted);">(${esc(p.addPos||'')})</span> ${p.addFairValue!=null?'&mdash; FV '+money(p.addFairValue):''} ${verdictChip(p.addVerdict)} ${p.addFPts!=null?'&mdash; '+fmt1(p.addFPts)+' FPts so far':''}</td>
      <td class="txn-row-drop">&minus; ${esc(p.dropPlayer)} ${p.dropFairValue!=null?'&mdash; FV '+money(p.dropFairValue):''} ${p.dropFPts!=null?'&mdash; '+fmt1(p.dropFPts)+' FPts so far':''}</td>
      <td>${money(p.bid)}</td>
      <td>${esc(p.gw||'&mdash;')}</td>
    </tr>`).join('');
    el.innerHTML = '<thead><tr><th>Manager</th><th>Added</th><th>Dropped</th><th>Bid</th><th>GW</th></tr></thead><tbody>' + rows + '</tbody>' +
      (STATE.claimPairs.length > 60 ? `<tfoot><tr><td colspan="5" style="color:var(--text-muted);font-size:11px;">+${STATE.claimPairs.length-60} more moves not shown</td></tr></tfoot>` : '');
  }

  function renderTradeTable() {
    const el = document.getElementById('mgrTradeTable');
    if (!STATE.tradeEvents.length) { el.innerHTML = '<tbody><tr><td style="color:var(--text-muted);">No trades loaded yet.</td></tr></tbody>'; return; }
    const rows = STATE.tradeEvents.map(evt => {
      const sides = evt.teams.map(t => {
        const rec = tradeSideValue(evt, t);
        const gets = evt.assets.filter(a => a.to === t).map(a => a.type==='budget' ? ('$'+a.amount) : a.player).join(', ');
        return `<b>${esc(t)}</b> gets ${esc(gets||'&mdash;')} (FV ${money(rec.val)}${rec.fptsVal?', '+fmt1(rec.fptsVal)+' FPts since':''})`;
      }).join('<br>');
      return `<tr><td>${esc(evt.gw||'&mdash;')}</td><td>${sides}</td></tr>`;
    }).join('');
    el.innerHTML = '<thead><tr><th>GW</th><th>Trade</th></tr></thead><tbody>' + rows + '</tbody>';
  }

  function renderFailed() {
    const el = document.getElementById('mgrFailedWrap');
    let html = '';
    if (STATE.failedBids.length) {
      html += '<h3 style="font-size:12.5px;margin:0 0 4px;">Failed waiver bids</h3><ul style="margin:0 0 10px;padding-left:18px;font-size:12px;">' +
        STATE.failedBids.slice(0,20).map(b => `<li>${esc(b.manager)} &mdash; ${esc(b.player)} (${money(b.bid)})</li>`).join('') + '</ul>';
    }
    if (STATE.failedTradeEvents.length) {
      html += '<h3 style="font-size:12.5px;margin:0 0 4px;">Unexecuted trade proposals</h3><ul style="margin:0;padding-left:18px;font-size:12px;">' +
        STATE.failedTradeEvents.map(e => `<li>${esc(e.teams.join(' &harr; '))}: ${esc(e.assets.map(a=>a.type==='budget'?('$'+a.amount):a.player).join(', '))}</li>`).join('') + '</ul>';
    }
    if (!html) html = '<p style="color:var(--text-muted);font-size:12px;">Nothing tracked yet &mdash; load claims/drops and trades above.</p>';
    el.innerHTML = html;
  }

  function renderStandings() {
    const el = document.getElementById('mgrStandingsWrap');
    // A failed load never hides already-loaded good weeks — it's surfaced as a banner above
    // whatever standings data (if any) is already on hand, not a full replacement of the view.
    const errBanner = STATE.standingsError
      ? `<p style="font-size:12.5px;color:var(--neg-ink);">${esc(STATE.standingsError.error)}</p>
         <details class="mgr-diag"><summary>Sections detected in your last upload</summary>${esc((STATE.standingsError.header||[]).join(' | ') || '(none)')}</details>`
      : '';
    if (!STATE.standingsWeeks.length) {
      el.innerHTML = errBanner || '<p style="font-size:12.5px;color:var(--text-secondary);">No standings export loaded yet.</p>';
      return;
    }
    const latest = STATE.standingsWeeks[STATE.standingsWeeks.length-1];
    const prev = STATE.standingsWeeks.length>1 ? STATE.standingsWeeks[STATE.standingsWeeks.length-2] : null;
    const teams = Object.keys(latest.standings).sort((a,b) => (latest.standings[a].rank||99) - (latest.standings[b].rank||99));

    const rows = teams.map(t => {
      const r = latest.standings[t];
      const prevFpts = prev && prev.standings[t] ? prev.standings[t].fpts : null;
      const delta = prevFpts != null ? r.fpts - prevFpts : null;
      return `<tr${t===USER_MGR?' style="font-weight:700;"':''}>
        <td>${r.rank!=null?r.rank:'&mdash;'}</td><td>${esc(t)}</td>
        <td>${fmt1(r.fpts)}</td><td>${fmt1(r.fpg)}</td>
        <td>${r.gPts!=null?fmt1(r.gPts):'&mdash;'} / ${r.ofPts!=null?fmt1(r.ofPts):'&mdash;'}</td>
        <td>${r.pbl!=null?fmt1(r.pbl):'&mdash;'}</td>
        <td>${delta!=null?(delta>=0?'+':'')+delta.toFixed(1):'&mdash;'}</td>
      </tr>`;
    }).join('');

    // points left on the bench — flag the highest cumulative PBL
    const pblSorted = teams.map(t => ({ team:t, pbl: latest.standings[t].pbl||0 })).sort((a,b) => b.pbl - a.pbl);
    const pblTop = pblSorted.slice(0,3).map(x => `<li>${esc(x.team)} &mdash; ${fmt1(x.pbl)} pts left on the bench</li>`).join('');
    const userPbl = latest.standings[USER_MGR] ? latest.standings[USER_MGR].pbl : null;
    const userPblRank = userPbl!=null ? pblSorted.findIndex(x=>x.team===USER_MGR)+1 : null;

    // implied strength this gameweek (weekly delta, all-play-all) — not a real head-to-head
    const deltas = weeklyDeltas();
    const thisWeekDelta = deltas[deltas.length-1];
    const implied = impliedStrength(thisWeekDelta.perTeam);
    const impliedRows = implied.map(x => `<tr${x.team===USER_MGR?' style="font-weight:700;"':''}>
      <td>${esc(x.team)}</td><td>${fmt1(x.fpts)}</td><td>${x.impliedWins}-${x.impliedTotal-x.impliedWins}</td>
    </tr>`).join('');

    el.innerHTML = `${errBanner}<div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>#</th><th>Manager</th><th>FPts</th><th>FP/G</th><th>GK/OF pts</th><th>PBL</th><th>&Delta; this week</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p style="font-size:12px;margin:10px 0 4px;"><b>Points left on the bench (top 3):</b></p>
      <ul style="margin:0 0 10px;padding-left:18px;font-size:12px;">${pblTop || '<li>&mdash;</li>'}</ul>
      ${userPbl!=null ? `<p style="font-size:11.5px;color:var(--text-secondary);margin:0 0 10px;">Emperors United: ${fmt1(userPbl)} pts left on the bench so far (rank ${userPblRank} of ${teams.length}, most wasteful first).</p>` : ''}
      <p style="font-size:12px;margin:10px 0 4px;"><b>Implied strength, ${esc(thisWeekDelta.label)} only</b> <span style="color:var(--text-muted);font-weight:400;">(all-play-all vs. this gameweek's scores &mdash; not a real head-to-head result, this export has no opponent pairing)</span>:</p>
      <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Manager</th><th>GW FPts</th><th>Implied W-L</th></tr></thead><tbody>${impliedRows}</tbody></table></div>`;
  }

  function renderBreakdownSelect() {
    const sel = document.getElementById('mgrBreakdownSelect');
    sel.innerHTML = MGR_ORDER.map(m => `<option value="${esc(m)}"${m===STATE.selectedBreakdownMgr?' selected':''}>${esc(m)}</option>`).join('');
  }

  function renderBreakdown() {
    const el = document.getElementById('mgrBreakdownWrap');
    const mgr = STATE.selectedBreakdownMgr;
    let playerHtml = '<p style="font-size:12px;color:var(--text-muted);">Load weekly GK/outfielder files in the Season Analysis tab first &mdash; this reads that same data.</p>';

    if (window.SEASON_TAB && window.SEASON_TAB.STATE.weeks.length) {
      const wk = window.SEASON_TAB.latestWeek();
      const roster = Object.keys(window.SEASON_TAB.DATA.players).filter(pid => window.SEASON_TAB.DATA.players[pid].owner === mgr);
      const rows = roster.map(pid => {
        const p = window.SEASON_TAB.DATA.players[pid];
        const live = wk.stats[pid];
        return { name: p.name, pos: (p.pos||'')[0] || '?', fpts: live ? live.FPts : 0 };
      }).sort((a,b) => b.fpts - a.fpts);
      const byPos = {};
      rows.forEach(r => { byPos[r.pos] = (byPos[r.pos]||0) + r.fpts; });
      const posOrder = ['G','D','M','F'];
      const posHtml = posOrder.filter(p => byPos[p]!=null).map(p => `<span class="verdict-chip" style="margin-right:6px;">${p}: ${fmt1(byPos[p])} pts</span>`).join('');
      const top = rows.slice(0,5).map(r => `<li>${esc(r.name)} (${esc(r.pos)}) &mdash; ${fmt1(r.fpts)} pts</li>`).join('');
      const bottom = rows.slice(-5).reverse().map(r => `<li>${esc(r.name)} (${esc(r.pos)}) &mdash; ${fmt1(r.fpts)} pts</li>`).join('');
      playerHtml = `<p style="font-size:12px;margin:0 0 8px;"><b>By position (player-level):</b> ${posHtml || '&mdash;'}</p>
        <div style="display:flex;gap:16px;flex-wrap:wrap;">
          <div><h4 style="font-size:12px;margin:0 0 4px;">Top contributors</h4><ul style="margin:0;padding-left:18px;font-size:12px;">${top || '<li>&mdash;</li>'}</ul></div>
          <div><h4 style="font-size:12px;margin:0 0 4px;">Dragging the total</h4><ul style="margin:0;padding-left:18px;font-size:12px;">${bottom || '<li>&mdash;</li>'}</ul></div>
        </div>`;
    }

    let catHtml = '<p style="font-size:12px;color:var(--text-muted);">Load a Standings export above for a category-level scoring profile.</p>';
    if (STATE.standingsWeeks.length) {
      const latest = STATE.standingsWeeks[STATE.standingsWeeks.length-1];
      const gk = (latest.pointsGk[mgr] && latest.pointsGk[mgr].cats) || {};
      const of = (latest.pointsOf[mgr] && latest.pointsOf[mgr].cats) || {};
      const combined = Object.assign({}, gk, of); // OF categories dominate for outfield-heavy teams; GK adds its own set
      const entries = Object.keys(combined).map(k => ({ cat:k, val: combined[k] })).filter(e => e.val !== 0);
      entries.sort((a,b) => b.val - a.val);
      const top = entries.slice(0,5).map(e => `<li>${esc(e.cat)}: ${e.val>=0?'+':''}${fmt1(e.val)} pts</li>`).join('');
      const bottomEntries = entries.filter(e => e.val < 0).slice(-5).reverse();
      const bottom = bottomEntries.map(e => `<li>${esc(e.cat)}: ${fmt1(e.val)} pts</li>`).join('');
      catHtml = `<p style="font-size:12px;margin:10px 0 4px;"><b>By category (team-wide, ${esc(latest.label)}):</b></p>
        <div style="display:flex;gap:16px;flex-wrap:wrap;">
          <div><h4 style="font-size:12px;margin:0 0 4px;">Biggest positive categories</h4><ul style="margin:0;padding-left:18px;font-size:12px;">${top || '<li>&mdash;</li>'}</ul></div>
          <div><h4 style="font-size:12px;margin:0 0 4px;">Biggest negative categories</h4><ul style="margin:0;padding-left:18px;font-size:12px;">${bottom || '<li>none yet</li>'}</ul></div>
        </div>`;
    }

    el.innerHTML = playerHtml + catHtml;
  }

  function renderAll() {
    renderKpis();
    renderBehaviorTable();
    renderWaiverTable();
    renderTradeTable();
    renderFailed();
    renderStandings();
    renderBreakdownSelect();
    renderBreakdown();
  }

  document.getElementById('mgrClaimsLoadBtn').addEventListener('click', function(){
    const input = document.getElementById('mgrClaimsFile');
    const statusEl = document.getElementById('mgrClaimsStatus');
    if (!input.files.length) { statusEl.textContent = 'Choose a file first.'; statusEl.className='mgr-status err'; return; }
    const reader = new FileReader();
    reader.onload = function(){
      const res = parseClaimsFile(reader.result);
      if (!res.ok) { statusEl.textContent = res.error; statusEl.className = 'mgr-status err'; return; }
      const paired = pairClaims(res.rows);
      STATE.claimPairs = paired.pairs; STATE.claimUnmatched = paired.unmatched; STATE.failedBids = paired.failedBids;
      statusEl.textContent = `Loaded ${res.rows.length} rows → ${paired.pairs.length} paired moves, ${paired.failedBids.length} failed bids.`;
      statusEl.className = 'mgr-status ok';
      renderAll();
    };
    reader.readAsText(input.files[0]);
  });

  document.getElementById('mgrTradesLoadBtn').addEventListener('click', function(){
    const input = document.getElementById('mgrTradesFile');
    const statusEl = document.getElementById('mgrTradesStatus');
    if (!input.files.length) { statusEl.textContent = 'Choose a file first.'; statusEl.className='mgr-status err'; return; }
    const reader = new FileReader();
    reader.onload = function(){
      const res = parseTradesFile(reader.result);
      if (!res.ok) { statusEl.textContent = res.error; statusEl.className = 'mgr-status err'; return; }
      const grouped = groupTrades(res.rows);
      STATE.tradeEvents = grouped.events; STATE.failedTradeEvents = grouped.failedEvents;
      statusEl.textContent = `Loaded ${res.rows.length} rows → ${grouped.events.length} trade events, ${grouped.failedEvents.length} unexecuted proposals.`;
      statusEl.className = 'mgr-status ok';
      renderAll();
    };
    reader.readAsText(input.files[0]);
  });

  document.getElementById('mgrStandingsFile').addEventListener('change', function(e){
    if (!e.target.files.length) return;
    const labelInput = document.getElementById('mgrStandingsWeekLabel');
    if (!labelInput.value) labelInput.value = guessGwLabel(e.target.files[0].name);
  });

  document.getElementById('mgrStandingsLoadBtn').addEventListener('click', function(){
    const input = document.getElementById('mgrStandingsFile');
    const statusEl = document.getElementById('mgrStandingsStatus');
    const labelInput = document.getElementById('mgrStandingsWeekLabel');
    if (!input.files.length) { statusEl.textContent = 'Choose a file first.'; statusEl.className='mgr-status err'; return; }
    const reader = new FileReader();
    reader.onload = function(){
      const res = parseStandingsFile(reader.result);
      if (!res.ok) {
        STATE.standingsError = res;
        statusEl.textContent = res.error + ' See diagnostic panel below.';
        statusEl.className = 'mgr-status err';
        renderAll();
        return;
      }
      STATE.standingsError = null;
      const label = (labelInput.value || guessGwLabel(input.files[0].name) || ('Week ' + (STATE.standingsWeeks.length+1))).trim();
      const entry = { label, standings: res.standings, pointsGk: res.pointsGk, pointsOf: res.pointsOf, statsGk: res.statsGk, statsOf: res.statsOf };
      // re-uploading the same GW label replaces that snapshot rather than duplicating it
      const existingIdx = STATE.standingsWeeks.findIndex(w => w.label === label);
      if (existingIdx !== -1) STATE.standingsWeeks[existingIdx] = entry;
      else STATE.standingsWeeks.push(entry);
      statusEl.textContent = `Loaded ${label} — ${Object.keys(res.standings).length} teams. ${STATE.standingsWeeks.length} week(s) tracked.`;
      statusEl.className = 'mgr-status ok';
      renderAll();
    };
    reader.readAsText(input.files[0]);
  });

  document.getElementById('mgrBreakdownSelect').addEventListener('change', function(e){
    STATE.selectedBreakdownMgr = e.target.value;
    renderBreakdown();
  });

  let __mgrInited = false;
  window.initTab_manager = function(){
    if (__mgrInited) return;
    __mgrInited = true;
    renderAll();
  };

  // The roster scoring breakdown reads window.SEASON_TAB live, so it needs to
  // re-render every time this tab becomes visible (not just once via
  // initTab_manager's one-shot guard) in case the Season Analysis tab loaded
  // new weekly data in the meantime.
  const __mgrNavBtn = document.querySelector('.main-tab-btn[data-tab="manager"]');
  if (__mgrNavBtn) __mgrNavBtn.addEventListener('click', function(){ renderBreakdown(); });
})();
</script>
"""
    js = js.replace('__DATA_JSON__', data_json).replace('__MGR_ORDER_JSON__', mgr_order_json)

    out = style + section_head + js
    out_path = os.path.join(FANTRAX_DIR, 'tab_manager.html')
    with open(out_path, 'w') as f:
        f.write(out)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB — {len(players)} players indexed for name matching')


if __name__ == '__main__':
    build()
