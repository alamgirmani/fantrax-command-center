import json

with open("fair_value_v3_data.json") as f:
    data = json.load(f)
data_json = json.dumps(data)

html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — 2026-27 Auction Cost vs. Fair Value (v3, market-calibrated)</title>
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
  .viz-root { max-width: 1150px; margin: 0 auto; padding: 28px 20px 60px; }
  header.top { margin-bottom: 22px; }
  header.top .eyebrow { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--text-muted); margin-bottom: 6px; }
  header.top h1 { font-size: 24px; margin: 0 0 6px; font-weight: 700; letter-spacing: -0.01em; }
  header.top p { margin: 0; color: var(--text-secondary); font-size: 13.5px; max-width: 800px; line-height: 1.5; }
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
  .gridline { stroke: var(--gridline); stroke-width: 1; }
  .data-label { fill: var(--text-secondary); font-size: 11px; font-weight: 600; }
  .chart-wrap { position: relative; }
  table.txn-table { width:100%; border-collapse: collapse; font-size: 12.5px; }
  table.txn-table th, table.txn-table td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--gridline); vertical-align: top; }
  table.txn-table th { color: var(--text-muted); font-weight: 600; font-size: 11.5px; cursor:pointer; user-select:none; }
  table.txn-table th:hover { color: var(--text-primary); }
  table.txn-table .num { text-align:right; font-variant-numeric: tabular-nums; white-space:nowrap; }
  table.txn-table tr.eu-row { background: var(--pos-band); }
  .verdict-tag { font-weight:700; padding: 2px 7px; border-radius: 10px; font-size: 11px; white-space:nowrap; }
  .v-overpay-sig { background: var(--neg-band); color: var(--neg-ink); }
  .v-overpay { background: var(--neg-band); color: var(--neg-ink); opacity:0.75; }
  .v-fair { background: var(--gray-mark); color: var(--surface-1); opacity:0.6; }
  .v-value { background: var(--pos-band); color: var(--pos-ink); opacity:0.8; }
  .v-steal { background: var(--pos-band); color: var(--pos-ink); }
  .v-negligible { color: var(--text-muted); }
  .filter-row { display:flex; gap:8px; flex-wrap:wrap; margin-bottom: 12px; align-items:center; }
  .filter-btn, select.filter-select {
    border:1px solid var(--border); background: var(--page-plane); color: var(--text-secondary);
    border-radius: 20px; padding: 5px 12px; font-size: 12px; cursor:pointer; font-family:inherit;
  }
  .filter-btn.active { background: var(--accent); color: #fff; border-color: var(--accent); }
  input.search-box {
    border:1px solid var(--border); background: var(--page-plane); color: var(--text-primary);
    border-radius: 8px; padding: 5px 10px; font-size: 12px; font-family:inherit; flex:1; min-width:160px;
  }
  .mgr-grid { display:grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .mgr-card { border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; }
  .mgr-card.is-eu { border-color: var(--accent); border-width: 2px; background: var(--pos-band); }
  .mgr-card .mgr-name { font-size: 13.5px; font-weight: 700; margin-bottom: 6px; display:flex; justify-content:space-between; }
  .mgr-card .mgr-net { font-variant-numeric: tabular-nums; }
  .mgr-card .mgr-note { font-size: 12px; line-height: 1.5; color: var(--text-secondary); margin-bottom: 8px; }
  .mgr-chips { display:flex; gap:6px; flex-wrap:wrap; font-size: 10.5px; }
  .mgr-chips span { padding: 2px 7px; border-radius: 10px; background: var(--page-plane); border:1px solid var(--border); color: var(--text-secondary); }
  .note {
    font-size: 12.5px; color: var(--text-secondary); background: var(--page-plane); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 22px; line-height: 1.5;
  }
  .note b { color: var(--text-primary); }
  .fit-table { width:100%; border-collapse:collapse; font-size:12px; margin-top:8px; }
  .fit-table th, .fit-table td { padding:5px 8px; text-align:right; border-bottom:1px solid var(--gridline); }
  .fit-table th:first-child, .fit-table td:first-child { text-align:left; }
  footer.src { font-size: 11.5px; color: var(--text-muted); text-align:center; margin-top: 30px; }
  @media (max-width: 800px) {
    .kpi-row { grid-template-columns: repeat(2, 1fr); }
    .mgr-grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="viz-root" id="root">
  <header class="top">
    <button class="theme-toggle" id="themeToggle" type="button">Dark mode</button>
    <div class="eyebrow">Kappa Beta Phi &middot; 2026-27 auction, preseason &middot; fair-value model v3 (market-calibrated)</div>
    <h1>Cost vs. fair value &mdash; market-calibrated hybrid model</h1>
    <p>Every one of the 180 players drafted in the 2026-27 auction, priced against a "fair value" that blends two real signals: what <b>this league has actually paid for this exact player before</b> (adjusted for how their output has moved since), and a curve fit directly to <b>this year's real bids</b> for players at that level of production and budget context. Unlike the earlier VORP/percentage-based passes, this one is built to land near real market prices for proven stars, not a theoretical floor &mdash; full methodology at the bottom.</p>
  </header>

  <div class="kpi-row" id="kpiRow"></div>

  <section class="card">
    <h2>Net value by manager: bid minus fair value</h2>
    <p class="card-sub">Negative (green) = paid less than fair value across their 18 picks, in aggregate &mdash; got more than they paid for, relative to the market's own remaining-budget pricing. Positive (red) = paid more than fair value in aggregate. Totals are not designed to net to zero &mdash; that's the point: it's what lets us rank managers against each other.</p>
    <div class="chart-wrap"><svg id="netChart" width="100%" height="360" viewBox="0 0 1000 360" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Manager verdicts</h2>
    <p class="card-sub">How each manager's 18 picks broke down under this model, and how the ranking compares to the earlier flat-$1000 linear model.</p>
    <div class="mgr-grid" id="mgrGrid"></div>
  </section>

  <section class="card">
    <h2>Full player list: cost vs. fair value</h2>
    <p class="card-sub">All 180 drafted players. Click a column header to sort. "Market memory" is this player's own price-history-derived estimate; "Curve $" is the production-based estimate; "Fair $" blends both. "Signal" flags reputation-premium vs breakout-price cases.</p>
    <div class="filter-row" id="tableFilters"></div>
    <table class="txn-table" id="playerTable"></table>
  </section>

  <div class="note" id="methodNote"></div>

  <footer class="src">Source: 2026-27 Fantrax draft results in nomination order, 2024-25/2025-26 season FPts, and a projection blend built earlier this season (players_2627_live / projections_2627_v2). Kappa Beta Phi league.</footer>
</div>

<script>
const DATA = __DATA_JSON__;

function fmtSigned(n, digits) {
  digits = digits === undefined ? 1 : digits;
  const v = Number(n).toFixed(digits);
  return (n > 0 ? '+' : '') + v;
}

function verdictClass(v) {
  if (v === 'significant overpay') return 'v-overpay-sig';
  if (v === 'overpaid') return 'v-overpay';
  if (v === 'fair value') return 'v-fair';
  if (v === 'underpaid / good value') return 'v-value';
  if (v === 'absolute steal') return 'v-steal';
  return 'v-negligible';
}

function signalTag(s) {
  if (s === 'priced on reputation') return '<span class="verdict-tag v-overpay" title="Market memory (past price) is well above what the current-production curve alone would fetch">rep. premium</span>';
  if (s === 'undervalued by history') return '<span class="verdict-tag v-value" title="Current-production curve is well above what this player\\'s past price would suggest">breakout price</span>';
  if (s === 'no price history') return '<span class="verdict-tag v-negligible" title="New to this league or no usable prior-season price/points data">no history</span>';
  return '<span class="verdict-tag v-fair" title="Market memory and current-production curve roughly agree">aligned</span>';
}

function renderKpi() {
  const totalBid = DATA.managerSummary.reduce((s,m)=>s+m.total_bid,0);
  const totalFair = DATA.managerSummary.reduce((s,m)=>s+m.total_fair,0);
  const steals = DATA.players.filter(p=>p.verdict==='absolute steal').length;
  const overpays = DATA.players.filter(p=>p.verdict==='significant overpay').length;
  const tiles = [
    {label:'Players drafted, priced', value: DATA.players.length, sub:'2026-27 auction, all 10 teams'},
    {label:'Total auction $ spent', value: '$'+totalBid.toLocaleString(), sub:'Actual, this draft'},
    {label:'Absolute steals', value: steals, sub:'$40+ under fair value'},
    {label:'Significant overpays', value: overpays, sub:'$80+ over fair value'},
  ];
  document.getElementById('kpiRow').innerHTML = tiles.map(t => `
    <div class="stat-tile">
      <div class="tile-label">${t.label}</div>
      <div class="tile-value">${t.value}</div>
      <div class="tile-sub">${t.sub}</div>
    </div>`).join('');
}

function hbarChart(svgId, items, opts) {
  opts = opts || {};
  const svg = document.getElementById(svgId);
  const W = 1000, rowH = opts.rowH || 30, padL = opts.padL || 175, padR = opts.padR || 70, padTop = 10;
  const H = padTop + items.length * rowH + 10;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('height', H);
  const maxAbs = Math.max(...items.map(d => Math.abs(d.value)), 1);
  const plotW = W - padL - padR;
  const zeroX = padL + plotW * (maxAbs / (maxAbs*2));
  const scale = (plotW/2) / maxAbs;
  let s = `<line x1="${zeroX}" y1="${padTop-4}" x2="${zeroX}" y2="${H-8}" class="gridline"/>`;
  items.forEach((d, i) => {
    const y = padTop + i * rowH;
    const barH = rowH - 10;
    const color = d.eu ? 'var(--accent)' : (d.value < 0 ? 'var(--status-good)' : 'var(--status-critical)');
    const w = Math.abs(d.value) * scale;
    const x = d.value >= 0 ? zeroX : zeroX - w;
    s += `<text x="${padL - 10}" y="${y + barH/2 + 4}" text-anchor="end" class="axis-label" font-weight="${d.eu?700:400}" fill="${d.eu ? 'var(--accent)' : 'var(--text-secondary)'}">${d.name}</text>`;
    s += `<rect x="${x}" y="${y+3}" width="${Math.max(w,1)}" height="${barH}" rx="4" fill="${color}"/>`;
    const labelX = d.value >= 0 ? x + w + 8 : zeroX + 8;
    s += `<text x="${labelX}" y="${y + barH/2 + 4}" text-anchor="start" class="data-label">${d.label}</text>`;
  });
  svg.innerHTML = s;
}

function renderNetChart() {
  const items = DATA.managerSummary.map(m => ({
    name: m.Manager, value: m.net, label: (m.net>=0?'+$':'-$') + Math.abs(Math.round(m.net)),
    eu: m.Manager === 'Emperors United',
  })).sort((a,b) => a.value - b.value);
  hbarChart('netChart', items, {rowH:32, padR:120});
}

function renderMgrGrid() {
  const order = [...DATA.managerSummary].sort((a,b) => a.net - b.net);
  const el = document.getElementById('mgrGrid');
  el.innerHTML = order.map(m => {
    const isEU = m.Manager === 'Emperors United';
    const netColor = m.net < 0 ? 'var(--status-good)' : 'var(--status-critical)';
    const chips = [
      ['significant overpay','sig. overpay'], ['overpaid','overpaid'], ['fair value','fair'],
      ['underpaid / good value','good value'], ['absolute steal','steal'],
    ].map(([k,label]) => `<span>${m[k]}&times; ${label}</span>`).join('');
    return `<div class="mgr-card ${isEU?'is-eu':''}">
      <div class="mgr-name"><span>${m.Manager}${isEU?' (you)':''}</span><span class="mgr-net" style="color:${netColor}">${fmtSigned(m.net,0)}</span></div>
      <div class="mgr-note">${m.note || ''}</div>
      <div class="mgr-chips">${chips}</div>
    </div>`;
  }).join('');
}

let filters = {manager:'all', verdict:'all', search:''};
let sortState = {col:'delta', dir:'desc'};

function renderTableFilters() {
  const managers = ['all', ...DATA.managerSummary.map(m=>m.Manager)];
  const el = document.getElementById('tableFilters');
  el.innerHTML = `<select id="mgrSel" class="filter-select"></select>` +
    `<select id="verdictSel" class="filter-select"></select>` +
    `<input id="searchBox" class="search-box" type="text" placeholder="Search player name...">`;
  document.getElementById('mgrSel').innerHTML = managers.map(m => `<option value="${m}">${m==='all'?'All managers':m}</option>`).join('');
  document.getElementById('verdictSel').innerHTML = ['all','significant overpay','overpaid','fair value','underpaid / good value','absolute steal','negligible']
    .map(v => `<option value="${v}">${v==='all'?'All verdicts':v}</option>`).join('');
  document.getElementById('mgrSel').addEventListener('change', e => { filters.manager = e.target.value; renderTable(); });
  document.getElementById('verdictSel').addEventListener('change', e => { filters.verdict = e.target.value; renderTable(); });
  document.getElementById('searchBox').addEventListener('input', e => { filters.search = e.target.value.toLowerCase(); renderTable(); });
}

function renderTable() {
  let rows = DATA.players.filter(p =>
    (filters.manager==='all' || p.manager===filters.manager) &&
    (filters.verdict==='all' || p.verdict===filters.verdict) &&
    (filters.search==='' || p.player.toLowerCase().includes(filters.search))
  );
  rows = rows.slice().sort((a,b) => {
    const av = a[sortState.col], bv = b[sortState.col];
    const cmp = (typeof av === 'string') ? String(av).localeCompare(String(bv)) : (av - bv);
    return sortState.dir === 'asc' ? cmp : -cmp;
  });
  const trs = rows.map(p => {
    const rowClass = p.manager === 'Emperors United' ? 'eu-row' : '';
    const anchor = (p.anchor_price !== null && p.anchor_price !== undefined) ? '$'+Math.round(p.anchor_price) : '—';
    return `<tr class="${rowClass}">
      <td class="num">${p.pick}</td><td>${p.player}</td><td>${p.pos}</td><td>${p.team}</td><td>${p.manager}</td>
      <td class="num">$${p.bid}</td>
      <td class="num">${p.proj_points}</td>
      <td class="num">${anchor}</td>
      <td class="num">$${Math.round(p.hedonic_price)}</td>
      <td class="num">$${p.fair_value}</td>
      <td class="num">${fmtSigned(p.delta,1)}</td>
      <td>${signalTag(p.signal)}</td>
      <td><span class="verdict-tag ${verdictClass(p.verdict)}">${p.verdict}</span></td>
    </tr>`;
  }).join('');
  const cols = [
    ['pick','Pick'],['player','Player'],['pos','Pos'],['team','Team'],['manager','Manager'],
    ['bid','2026-27 Bid'],['proj_points','Proj Pts'],['anchor_price','Market memory'],['hedonic_price','Curve $'],
    ['fair_value','Fair $'],['delta','Delta'],['signal','Signal'],['verdict','Verdict'],
  ];
  const thead = cols.map(([key,label]) => `<th data-col="${key}">${label}${sortState.col===key ? (sortState.dir==='asc'?' ↑':' ↓') : ''}</th>`).join('');
  document.getElementById('playerTable').innerHTML = `<thead><tr>${thead}</tr></thead><tbody>${trs}</tbody>`;
  document.querySelectorAll('#playerTable th').forEach(th => {
    th.addEventListener('click', () => {
      const col = th.dataset.col;
      if (sortState.col === col) sortState.dir = sortState.dir === 'asc' ? 'desc' : 'asc';
      else { sortState.col = col; sortState.dir = 'desc'; }
      renderTable();
    });
  });
}

function renderMethod() {
  const f = DATA.fits;
  const fitRows = ['F','M','D','G'].map(p => `<tr><td>${p}</td><td>${f[p].n}</td><td>${f[p].r2}</td>
    <td>${f[p].b_points.toFixed(2)}</td><td>${f[p].b_remaining.toFixed(2)}</td><td>${f[p].b_picksleft.toFixed(2)}</td></tr>`).join('');
  document.getElementById('methodNote').innerHTML = `
    <b>Methodology (v3 — market-calibrated hybrid):</b> the two earlier passes (linear VORP, then a remaining-budget % curve) were both <i>prescriptive</i> — they derived a "should cost" number from a formula, which is why Bruno Fernandes kept coming out "fair" around $150-200 against a real $476 bid: no useful benchmark, since no bidder in this league was ever getting him for that. v3 is <i>descriptive</i> instead — it tries to model what this market actually pays, from two independent real signals, blended by geometric mean:
    <br><br><b>(A) Market memory:</b> this exact player's own most recent real auction price in this league, adjusted by how much their points output has moved since the season that justified that price (using a recency-weighted 2-season baseline so one injury-hit or fluke season can't distort the read, and a tight &plusmn;40-80% cap so a single wild swing can't produce an absurd extrapolation). This is literally "keep abreast of market valuation" — anchored to what this league has actually shown it will pay for that specific player. 107 of 180 players (59%) have usable price history; the rest (rookies, transfers, players new to this league) have none.
    <br><b>(B) Hedonic curve:</b> <code>log(Bid) ~ b&#8321;&middot;log(points) + b&#8322;&middot;log(remaining $) + b&#8323;&middot;log(roster spots left) + const</code>, fit per position directly against this year's <i>real bids</i> (not a theoretical VORP share) — so the curve's scale matches real auction dollars, and it still honors "remaining budget as the whole" from the prior request. R² 0.67-0.78 across positions (small sample for G, read directionally):
    <table class="fit-table">
      <thead><tr><th>Pos</th><th>n</th><th>R²</th><th>points coef</th><th>remaining$ coef</th><th>slots-left coef</th></tr></thead>
      <tbody>${fitRows}</tbody>
    </table>
    Fair value = geometric mean of (A) and (B) where both exist, else whichever is available. The geometric mean means an outlier on either side — an old inflated price, or a curve blind to name value — gets pulled toward the other signal rather than dominating.
    <br><br><b>New this pass — a "signal" column:</b> where a player has both a market-memory price and a curve estimate, we tag whether they roughly agree ("aligned"), the market-memory price is well above the curve ("rep. premium" — reputation/name value carrying more weight than current production alone would justify), or the curve is well above the market-memory price ("breakout price" — someone's paying ahead of what this player's own history would suggest, a bet on a step forward). This is a more direct read on the "paying for the name, not the current signal" bias already documented elsewhere in this project than raw over/underpay dollars alone.
    <br><br><b>Real limitations:</b> the market-memory signal can still be misled by a single big prior-season price if that price was itself a market overpay (there's no independent audit of whether history was "right," just smoothing to reduce noise) — treat the signal tag, not just the dollar delta, as the fuller picture. Goalkeepers (n=10) are a small sample. Players with no price history (41% of the field) are priced on the hedonic curve alone, which is less reliable for genuine breakouts the market hasn't priced yet. See <code>auction_fair_value.html</code> (v1, linear VORP) and <code>auction_fair_value_v2.html</code> (v2, remaining-budget % curve) for the two earlier, more theoretical passes — kept for reference, not deleted, since each answers a slightly different question.
  `;
}

renderKpi();
renderNetChart();
renderMgrGrid();
renderTableFilters();
renderTable();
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
with open("auction_fair_value_v3.html", "w") as f:
    f.write(html)
print("Wrote auction_fair_value_v3.html, size:", len(html))
