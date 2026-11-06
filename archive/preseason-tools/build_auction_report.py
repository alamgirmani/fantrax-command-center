import json

with open("auction_data.json") as f:
    data = json.load(f)
data_json = json.dumps(data)

html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — Auction Behavior Across 3 Drafts</title>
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
    --border: rgba(11,11,11,0.10);
    --series-f:       #2a78d6;
    --series-m:       #eb6834;
    --series-d:       #1baf7a;
    --series-g:       #eda100;
    --accent:         #2a78d6;
    --gray-mark:      #c3c2b7;
    --status-good:    #0ca30c;
    --status-critical:#d03b3b;
    --pos-band:       #e6f2fc;
    --neg-band:       #fbeceb;
    --pos-ink:        #184f95;
    --neg-ink:        #a02a2a;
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
      --pos-band: rgba(57,135,229,0.13);
      --neg-band: rgba(230,103,103,0.13);
      --pos-ink:  #8fbcf0;
      --neg-ink:  #f0a4a4;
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
    --pos-band: rgba(57,135,229,0.13);
    --neg-band: rgba(230,103,103,0.13);
    --pos-ink:  #8fbcf0;
    --neg-ink:  #f0a4a4;
    --card-shadow: 0 1px 2px rgba(0,0,0,0.4);
  }

  * { box-sizing: border-box; }
  html, body { margin:0; padding:0; }
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .viz-root { max-width: 1100px; margin: 0 auto; padding: 28px 20px 60px; }

  header.top { margin-bottom: 22px; }
  header.top .eyebrow { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--text-muted); margin-bottom: 6px; }
  header.top h1 { font-size: 24px; margin: 0 0 6px; font-weight: 700; letter-spacing: -0.01em; }
  header.top p { margin: 0; color: var(--text-secondary); font-size: 13.5px; max-width: 760px; line-height: 1.5; }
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

  svg text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .axis-label { fill: var(--text-muted); font-size: 11px; }
  .gridline { stroke: var(--gridline); stroke-width: 1; }
  .data-label { fill: var(--text-secondary); font-size: 11px; font-weight: 600; }
  .chart-wrap { position: relative; }
  .legend { display:flex; gap: 14px; flex-wrap: wrap; margin: 2px 0 10px; }
  .legend .item { display:flex; align-items:center; gap: 6px; font-size: 12.5px; color: var(--text-secondary); }
  .legend .swatch { width: 10px; height: 10px; border-radius: 3px; display:inline-block; }

  table.txn-table { width:100%; border-collapse: collapse; font-size: 12.5px; }
  table.txn-table th, table.txn-table td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--gridline); vertical-align: top; }
  table.txn-table th { color: var(--text-muted); font-weight: 600; font-size: 11.5px; }
  table.txn-table .num { text-align:right; font-variant-numeric: tabular-nums; white-space:nowrap; }
  table.txn-table tr.smart-row .cls-tag { color: var(--status-good); font-weight:700; }
  table.txn-table tr.mistake-row .cls-tag { color: var(--status-critical); font-weight:700; }
  table.txn-table tr.ungraded-row .cls-tag { color: var(--text-muted); font-weight:600; }
  table.txn-table tr.eu-row { background: var(--pos-band); }

  .filter-row { display:flex; gap:8px; flex-wrap:wrap; margin-bottom: 12px; }
  .filter-btn {
    border:1px solid var(--border); background: var(--page-plane); color: var(--text-secondary);
    border-radius: 20px; padding: 5px 12px; font-size: 12px; cursor:pointer; font-family:inherit;
  }
  .filter-btn.active { background: var(--accent); color: #fff; border-color: var(--accent); }

  .case-card { border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; margin-bottom: 16px; }
  .case-card:last-child { margin-bottom: 0; }
  .case-card h3 { font-size: 14.5px; margin: 0 0 8px; font-weight: 700; }
  .case-card .case-summary { font-size: 13px; line-height: 1.6; margin-bottom: 10px; }
  .case-card .case-verdict { font-size: 12.5px; line-height: 1.55; background: var(--page-plane); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; }
  .case-card .case-verdict b { color: var(--accent); }
  .timeline { display:flex; flex-direction:column; gap:0; font-size: 12px; }
  .timeline .t-row { display:flex; gap: 10px; padding: 5px 0; border-bottom: 1px dashed var(--gridline); }
  .timeline .t-row:last-child { border-bottom: none; }
  .timeline .t-when { flex: 0 0 130px; color: var(--text-muted); font-weight:600; }
  .timeline .t-what { flex:1; color: var(--text-secondary); }

  .note {
    font-size: 12.5px; color: var(--text-secondary); background: var(--page-plane); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 22px; line-height: 1.5;
  }
  .note b { color: var(--text-primary); }
  footer.src { font-size: 11.5px; color: var(--text-muted); text-align:center; margin-top: 30px; }

  @media (max-width: 800px) {
    .kpi-row { grid-template-columns: repeat(2, 1fr); }
    .timeline .t-when { flex-basis: 100px; }
  }
</style>
</head>
<body>
<div class="viz-root" id="root">
  <header class="top">
    <button class="theme-toggle" id="themeToggle" type="button">Dark mode</button>
    <div class="eyebrow">Kappa Beta Phi &middot; 2024-25, 2025-26 &amp; 2026-27 auction drafts</div>
    <h1>Auction behavior across all three drafts</h1>
    <p>Every player any manager drafted, then drafted again, traded away and re-drafted, or dropped and bought back &mdash; across all three preseason auctions, matched by Fantrax's stable Player ID. Where the FPts are known (any repeat landing in a completed season), it's graded smart-buy or mistake. Repeats landing in the still-unplayed 2026-27 season are flagged as patterns to watch, not verdicts &mdash; see the methodology note for exactly where that line is drawn.</p>
  </header>

  <div class="kpi-row" id="kpiRow"></div>

  <section class="card">
    <h2>Repeat &amp; boomerang acquisitions, by manager</h2>
    <p class="card-sub">Every instance of a manager drafting, re-drafting, or buying back a player they'd previously owned or drafted. Green = graded smart (bargain rebound, conviction paid off, or good-value buy-back). Red = graded mistake (paid up into a decline, or a redraft that didn't return value). Gray = still unplayed, 2026-27 only &mdash; a pattern flagged for this season, not yet a verdict.</p>
    <div class="chart-wrap"><svg id="repeatChart" width="100%" height="360" viewBox="0 0 1000 360" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Case studies: Emperors United's repeat targets</h2>
    <p class="card-sub">The three most concrete examples, reconstructed from waiver claims, trades, and draft records together.</p>
    <div id="caseStudies"></div>
  </section>

  <section class="card">
    <h2>Full repeat-acquisition ledger</h2>
    <p class="card-sub">Every event behind the chart above. Filter by manager or by outcome.</p>
    <div class="filter-row" id="ledgerFilters"></div>
    <table class="txn-table" id="ledgerTable"></table>
  </section>

  <section class="card">
    <h2>Club concentration at the auction table</h2>
    <p class="card-sub">Each manager's single most-purchased club as a share of their total 3-draft spend. Separate from any single season's roster composition &mdash; this is cumulative auction dollars only.</p>
    <div class="chart-wrap"><svg id="clubChart" width="100%" height="360" viewBox="0 0 1000 360" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>The marquee tier: best and worst $250+ bids</h2>
    <p class="card-sub">Every bid of $250 or more, ranked by $ paid per FPt delivered that season (lower is better). Only 2024-25 and 2025-26 shown &mdash; 2026-27's marquee bids have no result yet.</p>
    <div class="filter-row" id="marqueeSeasonFilter"></div>
    <table class="txn-table" id="marqueeTable"></table>
  </section>

  <section class="card">
    <h2>Budget pacing: early vs. late spend</h2>
    <p class="card-sub">Share of 3-draft total spend committed in each quarter of the draft's pick order (Q1 = first quarter of picks nominated, Q4 = last). Everyone front-loads &mdash; the question is by how much.</p>
    <div class="chart-wrap"><svg id="pacingChart" width="100%" height="360" viewBox="0 0 1000 360" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <div class="note" id="methodNote"></div>

  <footer class="src">Source: Fantrax draft results (3 auctions), trade ledger, and waiver claims/drops, Kappa Beta Phi league.</footer>
</div>

<script>
const DATA = __DATA_JSON__;

function root() { return document.getElementById('root'); }

function hbarChart(svgId, items, opts) {
  opts = opts || {};
  const svg = document.getElementById(svgId);
  const W = 1000, rowH = opts.rowH || 30, padL = opts.padL || 175, padR = 70, padTop = 10;
  const H = padTop + items.length * rowH + 10;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('height', H);
  const maxAbs = Math.max(...items.map(d => Math.abs(d.value)), 1);
  const plotW = W - padL - padR;
  const zeroX = opts.diverging ? padL + plotW * (maxAbs / (maxAbs*2)) : padL;
  const scale = opts.diverging ? (plotW/2) / maxAbs : plotW / maxAbs;
  let svgContent = '';
  if (opts.diverging) {
    svgContent += `<line x1="${zeroX}" y1="${padTop-4}" x2="${zeroX}" y2="${H-8}" class="gridline"/>`;
  } else {
    svgContent += `<line x1="${padL}" y1="${padTop-4}" x2="${padL}" y2="${H-8}" class="gridline"/>`;
  }
  items.forEach((d, i) => {
    const y = padTop + i * rowH;
    const barH = rowH - 10;
    const color = d.eu ? 'var(--accent)' : (d.color || 'var(--gray-mark)');
    let x, w;
    if (opts.diverging) {
      w = Math.abs(d.value) * scale;
      x = d.value >= 0 ? zeroX : zeroX - w;
    } else {
      w = Math.max(d.value * scale, 1);
      x = padL;
    }
    svgContent += `<text x="${padL - 10}" y="${y + barH/2 + 4}" text-anchor="end" class="axis-label" font-weight="${d.eu ? 700 : 400}" fill="${d.eu ? 'var(--accent)' : 'var(--text-secondary)'}">${d.name}</text>`;
    svgContent += `<rect x="${x}" y="${y+3}" width="${w}" height="${barH}" rx="4" fill="${color}"/>`;
    const labelX = opts.diverging ? (d.value >= 0 ? x + w + 8 : zeroX + 8) : x + w + 8;
    svgContent += `<text x="${labelX}" y="${y + barH/2 + 4}" text-anchor="start" class="data-label">${d.label !== undefined ? d.label : d.value}</text>`;
  });
  svg.innerHTML = svgContent;
}

// stacked horizontal bar (smart/mistake/ungraded)
function stackedHbar(svgId, items) {
  const svg = document.getElementById(svgId);
  const W = 1000, rowH = 32, padL = 175, padR = 40, padTop = 10;
  const H = padTop + items.length * rowH + 30;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('height', H);
  const maxTotal = Math.max(...items.map(d => d.total), 1);
  const plotW = W - padL - padR;
  const scale = plotW / maxTotal;
  let s = '';
  items.forEach((d, i) => {
    const y = padTop + i * rowH;
    const barH = rowH - 10;
    let x = padL;
    const segs = [
      {v: d.smart, color: 'var(--status-good)'},
      {v: d.mistake, color: 'var(--status-critical)'},
      {v: d.ungraded, color: 'var(--gray-mark)'},
    ];
    s += `<text x="${padL - 10}" y="${y + barH/2 + 4}" text-anchor="end" class="axis-label" font-weight="${d.eu?700:400}" fill="${d.eu ? 'var(--accent)' : 'var(--text-secondary)'}">${d.name}</text>`;
    segs.forEach(seg => {
      if (seg.v <= 0) return;
      const w = seg.v * scale;
      s += `<rect x="${x}" y="${y+3}" width="${Math.max(w,1)}" height="${barH}" fill="${seg.color}"/>`;
      x += w;
    });
    s += `<text x="${x + 8}" y="${y + barH/2 + 4}" text-anchor="start" class="data-label">${d.total} total</text>`;
  });
  const legendY = H - 16;
  const legend = [
    {label:'Smart buy / good value', color:'var(--status-good)'},
    {label:'Mistake', color:'var(--status-critical)'},
    {label:'Ungraded (2026-27, to watch)', color:'var(--gray-mark)'},
  ];
  let lx = padL;
  legend.forEach(l => {
    s += `<rect x="${lx}" y="${legendY-9}" width="10" height="10" rx="2" fill="${l.color}"/>`;
    s += `<text x="${lx+14}" y="${legendY}" class="axis-label">${l.label}</text>`;
    lx += l.label.length * 6.2 + 34;
  });
  svg.innerHTML = s;
}

function renderKpi() {
  const k = DATA.leagueKpi;
  const tiles = [
    {label:'Repeat / boomerang acquisitions found', value: k.totalRepeatEvents, sub: 'Same manager, same player, across 3 auctions'},
    {label:'Graded on actual results', value: k.gradedEvents, sub: 'Repeats landing in a completed season'},
    {label:'Smart buys / good value', value: k.smartCount, sub: 'of ' + k.gradedEvents + ' graded events'},
    {label:'Mistakes', value: k.mistakeCount, sub: 'of ' + k.gradedEvents + ' graded events'},
  ];
  document.getElementById('kpiRow').innerHTML = tiles.map(t => `
    <div class="stat-tile">
      <div class="tile-label">${t.label}</div>
      <div class="tile-value">${t.value}</div>
      <div class="tile-sub">${t.sub}</div>
    </div>`).join('');
}

function renderRepeatChart() {
  const items = Object.entries(DATA.repeatSummary)
    .map(([name, s]) => ({name, ...s, eu: name==='Emperors United'}))
    .sort((a,b) => b.total - a.total);
  stackedHbar('repeatChart', items);
}

function renderCaseStudies() {
  const el = document.getElementById('caseStudies');
  el.innerHTML = DATA.caseStudies.map(c => `
    <div class="case-card">
      <h3>${c.title}</h3>
      <div class="case-summary">${c.summary}</div>
      <div class="case-verdict"><b>Read:</b> ${c.verdict}</div>
      <div class="timeline">
        ${c.timeline.map(t => `<div class="t-row"><div class="t-when">${t.when}</div><div class="t-what">${t.what}</div></div>`).join('')}
      </div>
    </div>`).join('');
}

let ledgerFilter = {manager: 'all', bucket: 'all'};
function renderLedgerFilters() {
  const managers = ['all', ...Object.keys(DATA.repeatSummary)];
  const el = document.getElementById('ledgerFilters');
  el.innerHTML = `<select id="mgrFilter" class="filter-btn"></select>` +
    ['all','smart','mistake','ungraded'].map(b => `<button class="filter-btn ${b==='all'?'active':''}" data-bucket="${b}">${b==='all'?'All outcomes':b.charAt(0).toUpperCase()+b.slice(1)}</button>`).join('');
  const sel = document.getElementById('mgrFilter');
  sel.innerHTML = managers.map(m => `<option value="${m}">${m==='all'?'All managers':m}</option>`).join('');
  sel.addEventListener('change', () => { ledgerFilter.manager = sel.value; renderLedgerTable(); });
  el.querySelectorAll('button[data-bucket]').forEach(btn => {
    btn.addEventListener('click', () => {
      el.querySelectorAll('button[data-bucket]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      ledgerFilter.bucket = btn.dataset.bucket;
      renderLedgerTable();
    });
  });
}

function renderLedgerTable() {
  let rows = DATA.repeatLedger;
  if (ledgerFilter.manager !== 'all') rows = rows.filter(r => r.manager === ledgerFilter.manager);
  if (ledgerFilter.bucket !== 'all') rows = rows.filter(r => r.bucket === ledgerFilter.bucket);
  const trs = rows.map(r => {
    const rowClass = (r.bucket === 'smart' ? 'smart-row' : r.bucket === 'mistake' ? 'mistake-row' : 'ungraded-row') + (r.manager === 'Emperors United' ? ' eu-row' : '');
    const prior = r.prior_bid !== null ? `$${r.prior_bid} &rarr; ${r.prior_fpts !== null ? r.prior_fpts + ' pts' : '—'}` : (r.prior_fpts !== null ? r.prior_fpts + ' pts (no auction bid)' : '—');
    const now = `$${r.new_bid}` + (r.new_fpts !== null ? ` &rarr; ${r.new_fpts} pts` : ' (season not played)');
    return `<tr class="${rowClass}"><td>${r.manager}</td><td>${r.player} <span style="color:var(--text-muted)">(${r.pos})</span></td><td style="font-size:11.5px;color:var(--text-muted);">${r.channel}</td><td>${r.prior_season}<br><span style="color:var(--text-muted);font-size:11px;">${prior}</span></td><td>${r.new_season}<br><span style="color:var(--text-muted);font-size:11px;">${now}</span></td><td class="cls-tag">${r.classification}</td></tr>`;
  }).join('');
  document.getElementById('ledgerTable').innerHTML = `<thead><tr><th>Manager</th><th>Player</th><th>Channel</th><th>Prior</th><th>Repeat</th><th>Verdict</th></tr></thead><tbody>${trs}</tbody>`;
}

function renderClubChart() {
  const items = DATA.clubConcentration.map(c => ({
    name: c.manager, value: c.pct, label: `${c.club} — ${c.pct}%`, eu: c.manager === 'Emperors United',
  }));
  hbarChart('clubChart', items, {diverging:false, rowH:32, padR:110});
}

let marqueeSeason = '2025-26';
function renderMarqueeFilters() {
  const el = document.getElementById('marqueeSeasonFilter');
  el.innerHTML = ['2025-26','2024-25'].map(s => `<button class="filter-btn ${s===marqueeSeason?'active':''}" data-season="${s}">${s}</button>`).join('');
  el.querySelectorAll('button').forEach(btn => btn.addEventListener('click', () => {
    el.querySelectorAll('button').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    marqueeSeason = btn.dataset.season;
    renderMarqueeTable();
  }));
}
function renderMarqueeTable() {
  const rows = DATA.marqueeTier[marqueeSeason] || [];
  const trs = rows.map((r,i) => {
    const tag = i < 2 ? '<span style="color:var(--status-good);font-weight:700;">best value</span>' : (i >= rows.length-2 ? '<span style="color:var(--status-critical);font-weight:700;">worst value</span>' : '');
    const rowClass = r.manager === 'Emperors United' ? 'eu-row' : '';
    return `<tr class="${rowClass}"><td>${r.player}</td><td>${r.manager}</td><td class="num">$${r.bid}</td><td class="num">${r.fpts}</td><td class="num">$${r.dpfpt}/pt</td><td>${tag}</td></tr>`;
  }).join('');
  document.getElementById('marqueeTable').innerHTML = `<thead><tr><th>Player</th><th>Manager</th><th class="num">Bid</th><th class="num">Season FPts</th><th class="num">$/FPt</th><th></th></tr></thead><tbody>${trs}</tbody>`;
}

function renderPacingChart() {
  const svg = document.getElementById('pacingChart');
  const items = DATA.budgetPacing;
  const W = 1000, rowH = 32, padL = 175, padR = 40, padTop = 10;
  const H = padTop + items.length * rowH + 30;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('height', H);
  const plotW = W - padL - padR;
  const colors = ['var(--series-f)','var(--series-m)','var(--series-d)','var(--series-g)'];
  let s = '';
  items.forEach((d, i) => {
    const y = padTop + i * rowH;
    const barH = rowH - 10;
    let x = padL;
    ['Q1','Q2','Q3','Q4'].forEach((q, qi) => {
      const w = (d[q]/100) * plotW;
      s += `<rect x="${x}" y="${y+3}" width="${Math.max(w,0.5)}" height="${barH}" fill="${colors[qi]}"/>`;
      if (d[q] > 4) s += `<text x="${x + w/2}" y="${y+barH/2+4}" text-anchor="middle" font-size="10" fill="#fff" font-weight="700">${d[q]}%</text>`;
      x += w;
    });
    const nameColor = d.manager === 'Emperors United' ? 'var(--accent)' : 'var(--text-secondary)';
    s += `<text x="${padL-10}" y="${y+barH/2+4}" text-anchor="end" class="axis-label" font-weight="${d.manager==='Emperors United'?700:400}" fill="${nameColor}">${d.manager}</text>`;
  });
  const legendY = H - 16;
  const labels = ['Q1 (earliest picks)','Q2','Q3','Q4 (latest picks)'];
  let lx = padL;
  labels.forEach((l,i) => {
    s += `<rect x="${lx}" y="${legendY-9}" width="10" height="10" rx="2" fill="${colors[i]}"/>`;
    s += `<text x="${lx+14}" y="${legendY}" class="axis-label">${l}</text>`;
    lx += l.length*6.2 + 30;
  });
  svg.innerHTML = s;
}

function renderMethod() {
  document.getElementById('methodNote').innerHTML = `
    <b>Methodology &amp; caveats:</b> A "repeat" is the same manager owning the same player (matched on Fantrax's stable Player ID for draft-to-draft repeats, and on diacritic-normalized name for trade/waiver boomerangs) across two or more of the three auctions. "Draft repeat" = drafted again directly. "Traded/dropped, later re-drafted" = the manager gave the player up via trade or waiver drop at some point, then bought them back at a later auction. Grading only applies when the repeat lands in a season with completed actual results (2024-25 or 2025-26) &mdash; every 2026-27 repeat is unproven by definition, since that season hasn't been played yet (all FPts are still 0 as of this report), and is shown as "ungraded / to watch" rather than judged. Draft-to-draft repeats are graded on price direction plus FPts trend (paid up + declined = sunk-cost mistake; paid up + held/improved = conviction paid off; discounted + held/improved = bargain rebound; discounted + declined = cheap punt that missed &mdash; a low-stakes swing, not treated the same as a full-price mistake). Boomerang buy-backs (no prior auction price to compare against, since the original acquisition wasn't a draft pick) are graded on $/FPt versus that season's league-wide median ($0.160/FPt in 2024-25, $0.129/FPt in 2025-26). Club concentration and budget pacing use draft-day spend only, not in-season waiver spend, and use each player's primary listed club (first team code for dual-eligible tags). The marquee tier includes every $250+ bid in a completed season, ranked by $/FPt within that group only &mdash; this is a relative comparison among big-ticket buys, not a comparison against the whole league's median, since expensive stars will always look worse on raw $/FPt than a $2 bench flier.
  `;
}

renderKpi();
renderRepeatChart();
renderCaseStudies();
renderLedgerFilters();
renderLedgerTable();
renderClubChart();
renderMarqueeFilters();
renderMarqueeTable();
renderPacingChart();
renderMethod();

document.getElementById('themeToggle').addEventListener('click', () => {
  const r = document.documentElement;
  const cur = r.getAttribute('data-theme');
  const next = cur === 'dark' ? 'light' : 'dark';
  r.setAttribute('data-theme', next);
  document.getElementById('themeToggle').textContent = next === 'dark' ? 'Light mode' : 'Dark mode';
});
</script>
</body>
</html>
"""

html = html.replace("__DATA_JSON__", data_json)
with open("auction_behavior_analysis.html", "w") as f:
    f.write(html)
print("Wrote auction_behavior_analysis.html, size:", len(html))
