// The pickers of the League Tables tab: a gameweek, a view of all seasons, a projected table.
(function () {
  const root = document.getElementById('tab-leaguetables');
  function pick(group, btn) {
    group.querySelectorAll('.chip-btn').forEach(function (b) {
      const on = b === btn;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  const weeks = root.querySelector('#ltPicker');
  weeks.addEventListener('click', function (e) {
    const btn = e.target.closest('.chip-btn');
    if (!btn) return;
    pick(weeks, btn);
    root.querySelectorAll('.lt-week').forEach(function (p) {
      p.hidden = p.id !== 'lt-' + btn.dataset.gw;
    });
  });
  const views = root.querySelector('#ltAllPicker');
  if (views) {
    views.addEventListener('click', function (e) {
      const btn = e.target.closest('.chip-btn');
      if (!btn) return;
      pick(views, btn);
      root.querySelectorAll('.lt-all').forEach(function (p) {
        p.hidden = p.id !== 'lta-' + btn.dataset.view;
      });
    });
  }
  const proj = root.querySelector('#ltProjPicker');
  if (proj) {
    proj.addEventListener('click', function (e) {
      const btn = e.target.closest('.chip-btn');
      if (!btn) return;
      proj.querySelectorAll('.chip-btn').forEach(function (b) {
        b.classList.toggle('on', b === btn);
        b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
      });
      root.querySelectorAll('.lt-proj').forEach(function (p) {
        p.hidden = p.id !== 'ltp-' + btn.dataset.table;
      });
    });
  }
})();
