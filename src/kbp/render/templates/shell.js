// The command center around the tabs: which one shows, by mouse and by keyboard, light or dark, and
// whose team they are seen from.
(function () {
  const nav = document.getElementById('mainTabNav');
  const TABS = Array.from(nav.querySelectorAll('.main-tab-btn'), function (btn) {
    return btn.dataset.tab;
  });

  function activate(key, focus) {
    TABS.forEach(function (k) {
      const panel = document.getElementById('tab-' + k);
      if (panel) panel.hidden = k !== key;
      const btn = document.getElementById('tabbtn-' + k);
      if (!btn) return;
      btn.classList.toggle('active', k === key);
      btn.setAttribute('aria-selected', k === key ? 'true' : 'false');
      btn.tabIndex = k === key ? 0 : -1;
      if (k === key && focus) btn.focus();
    });
  }

  nav.addEventListener('click', function (e) {
    const btn = e.target.closest('.main-tab-btn');
    if (btn) activate(btn.dataset.tab, false);
  });
  // WAI-ARIA tabs: arrows move between tabs, Home/End jump to the ends.
  nav.addEventListener('keydown', function (e) {
    const btn = e.target.closest('.main-tab-btn');
    if (!btn) return;
    const i = TABS.indexOf(btn.dataset.tab);
    const n = TABS.length;
    let to = null;
    if (e.key === 'ArrowRight') to = (i + 1) % n;
    else if (e.key === 'ArrowLeft') to = (i - 1 + n) % n;
    else if (e.key === 'Home') to = 0;
    else if (e.key === 'End') to = n - 1;
    if (to === null) return;
    e.preventDefault();
    activate(TABS[to], true);
  });

  // The button names the mode a click switches TO, so it must reflect the theme actually showing:
  // an explicit choice wins, otherwise the system preference decides.
  const root = document.documentElement;
  const toggle = document.getElementById('ccThemeToggle');
  const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function isDark() {
    const t = root.getAttribute('data-theme');
    return t ? t === 'dark' : !!(media && media.matches);
  }
  function syncToggle() {
    toggle.textContent = isDark() ? 'Light mode' : 'Dark mode';
    toggle.setAttribute('aria-pressed', isDark() ? 'true' : 'false');
  }
  toggle.addEventListener('click', function () {
    root.setAttribute('data-theme', isDark() ? 'light' : 'dark');
    syncToggle();
  });
  if (media && media.addEventListener) media.addEventListener('change', syncToggle);
  syncToggle();

  // The team is remembered in this browser, "" for none; a browser never asked opens on the build's own choice.
  const team = document.getElementById('ccViewer');
  const KEY = 'kbp-viewer-' + team.dataset.league;
  function remembered() {
    try {
      return localStorage.getItem(KEY);
    } catch {
      return null; // this browser keeps nothing: the choice lasts as long as the page
    }
  }
  function see(who) {
    team.value = who;
    if (team.value) root.dataset.viewer = team.value;
    else delete root.dataset.viewer;
  }
  team.addEventListener('change', function () {
    see(team.value);
    try {
      localStorage.setItem(KEY, team.value);
    } catch {
      /* not kept */
    }
  });
  const was = remembered();
  const known = Array.from(team.options, function (o) {
    return o.value;
  }).includes(was);
  see(known ? was : team.dataset.default);

  // default landing tab: the manager's own, or the league's while no team is chosen
  activate(team.value ? nav.dataset.first : nav.dataset.neutral, false);
})();
