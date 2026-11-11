import json

with open("txn_data.json") as f:
    data = json.load(f)
data_json = json.dumps(data)

html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kappa Beta Phi — Transaction Behavior Analysis (2024-26)</title>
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

  .mgr-grid { display:grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .mgr-card { border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
  .mgr-card.is-eu { border-color: var(--accent); border-width: 2px; background: var(--pos-band); }
  .mgr-card .mgr-name { font-size: 14px; font-weight: 700; margin-bottom: 1px; }
  .mgr-card .mgr-title { font-size: 12.5px; font-weight: 700; color: var(--accent); margin-bottom: 8px; }
  .mgr-card .mgr-blurb { font-size: 12.5px; line-height: 1.55; color: var(--text-primary); margin-bottom: 10px; }
  .mgr-stats { display:flex; flex-wrap:wrap; gap: 5px 12px; font-size: 11.5px; color: var(--text-secondary); margin-bottom: 8px; }
  .mgr-stats b { color: var(--text-primary); }
  .mgr-hm { font-size: 11.5px; }
  .mgr-hm .hm-row { display:flex; justify-content:space-between; gap:8px; padding: 3px 0; border-bottom: 1px dashed var(--gridline); }
  .mgr-hm .hm-row:last-child { border-bottom:none; }
  .mgr-hm .hm-label { flex: 0 0 34px; font-weight:700; font-size: 10px; text-transform: uppercase; letter-spacing:.03em; padding-top:2px; }
  .mgr-hm .hm-label.hit { color: var(--status-good); }
  .mgr-hm .hm-label.miss { color: var(--status-critical); }
  .mgr-hm .hm-text { flex:1; color: var(--text-secondary); }
  .mgr-hm .hm-delta { font-weight:700; font-variant-numeric: tabular-nums; white-space:nowrap; }

  table.txn-table { width:100%; border-collapse: collapse; font-size: 12.5px; }
  table.txn-table th, table.txn-table td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--gridline); vertical-align: top; }
  table.txn-table th { color: var(--text-muted); font-weight: 600; font-size: 11.5px; }
  table.txn-table .num { text-align:right; font-variant-numeric: tabular-nums; white-space:nowrap; }

  .note {
    font-size: 12.5px; color: var(--text-secondary); background: var(--page-plane); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 22px; line-height: 1.5;
  }
  .note b { color: var(--text-primary); }
  footer.src { font-size: 11.5px; color: var(--text-muted); text-align:center; margin-top: 30px; }

  .pattern-list { margin:0; padding-left: 18px; }
  .pattern-list li { font-size: 13px; line-height: 1.55; margin-bottom: 10px; }
  .pattern-list li:last-child { margin-bottom: 0; }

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
    <div class="eyebrow">Kappa Beta Phi &middot; 2024-25 &amp; 2025-26 transaction history</div>
    <h1>Manager-by-manager transaction analysis</h1>
    <p>Every waiver claim, drop, and trade across the last two full seasons, paired with actual season-long Fantrax output to score each move as a hit or a miss &mdash; plus the proposed trades and lost bidding wars that never actually happened, which are just as revealing. Franchise names reflect who's who today (BlackMamba &rarr; TrustTheProcessFC, LiverBird &rarr; Goal Digger's XI); nasheelimuniya (departed after 2024-25, replaced by Building Contrect) is excluded from the manager cards below but included in league totals. See the methodology note at the bottom for how "hit" and "miss" are defined and what this analysis can't see.</p>
  </header>

  <div class="kpi-row" id="kpiRow"></div>

  <section class="card">
    <h2>Waiver-wire activity, 2 seasons combined</h2>
    <p class="card-sub">Total claim/drop pairs per manager. More moves isn't automatically better — see the value chart below.</p>
    <div class="chart-wrap"><svg id="activityChart" width="100%" height="360" viewBox="0 0 1000 360" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Net value added on waivers</h2>
    <p class="card-sub">Sum of (added player's season FPts &minus; dropped player's season FPts) across every move. This compares full-season output, not rest-of-season performance after the swap &mdash; see methodology.</p>
    <div class="chart-wrap"><svg id="valueChart" width="100%" height="360" viewBox="0 0 1000 360" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Net value from trades</h2>
    <p class="card-sub">Sum of season FPts received minus season FPts given up, across all trades. Trade count shown per bar.</p>
    <div class="chart-wrap"><svg id="tradeChart" width="100%" height="300" viewBox="0 0 1000 300" preserveAspectRatio="xMinYMin meet"></svg></div>
  </section>

  <section class="card">
    <h2>Manager profiles</h2>
    <p class="card-sub">Archetype, key stats, and each manager's biggest waiver hit and miss by FPts swing.</p>
    <div class="mgr-grid" id="mgrGrid"></div>
  </section>

  <section class="card">
    <h2>Notable trades</h2>
    <p class="card-sub">The deals that moved the needle most, in the order they happened.</p>
    <table class="txn-table" id="tradeTable"></table>
  </section>

  <section class="card">
    <h2>What never happened: failed trades &amp; failed bids</h2>
    <p class="card-sub">Fantrax logs proposed trades and outbid waiver claims alongside the ones that actually went through, flagged by a blank Gameweek field. These were filtered out of every chart above so only real, executed moves count &mdash; but a rejected proposal or a lost bidding war is its own behavioral signal, so it's broken out here instead of just discarded.</p>
    <p style="font-size:12.5px; font-weight:700; margin: 4px 0 6px;">Trades proposed but never executed</p>
    <table class="txn-table" id="failedTradeTable" style="margin-bottom:16px;"></table>
    <p style="font-size:12.5px; font-weight:700; margin: 4px 0 6px;">Notable lost bidding wars</p>
    <table class="txn-table" id="failedBidTable" style="margin-bottom:16px;"></table>
    <p style="font-size:12.5px; font-weight:700; margin: 4px 0 6px;">Failed-bid volume by manager</p>
    <table class="txn-table" id="failedBidStatsTable"></table>
  </section>

  <section class="card">
    <h2>Other patterns worth knowing</h2>
    <ul class="pattern-list" id="patternList"></ul>
  </section>

  <div class="note" id="methodNote"></div>

  <footer class="src">Source: Fantrax transaction history (claims/drops + trades), Kappa Beta Phi league, 2024-25 &amp; 2025-26 seasons.</footer>
</div>

<script>
const DATA = __DATA_JSON__;

function fmtSigned(n, digits) {
  digits = digits === undefined ? 0 : digits;
  const v = Number(n).toFixed(digits);
  return (n > 0 ? '+' : '') + v;
}

function root() { return document.getElementById('root'); }

// ---------- KPI row ----------
function renderKpi() {
  const k = DATA.leagueKpi;
  const tiles = [
    {label:'Waiver claims processed', value: k.totalWaiverMoves.toLocaleString(), sub: '2024-25 + 2025-26, executed only'},
    {label:'Trades completed', value: k.totalTrades, sub: '+ 5 more proposed but never executed'},
    {label:'Total FAAB / auction $ spent on waivers', value: '$' + Math.round(k.totalFAAB).toLocaleString(), sub: 'Sum of all winning bids'},
    {label:'Most active manager', value: 'Grey Wardens', sub: '247 moves — nearly 60% more than #2'},
  ];
  const row = document.getElementById('kpiRow');
  row.innerHTML = tiles.map(t => `
    <div class="stat-tile">
      <div class="tile-label">${t.label}</div>
      <div class="tile-value">${t.value}</div>
      <div class="tile-sub">${t.sub}</div>
    </div>`).join('');
}

// ---------- Horizontal bar chart helper ----------
function hbarChart(svgId, items, opts) {
  // items: [{name, value, extra}], opts: {diverging, unit, eu}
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
  // gridline at zero
  if (opts.diverging) {
    svgContent += `<line x1="${zeroX}" y1="${padTop-4}" x2="${zeroX}" y2="${H-8}" class="gridline"/>`;
  } else {
    svgContent += `<line x1="${padL}" y1="${padTop-4}" x2="${padL}" y2="${H-8}" class="gridline"/>`;
  }

  items.forEach((d, i) => {
    const y = padTop + i * rowH;
    const barH = rowH - 10;
    const color = d.eu ? 'var(--accent)' : (d.value < 0 ? 'var(--status-critical)' : 'var(--gray-mark)');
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
    // For diverging charts, always park the value label in the empty half (opposite the bar's
    // origin side) so a long bar's tip never collides with the row-name label at padL.
    const labelX = opts.diverging ? (d.value >= 0 ? x + w + 8 : zeroX + 8) : x + w + 8;
    const anchor = 'start';
    svgContent += `<text x="${labelX}" y="${y + barH/2 + 4}" text-anchor="${anchor}" class="data-label">${d.label !== undefined ? d.label : d.value}</text>`;
  });

  svg.innerHTML = svgContent;
}

function renderActivityChart() {
  const items = Object.entries(DATA.managers)
    .map(([name, m]) => ({name, value: m.waiverMoves, label: m.waiverMoves + ' moves', eu: name === 'Emperors United'}))
    .sort((a,b) => b.value - a.value);
  hbarChart('activityChart', items, {diverging:false});
}

function renderValueChart() {
  const items = Object.entries(DATA.managers)
    .map(([name, m]) => ({name, value: m.netDelta, label: fmtSigned(m.netDelta,0) + ' pts', eu: name === 'Emperors United'}))
    .sort((a,b) => b.value - a.value);
  hbarChart('valueChart', items, {diverging:true});
}

function renderTradeChart() {
  const items = Object.entries(DATA.managers)
    .map(([name, m]) => ({name, value: m.tradeNet, label: fmtSigned(m.tradeNet,0) + ' pts (' + m.trades + (m.trades === 1 ? ' trade)' : ' trades)'), eu: name === 'Emperors United'}))
    .sort((a,b) => b.value - a.value);
  hbarChart('tradeChart', items, {diverging:true, rowH:28});
}

// ---------- Manager cards ----------
function renderMgrGrid() {
  const grid = document.getElementById('mgrGrid');
  const order = Object.entries(DATA.managers).sort((a,b) => b[1].waiverMoves - a[1].waiverMoves);
  grid.innerHTML = order.map(([name, m]) => {
    const isEU = name === 'Emperors United';
    const hit = m.hits && m.hits[0];
    const miss = m.misses && m.misses[0];
    const hmRows = [];
    if (hit) hmRows.push(`<div class="hm-row"><div class="hm-label hit">Hit</div><div class="hm-text">${hit.AddPlayer} <span style="color:var(--text-muted)">for</span> ${hit.DropPlayer} <span style="color:var(--text-muted)">(${hit.Season}, $${Math.round(hit.Bid)})</span></div><div class="hm-delta" style="color:var(--status-good)">${fmtSigned(hit.DeltaFPts,0)}</div></div>`);
    if (miss) hmRows.push(`<div class="hm-row"><div class="hm-label miss">Miss</div><div class="hm-text">${miss.AddPlayer} <span style="color:var(--text-muted)">for</span> ${miss.DropPlayer} <span style="color:var(--text-muted)">(${miss.Season}, $${Math.round(miss.Bid)})</span></div><div class="hm-delta" style="color:var(--status-critical)">${fmtSigned(miss.DeltaFPts,0)}</div></div>`);
    const churnEntries = Object.entries(m.topChurn || {});
    const churnText = churnEntries.length ? `Most-recycled: ${churnEntries.map(([p,c]) => `${p} (${c}&times;)`).join(', ')}` : '';
    return `
      <div class="mgr-card ${isEU ? 'is-eu' : ''}">
        <div class="mgr-name">${name}${isEU ? ' (you)' : ''}</div>
        <div class="mgr-title">${m.title || ''}</div>
        <div class="mgr-blurb">${m.blurb || ''}</div>
        <div class="mgr-stats">
          <span><b>${m.waiverMoves}</b> waiver moves</span>
          <span><b>${m.hitRate !== null ? m.hitRate + '%' : '—'}</b> hit rate</span>
          <span><b>${fmtSigned(m.netDelta,0)}</b> net pts</span>
          <span><b>${m.trades}</b> trade${m.trades === 1 ? '' : 's'} (${fmtSigned(m.tradeNet,0)} pts)</span>
        </div>
        <div class="mgr-hm">${hmRows.join('')}</div>
        ${churnText ? `<div style="margin-top:8px; font-size:11px; color:var(--text-muted);">${churnText}</div>` : ''}
      </div>`;
  }).join('');
}

// ---------- Notable trades table ----------
function renderTradeTable() {
  const notable = DATA.trades.filter(t => t.assets.some(a => a.type==='player'));
  // sort by season then date
  notable.sort((a,b) => a.date.localeCompare(b.date));
  const rows = notable.map(t => {
    const teams = t.teams.join(' &harr; ');
    const assetLines = t.assets.map(a => {
      if (a.type === 'budget') return `$${Math.round(a.amount)} budget: ${a.from} &rarr; ${a.to}`;
      const fpts = a.fpts !== null ? a.fpts.toFixed(1) : 'n/a';
      return `${a.player} (${fpts} pts season): ${a.from} &rarr; ${a.to}`;
    }).join('<br>');
    return `<tr><td class="num" style="text-align:left; white-space:nowrap;">${t.date}</td><td>${teams}</td><td>${assetLines}</td></tr>`;
  }).join('');
  const table = document.getElementById('tradeTable');
  table.innerHTML = `<thead><tr><th>Date</th><th>Teams</th><th>Assets moved</th></tr></thead><tbody>${rows}</tbody>`;
}

// ---------- Failed trades ----------
function renderFailedTradeTable() {
  const rows = (DATA.failedTrades || []).map(t => {
    const teams = t.teams.join(' &harr; ');
    const assetLines = t.assets.map(a => {
      if (a.type === 'budget') return `$${Math.round(a.amount)} budget: ${a.from} &rarr; ${a.to}`;
      const fpts = a.fpts !== null && a.fpts !== undefined ? a.fpts.toFixed(1) : 'n/a';
      return `${a.player} (${fpts} pts season): ${a.from} &rarr; ${a.to}`;
    }).join('<br>');
    const status = t.renegotiated ? '<span style="color:var(--status-good);font-weight:700;">Renegotiated into a real trade</span>' : '<span style="color:var(--status-critical);font-weight:700;">Never redone</span>';
    return `<tr><td style="white-space:nowrap;">${t.date}</td><td>${teams}</td><td>${assetLines}</td><td>${status}</td></tr>`;
  }).join('');
  document.getElementById('failedTradeTable').innerHTML = `<thead><tr><th>Date</th><th>Teams</th><th>Assets proposed</th><th>Outcome</th></tr></thead><tbody>${rows}</tbody>`;
}

function renderFailedBidTable() {
  const rows = (DATA.failedBidHighlights || []).map(h => {
    return `<tr><td>${h.manager}</td><td>${h.player}</td><td class="num">$${h.bid}</td><td>${h.wonBy}</td><td class="num">$${h.winningBid}</td><td>${h.season}</td></tr>`;
  }).join('');
  document.getElementById('failedBidTable').innerHTML = `<thead><tr><th>Manager (lost)</th><th>Player</th><th class="num">Their bid</th><th>Won by</th><th class="num">Winning bid</th><th>Season</th></tr></thead><tbody>${rows}</tbody>`;
}

function renderFailedBidStatsTable() {
  const stats = DATA.failedBidStats || {};
  const rows = Object.entries(stats).sort((a,b) => b[1].n - a[1].n).map(([m, s]) => {
    return `<tr><td>${m}${m==='Emperors United' ? ' (you)' : ''}</td><td class="num">${s.n}</td><td class="num">$${s.avgBid}</td><td class="num">${s.avgGap !== null ? (s.avgGap>=0?'+':'') + s.avgGap : '—'}</td></tr>`;
  }).join('');
  document.getElementById('failedBidStatsTable').innerHTML = `<thead><tr><th>Manager</th><th class="num">Failed bids</th><th class="num">Avg bid</th><th class="num">Avg losing gap</th></tr></thead><tbody>${rows}</tbody>`;
}

// ---------- Patterns ----------
function renderPatterns() {
  const items = [
    "<b>Everyone streams defenders hardest.</b> Across all 10 managers, defenders are the most-churned position on waivers (28–53% of adds), reflecting rotation and injury risk at the position &mdash; not a sign of any one manager's process.",
    "<b>Early-season bench auctions outperform in-season streaming, for most managers.</b> Moves made in the first 4 gameweeks (often a leftover-budget bench-fill auction right after the live draft) net a noticeably higher average FPts swing than moves made from gameweek 5 onward for most teams &mdash; Building Contrect's +167.7/move early vs. -14.6/move late is the starkest example. Grey Wardens is the exception: even their early moves aren't much better than their late ones.",
    "<b>One trade axis still dominates the league, but far less profitably than it first looked.</b> Feviquick 11 has been a party to 10 of the league's 18 real completed trades across two seasons &mdash; still the most of any manager, ahead of Grey Wardens' 8 &mdash; but the net value across those 10 is -150.5 FPts once every unexecuted proposal is stripped out, not the healthy profit it appeared to be before that correction. Feviquick 11 &harr; Grey Wardens is the single most common trading pair in the league (3 deals), not Emperors United &harr; Feviquick 11 (1 real deal, once the two failed 2024 proposals and the failed Nov 2025 Wirtz-for-Kolo-Muani swap are removed).",
    "<b>Volume and trade value are still not related.</b> Pontifex ⚜️ made exactly one trade in two seasons and it was the best-value trade in the league (+375 net FPts). Masters xi's best-in-league waiver record didn't carry over to trading, where their one big deal is still the worst-value trade in two seasons (-483.8 net FPts, corrected for a name-matching gap that had understated it).",
    "<b>Two teams sit at the extremes of activity.</b> Grey Wardens (247 waiver moves) and Sutta_Vada_London (5 waiver moves, zero trades, and zero transactions of any kind in 2024-25) anchor opposite ends of the engagement spectrum &mdash; neither extreme correlates cleanly with value added.",
    "<b>Failed bids follow the same spenders as failed trades.</b> Emperors United and TrustTheProcessFC both lost the most expensive bidding wars in the league's history &mdash; $300 (Gundogan) and $201 (Woltemade) for EU, $207 (Gundogan) and $206 (Kolo Muani) for TrustTheProcessFC &mdash; both losing to a rival's even bigger bid. Chasing a recognizable name in a bidding war and still losing it is a real, repeatable pattern for both, not a one-off.",
  ];
  document.getElementById('patternList').innerHTML = items.map(t => `<li>${t}</li>`).join('');
}

function renderMethod() {
  document.getElementById('methodNote').innerHTML = `
    <b>Methodology & caveats:</b> "Hit" and "miss" compare the <i>added</i> player's total season FPts (and FP/G) against the <i>dropped</i> player's total season FPts for that same season &mdash; not rest-of-season performance after the swap, since Fantrax's export doesn't include a week-by-week breakdown. A big positive delta on an early-season move partly reflects the season the dropped player was already having, not just foresight; the same caveat applies to trade valuations, which use full-season totals for both sides. Claim/drop pairing was done chronologically per manager per season; waiver claims that were outbid and never executed (blank Gameweek field in Fantrax's export, ~250 rows league-wide) were filtered out before pairing so only real, processed moves are counted, and the same blank-Gameweek flag was applied to the trades log (a fix made after the first version of this report incorrectly counted several proposed-but-rejected trades &mdash; including a Wirtz-for-Kolo-Muani swap between Emperors United and Feviquick 11 that never actually happened &mdash; as real; see "What never happened" above for the corrected picture). A handful of player names differ by accent mark between the transaction log and the player-points export (e.g. "João Palhinha" vs. "Joao Palhinha"); these are now matched on a diacritic-insensitive basis so their FPts aren't silently dropped. "Hit" = delta &gt; +20 FPts, "miss" = delta &lt; -20 FPts, everything between is neutral. FAAB/auction-budget totals include a handful of unusually large early-gameweek bids that likely reflect a post-draft, leftover-budget bench-fill auction rather than the league's standard $1/increment in-season waiver system &mdash; both are included together as "waiver activity" since Fantrax logs them identically. The "won by" reconstruction for failed bids matches each losing claim to the nearest winning claim for the same player within 21 days &mdash; a best-effort read, not a guaranteed same-bidding-war match, so treat individual "lost to" pairings as directional.
  `;
}

renderKpi();
renderActivityChart();
renderValueChart();
renderTradeChart();
renderMgrGrid();
renderTradeTable();
renderFailedTradeTable();
renderFailedBidTable();
renderFailedBidStatsTable();
renderPatterns();
renderMethod();

// theme toggle
const themeToggle = document.getElementById('themeToggle');
function applyTheme(t) {
  document.documentElement.setAttribute('data-theme', t);
  themeToggle.textContent = t === 'dark' ? 'Light mode' : 'Dark mode';
}
let current = 'light';
applyTheme(current);
themeToggle.addEventListener('click', () => {
  current = current === 'light' ? 'dark' : 'light';
  applyTheme(current);
});
</script>
</body>
</html>
"""

html = html.replace("__DATA_JSON__", data_json)
with open("transaction_analysis.html", "w") as f:
    f.write(html)
print("Wrote transaction_analysis.html, size:", len(html))
