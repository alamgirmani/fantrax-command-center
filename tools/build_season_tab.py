"""
Builds tab_season.html — the "Season Analysis & Waiver Radar" tab (7th tab in the
Command Center). This is a live weekly-workflow tool: every week during the season
the user uploads two fresh Fantrax stat exports (a goalkeeper sheet and an
outfielder sheet covering D/M/F together, same granular per-category format
already used elsewhere in this project — see stats_2627/gk_2526.csv and
stats_2627/outfield_2526.csv), and the tab computes:

  - actual output vs preseason projection AND vs auction cost ($/point)
  - a behavioral player-archetype classifier: Streamer (banks points from
    non-goal/assist categories), Game changer (explosive, high-variance
    attacking returns), Defensive stalwart (points from clean sheets/defensive
    actions rather than attacking output) — built the same way this project's
    real_stats_lookup.json trait engine works: per-category per-game rates,
    converted to within-position percentiles, then rule-classified
  - waiver/FA replacement suggestions, budget-aware, restricted to players the
    user has actually marked as "starting XI" (a simple in-tab toggle — there is
    no live matchup-sheet feed, so this is manual rather than auto-detected)
  - manager behavioral cross-referencing and forward (rest-of-season) predictions

No backend, no localStorage (consistent with every other tab in this project —
state lives in the browser tab only). Week-over-week history persists only via
explicit Export/Import Season Snapshot (a JSON file the user keeps themselves),
mirroring the "Load new-season CSV" pattern already established in the Live
Auction Assistant tab.

Data embedded at build time (the *starting* universe — each weekly upload can
extend it with any new PlayerIDs Fantrax adds):
  - current_rosters_v2.csv   -> the 180 drafted players: owner, Bid, proj_FPG/proj_Points
  - free_agent_pool_2627.csv -> filtered to the IDs that also appear in
                                  players_2627_live.csv (same purge logic already
                                  validated in build_live_auction_app.py)
  - fair_value_v3_full.csv   -> fair_value/verdict/delta_pct for the 180 rostered players
  - manager_profiles_v2.json -> archetype/bias_text/repeat_activity for behavioral callouts
  - manager_txn_summary.csv  -> historical waiver_moves/hit_rate/miss_rate baseline

Run: python3 build_season_tab.py   (then re-run build_command_center.py)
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
                'bid': _f(r['Bid']), 'projFPG': _f(r['proj_FPG']), 'projPoints': _f(r['proj_Points']),
                'confidence': r['confidence'] or None, 'v2Points': _f(r['v2_Points']),
                'fairValue': None, 'verdict': None, 'deltaPct': None,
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
                'bid': 0.0, 'projFPG': _f(r['proj_FPG']), 'projPoints': _f(r['proj_Points']),
                'confidence': None, 'v2Points': 0.0,
                'fairValue': None, 'verdict': None, 'deltaPct': None,
            }

    with open(os.path.join(FANTRAX_DIR, 'fair_value_v3_full.csv')) as f:
        for r in csv.DictReader(f):
            pid = r['PlayerID']
            if pid in players:
                players[pid]['fairValue'] = _f(r['fair_value'])
                players[pid]['verdict'] = r['verdict'] or None
                players[pid]['deltaPct'] = _f(r['delta_pct'])

    return players


def load_managers():
    mgr_order = ["Emperors United", "Feviquick 11", "Goal Digger's XI", "Grey Wardens",
                 "Masters xi", "Pontifex ⚜️", "Red Pichu1117", "Sutta_Vada_London",
                 "TrustTheProcessFC", "Building Contrect"]

    # Only the short archetype label is embedded here — the full behavioral profile
    # (bias text, bait tactic, favorite clubs, threat note, bias sliders) is a real
    # functional dependency of exactly two tabs (Bias Map, where it's the whole point,
    # and Live Auction Assistant, which computes bid predictions from it live) and
    # shouldn't be duplicated into every other tab that just wants a cross-reference
    # label. (2026-08-25 cleanup: this tab was embedding biasText/repeatActivity/isUser
    # too, none of which were ever actually rendered anywhere in this tab's JS.)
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
            }

    return mgr_order, profiles, txn


def build():
    players = load_players()
    mgr_order, profiles, txn = load_managers()

    owned_n = sum(1 for p in players.values() if p['owned'])
    fa_n = len(players) - owned_n

    data_json = json.dumps({
        'players': players,
        'mgrProfiles': profiles,
        'mgrTxn': txn,
    }, ensure_ascii=False)
    mgr_order_json = json.dumps(mgr_order, ensure_ascii=False)

    style = """
<style>
  #tab-season .season-controls { margin-bottom: 12px; }
  #tab-season textarea.text-area { font-family: ui-monospace, monospace; font-size: 11.5px; }
  #tab-season .budget-input { width: 64px; text-align:right; font-variant-numeric: tabular-nums;
    border:1px solid var(--border); border-radius:6px; padding:3px 6px; background:var(--surface-1); color:var(--text-primary); }
  #tab-season .season-pick-list { display:flex; flex-direction:column; gap:8px; }
  #tab-season .season-pick-row { border:1px solid var(--border); border-radius:10px; padding:9px 11px; background:var(--surface-2); }
  #tab-season .season-pick-row .spr-head { display:flex; justify-content:space-between; align-items:center; font-size:12.5px; font-weight:700; }
  #tab-season .season-pick-row .spr-sub { font-size:11.5px; color:var(--text-secondary); margin-top:2px; }
  #tab-season .season-pick-row .spr-cand { font-size:11.5px; margin-top:5px; padding-top:5px; border-top:1px dashed var(--gridline); }
  #tab-season .season-week-pill { display:inline-block; font-size:10.5px; border-radius:8px; padding:2px 8px; background:var(--surface-1); border:1px solid var(--border); margin-right:4px; }
  #tab-season .season-week-pill.active { background: var(--accent); color:#fff; border-color:var(--accent); }
  #tab-season .up { color: var(--pos-ink); font-weight:700; }
  #tab-season .down { color: var(--neg-ink); font-weight:700; }
  #tab-season .arch-chip { display:inline-block; font-size:10.5px; font-weight:700; border-radius:8px; padding:2px 8px; }
  #tab-season .arch-streamer { background: var(--gray-mark); color:var(--surface-1); opacity:0.85; }
  #tab-season .arch-gamechanger { background: var(--neg-band); color: var(--neg-ink); }
  #tab-season .arch-stalwart { background: var(--pos-band); color: var(--pos-ink); }
  #tab-season .arch-balanced { background: var(--surface-1); color: var(--text-secondary); border:1px solid var(--border); }
  #tab-season .arch-none { background: var(--surface-1); color: var(--text-muted); border:1px solid var(--border); }
  #tab-season .starter-check { width:15px; height:15px; }
</style>
"""

    section_head = f"""
<section id="tab-season" class="main-tab-panel" hidden>
<div class="card season-controls">
  <h2>Season Analysis &amp; Waiver Radar</h2>
  <p class="card-sub">Upload two fresh Fantrax stat exports every week &mdash; a goalkeeper sheet and an outfielder (D/M/F) sheet, same category-stat format used elsewhere in this project &mdash; and this tracks output vs preseason projection AND vs auction cost across all {len(players)} tracked players ({owned_n} rostered + {fa_n} free agents), classifies players into behavioral archetypes from their actual stat mix, suggests budget-aware waiver replacements for your starting XI, and predicts where the season is heading. State lives in this browser tab only &mdash; use Export/Import snapshot below to carry week-over-week history forward between sessions.</p>
  <div class="flex-row">
    <label class="fld-label" style="margin:0;">Outfielders (D/M/F) CSV<br><input type="file" id="seasonOutfieldFile" accept=".csv"></label>
    <label class="fld-label" style="margin:0;">Goalkeepers CSV<br><input type="file" id="seasonGkFile" accept=".csv"></label>
    <input type="text" id="seasonWeekLabel" class="text-input" placeholder="Week label (e.g. GW3)" style="width:140px; align-self:flex-end;">
    <button class="btn primary" id="seasonLoadBtn" type="button" style="align-self:flex-end;">Load this week's stats</button>
  </div>
  <div class="flex-row" style="margin-top:8px;">
    <button class="btn" id="seasonExportBtn" type="button">Export snapshot</button>
    <button class="btn" id="seasonImportBtn" type="button">Import snapshot</button>
    <input type="file" id="seasonSnapFile" accept=".json" style="display:none;">
  </div>
  <div id="seasonWeeksInfo" style="margin-top:8px; font-size:12px; color:var(--text-secondary);">No weekly data loaded yet &mdash; every panel below will show preseason projections until you load a week.</div>
</div>

<div class="kpi-row" id="seasonKpiRow"></div>

<div class="grid2">
  <div class="card">
    <h2 id="seasonTeamTitle">Emperors United &mdash; roster performance</h2>
    <p class="card-sub">Actual output vs preseason projection and $ paid, worst performers first. Uncheck "Start" for anyone on your bench so replacement radar leaves them alone.</p>
    <div style="overflow-x:auto;"><table class="data-table" id="seasonTeamTable"></table></div>
  </div>
  <div class="card">
    <h2>Replacement radar</h2>
    <p class="card-sub">Free-agent/waiver upgrades for your weakest starting-XI spots, weighted by your remaining waiver budget.</p>
    <div class="season-pick-list" id="seasonReplaceList"></div>
  </div>
</div>

<div class="grid2">
  <div class="card">
    <h2>League-wide breakouts &amp; busts</h2>
    <p class="card-sub">Biggest positive and negative deltas vs preseason projection across all tracked players (min. 3 games sampled).</p>
    <div id="seasonBreakoutBust"></div>
  </div>
  <div class="card">
    <h2>Manager behavior &amp; waiver-budget board</h2>
    <p class="card-sub">Editable remaining waiver budget per manager (default $100), cross-referenced with historical waiver activity, archetype, and this week's biggest roster mover.</p>
    <div style="overflow-x:auto;"><table class="data-table" id="seasonMgrTable"></table></div>
  </div>
</div>

<div class="card">
  <h2>Forward predictions &mdash; projected final standings</h2>
  <p class="card-sub">Rest-of-season projection blends actual per-game form (once enough games are sampled) with preseason projections, shrinking toward the projection early in the sample so one hot/cold week doesn't overreact.</p>
  <div style="overflow-x:auto;"><table class="data-table" id="seasonStandingsTable"></table></div>
</div>

<div class="card">
  <h2>Methodology</h2>
  <p style="font-size:12.5px; line-height:1.6; color:var(--text-secondary);">Each weekly load is stored as its own snapshot (never overwritten) so week-over-week deltas are always available once &ge;2 weeks are loaded, and both files carry their own real "GP" (games played) column so games-played no longer needs to be estimated. Rest-of-season per-game form is a shrinkage blend toward the preseason projection: <code>blended = (games&times;actualFPG + 6&times;projFPG) / (games+6)</code> &mdash; mirroring the same early-season-signal-is-noisy philosophy already used in the Live Auction Assistant's preseason fallback. Replacement suggestions only fire for players marked as starters, once they have &ge;3 games sampled and are running at &lt;85% of their preseason FP/G projection.<br><br><b>Archetype classifier:</b> every category stat (goals, assists, key passes, defensive actions, aerials, clean sheets, saves) is converted to a per-game rate, then to a percentile rank within the player's position among everyone currently loaded (&ge;5 games sampled, same minimum this project's historical real-stats engine uses) &mdash; the same method already used to build <code>real_stats_lookup.json</code>. <b>Defensive stalwart</b> = high defensive/clean-sheet percentile, low attacking percentile. <b>Game changer</b> = high attacking involvement with high week-to-week scoring variance (needs &ge;3 weeks loaded to measure variance directly; before that, an elite attacking percentile alone is used as a provisional read). <b>Streamer</b> = low attacking percentile but a standout percentile in at least one non-goal/assist category (key passes, defensive actions, or aerials, whichever is highest) &mdash; banking points without goals or assists, even as a specialist in just one of those categories rather than an all-rounder in all three. Anyone who doesn't clearly fit one of the three is labeled "Balanced contributor," not force-fit into a bucket. There is no live matchup-sheet feed in this tool, so starting-XI status is a manual per-player toggle you set yourself rather than auto-detected.</p>
</div>
</section>
"""

    js = r"""
<script>
(function(){
  const DATA = __DATA_JSON__;
  const USER_MGR = "Emperors United";
  const MGR_ORDER = __MGR_ORDER_JSON__;
  const SEASON_GAMES = 38;
  const SHRINK_K = 6;
  const SAMPLE_MIN = 3;      // min games for perf-ratio / replacement reads
  const CLASSIFY_MIN_GP = 5; // min games for archetype classification (matches real_stats_lookup.json convention)

  const STATE = { weeks: [], budgets: {}, starters: {}, selectedTeam: USER_MGR };
  MGR_ORDER.forEach(m => STATE.budgets[m] = 100);

  const NON_STAT_COLS = ['ID','Player','Team','Position','RkOv','Status','Opponent','FPts','FP/G','Ros','+/-','GP'];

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

  function esc(s) { return (s==null?'':String(s)).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
  function fmt1(n) { return (n==null || isNaN(n)) ? '&mdash;' : n.toFixed(1); }
  function fmt0(n) { return (n==null || isNaN(n)) ? '&mdash;' : Math.round(n).toLocaleString(); }
  function pct(n) { return (n==null || isNaN(n)) ? '&mdash;' : (n>=0?'+':'') + n.toFixed(0) + '%'; }

  function parseStatsCSV(text, kind) {
    const rows = parseCSV(text);
    if (!rows.length) return null;
    const header = rows[0].map(h => h.trim());
    const idx = {};
    header.forEach((h,i) => { if (idx[h]===undefined) idx[h]=i; });
    if (idx['ID']===undefined || idx['FPts']===undefined || idx['GP']===undefined) {
      alert((kind==='gk'?'Goalkeeper':'Outfielder') + ' CSV missing expected columns (ID, FPts, GP). Got: ' + header.join(', '));
      return null;
    }
    const out = {};
    for (let i=1;i<rows.length;i++) {
      const r = rows[i];
      const rawId = r[idx['ID']];
      if (!rawId) continue;
      const pid = rawId.replace(/\*/g,'');
      const posRaw = idx['Position']!==undefined ? r[idx['Position']] : '';
      const primaryPos = kind==='gk' ? 'G' : ((posRaw||'').split(',')[0].trim()[0] || '');
      const raw = {};
      header.forEach((h,hi) => { if (NON_STAT_COLS.indexOf(h)===-1) raw[h] = parseFloat(r[hi]) || 0; });
      const name = idx['Player']!==undefined ? r[idx['Player']] : null;
      const team = idx['Team']!==undefined ? r[idx['Team']] : null;
      out[pid] = {
        FPts: parseFloat(r[idx['FPts']]) || 0,
        FPG: idx['FP/G']!==undefined ? (parseFloat(r[idx['FP/G']]) || 0) : 0,
        GP: parseInt(r[idx['GP']],10) || 0,
        pos: primaryPos, name, team, raw,
      };
      if (!DATA.players[pid]) {
        DATA.players[pid] = { id: pid, name: name || pid, team: team || '', pos: primaryPos,
          owned: false, owner: null, bid: 0, projFPG: 0, projPoints: 0, confidence: null, v2Points: 0,
          fairValue: null, verdict: null, deltaPct: null, noProjection: true };
      }
    }
    return out;
  }

  function loadWeek(outfieldText, gkText, label) {
    const a = outfieldText ? parseStatsCSV(outfieldText, 'outfield') : null;
    const b = gkText ? parseStatsCSV(gkText, 'gk') : null;
    if (!a && !b) return false;
    const merged = Object.assign({}, a||{}, b||{});
    STATE.weeks.push({ label: label || ('Week ' + (STATE.weeks.length+1)), stats: merged });
    return true;
  }

  function latestWeek() { return STATE.weeks.length ? STATE.weeks[STATE.weeks.length-1] : null; }
  function priorWeek() { return STATE.weeks.length>1 ? STATE.weeks[STATE.weeks.length-2] : null; }

  function metricsFor(pid) {
    const p = DATA.players[pid];
    if (!p) return null;
    const wk = latestWeek();
    const live = wk ? wk.stats[pid] : null;
    const actualFPts = live ? live.FPts : 0;
    const gamesPlayed = live ? (live.GP||0) : 0;
    const actualFPG = live ? (live.FPG || (gamesPlayed>0 ? actualFPts/gamesPlayed : 0)) : 0;
    const hasProjection = !p.noProjection && p.projFPG > 0;
    const sampleOk = gamesPlayed >= SAMPLE_MIN;
    const perfRatio = (hasProjection && actualFPG > 0) ? (actualFPG / p.projFPG) : null;
    const blendedFPG = hasProjection
      ? ((gamesPlayed*actualFPG) + (SHRINK_K*p.projFPG)) / (gamesPlayed+SHRINK_K)
      : actualFPG;
    const gamesRemaining = Math.max(0, SEASON_GAMES - gamesPlayed);
    const projRest = blendedFPG * gamesRemaining;
    const projFinal = hasProjection ? (actualFPts + projRest) : (live ? actualFPts + projRest : p.projPoints);
    const pw = priorWeek();
    const priorLive = pw ? pw.stats[pid] : null;
    const wowDelta = (priorLive && live) ? (actualFPts - priorLive.FPts) : null;
    return { p, live, actualFPts, actualFPG, gamesPlayed, hasProjection, sampleOk, perfRatio, blendedFPG, gamesRemaining, projRest, projFinal, wowDelta };
  }

  function rosterFor(mgr) {
    return Object.keys(DATA.players).filter(pid => DATA.players[pid].owner === mgr);
  }

  function isStarter(pid) {
    return STATE.starters[pid] !== false; // default true (starter) unless explicitly unchecked
  }

  // ---- archetype classification ----
  function rateFor(row) {
    const gp = row.GP || 0;
    if (gp <= 0) return null;
    if (row.pos === 'G') {
      const Sv = row.raw.Sv||0, GA = row.raw.GA||0, CS = row.raw.CS||0, HCS = row.raw.HCS||0, Sm = row.raw.Sm||0;
      return { sv_pg: Sv/gp, ga_pg: GA/gp, cs_rate: CS/gp, hcs_pg: HCS/gp, sm_pg: Sm/gp, save_pct: Sv/Math.max(1,Sv+GA) };
    }
    const primary = (row.pos||'')[0];
    const TkW = row.raw.TkW||0, Int = row.raw.Int||0, CLR = row.raw.CLR||0;
    const defActions = primary === 'F' ? (TkW+Int) : (TkW+Int+CLR);
    return {
      goals_pg: (row.raw.G||0)/gp, assists_pg: (row.raw.AT||0)/gp, kp_pg: (row.raw.KP||0)/gp,
      sot_pg: (row.raw.SOT||0)/gp, def_actions_pg: defActions/gp, aer_pg: (row.raw.AER||0)/gp,
      cs_rate: (row.raw.CS||0)/gp, tkw_pg: TkW/gp, int_pg: Int/gp, clr_pg: CLR/gp,
      bcm_pg: (row.raw.BCM||0)/gp, dis_pg: (row.raw.DIS||0)/gp,
    };
  }

  let __pctCache = null, __pctCacheWeekLen = -1;
  function computePercentiles() {
    const wk = latestWeek();
    if (!wk) return {};
    if (__pctCache && __pctCacheWeekLen === STATE.weeks.length) return __pctCache;
    const groups = {};
    const rates = {};
    Object.keys(wk.stats).forEach(pid => {
      const row = wk.stats[pid];
      if (!row.GP || row.GP < CLASSIFY_MIN_GP) return;
      const rr = rateFor(row);
      if (!rr) return;
      rates[pid] = rr;
      const pos = row.pos === 'G' ? 'G' : row.pos;
      (groups[pos] = groups[pos] || []).push(pid);
    });
    const outfieldFields = ['goals_pg','assists_pg','kp_pg','def_actions_pg','aer_pg','cs_rate'];
    const gkFields = ['sv_pg','cs_rate','save_pct'];
    const pctOut = {};
    Object.keys(groups).forEach(pos => {
      const fields = pos === 'G' ? gkFields : outfieldFields;
      const pids = groups[pos];
      fields.forEach(f => {
        const vals = pids.map(p => rates[p][f]);
        pids.forEach(p => {
          const v = rates[p][f];
          const rank = vals.filter(x => x <= v).length / vals.length;
          pctOut[p] = pctOut[p] || {};
          pctOut[p][f] = rank;
        });
      });
    });
    __pctCache = pctOut; __pctCacheWeekLen = STATE.weeks.length;
    return pctOut;
  }

  function varianceFor(pid) {
    if (STATE.weeks.length < 3) return null;
    const deltas = [];
    for (let i=1;i<STATE.weeks.length;i++) {
      const prev = STATE.weeks[i-1].stats[pid], cur = STATE.weeks[i].stats[pid];
      if (prev && cur) deltas.push(cur.FPts - prev.FPts);
    }
    if (deltas.length < 2) return null;
    const mean = deltas.reduce((a,b)=>a+b,0) / deltas.length;
    if (mean <= 0) return null;
    const variance = deltas.reduce((a,b)=>a+(b-mean)*(b-mean),0) / deltas.length;
    return { cv: Math.sqrt(variance)/mean, weeksUsed: deltas.length };
  }

  function classify(pid) {
    const wk = latestWeek();
    if (!wk) return null;
    const row = wk.stats[pid];
    if (!row) return null;
    if (!row.GP || row.GP < CLASSIFY_MIN_GP) return { tag: 'none', label: 'Insufficient sample', detail: (row.GP||0) + ' games played (need ' + CLASSIFY_MIN_GP + '+)' };
    const pctAll = computePercentiles();
    const pc = pctAll[pid];
    if (!pc) return { tag: 'none', label: 'Insufficient sample', detail: 'not enough same-position players loaded yet to rank percentiles' };

    if (row.pos === 'G') {
      if (pc.cs_rate >= 0.7 && pc.sv_pg < 0.5) return { tag:'stalwart', label:'Defensive stalwart', detail:`Clean-sheet rate in the top ${Math.round((1-pc.cs_rate)*100)}% of goalkeepers with only middling save volume — the defense in front of him is doing the heavy lifting.` };
      if (pc.sv_pg >= 0.7) return { tag:'stalwart', label:'Defensive stalwart', detail:`Save volume in the top ${Math.round((1-pc.sv_pg)*100)}% of goalkeepers — a busy shot-stopper racking up points on volume.` };
      return { tag:'balanced', label:'Balanced contributor', detail:'No standout goalkeeper trait yet.' };
    }

    const attack = ((pc.goals_pg||0) + (pc.assists_pg||0)) / 2;
    // Max, not average, of the three secondary categories: a player who is
    // elite in just ONE non-goal/assist category (e.g. a pure creator with
    // huge key-pass volume but little defensive work) should still read as
    // a streamer, rather than being averaged down by categories they don't
    // specialize in.
    const secondary = Math.max(pc.kp_pg||0, pc.def_actions_pg||0, pc.aer_pg||0);
    const defense = ((pc.cs_rate||0) + (pc.def_actions_pg||0)) / 2;
    const variance = varianceFor(pid);

    if (defense >= 0.70 && attack < 0.50) {
      return { tag:'stalwart', label:'Defensive stalwart', detail:`Defensive/clean-sheet percentile ${Math.round(defense*100)} vs attacking percentile ${Math.round(attack*100)} — banks points defensively, not going forward.` };
    }
    if (variance && variance.cv >= 0.55 && attack >= 0.55) {
      return { tag:'gamechanger', label:'Game changer', detail:`Week-to-week scoring swings hard (CV ${variance.cv.toFixed(2)} over ${variance.weeksUsed} week-over-week samples) with strong attacking involvement (${Math.round(attack*100)}th percentile) — explosive when it lands, quiet when it doesn't.` };
    }
    if (!variance && attack >= 0.80) {
      return { tag:'gamechanger', label:'Game changer (provisional)', detail:`Elite attacking involvement (${Math.round(attack*100)}th percentile goals+assists) suggests boom/bust upside — load 2 more weeks to confirm from actual scoring variance.` };
    }
    if (attack < 0.55 && secondary >= 0.65) {
      return { tag:'streamer', label:'Streamer', detail:`Secondary-stat percentile ${Math.round(secondary*100)} (key passes/defensive actions/aerials) well above attacking percentile ${Math.round(attack*100)} — banks points without needing goals or assists.` };
    }
    return { tag:'balanced', label:'Balanced contributor', detail:`No single trait dominates (attack ${Math.round(attack*100)}th, secondary ${Math.round(secondary*100)}th, defense ${Math.round(defense*100)}th percentile).` };
  }

  function archChip(arch) {
    if (!arch) return '';
    const cls = arch.tag === 'none' ? 'arch-none' : ('arch-' + arch.tag);
    return `<span class="arch-chip ${cls}" title="${esc(arch.detail)}">${esc(arch.label)}</span>`;
  }

  function renderKpis() {
    const wk = latestWeek();
    const el = document.getElementById('seasonKpiRow');
    if (!wk) {
      el.innerHTML = '<div class="stat-tile"><div class="tile-label">Weeks loaded</div><div class="tile-value">0</div><div class="tile-sub">Load a weekly stats upload to activate live tracking</div></div>';
      return;
    }
    const allIds = Object.keys(DATA.players);
    const withSample = allIds.map(metricsFor).filter(m => m && m.sampleOk && m.hasProjection);
    const avgRatio = withSample.length ? withSample.reduce((s,m)=>s+m.perfRatio,0)/withSample.length : null;
    const euIds = rosterFor(USER_MGR).map(metricsFor).filter(Boolean);
    const euWithSample = euIds.filter(m=>m.sampleOk && m.hasProjection);
    const euAvgRatio = euWithSample.length ? euWithSample.reduce((s,m)=>s+m.perfRatio,0)/euWithSample.length : null;
    const euTotal = euIds.reduce((s,m)=>s+m.actualFPts,0);
    const tiles = [
      {label:'Weeks loaded', value: STATE.weeks.length, sub: wk.label + ' is latest'},
      {label:'Players with &ge;3 games sampled', value: withSample.length + ' / ' + allIds.length, sub: 'league-wide'},
      {label:'League avg form vs projection', value: avgRatio!=null ? pct((avgRatio-1)*100) : '&mdash;', sub: 'FP/G actual &divide; projected'},
      {label:'Emperors United avg form', value: euAvgRatio!=null ? pct((euAvgRatio-1)*100) : '&mdash;', sub: euAvgRatio!=null && euAvgRatio<0.95 ? 'below projection &mdash; check replacement radar' : 'on/above projection'},
      {label:'Emperors United FPts to date', value: fmt0(euTotal), sub: 'sum of latest-week season totals'},
    ];
    el.innerHTML = tiles.map(t => `<div class="stat-tile"><div class="tile-label">${t.label}</div><div class="tile-value">${t.value}</div><div class="tile-sub">${t.sub}</div></div>`).join('');
  }

  function renderWeeksInfo() {
    const el = document.getElementById('seasonWeeksInfo');
    if (!STATE.weeks.length) { el.innerHTML = 'No weekly data loaded yet &mdash; every panel below will show preseason projections until you load a week.'; return; }
    el.innerHTML = 'Loaded weeks: ' + STATE.weeks.map((w,i) => `<span class="season-week-pill${i===STATE.weeks.length-1?' active':''}">${esc(w.label)}</span>`).join(' ') +
      (STATE.weeks.length>1 ? ' &mdash; week-over-week deltas active.' : ' &mdash; load a second week to unlock week-over-week deltas.') +
      (STATE.weeks.length>2 ? ' Variance-based Game changer read is active (&ge;3 weeks).' : '');
  }

  function renderTeamTable() {
    const mgr = STATE.selectedTeam;
    document.getElementById('seasonTeamTitle').textContent = mgr + ' — roster performance';
    const ids = rosterFor(mgr);
    const rows = ids.map(metricsFor).filter(Boolean);
    const wk = latestWeek();
    const table = document.getElementById('seasonTeamTable');
    const isUserTeam = mgr === USER_MGR;
    if (!wk) {
      rows.sort((a,b) => (b.p.deltaPct||0) - (a.p.deltaPct||0));
      table.innerHTML = '<thead><tr>' + (isUserTeam?'<th>Start</th>':'') + '<th>Player</th><th>Pos</th><th class="num">Bid</th><th class="num">Proj FPG</th><th class="num">Fair value</th><th>Verdict</th></tr></thead><tbody>' +
        rows.map(m => `<tr>${isUserTeam?`<td><input type="checkbox" class="starter-check" data-pid="${esc(m.p.id)}" ${isStarter(m.p.id)?'checked':''}></td>`:''}<td>${esc(m.p.name)}</td><td>${esc(m.p.pos)}</td><td class="num">$${fmt0(m.p.bid)}</td><td class="num">${fmt1(m.p.projFPG)}</td><td class="num">${m.p.fairValue!=null?('$'+fmt0(m.p.fairValue)):'&mdash;'}</td><td>${esc(m.p.verdict||'&mdash;')}</td></tr>`).join('') +
        '</tbody>';
      wireStarterChecks(table);
      return;
    }
    rows.sort((a,b) => {
      const ar = a.perfRatio==null ? 1 : a.perfRatio, br = b.perfRatio==null ? 1 : b.perfRatio;
      return ar - br;
    });
    table.innerHTML = '<thead><tr>' + (isUserTeam?'<th>Start</th>':'') + '<th>Player</th><th>Pos</th><th>Archetype</th><th class="num">Bid</th><th class="num">FPts</th><th class="num">FP/G</th><th class="num">vs Proj</th><th class="num">$/pt</th></tr></thead><tbody>' +
      rows.map(m => {
        const vsProj = m.perfRatio!=null ? pct((m.perfRatio-1)*100) : (m.gamesPlayed>0 ? 'no proj' : 'no games yet');
        const cls = m.perfRatio!=null ? (m.perfRatio>=1?'up':(m.perfRatio<0.85?'down':'')) : '';
        const perPt = m.actualFPts>0 ? '$'+(m.p.bid/m.actualFPts).toFixed(2) : '&mdash;';
        const arch = classify(m.p.id);
        return `<tr>${isUserTeam?`<td><input type="checkbox" class="starter-check" data-pid="${esc(m.p.id)}" ${isStarter(m.p.id)?'checked':''}></td>`:''}<td>${esc(m.p.name)}</td><td>${esc(m.p.pos)}</td><td>${archChip(arch)}</td><td class="num">$${fmt0(m.p.bid)}</td><td class="num">${fmt1(m.actualFPts)}</td><td class="num">${fmt1(m.actualFPG)}</td><td class="num ${cls}">${vsProj}</td><td class="num">${perPt}</td></tr>`;
      }).join('') + '</tbody>';
    wireStarterChecks(table);
  }

  function wireStarterChecks(table) {
    table.querySelectorAll('.starter-check').forEach(cb => {
      cb.addEventListener('change', e => {
        STATE.starters[e.target.dataset.pid] = e.target.checked;
        renderReplaceList();
      });
    });
  }

  function posOverlap(a, b) {
    const as = (a||'').split(',').map(s=>s.trim()).filter(Boolean);
    const bs = (b||'').split(',').map(s=>s.trim()).filter(Boolean);
    return as.some(x => bs.includes(x));
  }

  function renderReplaceList() {
    const mgr = STATE.selectedTeam;
    const wk = latestWeek();
    const el = document.getElementById('seasonReplaceList');
    if (!wk) { el.innerHTML = '<div class="empty-state">Load a weekly stats upload to activate replacement suggestions &mdash; shown here purely off preseason fair value until then.</div>'; return; }
    const ids = rosterFor(mgr).filter(isStarter).map(metricsFor).filter(m => m && m.sampleOk && m.hasProjection && m.perfRatio < 0.85);
    if (!ids.length) { el.innerHTML = '<div class="empty-state">No underperforming starters (&ge;3 games, &lt;85% of projected FP/G) found for ' + esc(mgr) + ' yet.</div>'; return; }
    ids.sort((a,b) => a.perfRatio - b.perfRatio);
    const faPool = Object.keys(DATA.players).map(pid=>DATA.players[pid]).filter(p => !p.owned);
    const budget = STATE.budgets[mgr] != null ? STATE.budgets[mgr] : 100;
    const html = ids.slice(0,6).map(m => {
      const myArch = classify(m.p.id);
      const cands = faPool.filter(p => posOverlap(p.pos, m.p.pos))
        .map(p => { const cm = metricsFor(p.id); return {p, cm}; })
        .filter(x => x.cm)
        .sort((a,b) => {
          const av = a.cm.sampleOk ? a.cm.actualFPG : a.p.projFPG;
          const bv = b.cm.sampleOk ? b.cm.actualFPG : b.p.projFPG;
          return bv - av;
        }).slice(0,3);
      const candHtml = cands.map(x => {
        const wkStats = latestWeek().stats[x.p.id];
        const rosPct = x.p.owned ? null : (wkStats ? wkStats.Ros : null);
        const cheap = rosPct && parseFloat(rosPct) < 30;
        const afford = cheap ? 'likely a cheap claim within your $' + fmt0(budget) + ' budget' : 'contested pickup &mdash; expect a bigger FAAB bid vs your $' + fmt0(budget);
        const form = x.cm.sampleOk ? (fmt1(x.cm.actualFPG) + ' FP/G actual') : (fmt1(x.p.projFPG) + ' FP/G projected (too early for live form)');
        const candArch = classify(x.p.id);
        return `<div class="spr-cand">&rarr; <b>${esc(x.p.name)}</b> (${esc(x.p.pos)}, ${esc(x.p.team)}) ${archChip(candArch)} &mdash; ${form}, rostered ${rosPct||'&mdash;'} &mdash; ${afford}</div>`;
      }).join('');
      return `<div class="season-pick-row"><div class="spr-head"><span>${esc(m.p.name)} (${esc(m.p.pos)}) ${archChip(myArch)}</span><span class="down">${pct((m.perfRatio-1)*100)}</span></div><div class="spr-sub">Bid $${fmt0(m.p.bid)} &middot; ${fmt1(m.actualFPG)} FP/G actual vs ${fmt1(m.p.projFPG)} projected over ${m.gamesPlayed} games</div>${candHtml || '<div class="spr-cand">No same-position free agent found in the tracked pool.</div>'}</div>`;
    }).join('');
    el.innerHTML = html;
  }

  function renderBreakoutBust() {
    const wk = latestWeek();
    const el = document.getElementById('seasonBreakoutBust');
    if (!wk) { el.innerHTML = '<div class="empty-state">Load a weekly stats upload to surface breakouts and busts.</div>'; return; }
    const all = Object.keys(DATA.players).map(metricsFor).filter(m => m && m.sampleOk && m.hasProjection);
    if (!all.length) { el.innerHTML = '<div class="empty-state">No players with &ge;3 games sampled yet.</div>'; return; }
    const breakouts = [...all].sort((a,b)=>b.perfRatio-a.perfRatio).slice(0,5);
    const busts = [...all].sort((a,b)=>a.perfRatio-b.perfRatio).slice(0,5);
    function row(m, isBreakout) {
      const tag = m.p.owned ? (m.p.owner===USER_MGR ? 'on your roster' : ('rostered by ' + esc(m.p.owner))) : 'free agent';
      const advice = isBreakout
        ? (m.p.owned ? (m.p.owner===USER_MGR ? 'ride it' : 'trade bait &mdash; ' + esc(m.p.owner) + ' may overvalue on reputation now') : 'waiver target')
        : (m.p.owned ? (m.p.owner===USER_MGR ? 'consider cutting' : esc(m.p.owner) + ' may be sunk-cost holding at $' + fmt0(m.p.bid)) : 'avoid');
      const arch = classify(m.p.id);
      return `<div class="season-pick-row"><div class="spr-head"><span>${esc(m.p.name)} (${esc(m.p.pos)}, ${esc(m.p.team)}) ${archChip(arch)}</span><span class="${isBreakout?'up':'down'}">${pct((m.perfRatio-1)*100)}</span></div><div class="spr-sub">${tag} &middot; ${fmt1(m.actualFPG)} FP/G vs ${fmt1(m.p.projFPG)} proj &middot; ${esc(advice)}</div></div>`;
    }
    el.innerHTML = '<h3>Breakouts</h3><div class="season-pick-list">' + breakouts.map(m=>row(m,true)).join('') + '</div>' +
      '<h3 style="margin-top:14px;">Busts</h3><div class="season-pick-list">' + busts.map(m=>row(m,false)).join('') + '</div>';
  }

  function renderMgrTable() {
    const wk = latestWeek();
    const table = document.getElementById('seasonMgrTable');
    const rowsHtml = MGR_ORDER.map(mgr => {
      const prof = DATA.mgrProfiles[mgr] || {};
      const t = DATA.mgrTxn[mgr] || {};
      let mover = '&mdash;';
      if (wk) {
        const ms = rosterFor(mgr).map(metricsFor).filter(m => m && m.sampleOk && m.hasProjection);
        if (ms.length) {
          ms.sort((a,b) => Math.abs(b.perfRatio-1) - Math.abs(a.perfRatio-1));
          const top = ms[0];
          mover = esc(top.p.name) + ' (' + pct((top.perfRatio-1)*100) + ')';
        }
      }
      const isEu = mgr === USER_MGR;
      return `<tr${isEu?' class="eu-row"':''}><td>${esc(mgr)}</td><td><input type="number" class="budget-input" data-mgr="${esc(mgr)}" value="${STATE.budgets[mgr]}" min="0" step="1"></td><td class="num">${fmt0(t.waiverMoves||0)}</td><td class="num">${t.hitRate!=null?t.hitRate.toFixed(0)+'%':'&mdash;'}</td><td style="font-size:11px; color:var(--text-secondary);">${esc(prof.archetype||'')}</td><td style="font-size:11.5px;">${mover}</td></tr>`;
    }).join('');
    table.innerHTML = '<thead><tr><th>Manager</th><th>Waiver $ left</th><th class="num">Hist. waiver moves</th><th class="num">Hist. hit rate</th><th>Archetype</th><th>Biggest mover this week</th></tr></thead><tbody>' + rowsHtml + '</tbody>';
    table.querySelectorAll('.budget-input').forEach(inp => {
      inp.addEventListener('change', e => {
        STATE.budgets[e.target.dataset.mgr] = parseFloat(e.target.value) || 0;
        renderReplaceList();
      });
    });
  }

  function renderStandings() {
    const table = document.getElementById('seasonStandingsTable');
    const wk = latestWeek();
    const rows = MGR_ORDER.map(mgr => {
      const ms = rosterFor(mgr).map(metricsFor).filter(Boolean);
      const projTotal = ms.reduce((s,m)=>s+(m.projFinal||0),0);
      const preseasonTotal = ms.reduce((s,m)=>s+(m.p.projPoints||0),0);
      const actualToDate = ms.reduce((s,m)=>s+m.actualFPts,0);
      return { mgr, projTotal, preseasonTotal, actualToDate };
    });
    rows.sort((a,b) => b.projTotal - a.projTotal);
    table.innerHTML = '<thead><tr><th>#</th><th>Manager</th><th class="num">FPts to date</th><th class="num">Projected final</th><th class="num">vs preseason proj</th></tr></thead><tbody>' +
      rows.map((r,i) => {
        const delta = r.projTotal - r.preseasonTotal;
        const cls = delta>0?'up':(delta<0?'down':'');
        const isEu = r.mgr === USER_MGR;
        return `<tr${isEu?' class="eu-row"':''}><td>${i+1}</td><td>${esc(r.mgr)}</td><td class="num">${wk?fmt0(r.actualToDate):'&mdash;'}</td><td class="num">${fmt0(r.projTotal)}</td><td class="num ${cls}">${delta>=0?'+':''}${fmt0(delta)}</td></tr>`;
      }).join('') + '</tbody>';
  }

  function renderAll() {
    __pctCache = null;
    renderKpis();
    renderWeeksInfo();
    renderTeamTable();
    renderReplaceList();
    renderBreakoutBust();
    renderMgrTable();
    renderStandings();
  }

  function readFile(input) {
    return new Promise((resolve) => {
      const file = input.files[0];
      if (!file) { resolve(null); return; }
      const reader = new FileReader();
      reader.onload = ev => resolve(ev.target.result);
      reader.readAsText(file);
    });
  }

  document.getElementById('seasonLoadBtn').addEventListener('click', async () => {
    const outfieldInput = document.getElementById('seasonOutfieldFile');
    const gkInput = document.getElementById('seasonGkFile');
    if (!outfieldInput.files[0] && !gkInput.files[0]) { alert('Choose at least one of the two stat files first.'); return; }
    const [outfieldText, gkText] = await Promise.all([readFile(outfieldInput), readFile(gkInput)]);
    const label = document.getElementById('seasonWeekLabel').value.trim();
    if (loadWeek(outfieldText, gkText, label)) {
      document.getElementById('seasonWeekLabel').value = '';
      outfieldInput.value = ''; gkInput.value = '';
      renderAll();
    } else {
      alert('Could not parse either file.');
    }
  });

  document.getElementById('seasonExportBtn').addEventListener('click', () => {
    const snap = { weeks: STATE.weeks, budgets: STATE.budgets, starters: STATE.starters, players: DATA.players };
    const blob = new Blob([JSON.stringify(snap)], {type:'application/json'});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'kbp_season_snapshot.json';
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
  });
  document.getElementById('seasonImportBtn').addEventListener('click', () => document.getElementById('seasonSnapFile').click());
  document.getElementById('seasonSnapFile').addEventListener('change', e => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = ev => {
      try {
        const snap = JSON.parse(ev.target.result);
        if (Array.isArray(snap.weeks)) STATE.weeks = snap.weeks;
        if (snap.budgets) Object.assign(STATE.budgets, snap.budgets);
        if (snap.starters) Object.assign(STATE.starters, snap.starters);
        if (snap.players) Object.keys(snap.players).forEach(pid => { if (!DATA.players[pid]) DATA.players[pid] = snap.players[pid]; });
        renderAll();
        alert('Imported snapshot with ' + STATE.weeks.length + ' week(s).');
      } catch (err) { alert('Could not parse that snapshot file: ' + err.message); }
    };
    reader.readAsText(file);
    e.target.value = '';
  });

  let __seasonInited = false;
  window.initTab_season = function(){
    if (__seasonInited) return;
    __seasonInited = true;
    renderAll();
  };

  // Exposed so the Manager Analysis tab can read this tab's loaded weekly stats
  // (player-stats-wise / position-stats-wise breakdowns) without a duplicate upload.
  // DATA and STATE are live references — STATE.weeks is only ever pushed to, never
  // reassigned, so this stays in sync automatically as new weeks are loaded here.
  window.SEASON_TAB = { DATA, STATE, metricsFor, rosterFor, isStarter, classify, rateFor, latestWeek, priorWeek };
})();
</script>
"""
    js = js.replace('__DATA_JSON__', data_json).replace('__MGR_ORDER_JSON__', mgr_order_json)

    out = style + section_head + js
    out_path = os.path.join(FANTRAX_DIR, 'tab_season.html')
    with open(out_path, 'w') as f:
        f.write(out)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB — {len(players)} players ({owned_n} rostered + {fa_n} FA)')


if __name__ == '__main__':
    build()
