// Each table shows the players its own buttons and search box ask for.
document.querySelectorAll('#tab-fairvalue .players-pick').forEach(function (bar) {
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
  function draw() {
    const words = find.value.trim().toLowerCase();
    let n = 0;
    rows.forEach(function (r) {
      const show =
        (picked.who === 'all' || r.dataset.who === picked.who) &&
        (!picked.pos || r.dataset.pos === picked.pos) &&
        (!picked.label || r.dataset.labels.split(' ').includes(picked.label)) &&
        (!words || (r.cells[0].textContent + ' ' + r.dataset.owner).toLowerCase().includes(words));
      r.hidden = !show;
      n += show;
    });
    bar.querySelectorAll('.chip-btn').forEach(function (b) {
      const on = b.dataset[kind(b)] === picked[kind(b)];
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
  draw();
});
