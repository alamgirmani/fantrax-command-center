// Shared by every tab and by the draft-day simulator: sort a table by any heading, name the mark under the pointer,
// and switch a card between its views.
(function(){
  var NUMBER = /^[#$<>~+\-]*\$?(\d[\d,]*(\.\d+)?|\.\d+)/;
  function value(cell){
    var t = (cell ? cell.textContent : '').trim().replace(/[\u2212\u2013]/g, '-');
    if (!t || /^[-\u2014\u00b7]+$/.test(t)) return null;
    var n = t.match(NUMBER);
    return n ? parseFloat(n[1].replace(/,/g, '')) * (/^[#$<>~+]*-/.test(t) ? -1 : 1) : t.toLowerCase();
  }
  function compare(a, b){
    return typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'en', {numeric: true});
  }
  // A table can be sorted when it has one heading row and every row has a cell for each heading.
  function sortable(table){
    var body = table.tBodies[0];
    return table.tHead && table.tHead.rows.length === 1 && table.tBodies.length === 1 && body.rows.length > 2 &&
      !table.classList.contains('fixed') &&
      Array.prototype.every.call(body.rows, function(r){ return r.cells.length === table.tHead.rows[0].cells.length; });
  }
  function sort(th){
    var table = th.closest('table'), body = table.tBodies[0], col = th.cellIndex;
    var rows = Array.prototype.slice.call(body.rows);
    rows.forEach(function(r, i){ if (r.dataset.i === undefined) r.dataset.i = i; });
    var keys = new Map(rows.map(function(r){ return [r, value(r.cells[col])]; }));
    var text = rows.some(function(r){ return typeof keys.get(r) === 'string'; });
    var first = th.dataset.sort === 'asc' || (!th.dataset.sort && text) ? 'ascending' : 'descending';
    var now = th.getAttribute('aria-sort');
    var dir = now === 'descending' ? 'ascending' : now === 'ascending' ? 'descending' : first;
    table.querySelectorAll('th[aria-sort]').forEach(function(h){ h.removeAttribute('aria-sort'); });
    th.setAttribute('aria-sort', dir);
    var sign = dir === 'ascending' ? 1 : -1;
    rows.sort(function(a, b){
      var x = keys.get(a), y = keys.get(b);
      if (x === null || y === null) return (x === null) - (y === null) || a.dataset.i - b.dataset.i;  // blanks stay last
      return sign * compare(x, y) || a.dataset.i - b.dataset.i;
    });
    rows.forEach(function(r){ body.appendChild(r); });
  }
  function heading(e){
    var th = e.target.closest ? e.target.closest('table.data-table thead th') : null;
    return th && th.textContent.trim() && !e.target.closest('button, a, input') && sortable(th.closest('table')) ? th : null;
  }
  document.addEventListener('click', function(e){ var th = heading(e); if (th) sort(th); });
  document.addEventListener('keydown', function(e){
    if (e.key !== 'Enter' && e.key !== ' ') return;
    var th = heading(e);
    if (th) { e.preventDefault(); sort(th); }
  });
  function mark(){
    document.querySelectorAll('table.data-table').forEach(function(t){
      if (t.dataset.sorts || !sortable(t)) return;
      t.dataset.sorts = 'yes';
      Array.prototype.forEach.call(t.tHead.rows[0].cells, function(th){ if (th.textContent.trim()) th.tabIndex = 0; });
    });
  }
  mark();
  new MutationObserver(mark).observe(document.body, {childList: true, subtree: true});

  // Buttons with data-view show the panel of the same name inside their card.
  document.addEventListener('click', function(e){
    var btn = e.target.closest ? e.target.closest('.views .chip-btn') : null;
    if (!btn) return;
    btn.parentNode.querySelectorAll('.chip-btn').forEach(function(b){
      b.classList.toggle('on', b === btn);
      b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
    });
    btn.closest('.card').querySelectorAll('[data-panel]').forEach(function(p){ p.hidden = p.dataset.panel !== btn.dataset.view; });
  });

  // The details of a chart's mark, beside the pointer.
  var tip = document.createElement('div');
  tip.className = 'ch-tip'; tip.hidden = true; tip.setAttribute('role', 'status');
  document.body.appendChild(tip);
  document.addEventListener('pointermove', function(e){
    var at = e.target.closest ? e.target.closest('.ch [data-tip]') : null;
    tip.hidden = !at;
    if (!at) return;
    tip.textContent = at.dataset.tip;
    tip.style.left = Math.max(4, Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8)) + 'px';
    tip.style.top = Math.min(e.clientY + 16, window.innerHeight - tip.offsetHeight - 8) + 'px';
  });
})();
