// Marks the deadlines that have passed since the page was built, and says so when none is left.
(function () {
  document.querySelectorAll('.bl-due:not(.passed)').forEach(function (el) {
    if (new Date(el.dataset.deadline) < new Date()) {
      el.classList.add('passed');
      el.textContent += ' (passed)';
    }
  });
  document.querySelectorAll('.before-lock').forEach(function (card) {
    const over = card.querySelector('.bl-over');
    if (over) over.hidden = !card.querySelector('.bl-due') || Boolean(card.querySelector('.bl-due:not(.passed)'));
  });
})();
