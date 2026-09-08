import json

with open("bias_data.json") as f:
    data = json.load(f)
data_json = json.dumps(data)

html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — Rivals Bias Map</title>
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
    --quad-sniper:  rgba(27,175,122,0.08);
    --quad-wizard:  rgba(237,161,0,0.10);
    --quad-churn:   rgba(235,104,52,0.09);
    --quad-passive: rgba(195,194,183,0.18);
    --quad-sniper-lgd:  rgba(27,175,122,0.35);
    --quad-wizard-lgd:  rgba(237,161,0,0.40);
    --quad-churn-lgd:   rgba(235,104,52,0.35);
    --quad-passive-lgd: rgba(137,135,129,0.35);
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
      --quad-sniper:  rgba(25,158,112,0.14);
      --quad-wizard:  rgba(201,133,0,0.16);
      --quad-churn:   rgba(217,89,38,0.15);
      --quad-passive: rgba(69,69,63,0.35);
      --quad-sniper-lgd:  rgba(25,158,112,0.45);
      --quad-wizard-lgd:  rgba(201,133,0,0.45);
      --quad-churn-lgd:   rgba(217,89,38,0.45);
      --quad-passive-lgd: rgba(137,135,129,0.45);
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
    --quad-sniper:  rgba(25,158,112,0.14);
    --quad-wizard:  rgba(201,133,0,0.16);
    --quad-churn:   rgba(217,89,38,0.15);
    --quad-passive: rgba(69,69,63,0.35);
    --quad-sniper-lgd:  rgba(25,158,112,0.45);
    --quad-wizard-lgd:  rgba(201,133,0,0.45);
    --quad-churn-lgd:   rgba(217,89,38,0.45);
    --quad-passive-lgd: rgba(137,135,129,0.45);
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
  .stat-tile .tile-value { font-size: 22px; font-weight: 700; }
  .stat-tile .tile-sub { font-size: 12px; color: var(--text-secondary); margin-top: 4px; }

  section.card {
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 14px;
    padding: 18px 20px 16px; margin-bottom: 22px; box-shadow: var(--card-shadow);
  }
  section.card h2 { font-size: 15.5px; margin: 0 0 2px; font-weight: 700; }
  section.card .card-sub { font-size: 12.5px; color: var(--text-secondary); margin: 0 0 14px; }

  svg text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .axis-label { fill: var(--text-muted); font-size: 11px; }
  .quad-label { fill: var(--text-muted); font-size: 12px; font-weight: 700; letter-spacing: .01em; text-transform: uppercase; }
  .gridline { stroke: var(--gridline); stroke-width: 1; }
  .data-label { fill: var(--text-secondary); font-size: 11px; font-weight: 600; }
  .tooltip {
    position: absolute; pointer-events:none; background: var(--text-primary); color: var(--surface-1);
    font-size: 12px; padding: 7px 10px; border-radius: 8px; opacity: 0; transition: opacity .1s;
    z-index: 20; max-width: 240px; box-shadow: 0 4px 12px rgba(0,0,0,.2); line-height: 1.4;
  }
  .tooltip .tt-title { font-weight: 700; margin-bottom: 2px; }
  .chart-wrap { position: relative; }
  .legend { display:flex; gap: 14px; flex-wrap: wrap; margin: 2px 0 10px; }
  .legend .item { display:flex; align-items:center; gap: 6px; font-size: 12.5px; color: var(--text-secondary); }
  .legend .swatch { width: 10px; height: 10px; border-radius: 3px; display:inline-block; }

  .note {
    font-size: 12.5px; color: var(--text-secondary); background: var(--page-plane); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 22px; line-height: 1.5;
  }
  .note b { color: var(--text-primary); }
  footer.src { font-size: 11.5px; color: var(--text-muted); text-align:center; margin-top: 30px; }

  /* Bias profile cards */
  .bias-grid { display:grid; grid-template-columns: repeat(2, 1fr); gap: 12px; }
  .bias-card { border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
  .bias-card .bc-head { display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:4px; }
  .bias-card .bc-name { font-size: 14.5px; font-weight: 700; }
  .bias-card .bc-archetype { font-size: 11.5px; color: var(--text-secondary); margin-bottom: 8px; }
  .bias-card .bc-bias-tag { font-size: 11.5px; font-weight: 700; color: var(--accent); margin-bottom: 8px; }
  .bias-card ul { margin: 0 0 10px; padding-left: 16px; }
  .bias-card li { font-size: 12.5px; line-height: 1.5; margin-bottom: 5px; color: var(--text-primary); }
  .bias-card .bc-bait { font-size: 12.5px; line-height: 1.55; background: var(--page-plane); border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
  .bias-card .bc-bait b { color: var(--accent); }
  .tier { font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: 20px; text-transform: uppercase; letter-spacing: .02em; white-space: nowrap; }
  .tier-vhigh { background: rgba(208,59,59,.16); color: var(--status-critical); }
  .tier-high  { background: rgba(237,161,0,.18); color: var(--threat-ink); }
  .tier-medium{ background: rgba(195,194,183,.3); color: var(--text-secondary); }
  .tier-low   { background: rgba(12,163,12,.14); color: var(--status-good); }
  .tier-vlow  { background: rgba(12,163,12,.20); color: var(--status-good); }

  /* EU pitfalls */
  .pitfall-list { display:flex; flex-direction:column; gap: 10px; }
  .pitfall { border-radius: 12px; padding: 14px 16px; background: var(--weakness); border: 1px solid var(--border); }
  .pitfall .pf-title { font-size: 13.5px; font-weight: 700; color: var(--weakness-ink); margin-bottom: 2px; }
  .pitfall .pf-bias { font-size: 11.5px; font-weight: 700; color: var(--text-secondary); margin-bottom: 6px; text-transform: uppercase; letter-spacing: .01em; }
  .pitfall .pf-detail { font-size: 12.5px; line-height: 1.55; color: var(--text-primary); }

  table.watch-table { width:100%; border-collapse: collapse; font-size: 12.5px; }
  table.watch-table th, table.watch-table td { text-align: left; padding: 8px 8px; border-bottom: 1px solid var(--gridline); vertical-align:top; }
  table.watch-table th { color: var(--text-muted); font-weight: 600; font-size: 11.5px; text-transform: uppercase; letter-spacing:.02em; }
  table.watch-table td.num { text-align:right; font-variant-numeric: tabular-nums; white-space:nowrap; }
  table.watch-table tr.is-eu td { background: var(--strength); }

  @media (max-width: 800px) {
    .kpi-row { grid-template-columns: repeat(2, 1fr); }
    .bias-grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="viz-root" id="root">
  <header class="top">
    <button class="theme-toggle" id="themeToggle" type="button">Dark mode</button>
    <div class="eyebrow">Kappa Beta Phi &middot; Preseason 2026-27</div>
    <h1>Rivals bias map — what they're up to, and where to bait them</h1>
    <p>Behavioral read on all 9 rivals built from two full seasons of actual waiver, draft, and trade decisions — not just outcomes. Each profile names the underlying bias, the evidence for it, and a concrete way to use it against them this season. Emperors United's own pitfalls, built from the same evidence, close it out.</p>
  </header>

  <div class="kpi-row" id="kpiRow"></div>

  <section class="card">
    <h2>Waiver-wire bias map</h2>
    <p class="card-sub">Each manager's 2-season waiver record: how often they move (x) against how much value each move actually delivers (y). Quadrant position is the behavioral tell.</p>
    <div class="legend" id="quadLegend"></div>
    <div class="chart-wrap"><svg id="scatterChart" width="100%" height="420" viewBox="0 0 1000 420" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Trade net value, 2 seasons</h2>
    <p class="card-sub">Total FPts gained or lost across every completed trade. Emperors United highlighted.</p>
    <div class="chart-wrap"><svg id="tradeChart" width="100%" height="360" viewBox="0 0 1000 360" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>2026-27 threat leaderboard</h2>
    <p class="card-sub">Simulated win rate from the lineup-aware Monte Carlo model (see the SWOT report's methodology) — who's actually dangerous this season, independent of their historical behavior above.</p>
    <div class="chart-wrap"><svg id="threatChart" width="100%" height="320" viewBox="0 0 1000 320" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Manager bias profiles</h2>
    <p class="card-sub">Archetype, the specific bias behind it, the evidence, and how to use it — sorted by how dangerous each manager is this season (threat tier).</p>
    <div class="bias-grid" id="biasGrid"></div>
  </section>

  <section class="card">
    <h2>Priority watchlist</h2>
    <p class="card-sub">Everyone ranked by 2026-27 projected threat, with the one-line tactic for each.</p>
    <table class="watch-table" id="watchTable"></table>
  </section>

  <section class="card">
    <h2>Emperors United's own pitfalls</h2>
    <p class="card-sub">The same lens turned inward — the biases in EU's own two-season record worth correcting before rivals find them first.</p>
    <div class="pitfall-list" id="pitfallList"></div>
  </section>

  <div class="note">
    <b>Methodology &amp; caveats:</b> waiver figures are actual delivered Fantrax points (season-total comparison of added vs. dropped player, not rest-of-season tracking) across 984 executed moves, 2024-25 + 2025-26 combined; failed/outbid claims were filtered out before analysis. Trade figures are the same season-total comparison across all 22 completed trades. "Threat tier" and the win-rate leaderboard come from the 2026-27 lineup-aware Monte Carlo simulation (Fantrax's own projections, 400 replicate seasons, 1 GK / 3-5 D / 3-5 M / 1-3 F starting-11 format) — a different, forward-looking source from the backward-looking bias evidence, deliberately kept separate: a manager's historical bias doesn't guarantee this year's roster strength, and vice versa. Every "bait" tactic is a pattern-based hypothesis from 2 seasons of real decisions, not a certainty — treat it as an edge to test, not a guarantee, and keep updating it as this season's actual moves come in.
  </div>

  <footer class="src">Source: Fantrax draft, waiver/claim, trade, and standings exports (Kappa Beta Phi league), 2024-25 / 2025-26 / 2026-27. Built for Emperors United.</footer>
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

const TIER_CLASS = {'Very High':'tier-vhigh','High':'tier-high','Medium':'tier-medium','Low':'tier-low','Very Low':'tier-vlow'};

// ---------- KPI row ----------
(function(){
  const row = document.getElementById('kpiRow');
  const threat = DATA.threat;
  const euThreat = threat.find(t=>t.isEU);
  const topThreat = threat[0];
  const easiest = threat[threat.length-1];
  const vhigh = Object.entries(DATA.biasProfiles).filter(([k,v])=>v.threatTier==='Very High').map(([k])=>k);
  const tiles = [
    {label:'Biggest title threat', value: topThreat.team, sub: topThreat.winPct + '% projected win rate'},
    {label:'Emperors United', value: euThreat.winPct + '% win rate', sub: 'projected 3rd of 10'},
    {label:'Handle with caution', value: vhigh.length + ' manager' + (vhigh.length===1?'':'s'), sub: vhigh.join(' & ')},
    {label:'Easiest team on schedule', value: easiest.team, sub: easiest.winPct + '% projected win rate'},
  ];
  tiles.forEach(t=>{
    const d = document.createElement('div'); d.className='stat-tile';
    d.innerHTML = `<div class="tile-label">${t.label}</div><div class="tile-value">${t.value}</div><div class="tile-sub">${t.sub}</div>`;
    row.appendChild(d);
  });
})();

// ---------- Waiver bias quadrant scatter ----------
(function(){
  const svg = document.getElementById('scatterChart');
  const W = 1000, H = 420, padL = 60, padT = 50, plotW = 880, plotH = 320;
  const quadColor = {sniper:'var(--quad-sniper)', wizard:'var(--quad-wizard)', churn:'var(--quad-churn)', passive:'var(--quad-passive)'};

  // quadrant backgrounds (dividers at x=94*plotW/260 relative, y at eff=17.06)
  const xDiv = padL + (94/260)*plotW;
  const yDiv = padT + (1 - 17.06/50)*plotH;
  el('rect', {x:padL, y:padT, width:xDiv-padL, height:yDiv-padT, fill:quadColor.sniper}, svg); // top-left: low vol, high eff
  el('rect', {x:xDiv, y:padT, width:padL+plotW-xDiv, height:yDiv-padT, fill:quadColor.wizard}, svg); // top-right: high vol, high eff
  el('rect', {x:padL, y:yDiv, width:xDiv-padL, height:padT+plotH-yDiv, fill:quadColor.passive}, svg); // bottom-left: low vol, low eff
  el('rect', {x:xDiv, y:yDiv, width:padL+plotW-xDiv, height:padT+plotH-yDiv, fill:quadColor.churn}, svg); // bottom-right: high vol, low eff

  el('line', {x1:xDiv, y1:padT, x2:xDiv, y2:padT+plotH, class:'gridline'}, svg);
  el('line', {x1:padL, y1:yDiv, x2:padL+plotW, y2:yDiv, class:'gridline'}, svg);
  el('rect', {x:padL, y:padT, width:plotW, height:plotH, fill:'none', stroke:'var(--border)'}, svg);

  el('text', {x:padL+10, y:yDiv-12, class:'quad-label'}, svg).textContent = 'Efficient / Sniper';
  el('text', {x:padL+plotW-10, y:padT+20, class:'quad-label', 'text-anchor':'end'}, svg).textContent = 'Waiver Wizard';
  el('text', {x:padL+10, y:padT+plotH-12, class:'quad-label'}, svg).textContent = 'Passive / Underpowered';
  el('text', {x:padL+plotW-10, y:yDiv+22, class:'quad-label', 'text-anchor':'end'}, svg).textContent = 'Compulsive Churner';

  el('text', {x:padL+plotW/2, y:H-8, class:'axis-label', 'text-anchor':'middle'}, svg).textContent = 'Waiver moves, 2 seasons → (more active)';
  const yLabel = el('text', {x:16, y:padT+plotH/2, class:'axis-label', 'text-anchor':'middle', transform:`rotate(-90 16 ${padT+plotH/2})`}, svg);
  yLabel.textContent = 'Value per move (pts) → (more skilled)';

  DATA.waiverScatter.forEach(d => {
    const color = d.isEU ? 'var(--accent)' : 'var(--gray-mark)';
    const r = d.isEU ? 9 : 7;
    const dot = el('circle', {cx:d.px, cy:d.py, r:r, fill:color, stroke:'var(--surface-1)', 'stroke-width':2, style:'cursor:pointer'}, svg);
    dot.addEventListener('mousemove', (ev) => {
      showTip(`<div class="tt-title">${d.team}</div>${d.moves} waiver moves &middot; ${d.effPerMove} pts/move &middot; ${d.netDelta.toLocaleString()} net FPts`, ev.clientX, ev.clientY);
    });
    dot.addEventListener('mouseleave', hideTip);
    const label = el('text', {x:d.px+d.labelDx, y:d.py+d.labelDy, 'text-anchor':d.anchor, style: d.isEU ? 'font-weight:700;fill:var(--text-primary);font-size:12px;' : 'fill:var(--text-secondary);font-size:11.5px;'}, svg);
    label.textContent = d.team + (d.isEU ? ' (you)' : '');
  });

  const legend = document.getElementById('quadLegend');
  const items = [
    {c:'var(--quad-sniper-lgd)', t:'Low volume, high value — picks spots'},
    {c:'var(--quad-wizard-lgd)', t:'High volume, high value — genuinely elite'},
    {c:'var(--quad-passive-lgd)', t:'Low volume, low value — barely engaged'},
    {c:'var(--quad-churn-lgd)', t:'High volume, low value — reactive churn'},
  ];
  items.forEach(it => {
    const item = document.createElement('div'); item.className='item';
    item.innerHTML = `<span class="swatch" style="background:${it.c};border:1px solid var(--border)"></span>${it.t}`;
    legend.appendChild(item);
  });
})();

// ---------- Trade net value diverging bars ----------
(function(){
  const svg = document.getElementById('tradeChart');
  const rows = DATA.tradeBars;
  const W = 1000, H = 360, padL = 175, padR = 90, padT = 10, padB = 10;
  const plotW = W - padL - padR;
  const rowH = (H - padT - padB) / rows.length;
  const maxAbs = Math.max(...rows.map(r=>Math.abs(r.tradeNet))) * 1.1;
  const zeroX = padL + plotW/2;
  const scaleW = (plotW/2) / maxAbs;

  el('line', {x1:zeroX, y1:padT, x2:zeroX, y2:H-padB, class:'gridline'}, svg);

  rows.forEach((r,i) => {
    const y = padT + i*rowH + rowH*0.16;
    const barH = rowH*0.62;
    const w = Math.max(Math.abs(r.tradeNet)*scaleW, r.tradeNet===0?0:3);
    const x = r.tradeNet >= 0 ? zeroX : zeroX - w;
    const color = r.isEU ? 'var(--accent)' : (r.tradeNet >= 0 ? 'var(--series-d)' : 'var(--series-m)');
    el('text', {x:padL-10, y:y+barH/2+4, class:'axis-label', 'text-anchor':'end', style: r.isEU?'font-weight:700;fill:var(--text-primary);':''}, svg).textContent = r.team;
    if (w > 0) {
      const rect = el('rect', {x:x, y:y, width:w, height:barH, rx:4, fill:color, style:'cursor:pointer'}, svg);
      rect.addEventListener('mousemove', (ev) => {
        showTip(`<div class="tt-title">${r.team}</div>${r.trades} trade${r.trades===1?'':'s'} &middot; ${r.tradeNet >= 0 ? '+' : ''}${r.tradeNet.toLocaleString()} net FPts`, ev.clientX, ev.clientY);
      });
      rect.addEventListener('mouseleave', hideTip);
    }
    const labelX = r.tradeNet >= 0 ? x + w + 8 : zeroX + 8;
    el('text', {x:labelX, y:y+barH/2+4, class:'data-label', style: r.isEU?'fill:var(--accent);':''}, svg).textContent = (r.tradeNet>=0?'+':'') + r.tradeNet.toLocaleString() + ' (' + r.trades + ' trade' + (r.trades===1?'':'s') + ')';
  });
})();

// ---------- 2026-27 threat leaderboard ----------
(function(){
  const svg = document.getElementById('threatChart');
  const rows = DATA.threat;
  const W = 1000, H = 320, padL = 175, padR = 70, padT = 10, padB = 10;
  const plotW = W - padL - padR;
  const rowH = (H - padT - padB) / rows.length;
  const maxV = Math.max(...rows.map(r=>r.winPct)) * 1.12;

  rows.forEach((r,i) => {
    const y = padT + i*rowH + rowH*0.16;
    const barH = rowH*0.68;
    const w = Math.max((r.winPct/maxV)*plotW, 4);
    const color = r.isEU ? 'var(--accent)' : 'var(--gray-mark)';
    el('text', {x:padL-10, y:y+barH/2+4, class:'axis-label', 'text-anchor':'end', style: r.isEU?'font-weight:700;fill:var(--text-primary);':''}, svg).textContent = r.team;
    const rect = el('rect', {x:padL, y:y, width:w, height:barH, rx:4, fill:color, style:'cursor:pointer'}, svg);
    rect.addEventListener('mousemove', (ev) => {
      showTip(`<div class="tt-title">${r.team}</div>${r.winPct}% win rate &middot; ${r.seasonPts.toLocaleString()} proj. pts &middot; mean rank ${r.meanRank}`, ev.clientX, ev.clientY);
    });
    rect.addEventListener('mouseleave', hideTip);
    el('text', {x:padL+w+8, y:y+barH/2+4, class:'data-label', style: r.isEU?'fill:var(--accent);':''}, svg).textContent = r.winPct + '%';
  });
})();

// ---------- Manager bias profile cards ----------
(function(){
  const grid = document.getElementById('biasGrid');
  const order = DATA.threat.filter(t=>!t.isEU).map(t=>t.team);
  order.forEach(name => {
    const p = DATA.biasProfiles[name];
    if (!p) return;
    const card = document.createElement('div');
    card.className = 'bias-card';
    const tierCls = TIER_CLASS[p.threatTier] || 'tier-medium';
    card.innerHTML = `
      <div class="bc-head">
        <div><div class="bc-name">${name}</div><div class="bc-archetype">${p.archetype}</div></div>
        <span class="tier ${tierCls}">${p.threatTier} threat</span>
      </div>
      <div class="bc-bias-tag">${p.bias}</div>
      <ul>${p.evidence.map(e=>`<li>${e}</li>`).join('')}</ul>
      <div class="bc-bait"><b>Bait tactic:</b> ${p.bait}</div>
    `;
    grid.appendChild(card);
  });
})();

// ---------- Priority watchlist table ----------
(function(){
  const table = document.getElementById('watchTable');
  let thead = '<thead><tr><th>Manager</th><th class="num">Win%</th><th>Archetype</th><th>Bias</th><th>Tactic</th></tr></thead>';
  let tbody = '<tbody>' + DATA.threat.map(t => {
    if (t.isEU) {
      return `<tr class="is-eu"><td><b>Emperors United (you)</b></td><td class="num">${t.winPct}%</td><td colspan="3">See "Emperors United's own pitfalls" below.</td></tr>`;
    }
    const p = DATA.biasProfiles[t.team];
    return `<tr><td>${t.team}</td><td class="num">${t.winPct}%</td><td>${p.archetype}</td><td>${p.bias}</td><td>${p.bait}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
})();

// ---------- EU pitfalls ----------
(function(){
  const list = document.getElementById('pitfallList');
  list.innerHTML = DATA.euPitfalls.map(p => `
    <div class="pitfall">
      <div class="pf-title">${p.title}</div>
      <div class="pf-bias">${p.bias}</div>
      <div class="pf-detail">${p.detail}</div>
    </div>
  `).join('');
})();
</script>
</body>
</html>
"""

html = html.replace("__DATA_JSON__", data_json)
with open("bias_map.html", "w") as f:
    f.write(html)
print("Wrote bias_map.html, size:", len(html))
