// Marks the deadlines that have passed since the page was built.
(function () {
  document.querySelectorAll('#before-lock .bl-due').forEach(function (el) {
    if (new Date(el.dataset.deadline) < new Date()) {
      el.classList.add('passed');
      el.textContent += ' (passed)';
    }
  });
})();
