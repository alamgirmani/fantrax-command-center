import json

with open("dashboard_data.json") as f:
    data = json.load(f)

# Confirmed by league member: these are the same franchise renamed, not new entrants.
# nasheelimuniya (2024-25) is the only franchise that genuinely departed, replaced by
# Building Contrect (a real new entrant, joined 2025-26).
data["renameMap"] = {
    "TrustTheProcessFC": "BlackMamba",
    "Goal Digger’s XI": "LiverBird",
}

data_json = json.dumps(data)

html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — Draft Tracker</title>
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
    --good-text:      #006300;
    --series-f:       #2a78d6;
    --series-m:       #eb6834;
    --series-d:       #1baf7a;
    --series-g:       #eda100;
    --status-good:    #0ca30c;
    --status-critical:#d03b3b;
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
      --good-text:      #0ca30c;
      --series-f:       #3987e5;
      --series-m:       #d95926;
      --series-d:       #199e70;
      --series-g:       #c98500;
      --status-good:    #0ca30c;
      --status-critical:#e66767;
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
    --good-text:      #0ca30c;
    --series-f:       #3987e5;
    --series-m:       #d95926;
    --series-d:       #199e70;
    --series-g:       #c98500;
    --status-good:    #0ca30c;
    --status-critical:#e66767;
    --card-shadow: 0 1px 2px rgba(0,0,0,0.4);
  }

  * { box-sizing: border-box; }
  html, body { margin:0; padding:0; }
  body {
    background: var(--page-plane);
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    color: var(--text-primary);
  }
  .viz-root { max-width: 1160px; margin: 0 auto; padding: 28px 20px 60px; }

  header.top { display:flex; align-items:flex-start; justify-content:space-between; gap:16px; margin-bottom: 22px; flex-wrap: wrap; }
  header.top h1 { font-size: 22px; margin: 0 0 4px; font-weight: 700; letter-spacing: -0.01em; }
  header.top p { margin: 0; color: var(--text-secondary); font-size: 13.5px; }
  .theme-toggle {
    border: 1px solid var(--border); background: var(--surface-1); color: var(--text-secondary);
    border-radius: 8px; padding: 7px 12px; font-size: 12.5px; cursor: pointer; font-family: inherit;
  }
  .theme-toggle:hover { color: var(--text-primary); }

  .filter-row {
    display:flex; align-items:center; gap:10px; margin: 4px 0 22px; flex-wrap: wrap;
  }
  .filter-row .label { font-size: 12.5px; color: var(--text-muted); margin-right: 2px; }
  .seg {
    display:inline-flex; border:1px solid var(--border); border-radius: 9px; overflow:hidden; background: var(--surface-1);
  }
  .seg button {
    border: none; background: transparent; color: var(--text-secondary); font-family: inherit;
    font-size: 12.5px; padding: 7px 13px; cursor: pointer; border-right: 1px solid var(--border);
  }
  .seg button:last-child { border-right: none; }
  .seg button[aria-pressed="true"] { background: var(--series-f); color: #fff; font-weight: 600; }

  .kpi-row { display:grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 26px; }
  .stat-tile {
    background: var(--surface-1); border:1px solid var(--border); border-radius: 12px; padding: 14px 16px;
    box-shadow: var(--card-shadow);
  }
  .stat-tile .tile-label { font-size: 12px; color: var(--text-muted); margin-bottom: 6px; }
  .stat-tile .tile-value { font-size: 26px; font-weight: 700; font-variant-numeric: proportional-nums; }
  .stat-tile .tile-sub { font-size: 12px; color: var(--text-secondary); margin-top: 4px; }

  section.card {
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 14px;
    padding: 18px 20px 14px; margin-bottom: 22px; box-shadow: var(--card-shadow);
  }
  section.card h2 { font-size: 15.5px; margin: 0 0 2px; font-weight: 700; }
  section.card .card-sub { font-size: 12.5px; color: var(--text-secondary); margin: 0 0 14px; }
  .card-head { display:flex; justify-content:space-between; align-items:flex-start; gap: 12px; flex-wrap:wrap;}
  .table-toggle {
    font-size: 12px; color: var(--text-secondary); background: none; border: 1px solid var(--border);
    border-radius: 7px; padding: 5px 10px; cursor:pointer; font-family: inherit; white-space: nowrap;
  }
  .table-toggle:hover { color: var(--text-primary); }

  .legend { display:flex; gap: 14px; flex-wrap: wrap; margin: 2px 0 10px; }
  .legend .item { display:flex; align-items:center; gap: 6px; font-size: 12.5px; color: var(--text-secondary); }
  .legend .swatch { width: 10px; height: 10px; border-radius: 3px; display:inline-block; }

  svg text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .axis-label { fill: var(--text-muted); font-size: 11px; }
  .gridline { stroke: var(--gridline); stroke-width: 1; }
  .baseline { stroke: var(--baseline); stroke-width: 1; }
  .data-label { fill: var(--text-secondary); font-size: 11px; font-weight: 600; }

  .tooltip {
    position: absolute; pointer-events:none; background: var(--text-primary); color: var(--surface-1);
    font-size: 12px; padding: 7px 10px; border-radius: 8px; opacity: 0; transition: opacity .1s;
    z-index: 20; max-width: 220px; box-shadow: 0 4px 12px rgba(0,0,0,.2); line-height: 1.4;
  }
  .tooltip .tt-title { font-weight: 700; margin-bottom: 2px; }
  .chart-wrap { position: relative; }

  table.data-table { width:100%; border-collapse: collapse; font-size: 12.5px; margin-top: 6px; display:none; }
  table.data-table.show { display: table; }
  table.data-table th, table.data-table td { text-align: right; padding: 6px 8px; border-bottom: 1px solid var(--gridline); font-variant-numeric: tabular-nums; }
  table.data-table th:first-child, table.data-table td:first-child { text-align:left; font-variant-numeric: normal; }
  table.data-table th { color: var(--text-muted); font-weight: 600; }

  .mover-grid { display:grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
  .mover-card { border: 1px solid var(--border); border-radius: 10px; padding: 12px; }
  .mover-card .mp-name { font-size: 13px; font-weight: 700; margin-bottom: 1px; line-height:1.25; }
  .mover-card .mp-pos { font-size: 11px; color: var(--text-muted); margin-bottom: 8px; }
  .mover-card .mp-price { font-size: 19px; font-weight: 700; font-variant-numeric: proportional-nums; }
  .mover-card .mp-delta { font-size: 12px; font-weight: 700; display:flex; align-items:center; gap:4px; margin-top:2px;}
  .mover-card .mp-delta.good { color: var(--good-text); }
  .mover-card .mp-delta.bad { color: var(--status-critical); }
  .mover-card svg { display:block; margin-top: 8px; }

  .meter-row { display:flex; align-items:center; gap: 10px; padding: 7px 0; border-bottom: 1px solid var(--gridline); }
  .meter-row:last-child { border-bottom: none; }
  .meter-row .m-team { flex: 0 0 250px; font-size: 12.5px; color: var(--text-primary); line-height:1.3; }
  .meter-row .m-team .fka { color: var(--text-muted); font-size: 11px; display:block; }
  .meter-row { align-items: center; }
  .meter-row .m-track { flex:1; height: 10px; background: var(--gridline); border-radius: 5px; overflow:hidden; position:relative; }
  .meter-row .m-fill { height: 100%; background: var(--series-f); border-radius: 5px; }
  .meter-row .m-val { flex: 0 0 78px; text-align:right; font-size: 12px; color: var(--text-secondary); font-variant-numeric: tabular-nums; }

  .note {
    font-size: 12.5px; color: var(--text-secondary); background: var(--page-plane); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 22px;
  }
  .note b { color: var(--text-primary); }

  footer.src { font-size: 11.5px; color: var(--text-muted); text-align:center; margin-top: 30px; }

  @media (max-width: 900px) {
    .kpi-row { grid-template-columns: repeat(2, 1fr); }
    .mover-grid { grid-template-columns: repeat(2, 1fr); }
  }
</style>
</head>
<body>
<div class="viz-root" id="root">
  <header class="top">
    <div>
      <h1>Kappa Beta Phi — Auction Draft Tracker</h1>
      <p>Fantrax Premier League auction league · 3 drafts tracked: 2024&#8209;25, 2025&#8209;26, 2026&#8209;27</p>
    </div>
    <button class="theme-toggle" id="themeToggle" type="button">Dark mode</button>
  </header>

  <div class="note" id="turnoverNote"></div>

  <div class="kpi-row" id="kpiRow"></div>

  <section class="card">
    <div class="card-head">
      <div>
        <h2>Position price trend — league average bid</h2>
        <p class="card-sub">Average auction price by position across all three drafts</p>
      </div>
      <button class="table-toggle" data-target="posTrendTable">View table</button>
    </div>
    <div class="legend" id="posTrendLegend"></div>
    <div class="chart-wrap"><svg id="posTrendChart" width="100%" height="260" viewBox="0 0 1080 260" preserveAspectRatio="xMinYMin meet"></svg></div>
    <table class="data-table" id="posTrendTable"></table>
  </section>

  <section class="card">
    <div class="card-head">
      <div>
        <h2>Team spend by draft</h2>
        <p class="card-sub">Total auction dollars spent per team (budget: $1,000)</p>
      </div>
      <button class="table-toggle" data-target="teamSpendTable">View table</button>
    </div>
    <div class="filter-row" id="teamSpendFilter"></div>
    <div class="chart-wrap"><svg id="teamSpendChart" width="100%" height="320" viewBox="0 0 1080 320" preserveAspectRatio="xMinYMin meet"></svg></div>
    <table class="data-table" id="teamSpendTable"></table>
  </section>

  <section class="card">
    <div class="card-head">
      <div>
        <h2>League spend split by position</h2>
        <p class="card-sub">Share of total auction dollars, per draft</p>
      </div>
      <button class="table-toggle" data-target="posSplitTable">View table</button>
    </div>
    <div class="legend" id="posSplitLegend"></div>
    <div class="chart-wrap"><svg id="posSplitChart" width="100%" height="200" viewBox="0 0 1080 200" preserveAspectRatio="xMinYMin meet"></svg></div>
    <table class="data-table" id="posSplitTable"></table>
  </section>

  <section class="card">
    <h2>Biggest price movers, 2024&#8209;25 &rarr; 2026&#8209;27</h2>
    <p class="card-sub">Players drafted in all three auctions — top risers and fallers by dollar change</p>
    <p class="card-sub" style="margin:14px 0 6px; font-weight:600; color:var(--text-primary);">Risers</p>
    <div class="mover-grid" id="riserGrid"></div>
    <p class="card-sub" style="margin:16px 0 6px; font-weight:600; color:var(--text-primary);">Fallers</p>
    <div class="mover-grid" id="fallerGrid"></div>
  </section>

  <section class="card">
    <h2>Budget usage — 2026&#8209;27 draft</h2>
    <p class="card-sub">Share of the $1,000 auction budget each team committed</p>
    <div id="budgetMeters"></div>
  </section>

  <footer class="src">Source: Fantrax draft results exports (Kappa Beta Phi league), 2024&#8209;25 / 2025&#8209;26 / 2026&#8209;27 auction drafts.</footer>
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
function fmtMoney(v) { return '$' + Number(v).toLocaleString(); }
function showTip(html, x, y) {
  tooltip.innerHTML = html;
  tooltip.style.opacity = 1;
  tooltip.style.left = (x + 14) + 'px';
  tooltip.style.top = (y + 10) + 'px';
}
function hideTip() { tooltip.style.opacity = 0; }

// ---------- theme toggle ----------
const themeBtn = document.getElementById('themeToggle');
themeBtn.addEventListener('click', () => {
  const root = document.documentElement;
  const cur = root.getAttribute('data-theme');
  if (cur === 'dark') { root.setAttribute('data-theme','light'); themeBtn.textContent = 'Dark mode'; }
  else { root.setAttribute('data-theme','dark'); themeBtn.textContent = 'Light mode'; }
});

// ---------- table toggle ----------
document.querySelectorAll('.table-toggle').forEach(btn => {
  btn.addEventListener('click', () => {
    const t = document.getElementById(btn.dataset.target);
    t.classList.toggle('show');
    btn.textContent = t.classList.contains('show') ? 'Hide table' : 'View table';
  });
});

// ---------- helpers for franchise identity (renames vs real turnover) ----------
const RENAME_MAP = DATA.renameMap || {}; // current name -> previous name, confirmed by league
function priorName(name) { return RENAME_MAP[name] || null; }
function displayTeam(name) {
  const prev = priorName(name);
  return prev ? `${name} <span class="fka">(f.k.a. ${prev})</span>` : name;
}

// ---------- turnover note ----------
(function renderNote(){
  const seasons = DATA.seasons;
  const ts = DATA.teamSeasons;
  const lastSeason = seasons[seasons.length-1];
  const prevSeason = seasons[seasons.length-2];
  // "new" names that are actually renames of a franchise present last season don't count as turnover
  const newestRaw = ts[lastSeason].filter(t => !ts[prevSeason].includes(t));
  const renamedIn = newestRaw.filter(t => priorName(t) && ts[prevSeason].includes(priorName(t)));
  const genuinelyNew = newestRaw.filter(t => !renamedIn.includes(t));
  const renamedAway = renamedIn.map(t => priorName(t));
  const genuinelyDeparted = ts[prevSeason].filter(t => !ts[lastSeason].includes(t) && !renamedAway.includes(t));

  const note = document.getElementById('turnoverNote');
  const renameText = renamedIn.length ? renamedIn.map(t => `${priorName(t)} &rarr; ${t}`).join(', ') : null;
  note.innerHTML = `<b>Franchise identity:</b> most apparent "turnover" between seasons is actually renaming, not new ownership` +
    (renameText ? ` — <b>${renameText}</b> is the same franchise under a new name.` : '.') +
    (genuinelyNew.length ? ` Genuinely new in ${lastSeason}: <b>${genuinelyNew.join(', ')}</b>.` : '') +
    (genuinelyDeparted.length ? ` Genuinely departed after ${prevSeason}: <b>${genuinelyDeparted.join(', ')}</b>.` : '') +
    ` Team-level trends below label renamed franchises with their prior name so you can track the same manager across drafts.`;
})();

// ---------- KPI row ----------
(function renderKPI(){
  const seasons = DATA.seasons;
  const latest = seasons[seasons.length-1];
  const prev = seasons[seasons.length-2];
  const k = DATA.kpi[latest];
  const kPrev = DATA.kpi[prev];
  const row = document.getElementById('kpiRow');
  const avgDelta = (k.avgBid - kPrev.avgBid);
  const tiles = [
    {label: `Total spent — ${latest}`, value: fmtMoney(k.totalSpend), sub: `${k.teams} teams · ${k.picks} picks`},
    {label: `Average bid — ${latest}`, value: '$'+k.avgBid, sub: (avgDelta>=0?'+':'') + avgDelta.toFixed(1) + ` vs ${prev}`},
    {label: `Top bid — ${latest}`, value: fmtMoney(k.topBid.bid), sub: `${k.topBid.player} · ${k.topBid.team}`},
    {label: `Drafts tracked`, value: seasons.length, sub: seasons.join(' · ')},
  ];
  tiles.forEach(t => {
    const d = document.createElement('div');
    d.className = 'stat-tile';
    d.innerHTML = `<div class="tile-label">${t.label}</div><div class="tile-value">${t.value}</div><div class="tile-sub">${t.sub}</div>`;
    row.appendChild(d);
  });
})();

// ---------- Position trend line chart ----------
(function renderPosTrend(){
  const seasons = DATA.seasons;
  const posOrder = ['F','M','D','G'];
  const posColor = {F:'var(--series-f)', M:'var(--series-m)', D:'var(--series-d)', G:'var(--series-g)'};
  const posName = {F:'Forwards', M:'Midfielders', D:'Defenders', G:'Goalkeepers'};
  const svg = document.getElementById('posTrendChart');
  const W = 1080, H = 260, padL = 46, padR = 130, padT = 20, padB = 34;
  const plotW = W - padL - padR, plotH = H - padT - padB;

  let maxV = 0;
  posOrder.forEach(p => DATA.posTrend[p].forEach(v => { if (v !== null && v > maxV) maxV = v; }));
  maxV = Math.ceil(maxV / 10) * 10 + 10;

  const xFor = i => padL + (plotW * i / (seasons.length - 1));
  const yFor = v => padT + plotH - (v / maxV) * plotH;

  // gridlines
  const steps = 4;
  for (let i=0;i<=steps;i++){
    const v = maxV * i / steps;
    const y = yFor(v);
    el('line', {x1:padL, x2:padL+plotW, y1:y, y2:y, class:'gridline'}, svg);
    el('text', {x:8, y:y+4, class:'axis-label'}, svg).textContent = '$'+Math.round(v);
  }
  seasons.forEach((s,i) => {
    el('text', {x:xFor(i), y:H-10, class:'axis-label', 'text-anchor':'middle'}, svg).textContent = s;
  });

  posOrder.forEach(p => {
    const vals = DATA.posTrend[p];
    const pts = vals.map((v,i) => [xFor(i), yFor(v)]);
    const path = pts.map((pt,i) => (i===0?'M':'L') + pt[0].toFixed(1) + ',' + pt[1].toFixed(1)).join(' ');
    el('path', {d:path, fill:'none', stroke:posColor[p], 'stroke-width':2, 'stroke-linecap':'round'}, svg);
    pts.forEach((pt,i) => {
      const c = el('circle', {cx:pt[0], cy:pt[1], r:5, fill:posColor[p], stroke:'var(--surface-1)', 'stroke-width':2, style:'cursor:pointer'}, svg);
      c.addEventListener('mousemove', (ev) => {
        showTip(`<div class="tt-title">${posName[p]} · ${seasons[i]}</div>Avg bid: $${vals[i]}`, ev.clientX, ev.clientY);
      });
      c.addEventListener('mouseleave', hideTip);
    });
    // direct label at last point
    const last = pts[pts.length-1];
    el('text', {x:last[0]+10, y:last[1]+4, class:'data-label', fill:posColor[p]}, svg).textContent = posName[p] + ' $' + vals[vals.length-1];
  });

  // legend
  const legend = document.getElementById('posTrendLegend');
  posOrder.forEach(p => {
    const item = document.createElement('div'); item.className='item';
    item.innerHTML = `<span class="swatch" style="background:${posColor[p]}"></span>${posName[p]}`;
    legend.appendChild(item);
  });

  // table
  const table = document.getElementById('posTrendTable');
  let thead = '<thead><tr><th>Position</th>' + seasons.map(s=>`<th>${s}</th>`).join('') + '</tr></thead>';
  let tbody = '<tbody>' + posOrder.map(p => `<tr><td>${posName[p]}</td>` + DATA.posTrend[p].map(v=>`<td>$${v}</td>`).join('') + '</tr>').join('') + '</tbody>';
  table.innerHTML = thead + tbody;
})();

// ---------- Team spend bar chart (with season filter) ----------
(function renderTeamSpend(){
  const seasons = DATA.seasons;
  const filterRow = document.getElementById('teamSpendFilter');
  const label = document.createElement('span'); label.className='label'; label.textContent='Draft:';
  filterRow.appendChild(label);
  const seg = document.createElement('div'); seg.className='seg';
  filterRow.appendChild(seg);
  let current = seasons[seasons.length-1];

  seasons.forEach(s => {
    const b = document.createElement('button');
    b.textContent = s; b.setAttribute('aria-pressed', s===current ? 'true':'false');
    b.addEventListener('click', () => {
      current = s;
      seg.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x.textContent===s ? 'true':'false'));
      draw();
    });
    seg.appendChild(b);
  });

  const svg = document.getElementById('teamSpendChart');
  const table = document.getElementById('teamSpendTable');

  function draw(){
    svg.innerHTML = '';
    const rows = DATA.teamSpend[current];
    const W = 1080, H = 320, padL = 235, padR = 60, padT = 10, padB = 10;
    const plotW = W - padL - padR;
    const rowH = (H - padT - padB) / rows.length;
    const maxV = 1000;
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);

    // baseline grid at 250/500/750/1000
    [0,250,500,750,1000].forEach(v => {
      const x = padL + (v/maxV)*plotW;
      el('line', {x1:x, x2:x, y1:padT, y2:H-padB, class:'gridline'}, svg);
      el('text', {x:x, y:H-2, class:'axis-label', 'text-anchor':'middle'}, svg).textContent = '$'+v;
    });

    rows.forEach((r,i) => {
      const y = padT + i*rowH + rowH*0.18;
      const barH = rowH*0.64;
      const w = Math.max((r.spend/maxV)*plotW, 4);
      const label = el('text', {x:padL-10, y:y+barH/2+4, class:'axis-label', 'text-anchor':'end'}, svg);
      const prev = priorName(r.team);
      if (prev) {
        el('tspan', {}, label).textContent = r.team + ' ';
        const sub = el('tspan', {fill:'var(--text-muted)', 'font-size':'10px'}, label);
        sub.textContent = `(f.k.a. ${prev})`;
      } else {
        label.textContent = r.team;
      }
      const rect = el('rect', {x:padL, y:y, width:w, height:barH, rx:4, fill:'var(--series-f)', style:'cursor:pointer'}, svg);
      rect.addEventListener('mousemove', (ev) => {
        const tip = prev ? `${r.team} (f.k.a. ${prev})` : r.team;
        showTip(`<div class="tt-title">${tip}</div>${current}: ${fmtMoney(r.spend)} (${(r.spend/10).toFixed(0)}% of budget)`, ev.clientX, ev.clientY);
      });
      rect.addEventListener('mouseleave', hideTip);
      el('text', {x:padL+w+8, y:y+barH/2+4, class:'data-label'}, svg).textContent = fmtMoney(r.spend);
    });

    table.innerHTML = '<thead><tr><th>Team</th><th>Spend</th><th>% of budget</th></tr></thead><tbody>' +
      rows.map(r => `<tr><td>${priorName(r.team) ? r.team+' (f.k.a. '+priorName(r.team)+')' : r.team}</td><td>${fmtMoney(r.spend)}</td><td>${(r.spend/10).toFixed(0)}%</td></tr>`).join('') + '</tbody>';
  }
  draw();
})();

// ---------- Position split stacked bar ----------
(function renderPosSplit(){
  const seasons = DATA.seasons;
  const posOrder = ['F','M','D','G'];
  const posColor = {F:'var(--series-f)', M:'var(--series-m)', D:'var(--series-d)', G:'var(--series-g)'};
  const posName = {F:'Forwards', M:'Midfielders', D:'Defenders', G:'Goalkeepers'};
  const svg = document.getElementById('posSplitChart');
  const W = 1080, H = 200, padL = 90, padR = 30, padT = 16, padB = 30;
  const plotW = W - padL - padR;
  const rowH = (H - padT - padB) / seasons.length;
  const gap = 2;

  seasons.forEach((s,i) => {
    const y = padT + i*rowH + rowH*0.16;
    const barH = rowH * 0.68;
    let x = padL;
    el('text', {x:padL-10, y:y+barH/2+4, class:'axis-label', 'text-anchor':'end'}, svg).textContent = s;
    posOrder.forEach(p => {
      const pct = DATA.posSplit[s][p].pct;
      const w = Math.max((pct/100)*plotW - gap, 2);
      const rect = el('rect', {x:x, y:y, width:w, height:barH, rx:4, fill:posColor[p], style:'cursor:pointer'}, svg);
      rect.addEventListener('mousemove', (ev) => {
        showTip(`<div class="tt-title">${posName[p]} · ${s}</div>${fmtMoney(DATA.posSplit[s][p].abs)} (${pct}% of spend)`, ev.clientX, ev.clientY);
      });
      rect.addEventListener('mouseleave', hideTip);
      if (w > 34) {
        el('text', {x:x+w/2, y:y+barH/2+4, 'text-anchor':'middle', style:'fill:#fff;font-size:11px;font-weight:700;'}, svg).textContent = pct+'%';
      }
      x += w + gap;
    });
  });

  const legend = document.getElementById('posSplitLegend');
  posOrder.forEach(p => {
    const item = document.createElement('div'); item.className='item';
    item.innerHTML = `<span class="swatch" style="background:${posColor[p]}"></span>${posName[p]}`;
    legend.appendChild(item);
  });

  const table = document.getElementById('posSplitTable');
  let thead = '<thead><tr><th>Draft</th>' + posOrder.map(p=>`<th>${posName[p]}</th>`).join('') + '</tr></thead>';
  let tbody = '<tbody>' + seasons.map(s => `<tr><td>${s}</td>` + posOrder.map(p=>`<td>${DATA.posSplit[s][p].pct}%</td>`).join('') + '</tr>').join('') + '</tbody>';
  table.innerHTML = thead + tbody;
})();

// ---------- Mover cards with sparkline ----------
function sparkline(prices, colorVar){
  const w = 140, h = 40, pad = 4;
  const min = Math.min(...prices), max = Math.max(...prices);
  const range = (max - min) || 1;
  const xFor = i => pad + (w - pad*2) * i/(prices.length-1);
  const yFor = v => h - pad - ((v-min)/range)*(h-pad*2);
  const pts = prices.map((v,i)=>[xFor(i), yFor(v)]);
  const path = pts.map((p,i)=> (i===0?'M':'L')+p[0].toFixed(1)+','+p[1].toFixed(1)).join(' ');
  const last = pts[pts.length-1];
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
    <path d="${path}" fill="none" stroke="${colorVar}" stroke-width="2" stroke-linecap="round"/>
    ${pts.map(p=>`<circle cx="${p[0]}" cy="${p[1]}" r="2.5" fill="${colorVar}"/>`).join('')}
  </svg>`;
}
function renderMovers(list, gridId, isRiser){
  const grid = document.getElementById(gridId);
  const seasons = DATA.seasons;
  list.forEach(m => {
    const card = document.createElement('div'); card.className = 'mover-card';
    const color = isRiser ? 'var(--status-good)' : 'var(--status-critical)';
    const arrow = m.chg >= 0 ? '&#9650;' : '&#9660;';
    const cls = m.chg >= 0 ? 'good' : 'bad';
    card.innerHTML = `
      <div class="mp-name">${m.player}</div>
      <div class="mp-pos">${m.pos} · ${seasons[0]} $${m.prices[0]} &rarr; ${seasons[2]} $${m.prices[2]}</div>
      <div class="mp-price">$${m.prices[2]}</div>
      <div class="mp-delta ${cls}">${arrow} ${m.chg>=0?'+':''}${m.chg.toFixed(0)} (${m.pct>=0?'+':''}${m.pct}%)</div>
      ${sparkline(m.prices, color)}
    `;
    grid.appendChild(card);
  });
}
renderMovers(DATA.risers, 'riserGrid', true);
renderMovers(DATA.fallers, 'fallerGrid', false);

// ---------- Budget usage meters ----------
(function renderMeters(){
  const container = document.getElementById('budgetMeters');
  DATA.budgetUsage.forEach(t => {
    const row = document.createElement('div'); row.className = 'meter-row';
    row.innerHTML = `<div class="m-team">${displayTeam(t.team)}</div>
      <div class="m-track"><div class="m-fill" style="width:${t.pct}%"></div></div>
      <div class="m-val">${fmtMoney(t.spend)} (${t.pct}%)</div>`;
    container.appendChild(row);
  });
})();
</script>
</body>
</html>
"""

html = html.replace("__DATA_JSON__", data_json)

with open("dashboard.html", "w") as f:
    f.write(html)

print("Wrote dashboard.html, size:", len(html))
