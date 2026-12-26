// Names the buy nearest the pointer, within reach of it, on every chart of the card this stands in.
(() => {
  const card = document.currentScript.closest('.card');
  const tip = card.querySelector('.tip');
  const REACH = 16;
  card.querySelectorAll('svg').forEach(svg => {
    const buys = [...svg.querySelectorAll('[data-tip]')];
    if (!buys.length) return;
    svg.addEventListener('pointermove', e => {
      const near = buys
        .map(b => {
          const r = b.getBoundingClientRect();
          return [Math.hypot(r.x + r.width / 2 - e.clientX, r.y + r.height / 2 - e.clientY), b];
        })
        .reduce((a, b) => (b[0] < a[0] ? b : a));
      tip.hidden = near[0] > REACH;
      if (tip.hidden) return;
      const box = card.getBoundingClientRect();
      tip.textContent = near[1].dataset.tip;
      tip.style.left = Math.max(4, Math.min(e.clientX - box.x + 14, box.width - 250)) + 'px';
      tip.style.top = e.clientY - box.y + 16 + 'px';
    });
    svg.addEventListener('pointerleave', () => {
      tip.hidden = true;
    });
  });
})();
