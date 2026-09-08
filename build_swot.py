import json

with open("swot_data.json") as f:
    data = json.load(f)
with open("swot_addon_data.json") as f:
    addon = json.load(f)
data.update(addon)
data_json = json.dumps(data)

html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Emperors United — 2026-27 SWOT Analysis</title>
<style>
  :root {
    color-scheme: light;
    --surface-1:      #fcfcfb;
    --page-plane:     #f9f9f7;
    --text-primary:   #0b0b0b;
    --text-secondary: #52514e;
    --text-muted:     #898781;
    --gridline:       #e1e0d9;
    --baseline:       #c3c2b7;
    --border:         rgba(11,11,11,0.10);
    --series-f:       #2a78d6;
    --series-m:       #eb6834;
    --series-d:       #1baf7a;
    --series-g:       #eda100;
    --accent:         #2a78d6;
    --gray-mark:      #c3c2b7;
    --status-good:    #0ca30c;
    --status-critical:#d03b3b;
    --strength:       #e6f2fc;
    --weakness:       #fbeceb;
    --opportunity:    #eaf7ee;
    --threat:         #fdf3e3;
    --strength-ink:   #184f95;
    --weakness-ink:   #a02a2a;
    --opportunity-ink:#0f7a34;
    --threat-ink:     #a3690a;
    --card-shadow: 0 1px 2px rgba(11,11,11,0.06);
    background: var(--page-plane);
    color: var(--text-primary);
  }
  @media (prefers-color-scheme: dark) {
    :root:where(:not([data-theme="light"])) {
      color-scheme: dark;
      --surface-1:      #1a1a19;
      --page-plane:     #0d0d0d;
      --text-primary:   #ffffff;
      --text-secondary: #c3c2b7;
      --text-muted:     #898781;
      --gridline:       #2c2c2a;
      --baseline:       #383835;
      --border: rgba(255,255,255,0.10);
      --series-f:       #3987e5;
      --series-m:       #d95926;
      --series-d:       #199e70;
      --series-g:       #c98500;
      --accent:         #3987e5;
      --gray-mark:      #45453f;
      --status-good:    #0ca30c;
      --status-critical:#e66767;
      --strength: rgba(57,135,229,0.13);
      --weakness: rgba(230,103,103,0.13);
      --opportunity: rgba(12,163,12,0.13);
      --threat: rgba(201,133,0,0.15);
      --strength-ink:   #8fbcf0;
      --weakness-ink:   #f0a4a4;
      --opportunity-ink:#7fd89a;
      --threat-ink:     #e0b357;
      --card-shadow: 0 1px 2px rgba(0,0,0,0.4);
    }
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --surface-1:      #1a1a19;
    --page-plane:     #0d0d0d;
    --text-primary:   #ffffff;
    --text-secondary: #c3c2b7;
    --text-muted:     #898781;
    --gridline:       #2c2c2a;
    --baseline:       #383835;
    --border: rgba(255,255,255,0.10);
    --series-f:       #3987e5;
    --series-m:       #d95926;
    --series-d:       #199e70;
    --series-g:       #c98500;
    --accent:         #3987e5;
    --gray-mark:      #45453f;
    --status-good:    #0ca30c;
    --status-critical:#e66767;
    --strength: rgba(57,135,229,0.13);
    --weakness: rgba(230,103,103,0.13);
    --opportunity: rgba(12,163,12,0.13);
    --threat: rgba(201,133,0,0.15);
    --strength-ink:   #8fbcf0;
    --weakness-ink:   #f0a4a4;
    --opportunity-ink:#7fd89a;
    --threat-ink:     #e0b357;
    --card-shadow: 0 1px 2px rgba(0,0,0,0.4);
  }

  * { box-sizing: border-box; }
  html, body { margin:0; padding:0; }
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .viz-root { max-width: 1100px; margin: 0 auto; padding: 28px 20px 60px; }

  header.top { margin-bottom: 22px; }
  header.top .eyebrow { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--text-muted); margin-bottom: 6px; }
  header.top h1 { font-size: 24px; margin: 0 0 6px; font-weight: 700; letter-spacing: -0.01em; }
  header.top p { margin: 0; color: var(--text-secondary); font-size: 13.5px; max-width: 720px; line-height: 1.5; }
  .theme-toggle {
    border: 1px solid var(--border); background: var(--surface-1); color: var(--text-secondary);
    border-radius: 8px; padding: 7px 12px; font-size: 12.5px; cursor: pointer; font-family: inherit; float:right;
  }

  .kpi-row { display:grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 26px; }
  .stat-tile {
    background: var(--surface-1); border:1px solid var(--border); border-radius: 12px; padding: 14px 16px;
    box-shadow: var(--card-shadow);
  }
  .stat-tile .tile-label { font-size: 12px; color: var(--text-muted); margin-bottom: 6px; }
  .stat-tile .tile-value { font-size: 24px; font-weight: 700; }
  .stat-tile .tile-sub { font-size: 12px; color: var(--text-secondary); margin-top: 4px; }

  section.card {
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 14px;
    padding: 18px 20px 16px; margin-bottom: 22px; box-shadow: var(--card-shadow);
  }
  section.card h2 { font-size: 15.5px; margin: 0 0 2px; font-weight: 700; }
  section.card .card-sub { font-size: 12.5px; color: var(--text-secondary); margin: 0 0 14px; }

  .swot-grid { display:grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .swot-box { border-radius: 12px; padding: 16px 18px; }
  .swot-box h3 { margin: 0 0 10px; font-size: 14px; font-weight: 800; letter-spacing: .01em; display:flex; align-items:center; gap:7px;}
  .swot-box ul { margin: 0; padding-left: 18px; }
  .swot-box li { font-size: 13px; line-height: 1.55; margin-bottom: 10px; color: var(--text-primary); }
  .swot-box li:last-child { margin-bottom: 0; }
  .swot-box .tag { font-size: 10.5px; font-weight: 700; padding: 1px 6px; border-radius: 5px; background: rgba(0,0,0,.06); margin-right:4px;}
  .s-box { background: var(--strength); } .s-box h3 { color: var(--strength-ink); }
  .w-box { background: var(--weakness); } .w-box h3 { color: var(--weakness-ink); }
  .o-box { background: var(--opportunity); } .o-box h3 { color: var(--opportunity-ink); }
  .t-box { background: var(--threat); } .t-box h3 { color: var(--threat-ink); }

  svg text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .axis-label { fill: var(--text-muted); font-size: 11px; }
  .gridline { stroke: var(--gridline); stroke-width: 1; }
  .data-label { fill: var(--text-secondary); font-size: 11px; font-weight: 600; }
  .tooltip {
    position: absolute; pointer-events:none; background: var(--text-primary); color: var(--surface-1);
    font-size: 12px; padding: 7px 10px; border-radius: 8px; opacity: 0; transition: opacity .1s;
    z-index: 20; max-width: 220px; box-shadow: 0 4px 12px rgba(0,0,0,.2); line-height: 1.4;
  }
  .tooltip .tt-title { font-weight: 700; margin-bottom: 2px; }
  .chart-wrap { position: relative; }
  .legend { display:flex; gap: 14px; flex-wrap: wrap; margin: 2px 0 10px; }
  .legend .item { display:flex; align-items:center; gap: 6px; font-size: 12.5px; color: var(--text-secondary); }
  .legend .swatch { width: 10px; height: 10px; border-radius: 3px; display:inline-block; }

  table.roster-table { width:100%; border-collapse: collapse; font-size: 12.5px; }
  table.roster-table th, table.roster-table td { text-align: right; padding: 6px 8px; border-bottom: 1px solid var(--gridline); font-variant-numeric: tabular-nums; }
  table.roster-table th:first-child, table.roster-table td:first-child { text-align:left; font-variant-numeric: normal; }
  table.roster-table th:nth-child(2), table.roster-table td:nth-child(2) { text-align:left; }
  table.roster-table th { color: var(--text-muted); font-weight: 600; }
  .conf { font-size: 10.5px; padding: 1px 6px; border-radius: 5px; }
  .conf-high { background: rgba(12,163,12,.15); color: var(--status-good); }
  .conf-medium { background: rgba(237,161,0,.18); color: #a3690a; }
  .conf-low { background: rgba(208,59,59,.15); color: var(--status-critical); }

  table.tier-table { width:100%; border-collapse: collapse; font-size: 12.5px; margin-bottom: 18px; }
  table.tier-table th, table.tier-table td { text-align: right; padding: 6px 8px; border-bottom: 1px solid var(--gridline); font-variant-numeric: tabular-nums; }
  table.tier-table th:first-child, table.tier-table td:first-child { text-align:left; font-variant-numeric: normal; }
  table.tier-table th { color: var(--text-muted); font-weight: 600; }

  .note {
    font-size: 12.5px; color: var(--text-secondary); background: var(--page-plane); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 22px; line-height: 1.5;
  }
  .note b { color: var(--text-primary); }
  .note.warn { border-color: rgba(237,161,0,.4); background: var(--threat); }
  footer.src { font-size: 11.5px; color: var(--text-muted); text-align:center; margin-top: 30px; }

  /* Manager profile cards */
  .mgr-grid { display:grid; grid-template-columns: repeat(2, 1fr); gap: 12px; }
  .mgr-card { border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
  .mgr-card.is-eu { border-color: var(--accent); border-width: 2px; background: var(--strength); }
  .mgr-card .mgr-name { font-size: 14px; font-weight: 700; margin-bottom: 2px; }
  .mgr-card .mgr-tag { font-size: 11.5px; color: var(--text-secondary); margin-bottom: 10px; }
  .mgr-posbar { display:flex; height: 10px; border-radius: 5px; overflow:hidden; margin-bottom: 8px; }
  .mgr-posbar span { height:100%; }
  .mgr-stats { display:flex; flex-wrap:wrap; gap: 6px 14px; font-size: 11.5px; color: var(--text-secondary); }
  .mgr-stats b { color: var(--text-primary); }
  .mgr-clubs { margin-top: 8px; font-size: 11.5px; color: var(--text-secondary); }
  .mgr-clubs .club-chip { display:inline-block; background: var(--page-plane); border: 1px solid var(--border); border-radius: 6px; padding: 1px 7px; margin: 2px 4px 0 0; }

  .rivalry-row { display:flex; align-items:center; gap: 10px; padding: 6px 0; border-bottom: 1px solid var(--gridline); font-size: 12.5px; }
  .rivalry-row:last-child { border-bottom:none; }
  .rivalry-row .rv-club { flex: 0 0 60px; font-weight: 700; }
  .rivalry-row .rv-bar-wrap { flex:1; display:flex; align-items:center; gap:8px; }
  .rivalry-row .rv-bar { height: 16px; border-radius: 4px; background: var(--gray-mark); display:flex; align-items:center; padding-left:6px; font-size:10.5px; color:#fff; font-weight:700; white-space:nowrap; }
  .rivalry-row .rv-bar.is-eu { background: var(--accent); }
  .rivalry-row .rv-name { flex: 0 0 160px; color: var(--text-secondary); }

  table.fa-table { width:100%; border-collapse: collapse; font-size: 12.5px; }
  table.fa-table th, table.fa-table td { text-align: right; padding: 6px 8px; border-bottom: 1px solid var(--gridline); font-variant-numeric: tabular-nums; }
  table.fa-table th:first-child, table.fa-table td:first-child { text-align:left; font-variant-numeric: normal; }
  table.fa-table th { color: var(--text-muted); font-weight: 600; }

  @media (max-width: 800px) {
    .kpi-row { grid-template-columns: repeat(2, 1fr); }
    .swot-grid { grid-template-columns: 1fr; }
    .mgr-grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="viz-root" id="root">
  <header class="top">
    <button class="theme-toggle" id="themeToggle" type="button">Dark mode</button>
    <div class="eyebrow">Kappa Beta Phi &middot; Preseason 2026-27</div>
    <h1>Emperors United — SWOT vs. the other 9 managers</h1>
    <p>Built from three seasons of draft results, two seasons of final standings, Fantrax's own 2026-27 player projections, and a lineup-aware Monte Carlo simulation of this league's actual roster/scoring rules (1 GK, 3-5 D, 3-5 M, 1-3 F starting 11). See the methodology note at the bottom for how the model works and where its uncertainty lives.</p>
  </header>

  <div class="kpi-row" id="kpiRow"></div>

  <section class="card">
    <div class="swot-grid">
      <div class="swot-box s-box"><h3>&#9650; Strengths</h3><ul id="sList"></ul></div>
      <div class="swot-box w-box"><h3>&#9660; Weaknesses</h3><ul id="wList"></ul></div>
      <div class="swot-box o-box"><h3>&#9679; Opportunities</h3><ul id="oList"></ul></div>
      <div class="swot-box t-box"><h3>&#9670; Threats</h3><ul id="tList"></ul></div>
    </div>
  </section>

  <section class="card">
    <h2>Projected total points, 2026-27 — all 10 teams</h2>
    <p class="card-sub">Mean simulated season total from the starting-11 lineup simulation (400 replicates, Fantrax's own projections) — not a naive roster sum. Emperors United highlighted.</p>
    <div class="chart-wrap"><svg id="teamRankChart" width="100%" height="320" viewBox="0 0 1000 320" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Emperors United's position spend, 3 drafts</h2>
    <p class="card-sub">Share of auction budget by position, each season — the swing that maps to the win-loss record below</p>
    <div class="legend" id="posSpendLegend"></div>
    <div class="chart-wrap"><svg id="posSpendChart" width="100%" height="180" viewBox="0 0 1000 180" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Emperors United's full 2026-27 roster, with projections</h2>
    <p class="card-sub">Sorted by expected points. "Fantrax proj." is that source's raw season total; "Exp. starts" and "Exp. points" come from the lineup-aware simulation (400 replicates) and reflect games actually won a starting berth in this league's 1 GK / 3-5 D / 3-5 M / 1-3 F format &mdash; the gap between the two columns is bench risk.</p>
    <table class="roster-table" id="rosterTable"></table>
  </section>

  <section class="card">
    <h2>Auction price-tier ROI, last 2 seasons</h2>
    <p class="card-sub">335 drafted players, 2024-25 + 2025-26 combined, bucketed by winning bid. "Bust rate" = share of the tier that finished under 100 Fantrax points that season.</p>
    <table class="tier-table" id="tierTable"></table>
    <p class="card-sub" style="margin-top:14px;">Emperors United's 2026-27 budget allocation by the same tiers, vs. the rest of the league &mdash; EU highlighted.</p>
    <div class="chart-wrap"><svg id="tierAllocChart" width="100%" height="340" viewBox="0 0 1000 340" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Manager intelligence — bidding patterns &amp; preferences</h2>
    <p class="card-sub">Built from 3 seasons of draft history per manager (2 for Building Contrect, who joined in 2025-26). "Draft ROI" is <i>actual</i> Fantrax points delivered per $100 bid, 2024-25 + 2025-26 combined — a real skill signal, not a projection.</p>
    <div class="mgr-grid" id="mgrGrid"></div>
  </section>

  <section class="card">
    <h2>Who's competing for your favorite clubs</h2>
    <p class="card-sub">Emperors United's top 3 real-world clubs by picks made (2024-25 to 2026-27): Man United, Liverpool, Man City. Total $ spent on that club's players, all 3 seasons.</p>
    <div id="rivalryBlock"></div>
  </section>

  <section class="card">
    <h2>Recommended moves</h2>
    <p class="card-sub">Concrete alternatives to the roster's weakest links, grounded in the projections above.</p>
    <p style="font-size:13px; line-height:1.6; margin: 0 0 14px;" id="tradeText"></p>
    <p style="font-size:13px; font-weight:700; margin: 14px 0 6px;">Best available defenders on waivers (undrafted in the 2026-27 auction)</p>
    <table class="fa-table" id="faTable"></table>
    <div class="note warn" id="curiosityNote" style="margin-top:14px;"></div>
  </section>

  <section class="card">
    <h2>Other patterns worth knowing</h2>
    <ul id="patternList" style="font-size:13px; line-height:1.7; margin:0; padding-left:18px;"></ul>
  </section>

  <div class="note">
    <b>Methodology &amp; caveats (v3):</b> player-level scoring now comes directly from <b>Fantrax's own official 2026-27 projected FPts / FP-G</b> (their player export, 666 players), not a self-built historical blend. A comparison of the two sources (correlation 0.77, mean absolute difference ~52 pts/player) showed Fantrax's own figures rate cheap, thin-track-record picks &mdash; new signings, promoted-club players, breakout candidates &mdash; meaningfully higher than a pure 2024-26 stats blend alone would; that's the single biggest driver of every team total in this report. <b>Team and player totals are no longer naive full-roster sums.</b> This league starts exactly 11 of each 16-18 man roster (1 GK, 3-5 D, 3-5 M, 1-3 F) with the other up to 7 scoring zero, so every number here comes from a Monte Carlo simulation (400 replicate seasons &times; 38 gameweeks): each player is independently available in a given week with probability (projected games/38), scores when available with a lognormal performance shock (45% week-to-week coefficient of variation) around their projected FP/G, and each team's manager is assumed to start the highest-scoring legal lineup from who's available &mdash; the model doesn't simulate missed lineup changes. Standings are simulated on a fixed balanced round-robin schedule (the real 2026-27 fixture list isn't out yet). "Exp. starts" and "Exp. points" in the roster table are the average, across those 400 replicates, of how often and how much each player actually contributed to the starting 11 &mdash; the gap against the raw Fantrax projection is bench risk from squeezing 16-18 players into 11 lineup slots. The price-tier ROI table uses <i>actual</i> delivered Fantrax points against winning auction bid, 2024-25 + 2025-26 combined (335 players), independent of any projection model. Rosters and the free-agent pool come from this week's live 2026-27 Fantrax player export and reflect the 5 waiver moves made league-wide since the Aug 16-17 draft. This is still a data-driven estimate, not a professional scouting projection or betting model &mdash; it doesn't know about training-ground rumors, tactical trials, or news younger than this research pass. Team point differential ("Diff") is FPtsF minus FPtsA from the official standings export. Treat all of this as directional, not as a guarantee.
  </div>

  <footer class="src">Source: Fantrax draft results, standings, and player-points exports (Kappa Beta Phi league), 2024-25 / 2025-26 / 2026-27.</footer>
</div>
<div class="tooltip" id="tooltip"></div>

<script>
const DATA = __DATA_JSON__;
const tooltip = document.getElementById('tooltip');
const svgNS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent) {
  const n = document.createElementNS(svgNS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}
function showTip(html, x, y) {
  tooltip.innerHTML = html; tooltip.style.opacity = 1;
  tooltip.style.left = (x + 14) + 'px'; tooltip.style.top = (y + 10) + 'px';
}
function hideTip() { tooltip.style.opacity = 0; }

document.getElementById('themeToggle').addEventListener('click', function(){
  const root = document.documentElement;
  const cur = root.getAttribute('data-theme');
  if (cur === 'dark') { root.setAttribute('data-theme','light'); this.textContent = 'Dark mode'; }
  else { root.setAttribute('data-theme','dark'); this.textContent = 'Light mode'; }
});

// ---------- KPI row ----------
(function(){
  const row = document.getElementById('kpiRow');
  const rank = DATA.teamRank;
  const euIdx = rank.findIndex(r=>r.isEU) + 1;
  const tiles = [
    {label:'2024-25 finish', value:'10th of 10', sub:'12-26, worst point diff in the league (-627.8)'},
    {label:'2025-26 finish', value:'8th of 10', sub:'18-20, but +57.3 point diff (3rd-best defense)'},
    {label:'2026-27 projected rank', value: euIdx + ' of 10', sub: rank.find(r=>r.isEU).proj.toLocaleString() + ' proj. points'},
    {label:'2026-27 draft spend', value:'$999', sub:'near-full budget, up from $850 in 2024-25'},
  ];
  tiles.forEach(t=>{
    const d = document.createElement('div'); d.className='stat-tile';
    d.innerHTML = `<div class="tile-label">${t.label}</div><div class="tile-value">${t.value}</div><div class="tile-sub">${t.sub}</div>`;
    row.appendChild(d);
  });
})();

// ---------- SWOT lists ----------
const SWOT = {
  s: [
    "<b>A dramatically better projection once you use Fantrax's own numbers.</b> Fantrax's built-in 2026-27 projections (not our own historical blend) rate several of the roster's cheap picks far higher than 2-season history alone suggested: Kai Havertz ($105&rarr;228 proj, was 114), Nick Woltemade ($13&rarr;290, was 176), Kiernan Dewsbury-Hall ($29&rarr;273, was 164), Brian Brobbey ($14&rarr;232, was 130). Net effect: total projected output rises from 3,175 to 3,539 lineup-adjusted points, and projected finish jumps from 8th to <b>3rd of 10</b> (57.1% projected win rate).",
    "<b>An empirically-validated budget strategy.</b> Across 335 drafted players over the last 2 completed seasons, the $75-149 bid tier delivered 215.8 points per $100 spent with only a 10.5% bust rate &mdash; a far better risk-adjusted return than the $150-249 tier (141.0 pts/$100) or $250+ stars (109.2 pts/$100, the least efficient tier by dollar). Emperors United put 58.7% of this year's budget into that exact tier (6 players, $76-$110 each) &mdash; the heaviest concentration of any manager in the league, more than double the next-closest team.",
    "<b>Genuine draft-day bargains, confirmed by an independent projection source.</b> Alisson Ramses Becker for $1 projects 168 points &mdash; a full-season starting keeper for a Top-10 side, for the minimum bid. Ryan Gravenberch ($16&rarr;251 proj) and Nick Woltemade ($13&rarr;290 proj) round out a bench full of picks projected to return well over 10x their cost.",
    "<b>A stable roster while others scramble.</b> Emperors United hasn't made a single roster move since the draft &mdash; 5 rivals already have (Goal Digger's XI, Grey Wardens, Feviquick 11, Red Pichu1117, TrustTheProcessFC all made waiver swaps). Not moving isn't automatically right, but it means every number in this report reflects the roster as actually built, not a moving target."
  ],
  w: [
    "<b>The defense still hasn't been fixed, and it shows even more starkly under the new numbers.</b> Only 4 defenders are rostered against a 3-5 active requirement, and two of them project weakly under Fantrax's own numbers: Piero Hincapi&eacute; ($26&rarr;58 proj, worst pts/$100 on the roster among rostered defenders) and Micky van de Ven ($10&rarr;74 proj). One injury or rotation week at the position and this roster can struggle to field a legal back line, let alone a competitive one.",
    "<b>Two picks are underperforming their price tier.</b> Benjamin Sesko ($86 bid) projects to exactly 86 points &mdash; 100 pts/$100, well under the $75-149 tier's historical average of 215.8. Phil Foden ($103&rarr;190 proj, 184 pts/$100) is similarly below tier-average for what he cost. Neither is a disaster, but both are the roster's softest value picks once you set aside the raw price tag.",
    "<b>This year's roster shape still echoes the losing season, not the winning one.</b> Position spend: 2024-25 (last place) = 68% forwards / 13% defenders. 2025-26 (winning record on points) = 29% forwards / 58% midfield / 13% defenders. 2026-27 (now) = 58% forwards / 35% midfield / <b>7.6% defenders &mdash; the lowest defensive investment of all three years</b> &mdash; a real structural risk even though the projection has improved.",
    "<b>The projection swing itself is a warning sign.</b> Moving from a historical-blend model to Fantrax's own projections moved this roster's outlook by +364 points and 5 full rank spots (8th&rarr;3rd). That's a lot of movement from a methodology change alone &mdash; a reminder that any single projection source, including this one, carries real uncertainty. Treat 3rd place as a plausible outcome, not a lock."
  ],
  o: [
    "<b>Two teams have separated from the field &mdash; leaving a real gap at 3rd.</b> Pontifex &#9878;&#65039; (85.5% projected win rate) and Feviquick 11 (79.9%) are projected well clear of everyone else. Nobody else in the league, including Emperors United, is projected above a 57% win rate &mdash; meaning the realistic target this year is winning the &ldquo;best of the rest&rdquo; tier outright, with a genuine shot at 3rd if the Fantrax-rated bargains hold up.",
    "<b>Available defenders exist, but the pickings are thinner than they looked under the old model.</b> Omar Alderete (139 proj, Sunderland) and Pascal Struijk (133, Brighton) remain solid, verified-available options; a few longer-shot names (Bobby Thomas at Coventry, 163.5 proj; Tarik Muharemovic at Leeds, 145.8) project even higher but are far less proven &mdash; worth a specific team-news check before bidding big, not blind faith in a single projection number.",
    "<b>Unlimited, all-year trading is available</b> (only draft picks can't be traded). The roster still carries 7 forwards against a 3-max active slot &mdash; real, tradeable surplus even now that several of those forwards project well &mdash; packaging one for defensive depth would directly address the roster's one clear structural weakness."
  ],
  t: [
    "<b>The top of the table is a two-team race, and Emperors United isn't in it.</b> Pontifex ⚜️ (4,288 lineup-adjusted proj. pts) and Feviquick 11 (4,080) project well clear of the rest of the league on Fantrax's own numbers &mdash; both would need to badly underperform their projections for the title fight to include a third team.",
    "<b>Uncomfortable concentration in a declining club.</b> 5 of Emperors United's 18 players (Gakpo, Gravenberch, Kerkez, Alisson, Frimpong &mdash; over a quarter of the roster) are Liverpool players, and Liverpool are predicted only 7th for 2026-27, a real step down from the level that produced their historical stats. That's correlated risk sitting in one place, not diversified.",
    "<b>The scoring system rewards exactly what this roster is still short on.</b> Clean sheets and defensive actions (interceptions, tackles) carry real point value in this scoring system. A thin, low-invested back line is a specific, recurring exposure &mdash; the improved forward/midfield projection doesn't change what happens on the weeks a defender-heavy opponent's back line clicks and this roster's doesn't.",
    "<b>Manager uncertainty at three clubs with EU players.</b> Chelsea (Enzo Fernandez), Man United (Sesko, Mainoo) and Tottenham (van de Ven) have all changed manager since January 2026 &mdash; new tactical setups add real variance to those players' outlooks, for better or worse."
  ]
};
document.getElementById('sList').innerHTML = SWOT.s.map(x=>`<li>${x}</li>`).join('');
document.getElementById('wList').innerHTML = SWOT.w.map(x=>`<li>${x}</li>`).join('');
document.getElementById('oList').innerHTML = SWOT.o.map(x=>`<li>${x}</li>`).join('');
document.getElementById('tList').innerHTML = SWOT.t.map(x=>`<li>${x}</li>`).join('');

// ---------- Team rank emphasis bar chart ----------
(function(){
  const svg = document.getElementById('teamRankChart');
  const rows = DATA.teamRank;
  const W = 1000, H = 320, padL = 175, padR = 70, padT = 10, padB = 10;
  const plotW = W - padL - padR;
  const rowH = (H - padT - padB) / rows.length;
  const maxV = Math.max(...rows.map(r=>r.proj)) * 1.08;

  rows.forEach((r,i) => {
    const y = padT + i*rowH + rowH*0.16;
    const barH = rowH*0.68;
    const w = Math.max((r.proj/maxV)*plotW, 4);
    const color = r.isEU ? 'var(--accent)' : 'var(--gray-mark)';
    el('text', {x:padL-10, y:y+barH/2+4, class:'axis-label', 'text-anchor':'end', style: r.isEU?'font-weight:700;fill:var(--text-primary);':''}, svg).textContent = r.team;
    const rect = el('rect', {x:padL, y:y, width:w, height:barH, rx:4, fill:color, style:'cursor:pointer'}, svg);
    rect.addEventListener('mousemove', (ev) => {
      showTip(`<div class="tt-title">${r.team}</div>${r.proj.toLocaleString()} proj. pts &middot; ${r.perDollar} pts/$100 spent`, ev.clientX, ev.clientY);
    });
    rect.addEventListener('mouseleave', hideTip);
    el('text', {x:padL+w+8, y:y+barH/2+4, class:'data-label', style: r.isEU?'fill:var(--accent);':''}, svg).textContent = r.proj.toLocaleString();
  });
})();

// ---------- EU position spend stacked bar ----------
(function(){
  const svg = document.getElementById('posSpendChart');
  const seasons = Object.keys(DATA.posSpend);
  const posOrder = ['F','M','D','G'];
  const posColor = {F:'var(--series-f)', M:'var(--series-m)', D:'var(--series-d)', G:'var(--series-g)'};
  const posName = {F:'Forwards', M:'Midfielders', D:'Defenders', G:'Goalkeepers'};
  const W = 1000, H = 180, padL = 90, padR = 30, padT = 16, padB = 30;
  const plotW = W - padL - padR;
  const rowH = (H - padT - padB) / seasons.length;
  const gap = 2;

  seasons.forEach((s,i) => {
    const y = padT + i*rowH + rowH*0.16;
    const barH = rowH * 0.68;
    let x = padL;
    el('text', {x:padL-10, y:y+barH/2+4, class:'axis-label', 'text-anchor':'end'}, svg).textContent = s;
    posOrder.forEach(p => {
      const pct = DATA.posSpend[s][p];
      const w = Math.max((pct/100)*plotW - gap, 2);
      const rect = el('rect', {x:x, y:y, width:w, height:barH, rx:4, fill:posColor[p], style:'cursor:pointer'}, svg);
      rect.addEventListener('mousemove', (ev) => {
        showTip(`<div class="tt-title">${posName[p]} &middot; ${s}</div>${pct}% of that draft's budget`, ev.clientX, ev.clientY);
      });
      rect.addEventListener('mouseleave', hideTip);
      if (w > 30) {
        el('text', {x:x+w/2, y:y+barH/2+4, 'text-anchor':'middle', style:'fill:#fff;font-size:11px;font-weight:700;'}, svg).textContent = pct+'%';
      }
      x += w + gap;
    });
  });
  const legend = document.getElementById('posSpendLegend');
  posOrder.forEach(p => {
    const item = document.createElement('div'); item.className='item';
    item.innerHTML = `<span class="swatch" style="background:${posColor[p]}"></span>${posName[p]}`;
    legend.appendChild(item);
  });
})();

// ---------- Roster table ----------
(function(){
  const table = document.getElementById('rosterTable');
  const rows = DATA.euRoster.slice().sort((a,b)=> b.expPoints - a.expPoints);
  let thead = '<thead><tr><th>Player</th><th>Pos</th><th>Bid</th><th>Fantrax proj.</th><th>Exp. starts /38</th><th>Exp. points</th></tr></thead>';
  let tbody = '<tbody>' + rows.map(r => {
    return `<tr><td>${r.Player}</td><td>${r.Pos}</td><td>$${r.Bid}</td><td>${r.proj}</td><td>${r.expStarts}</td><td>${r.expPoints}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
})();

// ---------- Price-tier ROI table + allocation chart ----------
(function(){
  const table = document.getElementById('tierTable');
  let thead = '<thead><tr><th>Tier</th><th>Players</th><th>Avg bid</th><th>Avg FPts</th><th>Pts / $100</th><th>Bust rate</th></tr></thead>';
  let tbody = '<tbody>' + DATA.tierStats.map(t => {
    return `<tr><td>${t.tier}</td><td>${t.n}</td><td>$${t.avgBid}</td><td>${t.avgFPts}</td><td><b>${t.ptsPer100}</b></td><td>${t.bustRate}%</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;

  const svg = document.getElementById('tierAllocChart');
  const tiers = DATA.tierStats.map(t=>t.tier);
  const tierColor = {'$1-74':'var(--gray-mark)', '$75-149':'var(--series-d)', '$150-249':'var(--series-m)', '$250-501':'var(--series-f)'};
  const mgrs = Object.keys(DATA.tierAlloc26).sort((a,b)=>{
    if (a === 'Emperors United') return -1;
    if (b === 'Emperors United') return 1;
    return DATA.tierAlloc26[b].pct['$75-149'] - DATA.tierAlloc26[a].pct['$75-149'];
  });
  const W = 1000, H = 340, padL = 150, padR = 30, padT = 10, padB = 26;
  const plotW = W - padL - padR;
  const rowH = (H - padT - padB) / mgrs.length;
  const gap = 2;

  mgrs.forEach((mgr,i) => {
    const isEU = mgr === 'Emperors United';
    const y = padT + i*rowH + rowH*0.14;
    const barH = rowH * 0.68;
    let x = padL;
    el('text', {x:padL-10, y:y+barH/2+4, class:'axis-label', 'text-anchor':'end', style: isEU?'font-weight:700;fill:var(--text-primary);':''}, svg).textContent = mgr + (isEU?' (you)':'');
    tiers.forEach(t => {
      const pct = DATA.tierAlloc26[mgr].pct[t];
      const n = DATA.tierAlloc26[mgr].n[t];
      const w = Math.max((pct/100)*plotW - gap, pct>0?2:0);
      if (w <= 0) return;
      const rect = el('rect', {x:x, y:y, width:w, height:barH, rx:4, fill:tierColor[t], style:'cursor:pointer' + (isEU?';stroke:var(--accent);stroke-width:1.5;':'')}, svg);
      rect.addEventListener('mousemove', (ev) => {
        showTip(`<div class="tt-title">${mgr} &middot; ${t}</div>${pct}% of budget &middot; ${n} player${n===1?'':'s'}`, ev.clientX, ev.clientY);
      });
      rect.addEventListener('mouseleave', hideTip);
      if (w > 28) {
        el('text', {x:x+w/2, y:y+barH/2+4, 'text-anchor':'middle', style:'fill:#fff;font-size:10.5px;font-weight:700;'}, svg).textContent = pct+'%';
      }
      x += w + gap;
    });
  });
  const legend = document.createElement('div'); legend.className = 'legend'; legend.style.marginTop = '8px';
  tiers.forEach(t => {
    const item = document.createElement('div'); item.className='item';
    item.innerHTML = `<span class="swatch" style="background:${tierColor[t]}"></span>${t}`;
    legend.appendChild(item);
  });
  svg.parentElement.insertAdjacentElement('afterend', legend);
})();

// ---------- Manager intelligence cards ----------
(function(){
  const grid = document.getElementById('mgrGrid');
  const posColor = {F:'var(--series-f)', M:'var(--series-m)', D:'var(--series-d)', G:'var(--series-g)'};
  const entries = Object.entries(DATA.profiles).sort((a,b)=> (b[1].roi||0) - (a[1].roi||0));
  entries.forEach(([mgr, p]) => {
    const isEU = mgr === 'Emperors United';
    const card = document.createElement('div');
    card.className = 'mgr-card' + (isEU ? ' is-eu' : '');
    const style = p.top3Share >= 68 ? 'Stars-and-scrubs' : (p.top3Share <= 58 ? 'Balanced spender' : 'Moderately top-heavy');
    const domPos = Object.entries(p.posMix).sort((a,b)=>b[1]-a[1])[0];
    const posName = {F:'forwards', M:'midfielders', D:'defenders', G:'goalkeepers'}[domPos[0]];
    const bar = ['F','M','D','G'].map(k => `<span style="width:${p.posMix[k]}%; background:${posColor[k]}"></span>`).join('');
    const clubs = p.favoriteClubs.map(c => `<span class="club-chip">${c.club} &middot; ${c.index}x avg &middot; $${c.spend}</span>`).join('');
    const roiTxt = p.roi ? `${p.roi} pts/$100` : 'n/a';
    card.innerHTML = `
      <div class="mgr-name">${mgr}${isEU ? ' (you)' : ''}</div>
      <div class="mgr-tag">${style} &middot; leans ${posName} (${domPos[1]}% career spend)</div>
      <div class="mgr-posbar">${bar}</div>
      <div class="mgr-stats">
        <span>Draft ROI: <b>${roiTxt}</b></span>
        <span>Avg pick taken: <b>${p.avgPick}</b></span>
        <span>Top-3 picks share: <b>${p.top3Share}%</b></span>
      </div>
      <div class="mgr-clubs">${clubs}</div>
    `;
    grid.appendChild(card);
  });
})();

// ---------- Club rivalry bars ----------
(function(){
  const block = document.getElementById('rivalryBlock');
  const clubNames = {MUN:'Man United', LIV:'Liverpool', MCI:'Man City'};
  Object.entries(DATA.rivalry).forEach(([club, rows]) => {
    const wrap = document.createElement('div');
    wrap.style.marginBottom = '14px';
    const maxV = Math.max(...rows.map(r=>r.spend));
    const title = document.createElement('div');
    title.style.cssText = 'font-size:12.5px; font-weight:700; margin-bottom:6px; color:var(--text-primary);';
    title.textContent = clubNames[club] + ' (' + club + ')';
    wrap.appendChild(title);
    rows.forEach(r => {
      const isEU = r.manager === 'Emperors United';
      const w = Math.max((r.spend/maxV)*100, 6);
      const row = document.createElement('div'); row.className = 'rivalry-row';
      row.innerHTML = `<div class="rv-name"${isEU?' style="font-weight:700;color:var(--text-primary);"':''}>${r.manager}${isEU?' (you)':''}</div>
        <div class="rv-bar-wrap"><div class="rv-bar${isEU?' is-eu':''}" style="width:${w}%">$${r.spend}</div></div>`;
      wrap.appendChild(row);
    });
    block.appendChild(wrap);
  });
})();

// ---------- Recommended moves ----------
(function(){
  const rc = DATA.rosterCounts;
  const tradeText = document.getElementById('tradeText');
  tradeText.innerHTML = `<b>Trade targets:</b> Emperors United is rostering 7 forwards against a 3-max active lineup slot — real, tradeable surplus, especially the roster's least efficient picks under Fantrax's own projections (Benjamin Sesko, $86 bid &rarr; 86 proj., 100 pts/$100; Phil Foden, $103 &rarr; 190 proj., 184 pts/$100 — both below the $75-149 tier's 215.8 pts/$100 historical average). ` +
    `Goal Digger's XI (${rc["Goal Digger’s XI"].D} rostered defenders, tied for most in the league, against a 5-max active need) and Masters xi (${rc["Masters xi"].D} defenders) both carry defensive depth beyond what they can start &mdash; the natural shape for a "forward-for-defender" trade. ` +
    `Note Goal Digger's XI already used a waiver move to fix their goalkeeper spot (added Robert Sanchez) since the draft, so they're clearly an active manager — don't assume they're asleep at the wheel on a trade offer either.`;

  const faTable = document.getElementById('faTable');
  const worstEU = Math.min(...DATA.euDefenders.map(d=>d.proj));
  let thead = '<thead><tr><th>Player</th><th>Club</th><th>Proj. pts</th><th>vs. your weakest D</th></tr></thead>';
  let tbody = '<tbody>' + DATA.faDefenders.map(d => {
    const diff = (d.proj - worstEU).toFixed(0);
    const sign = diff >= 0 ? '+' : '';
    return `<tr><td>${d.Player}</td><td>${d.Team}</td><td>${d.proj}</td><td style="color:${diff>=0?'var(--status-good)':'var(--status-critical)'}">${sign}${diff}</td></tr>`;
  }).join('') + '</tbody>';
  faTable.innerHTML = thead + tbody;

  const curioNote = document.getElementById('curiosityNote');
  curioNote.innerHTML = `<b>Confirmed, not just suspected:</b> ${DATA.curiosities.map(c=>`${c.Player} (${c.lastSeasonPts} pts in 2025-26, projected ${c.proj})`).join(' and ')} were flagged in the last version of this report as "too good to be undrafted, verify before acting." Cross-checked against this week's live 2026-27 player pool (666 players) — neither appears anywhere in it. Both have genuinely left the league (transfer, retirement, or move outside Fantrax's tracked pool), confirming the original caution was warranted. This is also a reminder that the free-agent table above is now sourced from the live pool directly, not inferred by diffing against last year's list, so it doesn't carry the same risk.`;
})();

// ---------- Other patterns ----------
(function(){
  const list = document.getElementById('patternList');
  const items = [
    "<b>Spend buys offense, not defense.</b> Across both completed seasons, draft spend correlates with final league points at r=0.49, and with points scored (FPtsF) at r=0.56 &mdash; but only r=&minus;0.18 with points allowed (FPtsA). Outspending the league tends to buy attacking returns; a good defense looks more like a <i>skill/allocation</i> outcome than a budget outcome, which matches Emperors United's own history (defense improved most in the year D+M allocation rose, not the year total spend rose most).",
    "<b>Emperors United buys earlier than anyone else in the league.</b> Average pick number of 76.6 is the lowest (earliest) of all 10 managers &mdash; but that early money goes to midfielders and forwards first (avg pick 63-67) with defenders (97) and the goalkeeper (113) addressed dead last each year, which is exactly the sequencing that leaves the budget thin by the time defense comes up.",
    "<b>Realized draft skill, not just projected:</b> using actual final-season points delivered per $100 bid (2024-25 + 2025-26 combined), Pontifex ⚜️ (391 pts/$100) and Red Pichu1117 (377) are the league's best value drafters historically; Emperors United (298) sits below the league median &mdash; a real, historical result, not a projection.",
    "<b>Nearly everyone spends to the cap.</b> 8 of 10 managers spent $970+ of their $1,000 budget in the most recent draft &mdash; underspending (like Emperors United's own $850 in 2024-25) is rare and, on this league's evidence, correlates with worse finishes.",
    "<b>Building Contrect and Sutta_Vada_London run the most concentrated &ldquo;stars and scrubs&rdquo; rosters</b> (71%+ of budget in their top 3 picks each season) while Emperors United runs the most balanced spread in the league (56%) &mdash; useful context when reading the value-picks vs. big-name-picks tension on this roster.",
    "<b>The league is already active on waivers, five days before a ball's kicked.</b> 5 of 10 teams have made a roster move since the Aug 16-17 draft (Goal Digger's XI, Grey Wardens, Feviquick 11, Red Pichu1117, TrustTheProcessFC) &mdash; Emperors United is one of 5 that hasn't touched their roster. Neither is inherently right, but it means the free-agent board is moving faster than a typical week-1 waiver period, and good value (like the Saliba pickup above) won't sit for long.",
    "<b>The projection source matters more than any single real-world adjustment.</b> Swapping from a self-built historical-blend model to Fantrax's own 2026-27 projections &mdash; without changing a single roster decision &mdash; moved Emperors United's lineup-adjusted season total from 3,175 to 3,539 points and their projected finish from 8th to 3rd. Fantrax's model appears to weight underlying club/role signal more heavily for players with thin 2024-26 track records (new signings, promoted-club players, breakouts) than a pure 2-season stats blend can. Neither source is infallible &mdash; treat the gap itself as the uncertainty band on this whole report."
  ];
  list.innerHTML = items.map(x=>`<li>${x}</li>`).join('');
})();
</script>
</body>
</html>
"""

html = html.replace("__DATA_JSON__", data_json)
with open("swot_emperors_united.html", "w") as f:
    f.write(html)
print("Wrote swot_emperors_united.html, size:", len(html))
