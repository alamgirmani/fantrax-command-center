// How the squads might come out: 1,000 seasons in which every player lands as far from what is expected of him as such
// players do (kbp.analytics.auction_report has the same, and how it held in past seasons). One squad's luck is larger
// than the gaps between squads, so they get a range and chances instead of a place.
const SEASONS = 1000;
const BEST = 3;

// Normal draws, the same for the same auction, so that its report does not change (mulberry32 and Box-Muller).
function dice(seed) {
  const even = () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return () => Math.sqrt(-2 * Math.log(1 - even())) * Math.cos(2 * Math.PI * even());
}
// The points of `side`, for rows of [line, points].
function elevenOf(rows) {
  const best = q =>
    rows
      .filter(r => r[0] === q)
      .map(r => r[1])
      .sort((a, b) => b - a);
  const line = Object.fromEntries(LINES.map(q => [q, best(q)]));
  const field = LINES.filter(q => q !== 'G');
  const first = LINES.flatMap(q => line[q].slice(0, XI[q][0]));
  const men = sum(field.map(q => Math.min(line[q].length, XI[q][0])));
  const others = field.flatMap(q => line[q].slice(XI[q][0], XI[q][1])).sort((a, b) => b - a);
  return sum(first) + sum(others.slice(0, PLAN.xi - 1 - men));
}
// [{eleven: [points in each season], all: [...]}] of every squad.
function played(squads) {
  const throwOne = dice(18);
  const told = squads.map(() => ({ eleven: [], all: [] }));
  const men = squads.map(rows => rows.map(s => [s.pos[0], gives(s), misses(s)]));
  for (let k = 0; k < SEASONS; k++) {
    men.forEach((rows, i) => {
      const season = rows.map(([q, week, miss]) => [q, week + miss * throwOne()]);
      told[i].eleven.push(elevenOf(season));
      told[i].all.push(sum(season.map(r => r[1])));
    });
  }
  return told;
}
// What to say of each squad's `seasons`: the points, their range, and how often it came first and among the BEST.
function readChances(seasons) {
  const best = seasons.map(() => 0);
  const top = seasons.map(() => 0);
  for (let k = 0; k < SEASONS; k++) {
    const order = seasons.map((points, i) => [points[k], i]).sort((a, b) => b[0] - a[0]);
    order.slice(0, BEST).forEach(([, i]) => top[i]++);
    best[order[0][1]]++;
  }
  return seasons.map((points, i) => {
    const all = [...points].sort((a, b) => a - b);
    return {
      said: sum(all) / SEASONS,
      low: all[SEASONS / 10],
      high: all[(SEASONS * 9) / 10],
      best: best[i] / SEASONS,
      top: top[i] / SEASONS,
    };
  });
}
function chances(squads) {
  const told = played(squads);
  const eleven = readChances(told.map(r => r.eleven));
  const all = readChances(told.map(r => r.all));
  return told.map((_, i) => ({ eleven: eleven[i], all: all[i] }));
}
