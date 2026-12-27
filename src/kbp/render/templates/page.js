// Shared by every tab and by the draft-day simulator: sort a table by any heading, name the mark under the pointer,
// switch a card between its views, and show what belongs to the team the page is seen from.
(function () {
  const NUMBER = /^[#$<>~+-]*\$?(\d[\d,]*(\.\d+)?|\.\d+)/;
  function value(cell) {
    const t = (cell ? cell.textContent : '').trim().replace(/[\u2212\u2013]/g, '-');
    if (!t || /^([-\u2014\u00b7]+|good at any price|at your risk at any price)(,|$)/i.test(t)) return null;
    const n = t.match(NUMBER);
    return n ? parseFloat(n[1].replace(/,/g, '')) * (/^[#$<>~+]*-/.test(t) ? -1 : 1) : t.toLowerCase();
  }
  function compare(a, b) {
    return typeof a === 'number' && typeof b === 'number'
      ? a - b
      : String(a).localeCompare(String(b), 'en', { numeric: true });
  }
  // A table can be sorted when it has one heading row and every row has a cell for each heading.
  function sortable(table) {
    const body = table.tBodies[0];
    return (
      table.tHead &&
      table.tHead.rows.length === 1 &&
      table.tBodies.length === 1 &&
      body.rows.length > 2 &&
      !table.classList.contains('fixed') &&
      Array.prototype.every.call(body.rows, function (r) {
        return r.cells.length === table.tHead.rows[0].cells.length;
      })
    );
  }
  function sort(th) {
    const table = th.closest('table');
    const body = table.tBodies[0];
    const col = th.cellIndex;
    const rows = Array.prototype.slice.call(body.rows);
    rows.forEach(function (r, i) {
      if (r.dataset.i === undefined) r.dataset.i = i;
    });
    const keys = new Map(
      rows.map(function (r) {
        return [r, value(r.cells[col])];
      }),
    );
    const text = rows.some(function (r) {
      return typeof keys.get(r) === 'string';
    });
    const first = th.dataset.sort === 'asc' || (!th.dataset.sort && text) ? 'ascending' : 'descending';
    const now = th.getAttribute('aria-sort');
    const dir = now === 'descending' ? 'ascending' : now === 'ascending' ? 'descending' : first;
    table.querySelectorAll('th[aria-sort]').forEach(function (h) {
      h.removeAttribute('aria-sort');
    });
    th.setAttribute('aria-sort', dir);
    const sign = dir === 'ascending' ? 1 : -1;
    rows.sort(function (a, b) {
      const x = keys.get(a);
      const y = keys.get(b);
      if (x === null || y === null) return (x === null) - (y === null) || a.dataset.i - b.dataset.i; // blanks stay last
      return sign * compare(x, y) || a.dataset.i - b.dataset.i;
    });
    rows.forEach(function (r) {
      body.appendChild(r);
    });
  }
  function heading(e) {
    const th = e.target.closest ? e.target.closest('table.data-table thead th') : null;
    return th && th.textContent.trim() && !e.target.closest('button, a, input') && sortable(th.closest('table'))
      ? th
      : null;
  }
  document.addEventListener('click', function (e) {
    const th = heading(e);
    if (th) sort(th);
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const th = heading(e);
    if (th) {
      e.preventDefault();
      sort(th);
    }
  });
  function mark() {
    document.querySelectorAll('table.data-table').forEach(function (t) {
      if (t.dataset.sorts || !sortable(t)) return;
      t.dataset.sorts = 'yes';
      Array.prototype.forEach.call(t.tHead.rows[0].cells, function (th) {
        if (th.textContent.trim()) th.tabIndex = 0;
      });
    });
  }

  // data-viewer on the root names the team the page is seen from, and is the only place that does (ADR 0020). What
  // carries that team's name in data-mgr stands out; what is meant for one manager (data-for) is shown to them only.
  const root = document.documentElement;
  function seen() {
    const who = root.dataset.viewer || '';
    document.querySelectorAll('[data-for]').forEach(function (el) {
      el.hidden = el.dataset.for === '*' ? !who : el.dataset.for !== who;
    });
    document.querySelectorAll('[data-mgr]').forEach(function (el) {
      const mine = !!who && el.dataset.mgr === who;
      el.classList.toggle('me', mine);
      // a line is drawn over the ones before it
      if (mine && el.localName === 'g' && el.nextElementSibling) el.parentNode.appendChild(el);
    });
    document.querySelectorAll('[data-viewer-name]').forEach(function (el) {
      if (el.textContent !== who) el.textContent = who;
    });
  }
  function added(changes) {
    return changes.some(function (c) {
      return Array.prototype.some.call(c.addedNodes, function (n) {
        return n.nodeType === Node.ELEMENT_NODE;
      });
    });
  }
  mark();
  seen();
  new MutationObserver(function (changes) {
    if (!added(changes)) return;
    mark();
    seen();
  }).observe(document.body, { childList: true, subtree: true });
  new MutationObserver(function () {
    seen();
    document.dispatchEvent(new Event('viewer'));
  }).observe(root, { attributes: true, attributeFilter: ['data-viewer'] });

  // Buttons with data-view show the panel of the same name inside their card.
  document.addEventListener('click', function (e) {
    const btn = e.target.closest ? e.target.closest('.views .chip-btn') : null;
    if (!btn) return;
    btn.parentNode.querySelectorAll('.chip-btn').forEach(function (b) {
      b.classList.toggle('on', b === btn);
      b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
    });
    btn
      .closest('.card')
      .querySelectorAll('[data-panel]')
      .forEach(function (p) {
        p.hidden = p.dataset.panel !== btn.dataset.view;
      });
  });

  // The details of a chart's mark, beside the pointer.
  const tip = document.createElement('div');
  tip.className = 'ch-tip';
  tip.hidden = true;
  tip.setAttribute('role', 'status');
  document.body.appendChild(tip);
  document.addEventListener('pointermove', function (e) {
    const at = e.target.closest ? e.target.closest('.ch [data-tip]') : null;
    tip.hidden = !at;
    if (!at) return;
    tip.textContent = at.dataset.tip;
    tip.style.left = Math.max(4, Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8)) + 'px';
    tip.style.top = Math.min(e.clientY + 16, window.innerHeight - tip.offsetHeight - 8) + 'px';
  });
})();
