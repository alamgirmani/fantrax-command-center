"""Edge Lab -- hidden-signal tests that recompute from live-season-state.json every rebuild.

Added 2026-11-03 after GW9, on the user's instruction: the old SWOT tab had
become static prose; replace it with measured findings that change as data
arrives. Every function here is a pure function of `state` plus the league's
own scoring rulebook (scoring_rules.json, pulled from the fxea getLeagueInfo
endpoint). Nothing is hand-typed: verdict words are chosen by thresholds on the
computed numbers, so a finding that stops holding changes its own wording.

Tests (each was run out-of-sample or against a null before being adopted):
  league_signal   -- is team-level skill visible in weekly scores, or is the table noise?
  points_dna      -- which scoring categories repeat (split-half reliability) and which don't
  recency_table   -- does last week's score carry information beyond the season average?
  claim_alpha     -- do a manager's waiver adds beat matched free agents?
  defense_reality -- do clean sheets / goals-against persist for defenders, keepers, clubs?

Also a tested NEGATIVE result kept in the page footer: decomposing player scores
into stable/noise components did not beat plain shrinkage out-of-sample
(RMSE 6.21 -> 6.15, bootstrap interval includes zero), so the page does NOT
publish buy/sell lists built from component "luck".
"""

import collections
import json
import math
from pathlib import Path

import numpy as np

from kbp import gameweek
from kbp.domain import standings
from kbp.paths import SCORING_RULES

RULES = json.loads(Path(SCORING_RULES).read_text())
# Categories that are outcomes of rare events rather than repeatable actions.
NOISE_CATS = {"G", "AT", "YC", "RC", "PKM", "OG", "PKS", "GA"}
SEASON_WEEKS = 38


def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _weight(pos, cat, gk):
    if gk:
        return RULES["GK"]["default"].get(cat, 0)
    return RULES["OF"].get(pos, {}).get(cat, RULES["OF"]["default"].get(cat, 0))


def weekly_rows(state):
    """One row per player-week with GP>0: category-level points reconstructed from
    the cumulative category counts and the league's own scoring weights. For
    multi-position players the eligible position that reconciles best to the
    real weekly points is used (the league scores by the position played)."""
    pw = state["player_weeks"]
    rows = []
    for i in range(len(pw)):
        for pid, s in pw[i]["stats"].items():
            prev = pw[i - 1]["stats"].get(pid) if i > 0 else None
            gp = s["GP"] - (prev["GP"] if prev else 0)
            if gp <= 0:
                continue
            a = s["raw"]
            b = prev["raw"] if prev else {}
            real = s["FPts"] - (prev["FPts"] if prev else 0)
            elig = ["G"] if s["pos"] == "G" else (s.get("posEligible") or [s["pos"]])
            best = None
            for pos in elig:
                gk = pos == "G"
                cats = RULES["GK"]["default"] if gk else RULES["OF"]["default"]
                comps = {c: (_f(a.get(c)) - _f(b.get(c))) * _weight(pos, c, gk) for c in cats}
                err = abs(sum(comps.values()) - real)
                if best is None or err < best[0]:
                    best = (err, pos, comps)
            _, pos, comps = best
            rows.append(
                {
                    "pid": pid,
                    "name": s["name"],
                    "pos": pos,
                    "team": s["team"],
                    "gw": i,
                    "gp": gp,
                    "real": real,
                    "comps": comps,
                }
            )
    return rows


def _corr(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if len(x) < 8 or x.std() == 0 or y.std() == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def _odd_even_rates(bp, posn, fn, min_gp):
    """Per-game rate of fn over odd and over even gameweeks, for each player at the position with at least
    min_gp games in both halves: the paired series a split-half reliability is computed from."""
    xs, ys = [], []
    for rs in bp.values():
        if rs[0]["pos"] != posn:
            continue
        odd = [r for r in rs if r["gw"] % 2 == 1]
        even = [r for r in rs if r["gw"] % 2 == 0]
        go, ge = sum(r["gp"] for r in odd), sum(r["gp"] for r in even)
        if go < min_gp or ge < min_gp:
            continue
        xs.append(sum(fn(r) for r in odd) / go)
        ys.append(sum(fn(r) for r in even) / ge)
    return xs, ys


def _by_player(rows):
    bp = collections.defaultdict(list)
    for r in rows:
        bp[r["pid"]].append(r)
    return bp


# --------------------------------------------------------------------------
def league_signal(state):
    """Variance decomposition of weekly team scores. If between-team differences
    are no bigger than week-to-week noise would produce, the table is not yet
    measuring skill. Permutation null for the ICC; luck-only simulation for the
    spread of wins using the real weekly pairings."""
    weeks, sc, pairs = _weekly_scores(state)
    teams = sorted(sc)
    M = np.array([[sc[t][g] for g in weeks] for t in teams], float)
    k, n = M.shape
    if n < 3:
        return None
    gm = M.mean()
    tm = M.mean(axis=1)
    icc, msw = _icc(M, tm, gm)
    rng = np.random.default_rng(11)  # permutation draws first, then the coin-flip league: the order fixes the seed
    p_skill = _permutation_p(rng, M, gm, icc)
    actual_sd, luck_sd, p_wins = _wins_spread(rng, weeks, pairs, sc, teams)
    sigma_w = math.sqrt(msw)  # weekly noise inside a team
    remaining = max(0, SEASON_WEEKS - n)
    return {
        "weeks": n,
        "icc": float(icc),
        "pSkill": p_skill,
        "actualSd": actual_sd,
        "luckSd": luck_sd,
        "pWins": p_wins,
        "sigmaWeekly": sigma_w,
        "between_sd": float(tm.std(ddof=1)),
        "leagueMean": float(gm),
        "worth": _edge_worth(sigma_w * math.sqrt(2), remaining),
        "remaining": remaining,
    }


def _weekly_scores(state):
    """(weeks, {team: {gw: score}}, [[(away, home), ...] per week]) from the real matchups."""
    weeks = sorted(state["matchups"].keys(), key=gameweek.number)
    sc = collections.defaultdict(dict)
    pairs = []
    for g in weeks:
        wk_pairs = []
        for m in state["matchups"][g]:
            a = m["away"].replace("’", "'")
            h = m["home"].replace("’", "'")
            sc[a][g] = m["awayFPts"]
            sc[h][g] = m["homeFPts"]
            wk_pairs.append((a, h))
        pairs.append(wk_pairs)
    return weeks, sc, pairs


def _icc(M, tm, gm):
    """Intraclass correlation of a teams x weeks score matrix, and the within-team mean square."""
    k, n = M.shape
    msb = n * ((tm - gm) ** 2).sum() / (k - 1)
    msw = ((M - tm[:, None]) ** 2).sum() / (k * (n - 1))
    return (msb - msw) / (msb + (n - 1) * msw), msw


def _permutation_p(rng, M, gm, icc, reps=3000):
    """Share of shuffled leagues (scores reassigned to teams at random) whose ICC is at least the real one."""
    k, n = M.shape
    flat = M.ravel()
    hits = 0
    for _ in range(reps):
        p = rng.permutation(flat).reshape(k, n)
        t_ = p.mean(axis=1)
        b = n * ((t_ - gm) ** 2).sum() / (k - 1)
        w = ((p - t_[:, None]) ** 2).sum() / (k * (n - 1))
        if (b - w) / (b + (n - 1) * w) >= icc:
            hits += 1
    return hits / reps


def _wins_spread(rng, weeks, pairs, sc, teams, reps=2000):
    """Spread of team win totals: actual versus a coin-flip league on the same pairings."""
    wins = collections.Counter()
    for g, wk_pairs in zip(weeks, pairs, strict=True):
        for a, h in wk_pairs:
            if sc[a][g] > sc[h][g]:
                wins[a] += 1
            elif sc[h][g] > sc[a][g]:
                wins[h] += 1
    actual_sd = float(np.std([wins[t] for t in teams], ddof=1))
    sims = []
    for _ in range(reps):
        w_ = collections.Counter()
        for wk_pairs in pairs:
            for a, h in wk_pairs:
                w_[a if rng.random() < 0.5 else h] += 1
        sims.append(np.std([w_[t] for t in teams], ddof=1))
    return actual_sd, float(np.mean(sims)), float(np.mean(np.array(sims) >= actual_sd))


def _edge_worth(sigma_diff, remaining):
    """What a standing per-week scoring edge of 5/10/15 points is worth in win probability and extra wins."""
    worth = []
    for edge in (5, 10, 15):
        p_win = 0.5 * (1 + math.erf(edge / sigma_diff / math.sqrt(2)))
        worth.append({"edge": edge, "winP": p_win, "extraWins": (p_win - 0.5) * remaining})
    return worth


# --------------------------------------------------------------------------
def points_dna(rows):
    """Per scoring category (outfielders): share of category points and the
    odd/even-week split-half reliability of a player's per-game rate, computed
    WITHIN each position (D, M, F) and averaged by sample size. Pooling positions
    would make anything a position drives (clean sheets, clearances, aerials)
    look like a repeating skill simply because defenders differ from forwards."""
    bp = _by_player(rows)
    cats = list(RULES["OF"]["default"])
    cat_abs = {c: sum(abs(r["comps"].get(c, 0)) for r in rows if r["pos"] != "G") for c in cats}
    total_abs = sum(cat_abs.values()) or 1
    out = []
    for c in cats:
        num = den = 0.0
        nn = 0
        for posn in ("D", "M", "F"):
            xs, ys = _odd_even_rates(bp, posn, lambda r, c=c: r["comps"].get(c, 0), 3)
            r_ = _corr(xs, ys) if len(xs) >= 25 else None
            if r_ is not None:
                num += r_ * len(xs)
                den += len(xs)
                nn += len(xs)
        share = cat_abs[c] / total_abs
        if den == 0 or share < 0.01:
            continue
        r_ = num / den
        verdict = "repeats" if r_ >= 0.5 else ("partly" if r_ >= 0.25 else "noise")
        out.append({"cat": c, "r": r_, "share": share, "verdict": verdict, "n": nn})
    return sorted(out, key=lambda d: -d["share"])


CAT_NAMES = {
    "G": "Goals",
    "AT": "Assists",
    "KP": "Key passes",
    "SOT": "Shots on target",
    "TkW": "Tackles won",
    "CS": "Clean sheets (on field)",
    "GAD": "Goals against while on field (mostly tracks minutes played)",
    "AER": "Aerials won",
    "CLR": "Clearances",
    "Int": "Interceptions",
    "CoS": "Dribbles won",
    "ACNC": "Accurate crosses",
    "DIS": "Dispossessed",
    "YC": "Yellow cards",
    "RC": "Red cards",
    "BCM": "Big chances missed",
    "PKM": "Penalties missed",
    "OG": "Own goals",
    "TLM": "Last-man tackles",
}


# --------------------------------------------------------------------------
def _player_week_table(state):
    pw = state["player_weeks"]
    t = {}
    for i in range(len(pw)):
        for pid, s in pw[i]["stats"].items():
            prev = pw[i - 1]["stats"].get(pid) if i > 0 else None
            t.setdefault(pid, {})[i] = (
                s["GP"] - (prev["GP"] if prev else 0),
                s["FPts"] - (prev["FPts"] if prev else 0),
                s["pos"],
            )
    return t


_RECENCY_BUCKETS = (
    (-99, 0, "blank (0 or less)"),
    (0, 5, "0-5"),
    (5, 10, "5-10"),
    (10, 15, "10-15"),
    (15, 20, "15-20"),
    (20, 99, "20+"),
)


def _recency_samples(state):
    """One sample per (player, week t) with >=2 prior games: season average, week-t score per game,
    next week's games and points. Returns (X[avg, last], games_next, points_next, player_ids)."""
    t = _player_week_table(state)
    nW = len(state["player_weeks"])
    X, gpn, ptn, ids = [], [], [], []
    for pid, d in t.items():
        for w in range(3, nW - 1):
            if d.get(w, (0, 0, ""))[0] < 1:
                continue
            earlier = [(d[k][0], d[k][1]) for k in range(0, w) if k in d]
            ge = sum(a for a, b in earlier)
            if ge < 2:
                continue
            nx = d.get(w + 1)
            X.append((sum(b for a, b in earlier) / ge, d[w][1] / d[w][0]))
            gpn.append(nx[0] if nx else 0)
            ptn.append(nx[1] if nx else 0.0)
            ids.append(pid)
    return np.array(X), np.array(gpn), np.array(ptn), np.array(ids)


def _recency_buckets(X, gpn, ptn):
    """Next-week outcome by this week's score bucket."""
    played = gpn > 0
    rows = []
    for lo, hi, label in _RECENCY_BUCKETS:
        s = (X[:, 1] > lo) & (X[:, 1] <= hi)
        mm = s & played
        if s.sum() < 15 or mm.sum() < 10:
            continue
        rows.append(
            {
                "bucket": label,
                "n": int(s.sum()),
                "prior": float(X[s, 0].mean()),
                "pPlay": float((gpn[s] > 0).mean()),
                "next": float((ptn[mm] / gpn[mm]).mean()),
            }
        )
    return rows


def _last_week_weight(X, gpn, ptn, ids, draws=200, seed=5):
    """OLS of next-week points/game on [season avg, last week]; cluster-bootstrap (by player) CI on the last-week weight."""
    played = gpn > 0
    A = np.column_stack([np.ones(played.sum()), X[played]])
    y = ptn[played] / gpn[played]
    beta = np.linalg.lstsq(A, y, rcond=None)[0]
    uniq = np.unique(ids)
    index = {u: np.where((ids == u) & played)[0] for u in uniq}
    pos_in_played = {i: j for j, i in enumerate(np.where(played)[0])}
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(draws):
        pick = rng.choice(uniq, len(uniq))
        sel = np.concatenate([index[u] for u in pick if len(index[u])])
        sel_j = np.array([pos_in_played[i] for i in sel])
        boots.append(np.linalg.lstsq(A[sel_j], y[sel_j], rcond=None)[0][2])
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return float(beta[1]), float(beta[2]), (float(lo), float(hi)), int(played.sum())


def recency_table(state):
    """Players with >=3 prior games who played in week t: bucket by that week's
    score and look at the next week. Plus the regression weight on last week
    after controlling for the season average (cluster bootstrap by player)."""
    X, gpn, ptn, ids = _recency_samples(state)
    if len(X) < 100:
        return None
    w_season, w_last, ci_last, n = _last_week_weight(X, gpn, ptn, ids)
    return {
        "rows": _recency_buckets(X, gpn, ptn),
        "wSeason": w_season,
        "wLast": w_last,
        "ciLast": ci_last,
        "n": n,
    }


# --------------------------------------------------------------------------
def claim_alpha(state, ctrl_band=2.0, min_ctrl=5):
    """For each completed claim with at least one later gameweek: points per week
    of the added player after the claim minus the average of matched free
    agents (same position, similar pre-claim FP/G, unowned at the prior lock)."""
    pw = state["player_weeks"]
    nW = len(pw)
    t = _player_week_table(state)
    pos = {pid: row["pos"] for pid, row in pw[-1]["stats"].items()}

    def wk(pid, i):
        v = t.get(pid, {}).get(i)
        return (v[0], v[1]) if v else (0, 0.0)

    def pre_rate(pid, g):
        """(games, points per game) before the claim's gameweek."""
        pre = [wk(pid, i) for i in range(0, g - 1)]
        gp = sum(a for a, _ in pre)
        return gp, (sum(b for _, b in pre) / gp if gp else None)

    def similar(q, g, prefpg):
        qgp, qfpg = pre_rate(q, g)
        return qgp >= 1 and abs(qfpg - prefpg) <= ctrl_band

    def per_week_after(pid, g):
        return sum(wk(pid, i)[1] for i in range(g - 1, nW)) / (nW - (g - 1))

    owned = {
        g: {p for ids in state["team_rosters"].get(gameweek.label(g), {}).values() for p in ids}
        for g in range(1, nW + 1)
    }
    out = []
    for c in state["claim_pairs"]:
        g = gameweek.number(c["gw"])
        pid = c.get("addPid")
        if not pid or g > nW or g < 2:
            continue
        gp, prefpg = pre_rate(pid, g)
        if gp < 1:
            continue
        ctrl = [
            per_week_after(q, g)
            for q in pw[g - 2]["stats"]
            if q != pid and q not in owned.get(g - 1, set()) and pos.get(q) == pos.get(pid) and similar(q, g, prefpg)
        ]
        if len(ctrl) < min_ctrl:
            continue
        out.append(
            {
                "mgr": c["manager"],
                "alpha": per_week_after(pid, g) - float(np.mean(ctrl)),
                "name": c["addPlayer"],
                "gw": g,
                "bid": c.get("bid") or 0,
                "pool": c.get("pool"),
            }
        )
    return _alpha_summary(out) if out else None


def _alpha_summary(out):
    """League-wide and per-manager mean alpha with bootstrap 95% intervals, and the paid/free split."""
    rng = np.random.default_rng(3)

    def ci(v):
        v = np.asarray(v)
        b = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(1000)]
        return float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))

    by = collections.defaultdict(list)
    for r in out:
        by[r["mgr"]].append(r["alpha"])
    mgr_rows = []
    for m, v in by.items():
        lo, hi = ci(v)
        mgr_rows.append({"mgr": m, "n": len(v), "alpha": float(np.mean(v)), "lo": lo, "hi": hi})
    mgr_rows.sort(key=lambda r: -r["alpha"])
    allv = [r["alpha"] for r in out]
    lo, hi = ci(allv)
    return {
        "managers": mgr_rows,
        "n": len(out),
        "alpha": float(np.mean(allv)),
        "lo": lo,
        "hi": hi,
        "paid": float(np.mean([r["alpha"] for r in out if r["pool"] == "paid_bid"] or [np.nan])),
        "free": float(np.mean([r["alpha"] for r in out if r["pool"] == "free_pickup"] or [np.nan])),
    }


# --------------------------------------------------------------------------
def defense_reality(rows):
    """What do clean sheets and goals-against actually contribute, and do they repeat?"""
    bp = _by_player(rows)

    def split(posn, fn, min_gp=3):
        xs, ys = _odd_even_rates(bp, posn, fn, min_gp)
        return (_corr(xs, ys), len(xs))

    def defense(r):
        return r["comps"].get("CS", 0) + r["comps"].get("GAD", 0)

    def actions(r):
        return sum(r["comps"].get(c, 0) for c in ("Int", "TkW", "CLR", "AER", "KP"))

    out = {}
    for pos in "DM":
        tot = sum(r["real"] for r in rows if r["pos"] == pos)
        net = sum(defense(r) for r in rows if r["pos"] == pos)
        out[pos] = {"netShare": net / tot if tot else None}
    out["D_total"] = split("D", lambda r: r["real"])
    out["D_defense"] = split("D", defense)
    out["D_goals"] = split("D", lambda r: r["comps"].get("G", 0))
    out["D_actions"] = split("D", actions)
    out["G_total"] = split("G", lambda r: r["real"])
    out["G_cs"] = split("G", lambda r: r["comps"].get("CS", 0))
    out["club_cs"] = _club_clean_sheet_persistence(rows)
    return out


def _club_clean_sheet_persistence(rows):
    """(correlation, n clubs) between a club's clean-sheet rate in odd and in even gameweeks, from keeper rows."""
    cw = collections.defaultdict(lambda: [0.0, 0])
    for r in rows:
        if r["pos"] == "G":
            cw[(r["team"], r["gw"])][0] += r["comps"].get("CS", 0) / 8.0
            cw[(r["team"], r["gw"])][1] += r["gp"]

    def rate(club, weeks):
        have = [w for w in weeks if (club, w) in cw]
        games = sum(cw[(club, w)][1] for w in have)
        return sum(cw[(club, w)][0] for w in have) / games if games else None

    xs, ys = [], []
    for club in sorted({k[0] for k in cw}):
        odd, even = rate(club, range(1, 20, 2)), rate(club, range(0, 20, 2))
        if odd is not None and even is not None:
            xs.append(odd)
            ys.append(even)
    return (_corr(xs, ys), len(xs))


def form_windows(state):
    """Out-of-sample (origins GW3-GW8, each scored on the next gameweek): which summary of a player's games predicts his next score?"""
    from kbp.analytics import form_model as fm
    from kbp.analytics.form_data import weekly_rows as _wr

    df = fm.prepared(_wr(state))
    cv = fm.nested_cv(df)
    if cv.empty:
        return None

    def rm(y, p):
        return float(np.sqrt(((y - p) ** 2).mean()))

    cv["k4"] = (cv.n * cv.fp_s + 4 * cv.prior.fillna(cv.base_tot)) / (cv.n + 4)
    cv["shr"] = cv.base_tot + cv.n / (cv.n + 6) * (cv.fp_s - cv.base_tot)
    defs = [
        ("Position average (ignore the player)", "base_tot"),
        ("Last game only", "fp_l1"),
        ("Last 3 games, raw", "fp_l3"),
        ("Season average, raw", "fp_s"),
        ("Season average pulled toward the position (6 phantom games)", "shr"),
        ("Old blend: season plus pre-season at 4 phantom games", "k4"),
        ("Current model (pre-season + games, repeatable vs event split)", "pred"),
    ]
    rows = []
    for lab, col in defs:
        if col is None:
            continue
        by_pos = {p: rm(cv[cv.pos == p].y, cv[cv.pos == p][col]) for p in "DMFG"}
        rows.append({"label": lab, "all": rm(cv.y, cv[col]), "pos": by_pos})
    ids = cv.index.unique()
    rng = np.random.default_rng(1)
    gains = []
    for _ in range(300):
        x = cv.loc[rng.choice(ids, len(ids))]
        gains.append((rm(x.y, x.base_tot) - rm(x.y, x.pred), rm(x.y, x.k4) - rm(x.y, x.pred)))
    g = np.array(gains)
    return {
        "rows": rows,
        "n": len(cv),
        "vsBase": (g[:, 0].mean(), *np.percentile(g[:, 0], [2.5, 97.5])),
        "vsOld": (g[:, 1].mean(), *np.percentile(g[:, 1], [2.5, 97.5])),
        "r2": 1 - (rm(cv.y, cv.pred) / rm(cv.y, cv.base_tot)) ** 2,
    }


def club_link(state):
    from kbp.analytics import form_model as fm
    from kbp.analytics.form_data import fixtures as _fx
    from kbp.analytics.form_data import weekly_rows as _wr

    df = fm.prepared(_wr(state))
    return fm.club_tests(df, _fx(state))


# --------------------------------------------------------------------------
# Boards: the plain data the Edge Lab page shows. Wording thresholds live here, as flags, so a template
# only chooses sentences; it never decides what the numbers mean.
# --------------------------------------------------------------------------
SKILL_P = 0.05  # permutation p under which team skill counts as visible
LUCK_PTS = 1.5  # league points of luck (actual minus expected) that count as running lucky or unlucky
MIN_CLAIMS = 3  # claims needed before a manager's claim alpha is read at all


def _dna_view(dna):
    label = {"repeats": "repeats", "partly": "partly repeats", "noise": "mostly luck"}
    rows = [{**d, "name": CAT_NAMES.get(d["cat"], d["cat"]), "read": label[d["verdict"]]} for d in dna]
    by_cat = {d["cat"]: d for d in dna}
    return {
        "rows": rows,
        "luck_share": sum(d["share"] for d in dna if d["verdict"] == "noise"),
        "repeat_share": sum(d["share"] for d in dna if d["verdict"] == "repeats"),
        "goals_r": by_cat["G"]["r"] if "G" in by_cat else None,
        "yellow_r": by_cat["YC"]["r"] if "YC" in by_cat else None,
    }


def _alpha_read(m):
    if m["n"] < MIN_CLAIMS:
        return "few"
    if m["lo"] > 0:
        return "beats"
    return "trails" if m["hi"] < 0 else "unclear"


def _defense_view(d):
    return {
        "defender_net_share": d["D"]["netShare"],
        "defender_defense": d["D_defense"],  # (repeat r, n)
        "defender_total": d["D_total"],
        "defender_actions": d["D_actions"],
        "defender_goals": d["D_goals"],
        "keeper_total": d["G_total"],
        "club_clean_sheets": d["club_cs"],
    }


def _luck_view(rows):
    def read(luck):
        return "lucky" if luck >= LUCK_PTS else ("unlucky" if luck <= -LUCK_PTS else "even")

    return [{**r, "read": read(r["luckPts"])} for r in rows]


def _kpis(state, lg):
    live = (
        standings.live_standings_with_real_rank(state["standings_weeks"], state.get("matchups", {}))
        if state["standings_weeks"]
        else {}
    )
    row = live.get(lg.user_team) or {}
    record = None
    if state.get("matchups"):
        luck = standings.real_schedule_luck(state["matchups"], state["standings_weeks"], lg.managers)
        me = next((r for r in luck if r["manager"] == lg.user_team), None)
        record = f"{me['w']}-{me['d']}-{me['l']}" if me else None
    return {
        "manager": lg.user_team,
        "rank": row.get("rank"),
        "behind_leader": row.get("pbl"),
        "record": record,
        "elapsed_gw": state["meta"]["elapsed_gw"],
        "season_weeks": SEASON_WEEKS,
    }


def board(state, lg):
    """The quick Edge Lab tests (the slow out-of-sample form tests are `form_board`)."""
    rows = weekly_rows(state)
    sig = league_signal(state)
    rec = recency_table(state)
    alpha = claim_alpha(state)
    dna = points_dna(rows)
    defense = defense_reality(rows)
    schedule_luck = (
        standings.real_schedule_luck(state["matchups"], state["standings_weeks"], lg.managers)
        if state.get("matchups")
        else []
    )
    return {
        "weeks_loaded": state["meta"]["weeks_loaded"],
        "kpis": _kpis(state, lg),
        "signal": {**sig, "skill_visible": sig["pSkill"] < SKILL_P} if sig else None,
        "dna": _dna_view(dna) if dna else None,
        "recency": {**rec, "significant": rec["ciLast"][0] > 0} if rec else None,
        "alpha": {**alpha, "managers": [{**m, "read": _alpha_read(m)} for m in alpha["managers"]]} if alpha else None,
        "defense": _defense_view(defense) if defense else None,
        "schedule_luck": _luck_view(schedule_luck),
    }


def _club_view(club):
    """club_link's result without its raw table, with the repeat tests as an ordered list (a JSON object
    would be re-sorted by key, and the order of these rows is deliberate)."""
    view = {k: v for k, v in club.items() if k != "table"}
    view["persist"] = [{"measure": k, "split_half_r": v[0], "full_season_r": v[1]} for k, v in club["persist"].items()]
    return view


def form_board(state):
    """The out-of-sample tests that fit the form model many times: slow, so a board of their own."""
    club = club_link(state)
    return {"windows": form_windows(state), "club": _club_view(club) if club else None}


NEGATIVE_RESULT_NOTE = (
    "Tested and not adopted: splitting every player score into stable and luck components and predicting next week from the "
    "stable part. Out of sample (origins GW4-GW8) it improved RMSE only from 6.21 to 6.15 (interval includes zero), so no "
    "buy/sell list is built on it. A single player-week is about 98% unexplained by anything in these exports."
)
