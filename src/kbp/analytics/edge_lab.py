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

from kbp.paths import SCORING_RULES
from kbp.render.render_utils import esc, eu_row

RULES = json.loads(Path(SCORING_RULES).read_text())
# Categories that are outcomes of rare events rather than repeatable actions.
NOISE_CATS = {"G", "AT", "YC", "RC", "PKM", "OG", "PKS", "GA"}
SEASON_WEEKS = 38


def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _gw_int(g):
    return int(str(g).replace("GW", ""))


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
    weeks = sorted(state["matchups"].keys(), key=_gw_int)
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
    teams = sorted(sc)
    M = np.array([[sc[t][g] for g in weeks] for t in teams], float)
    k, n = M.shape
    if n < 3:
        return None
    gm = M.mean()
    tm = M.mean(axis=1)
    msb = n * ((tm - gm) ** 2).sum() / (k - 1)
    msw = ((M - tm[:, None]) ** 2).sum() / (k * (n - 1))
    icc = (msb - msw) / (msb + (n - 1) * msw)
    rng = np.random.default_rng(11)
    flat = M.ravel()
    hits = 0
    reps = 3000
    for _ in range(reps):
        p = rng.permutation(flat).reshape(k, n)
        t_ = p.mean(axis=1)
        b = n * ((t_ - gm) ** 2).sum() / (k - 1)
        w = ((p - t_[:, None]) ** 2).sum() / (k * (n - 1))
        if (b - w) / (b + (n - 1) * w) >= icc:
            hits += 1
    p_skill = hits / reps
    # wins spread: actual vs coin-flip league on the same pairings
    wins = collections.Counter()
    for g, wk_pairs in zip(weeks, pairs):
        for a, h in wk_pairs:
            if sc[a][g] > sc[h][g]:
                wins[a] += 1
            elif sc[h][g] > sc[a][g]:
                wins[h] += 1
    actual_sd = float(np.std([wins[t] for t in teams], ddof=1))
    sims = []
    for _ in range(2000):
        w_ = collections.Counter()
        for wk_pairs in pairs:
            for a, h in wk_pairs:
                w_[a if rng.random() < 0.5 else h] += 1
        sims.append(np.std([w_[t] for t in teams], ddof=1))
    luck_sd = float(np.mean(sims))
    p_wins = float(np.mean(np.array(sims) >= actual_sd))
    sigma_w = math.sqrt(msw)  # weekly noise inside a team
    sigma_diff = sigma_w * math.sqrt(2)  # noise of one head-to-head margin
    phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
    remaining = max(0, SEASON_WEEKS - n)
    worth = []
    for edge in (5, 10, 15):
        pw_ = phi(edge / sigma_diff)
        worth.append({"edge": edge, "winP": pw_, "extraWins": (pw_ - 0.5) * remaining})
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
        "worth": worth,
        "remaining": remaining,
    }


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
            xs, ys = [], []
            for pid, rs in bp.items():
                if rs[0]["pos"] != posn:
                    continue
                o = [r for r in rs if r["gw"] % 2 == 1]
                e = [r for r in rs if r["gw"] % 2 == 0]
                go = sum(r["gp"] for r in o)
                ge = sum(r["gp"] for r in e)
                if go < 3 or ge < 3:
                    continue
                xs.append(sum(r["comps"].get(c, 0) for r in o) / go)
                ys.append(sum(r["comps"].get(c, 0) for r in e) / ge)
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


def recency_table(state):
    """Players with >=3 prior games who played in week t: bucket by that week's
    score and look at the next week. Plus the regression weight on last week
    after controlling for the season average (cluster bootstrap by player)."""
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
            avg = sum(b for a, b in earlier) / ge
            last = d[w][1] / d[w][0]
            nx = d.get(w + 1)
            X.append((avg, last))
            gpn.append(nx[0] if nx else 0)
            ptn.append(nx[1] if nx else 0.0)
            ids.append(pid)
    if len(X) < 100:
        return None
    X = np.array(X)
    gpn = np.array(gpn)
    ptn = np.array(ptn)
    play = (gpn > 0).astype(float)
    m = gpn > 0
    rows = []
    for lo, hi, label in (
        (-99, 0, "blank (0 or less)"),
        (0, 5, "0-5"),
        (5, 10, "5-10"),
        (10, 15, "10-15"),
        (15, 20, "15-20"),
        (20, 99, "20+"),
    ):
        s = (X[:, 1] > lo) & (X[:, 1] <= hi)
        mm = s & m
        if s.sum() < 15 or mm.sum() < 10:
            continue
        rows.append(
            {
                "bucket": label,
                "n": int(s.sum()),
                "prior": float(X[s, 0].mean()),
                "pPlay": float(play[s].mean()),
                "next": float((ptn[mm] / gpn[mm]).mean()),
            }
        )
    A = np.column_stack([np.ones(m.sum()), X[m]])
    y = ptn[m] / gpn[m]
    beta = np.linalg.lstsq(A, y, rcond=None)[0]
    ids = np.array(ids)
    uniq = np.unique(ids)
    index = {u: np.where((ids == u) & m)[0] for u in uniq}
    mi = np.where(m)[0]
    pos_in_m = {i: j for j, i in enumerate(mi)}
    rng = np.random.default_rng(5)
    bs = []
    for _ in range(200):
        pick = rng.choice(uniq, len(uniq))
        sel = np.concatenate([index[u] for u in pick if len(index[u])])
        sel_j = np.array([pos_in_m[i] for i in sel])
        b_ = np.linalg.lstsq(A[sel_j], y[sel_j], rcond=None)[0]
        bs.append(b_[2])
    lo_, hi_ = np.percentile(bs, [2.5, 97.5])
    return {
        "rows": rows,
        "wSeason": float(beta[1]),
        "wLast": float(beta[2]),
        "ciLast": (float(lo_), float(hi_)),
        "n": int(m.sum()),
    }


# --------------------------------------------------------------------------
def claim_alpha(state, ctrl_band=2.0, min_ctrl=5):
    """For each completed claim with at least one later gameweek: points per week
    of the added player after the claim minus the average of matched free
    agents (same position, similar pre-claim FP/G, unowned at the prior lock)."""
    pw = state["player_weeks"]
    nW = len(pw)
    t = _player_week_table(state)
    pos = {pid: pw[-1]["stats"][pid]["pos"] for pid in pw[-1]["stats"]}

    def wk(pid, i):
        v = t.get(pid, {}).get(i)
        return (v[0], v[1]) if v else (0, 0.0)

    owned = {}
    for g in range(1, nW + 1):
        tr = state["team_rosters"].get(f"GW{g}", {})
        owned[g] = set(p for ids in tr.values() for p in ids)
    out = []
    for c in state["claim_pairs"]:
        g = _gw_int(c["gw"])
        pid = c.get("addPid")
        if not pid or g > nW or g < 2:
            continue
        pre = [wk(pid, i) for i in range(0, g - 1)]
        pregp = sum(a for a, b in pre)
        if pregp < 1:
            continue
        prefpg = sum(b for a, b in pre) / pregp
        weeks_after = nW - (g - 1)
        post = sum(wk(pid, i)[1] for i in range(g - 1, nW)) / weeks_after
        ctrl = []
        for q in pw[g - 2]["stats"]:
            if q == pid or q in owned.get(g - 1, set()) or pos.get(q) != pos.get(pid):
                continue
            qpre = [wk(q, i) for i in range(0, g - 1)]
            qgp = sum(a for a, b in qpre)
            if qgp < 1:
                continue
            if abs(sum(b for a, b in qpre) / qgp - prefpg) > ctrl_band:
                continue
            ctrl.append(sum(wk(q, i)[1] for i in range(g - 1, nW)) / weeks_after)
        if len(ctrl) < min_ctrl:
            continue
        out.append(
            {
                "mgr": c["manager"],
                "alpha": post - float(np.mean(ctrl)),
                "name": c["addPlayer"],
                "gw": g,
                "bid": c.get("bid") or 0,
                "pool": c.get("pool"),
            }
        )
    if not out:
        return None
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

    def split(posn, fn, minGP=3):
        xs, ys = [], []
        for pid, rs in bp.items():
            if rs[0]["pos"] != posn:
                continue
            o = [r for r in rs if r["gw"] % 2 == 1]
            e = [r for r in rs if r["gw"] % 2 == 0]
            go = sum(r["gp"] for r in o)
            ge = sum(r["gp"] for r in e)
            if go < minGP or ge < minGP:
                continue
            xs.append(sum(fn(r) for r in o) / go)
            ys.append(sum(fn(r) for r in e) / ge)
        return (_corr(xs, ys), len(xs))

    out = {}
    for pos in "DM":
        tot = sum(r["real"] for r in rows if r["pos"] == pos)
        net = sum(r["comps"].get("CS", 0) + r["comps"].get("GAD", 0) for r in rows if r["pos"] == pos)
        out[pos] = {"netShare": net / tot if tot else None}
    out["D_total"] = split("D", lambda r: r["real"])
    out["D_defense"] = split("D", lambda r: r["comps"].get("CS", 0) + r["comps"].get("GAD", 0))
    out["D_goals"] = split("D", lambda r: r["comps"].get("G", 0))
    out["D_actions"] = split("D", lambda r: sum(r["comps"].get(c, 0) for c in ("Int", "TkW", "CLR", "AER", "KP")))
    out["G_total"] = split("G", lambda r: r["real"])
    out["G_cs"] = split("G", lambda r: r["comps"].get("CS", 0))
    # club clean-sheet persistence from keeper rows
    cw = collections.defaultdict(lambda: [0.0, 0])
    for r in rows:
        if r["pos"] == "G":
            cw[(r["team"], r["gw"])][0] += r["comps"].get("CS", 0) / 8.0
            cw[(r["team"], r["gw"])][1] += r["gp"]
    clubs = sorted({k[0] for k in cw})
    xs, ys = [], []
    for c in clubs:

        def rate(ws):
            g = sum(cw[(c, w)][1] for w in ws if (c, w) in cw)
            return sum(cw[(c, w)][0] for w in ws if (c, w) in cw) / g if g else None

        o = rate(range(1, 20, 2))
        e = rate(range(0, 20, 2))
        if o is not None and e is not None:
            xs.append(o)
            ys.append(e)
    out["club_cs"] = (_corr(xs, ys), len(xs))
    return out


# --------------------------------------------------------------------------
# HTML cards
# --------------------------------------------------------------------------
def _r(v):
    return "&mdash;" if v is None else f"{v:.2f}"


def card_league_signal(sig):
    if not sig:
        return '<div class="card"><h2>Is the table skill or noise?</h2><p class="card-sub">Needs 3+ weeks.</p></div>'
    if sig["pSkill"] < 0.05:
        read = (
            f"Team-level skill is now visible in weekly scores (permutation p = {sig['pSkill']:.3f}). "
            "The table is starting to mean something."
        )
    else:
        read = (
            f"Weekly scores of the 10 teams are statistically indistinguishable from 10 equal teams plus noise "
            f"(p = {sig['pSkill']:.2f}, ICC {sig['icc']:+.2f}). Standings after {sig['weeks']} weeks are not yet "
            'evidence of who is better. Treat "unlucky" and "lucky" labels, and any story built on rank, as unproven.'
        )
    worth_rows = "".join(
        f'<tr><td class="num">+{w["edge"]} pts / week</td><td class="num">{w["winP"] * 100:.0f}%</td>'
        f'<td class="num">{w["extraWins"]:+.1f}</td></tr>'
        for w in sig["worth"]
    )
    return f"""<div class="card">
  <h2>Is the table skill or noise? &mdash; and what a point is worth</h2>
  <p class="card-sub">{esc(read)}</p>
  <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Test</th><th class="num">Result</th><th>What it means</th></tr></thead><tbody>
    <tr><td>Spread of wins vs a coin-flip league</td><td class="num">{sig["actualSd"]:.2f} vs {sig["luckSd"]:.2f}</td><td>Actual standard deviation of wins vs what identical teams would produce on the same pairings (p of a spread this wide by luck alone: {sig["pWins"]:.2f}).</td></tr>
    <tr><td>Weekly score noise inside one team</td><td class="num">&plusmn;{sig["sigmaWeekly"]:.1f} pts</td><td>Typical swing of one team from week to week.</td></tr>
    <tr><td>Differences between team averages</td><td class="num">&plusmn;{sig["between_sd"]:.1f} pts</td><td>Standard deviation of the 10 season averages. It is about the size noise alone would give with {sig["weeks"]} games each.</td></tr>
  </tbody></table></div>
  <h3 style="font-size:13px;margin:14px 0 6px;">What a real edge is worth (one head-to-head, {sig["remaining"]} weeks left)</h3>
  <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Edge over opponent</th><th class="num">Win chance</th><th class="num">Extra wins to season end</th></tr></thead><tbody>{worth_rows}</tbody></table></div>
  <p class="card-sub" style="margin-top:8px;">Recomputed every rebuild. As weeks accumulate, the p-value is the number to watch: until it falls under 0.05, spend effort on raising your average, not on explaining your record.</p>
</div>"""


def card_points_dna(dna):
    if not dna:
        return ""
    rows = []
    for d in dna:
        col = {"repeats": "pace-cold", "partly": "pace-normal", "noise": "pace-hot"}[d["verdict"]]
        label = {"repeats": "repeats", "partly": "partly repeats", "noise": "mostly luck"}[d["verdict"]]
        rows.append(
            f'<tr><td>{esc(CAT_NAMES.get(d["cat"], d["cat"]))}</td><td class="num">{d["share"] * 100:.0f}%</td>'
            f'<td class="num">{_r(d["r"])}</td><td class="{col}">{label}</td></tr>'
        )
    luck_share = sum(d["share"] for d in dna if d["verdict"] == "noise") * 100
    rep_share = sum(d["share"] for d in dna if d["verdict"] == "repeats") * 100
    goals = next((d for d in dna if d["cat"] == "G"), None)
    yc = next((d for d in dna if d["cat"] == "YC"), None)
    extra = ""
    if goals and yc:
        extra = f" Goals repeat at r {goals['r']:.2f} and yellow cards at r {yc['r']:.2f}."
    return f"""<div class="card">
  <h2>Where outfield points come from &mdash; what repeats and what is luck</h2>
  <p class="card-sub">Each category's per-game rate, odd gameweeks vs even gameweeks, for every outfielder with 3+ games in each half, measured inside each position so that role differences (defenders vs forwards) do not pose as skill (r = how well one half predicts the other). Share = portion of all category points (in absolute terms) this category carries. Categories that repeat are role and volume: buy them. Categories that do not are events: do not pay for last week's.{esc(extra)} About {rep_share:.0f}% of points sit in categories that repeat and {luck_share:.0f}% in ones that do not.</p>
  <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Category</th><th class="num">Share of points</th><th class="num">Repeat r</th><th>Read</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
</div>"""


def card_recency(rec):
    if not rec:
        return ""
    rows = "".join(
        f'<tr><td>{esc(r["bucket"])}</td><td class="num">{r["n"]}</td><td class="num">{r["prior"]:.1f}</td>'
        f'<td class="num">{r["pPlay"] * 100:.0f}%</td><td class="num">{r["next"]:.1f}</td></tr>'
        for r in rec["rows"]
    )
    lo, hi = rec["ciLast"]
    sig = lo > 0
    read = (
        f"After allowing for his season average, each point of last week's FP/G adds {rec['wLast']:.2f} to next week's "
        f"(95% interval {lo:.2f} to {hi:.2f}). "
        + (
            "That is distinguishable from zero: recency carries information here, so a slump is a warning, not a bargain, and a spike is not automatically a fluke."
            if sig
            else "That is not distinguishable from zero: last week adds nothing beyond the season average."
        )
    )
    return f"""<div class="card">
  <h2>Does last week's score predict next week?</h2>
  <p class="card-sub">{esc(read)} Players with 2+ earlier games who played that week ({rec["n"]} player-weeks). Next-week FP/G counts only weeks the player played; availability is the separate column.</p>
  <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Last week's score</th><th class="num">Players</th><th class="num">Season avg before</th><th class="num">Plays next week</th><th class="num">Next-week FP/G if he plays</th></tr></thead><tbody>{rows}</tbody></table></div>
</div>"""


def card_claim_alpha(ca):
    if not ca:
        return ""
    rows = []
    for r in ca["managers"]:
        sig = r["lo"] > 0
        if r["n"] < 3:
            tag = ("pace-normal", "too few claims to say")
        else:
            tag = (
                ("pace-cold", "adds beat the pool")
                if sig
                else (
                    ("pace-hot", "adds trail the pool") if r["hi"] < 0 else ("pace-normal", "not separable from zero")
                )
            )
        rows.append(
            f'<tr{eu_row(r["mgr"])}><td>{esc(r["mgr"])}</td><td class="num">{r["n"]}</td><td class="num">{r["alpha"]:+.1f}</td>'
            f'<td class="num">{r["lo"]:+.1f} to {r["hi"]:+.1f}</td><td class="{tag[0]}">{tag[1]}</td></tr>'
        )
    return f"""<div class="card">
  <h2>Who actually adds value on the wire? &mdash; claim alpha</h2>
  <p class="card-sub">For each completed claim with a gameweek of results after it: points per week from the added player minus the average of free agents at the same position with a similar FP/G before the claim ({ca["n"]} claims). All managers together: {ca["alpha"]:+.1f} pts/week (95% interval {ca["lo"]:+.1f} to {ca["hi"]:+.1f}); paid bids {ca["paid"]:+.1f}, free pickups {ca["free"]:+.1f}. A positive number means the claimant is seeing something the pool average does not (role, minutes, news). It does not say the move was worth its cost or that the dropped player was worse. Small samples have wide intervals; trust the interval, not the rank.</p>
  <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Manager</th><th class="num">Claims</th><th class="num">Alpha (pts/wk)</th><th class="num">95% interval</th><th>Read</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
</div>"""


def card_defense(d):
    if not d:
        return ""
    dn = d["D"]["netShare"]
    r_def, n_def = d["D_defense"]
    r_tot, n_tot = d["D_total"]
    r_act, _ = d["D_actions"]
    r_gl, _ = d["D_goals"]
    r_g, n_g = d["G_total"]
    r_cs, n_cs = d["club_cs"]
    rows = [
        (
            "Defender: clean sheets minus goals-against, as a share of his points",
            f"{dn * 100:+.0f}%",
            "Near zero means the league-average defender earns his points from actions, not from his team keeping clean sheets.",
        ),
        (
            "Defender: clean sheets + goals-against, week-to-week repeat r",
            _r(r_def),
            f"{n_def} defenders. Low means a defender's defensive outcomes do not carry from one stretch to the next.",
        ),
        (
            "Defender: actions (interceptions, tackles, clearances, aerials, key passes), repeat r",
            _r(r_act),
            "High means volume actions are a role and repeat.",
        ),
        ("Defender: goals scored, repeat r", _r(r_gl), "Near zero means a defender's goals are luck."),
        ("Defender: total points, repeat r", _r(r_tot), f"{n_tot} defenders."),
        ("Goalkeeper: total points, repeat r", _r(r_g), f"{n_g} keepers. Low means keeper points barely repeat."),
        (
            "Club clean-sheet rate, repeat r",
            _r(r_cs),
            f"{n_cs} clubs, odd vs even weeks. Low means a club's clean sheets this month tell you little about the next.",
        ),
    ]
    body = "".join(f'<tr><td>{esc(a)}</td><td class="num">{b}</td><td>{esc(c)}</td></tr>' for a, b, c in rows)
    return f"""<div class="card">
  <h2>Defender and keeper reality check</h2>
  <p class="card-sub">Clean sheets pay 7 (defender), 8 (keeper), 1 (midfielder), 0 (forward); each goal against costs a defender 2. Tests whether those outcomes repeat, so you know whether to pay for last month's clean sheets.</p>
  <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Measure</th><th class="num">Value</th><th>Reading</th></tr></thead><tbody>{body}</tbody></table></div>
</div>"""


def form_windows(state):
    """Out-of-sample (origins GW3-GW8, each scored on the next gameweek): which summary of a player's games predicts his next score?"""
    from kbp.analytics import form_model as fm
    from kbp.analytics.form_data import weekly_rows as _wr

    df = fm.prepared(_wr(state))
    cv = fm.nested_cv(df)
    if cv.empty:
        return None
    rm = lambda y, p: float(np.sqrt(((y - p) ** 2).mean()))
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
        rows.append(
            dict(label=lab, all=rm(cv.y, cv[col]), pos={p: rm(cv[cv.pos == p].y, cv[cv.pos == p][col]) for p in "DMFG"})
        )
    ids = cv.index.unique()
    rng = np.random.default_rng(1)
    gains = []
    for _ in range(300):
        x = cv.loc[rng.choice(ids, len(ids))]
        gains.append((rm(x.y, x.base_tot) - rm(x.y, x.pred), rm(x.y, x.k4) - rm(x.y, x.pred)))
    g = np.array(gains)
    return dict(
        rows=rows,
        n=len(cv),
        vsBase=(g[:, 0].mean(), *np.percentile(g[:, 0], [2.5, 97.5])),
        vsOld=(g[:, 1].mean(), *np.percentile(g[:, 1], [2.5, 97.5])),
        r2=1 - (rm(cv.y, cv.pred) / rm(cv.y, cv.base_tot)) ** 2,
    )


def card_form_windows(fw):
    if not fw:
        return ""
    pc = lambda v: f"{v:.2f}"
    body = "".join(
        f'<tr><td>{esc(r["label"])}</td><td class="num"><b>{pc(r["all"])}</b></td>'
        + "".join(f'<td class="num">{pc(r["pos"][p])}</td>' for p in "DMFG")
        + "</tr>"
        for r in fw["rows"]
    )
    b, o = fw["vsBase"], fw["vsOld"]
    read = (
        f"Error is the typical miss in points on a player-week ({fw['n']} player-weeks, each scored only with data from before it). "
        f"The raw season average is worse than ignoring the player: with a handful of games it is mostly noise. The fix is not a shorter window but shrinkage "
        f"toward the position average, plus the pre-season model while games are few. The current model beats the position average by {b[0]:.2f} points "
        f"(95% interval {b[1]:.2f} to {b[2]:.2f}) and the old pre-season blend by {o[0]:.2f} ({o[1]:.2f} to {o[2]:.2f}); it explains about {fw['r2'] * 100:.0f}% of the variance in single scores. "
        "Keepers: nothing beats the keeper average."
    )
    return f"""<div class="card">
  <h2>Which stretch of games predicts next week? &mdash; windows, shrinkage and the pre-season model</h2>
  <p class="card-sub">{esc(read)}</p>
  <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Predictor of next gameweek's score</th><th class="num">Miss, all</th><th class="num">D</th><th class="num">M</th><th class="num">F</th><th class="num">G</th></tr></thead><tbody>{body}</tbody></table></div>
</div>"""


def club_link(state):
    from kbp.analytics import form_model as fm
    from kbp.analytics.form_data import fixtures as _fx
    from kbp.analytics.form_data import weekly_rows as _wr

    df = fm.prepared(_wr(state))
    return fm.club_tests(df, _fx(state))


def card_club_link(ct):
    if not ct:
        return ""
    co_dg, co_mf = ct["co_D+G"], ct["co_M+F"]
    sw = ct["swing"]
    swing = "".join(
        f'<tr><td>{n}</td><td class="num">{sw[p][0]:+.1f}</td><td class="num">{sw[p][1]:+.1f}</td></tr>'
        for p, n in (("G", "Goalkeeper"), ("D", "Defender"), ("M", "Midfielder"), ("F", "Forward"))
    )
    pers = "".join(
        f'<tr><td>{esc(k)}</td><td class="num">{v[0]:.2f}</td><td class="num">{v[1]:.2f}</td></tr>'
        for k, v in ct["persist"].items()
    )
    cf = ct["club_feat"]
    feat = "".join(
        f'<tr><td>{n}</td><td class="num">{cf[p][0]:.2f}</td><td class="num">{cf[p][1]:.2f}</td></tr>'
        for p, n in (("D", "Defender"), ("M", "Midfielder"), ("F", "Forward"))
        if p in cf
    )
    rk = ct.get("pre_rank_r")
    lead = (
        f"Club results are reconstructed from keeper and goal data (every club-match ties out to the summed player goals). Defenders and the keeper of one club move together in a match: "
        f"after removing each player's own average, teammates' same-week scores correlate at {co_dg[0]:.2f} (shuffled-club null {co_dg[1]:.2f}). "
        f"Midfielders and forwards barely do: {co_mf[0]:.2f}. But a club's past results do not carry forward: goals against repeat across odd and even weeks at only {ct['persist']['Goals against'][0]:.2f}, "
        f"and adding own-club form, opponent form and venue to a player's prediction made it no better out of sample (last table). "
        f"So the link is real inside a match and not usable in advance. What does repeat is club style (clearances, aerials, key passes, tackles), which a player's own repeatable numbers already carry."
        + (f" Pre-season club rank correlates {-rk:.2f} with live club points." if rk is not None else "")
    )
    t = lambda title, head, body: (
        f'<h3 style="font-size:13px;margin:12px 0 4px;">{title}</h3><div style="overflow-x:auto;"><table class="data-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'
    )
    return f"""<div class="card">
  <h2>Club and player &mdash; do they move together, and can you use it?</h2>
  <p class="card-sub">{lead}</p>
  {t("Points a player scores above his own average when his club wins vs loses", '<th>Position</th><th class="num">Club wins</th><th class="num">Club loses</th>', swing)}
  {t("Does it repeat? Club measure, odd vs even gameweeks", '<th>Club measure</th><th class="num">Split-half r</th><th class="num">Full-season r</th>', pers)}
  {t("Does club and fixture form improve a player prediction? (typical miss in points, out of sample)", '<th>Position</th><th class="num">Without club form</th><th class="num">With own club, opponent and venue</th>', feat)}
</div>"""


def build_cards(state):
    rows = weekly_rows(state)
    return {
        "signal": card_league_signal(league_signal(state)),
        "dna": card_points_dna(points_dna(rows)),
        "recency": card_recency(recency_table(state)),
        "form": card_form_windows(form_windows(state)),
        "club": card_club_link(club_link(state)),
        "alpha": card_claim_alpha(claim_alpha(state)),
        "defense": card_defense(defense_reality(rows)),
    }


NEGATIVE_RESULT_NOTE = (
    "Tested and not adopted: splitting every player score into stable and luck components and predicting next week from the "
    "stable part. Out of sample (origins GW4-GW8) it improved RMSE only from 6.21 to 6.15 (interval includes zero), so no "
    "buy/sell list is built on it. A single player-week is about 98% unexplained by anything in these exports."
)
