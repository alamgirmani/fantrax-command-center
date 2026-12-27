// Each table shows the players its own buttons and search box ask for. Included by every tab with such a bar.
document.querySelectorAll('.players-pick:not([data-ready])').forEach(function (bar) {
  bar.dataset.ready = 'yes';
  const picked = { who: bar.dataset.first, pos: '', label: '' };
  const find = bar.querySelector('input');
  const said = bar.querySelector('span');
  const rows = Array.prototype.slice.call(bar.closest('.card').querySelectorAll('tbody tr[data-pos]'));
  const kinds = ['who', 'pos', 'label'];
  function kind(b) {
    return kinds.find(function (k) {
      return b.dataset[k] !== undefined;
    });
  }
  const root = document.documentElement;
  // "Yours" means everybody until a team is chosen.
  function wanted(k) {
    return k === 'who' && picked.who === 'mine' && !root.dataset.viewer ? 'all' : picked[k];
  }
  function whose(r) {
    const who = wanted('who');
    return who === 'all' || (who === 'mine' ? r.dataset.owner === root.dataset.viewer : r.dataset.who === who);
  }
  function draw() {
    const words = find.value.trim().toLowerCase();
    let n = 0;
    rows.forEach(function (r) {
      const show =
        whose(r) &&
        (!picked.pos || r.dataset.pos === picked.pos) &&
        (!picked.label || r.dataset.labels.split(' ').includes(picked.label)) &&
        (!words || (r.cells[0].textContent + ' ' + r.dataset.owner).toLowerCase().includes(words));
      r.hidden = !show;
      n += show;
    });
    bar.querySelectorAll('.chip-btn').forEach(function (b) {
      const on = b.dataset[kind(b)] === wanted(kind(b));
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    said.textContent = n + (n === 1 ? ' player' : ' players');
  }
  bar.addEventListener('click', function (e) {
    const b = e.target.closest('.chip-btn');
    if (!b) return;
    picked[kind(b)] = b.dataset[kind(b)];
    draw();
  });
  find.addEventListener('input', draw);
  document.addEventListener('viewer', draw);
  draw();
});
