"""Wire Board: best unowned players ranked by REPEATABLE points, and what each
would add to Emperors United's expected XI. Self-recomputing from:
  - live-season-state.json (cumulative per-GW player stats)
  - api_fixtures/rosters_gw*.json (latest = who is owned, EU lineup)
  - api_fixtures/wire_status_*.json (latest = which unowned players are on
    waivers (Thu clear) vs free agents)
  - scoring_rules.json (league weights)
Method is the Edge Lab's: categories that repeat (tackles, key passes,
clearances, aerials, interceptions, shots on target...) are role and volume;
goals, assists, clean sheets, goals against, cards-as-events are events.
Expected FP/G = 0.6*season repeatable + 0.4*last-3 repeatable (if 2+ games)
+ the position's average event residual (what goals/assists/CS add on
average). Defenders also get 0.3x their own CS+GAD deviation (that repeats at
r~0.32). Keepers: points repeat at r~0.19, so they are shrunk hard to the
league keeper mean.
"""

import glob
import html
import json
import os
import re
import statistics as st
from pathlib import Path

from kbp.ingest import state_io as state_io
from kbp.paths import API_DIR, SCORING_RULES, STATE_PATH

ME = "Emperors United"
STAB = ["TkW", "KP", "CoS", "Int", "AER", "CLR", "SOT", "ACNC", "DIS", "YC"]
MAXPOS = {"D": 5, "M": 5, "F": 3}
esc = html.escape


def _latest(pattern):
    fs = glob.glob(str(API_DIR / pattern))
    key = lambda f: [int(x) for x in re.findall(r"\d+", os.path.basename(f))]
    return max(fs, key=key) if fs else None


def _cum(state):
    C = {}
    for wk in state["player_weeks"]:
        g = int(re.sub(r"\D", "", wk["label"]))
        for pid, d in wk["stats"].items():
            p = C.setdefault(pid, {"name": d["name"], "team": d["team"], "pos": d["pos"], "c": {}})
            p["pos"] = d["pos"]
            p["c"][g] = (d["FPts"], d["GP"], d.get("raw") or {})
    return C


def _at(c, g):
    ks = [k for k in c if k <= g]
    return c[max(ks)] if ks else (0, 0, {})


def compute(state):
    rf, wf = _latest("rosters_gw*.json"), _latest("wire_status_*.json")
    if not (rf and wf) or not state.get("player_weeks"):
        return None
    ros = json.loads(Path(rf).read_text())["rosters"]
    owned = {r["id"]: (t["teamName"], r["status"]) for t in ros.values() for r in t["rosterItems"]}
    ww = set(json.loads(Path(wf).read_text())["ww"])
    rules = json.loads(Path(SCORING_RULES).read_text())
    C = _cum(state)
    last = max(g for p in C.values() for g in p["c"])
    prev = last - 3

    def w(pos, k):
        return rules["OF"].get(pos, {}).get(k, rules["OF"]["default"].get(k, 0))

    rows = {}
    for pid, p in C.items():
        pos = p["pos"].split(",")[0]
        f9, g9, r9 = _at(p["c"], last)
        f6, g6, r6 = _at(p["c"], prev)
        r = dict(
            pid=pid,
            name=p["name"],
            team=p["team"],
            pos=pos,
            gp=g9,
            fpg=(f9 / g9 if g9 else 0.0),
            l3g=g9 - g6,
            l3=((f9 - f6) / (g9 - g6) if g9 - g6 > 0 else None),
            lastwk=int(g9 - _at(p["c"], last - 1)[1]),
            rep=None,
            rep3=None,
            net=None,
            exp=None,
            exp_play=None,
            p_play=None,
            app3=0,
        )
        if pos != "G" and g9:
            r["rep"] = sum(w(pos, k) * float(r9.get(k, 0) or 0) for k in STAB) / g9
            if g9 - g6 > 0:
                r["rep3"] = sum(w(pos, k) * (float(r9.get(k, 0) or 0) - float(r6.get(k, 0) or 0)) for k in STAB) / (
                    g9 - g6
                )
            if pos == "D":
                r["net"] = (7 * float(r9.get("CS", 0) or 0) - 2 * float(r9.get("GAD", 0) or 0)) / g9
        rows[pid] = r
    from kbp.analytics import form_model

    fx_, _prm, _last = form_model.current_expectations(state)
    for pid, r in rows.items():
        if pid in fx_.index and r["gp"]:
            r["exp_play"] = float(fx_.loc[pid, "exp_play"])
            r["p_play"] = float(fx_.loc[pid, "p_play"])
            r["app3"] = int(fx_.loc[pid, "app3"])
            r["exp"] = r["exp_play"] * r["p_play"]  # expected points next gameweek
    gks = [r["fpg"] for r in rows.values() if r["pos"] == "G" and r["gp"] >= 5]
    gk_mean = st.mean(gks) if gks else 0.0
    for pid, r in rows.items():
        r["owner"] = owned[pid][0] if pid in owned else ("WW" if pid in ww else "FA")
    me = [rows[p] for p, v in owned.items() if v[0] == ME and p in rows]
    return dict(
        rows=rows,
        me=me,
        owned=owned,
        last=last,
        rosters_file=os.path.basename(rf),
        wire_file=os.path.basename(wf),
        gk_mean=gk_mean,
    )


def _best_xi(players):
    pl = sorted([p for p in players if p["exp"] is not None and p["pos"] in MAXPOS], key=lambda r: -r["exp"])
    best = (0.0, None)
    for nd in range(MAXPOS["D"] + 1):
        for nm in range(MAXPOS["M"] + 1):
            nf = 10 - nd - nm
            if not 0 <= nf <= MAXPOS["F"]:
                continue
            pick, ok = [], True
            for pos, n in (("D", nd), ("M", nm), ("F", nf)):
                c = [r for r in pl if r["pos"] == pos][:n]
                if len(c) < n:
                    ok = False
                    break
                pick += c
            if ok:
                t = sum(r["exp"] for r in pick)
                if t > best[0]:
                    best = (t, pick)
    return best


def build_card(state):
    d = compute(state)
    if not d:
        return ""
    rows, me = d["rows"], d["me"]
    base, xi = _best_xi(me)
    pool = [
        r
        for r in rows.values()
        if r["owner"] in ("FA", "WW")
        and r["gp"] >= 4
        and r["app3"] >= 2
        and r["exp"] is not None
        and r["pos"] in MAXPOS
    ]
    for r in pool:
        r["lift"] = _best_xi(me + [r])[0] - base

    def tbl(pos, n):
        c = sorted([r for r in pool if r["pos"] == pos], key=lambda r: -r["exp"])[:n]
        out = ""
        for r in c:
            l3 = f"{r['l3']:.1f}" if r["l3"] is not None else "&mdash;"
            rep = f"{r['rep']:.1f}" if r["rep"] is not None else "&mdash;"
            wire = "Waivers (Thu)" if r["owner"] == "WW" else "Free agent"
            out += (
                f"<tr><td>{esc(r['name'])}</td><td>{esc(r['team'])}</td><td>{wire}</td>"
                f'<td class="num">{r["gp"]:.0f}</td><td class="num">{r["fpg"]:.1f}</td><td class="num">{rep}</td>'
                f'<td class="num">{l3}</td><td class="num">{r["app3"]}/3</td>'
                f'<td class="num">{r["exp_play"]:.1f}</td><td class="num">{r["p_play"] * 100:.0f}%</td>'
                f'<td class="num"><b>{r["exp"]:.1f}</b></td><td class="num">{r["lift"]:+.1f}</td></tr>'
            )
        names = {"D": "Defenders", "M": "Midfielders", "F": "Forwards"}
        return (
            f'<h3 style="font-size:13px;margin:12px 0 4px;">{names[pos]}</h3>'
            '<div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Player</th><th>Club</th><th>Wire</th>'
            '<th class="num">GP</th><th class="num">FP/G</th><th class="num">Repeatable FP/G</th><th class="num">Last 3 FP/G</th>'
            '<th class="num">Played last 3</th><th class="num">Expected if he plays</th><th class="num">Plays next GW</th>'
            f'<th class="num">Expected points</th><th class="num">Lifts your XI /wk</th></tr></thead><tbody>{out}</tbody></table></div>'
        )

    bench = sorted(
        [r for r in me if r["pos"] in MAXPOS and r["exp"] is not None and r not in xi and r["app3"] >= 2],
        key=lambda r: r["exp_play"],
    )
    # drop room = bench players whose HEALTHY value is lowest (what the pool can replicate);
    # injured / returning stars are holds: the 7-slot bench is free storage and the pool can't replace them
    drop = ", ".join(f"{esc(r['name'])} ({r['exp_play']:.1f} when fit)" for r in bench[:3])
    cur_active = [
        rows[p]
        for p, v in d["owned"].items()
        if v[0] == ME and v[1] == "ACTIVE" and p in rows and rows[p]["exp"] is not None and rows[p]["pos"] in MAXPOS
    ]
    cur_tot = sum(r["exp"] for r in cur_active)
    top = max(pool, key=lambda r: r["lift"], default=None)
    lead = ""
    if top:
        lead = (
            f"Best single add for {ME}: <b>{esc(top['name'])}</b> ({top['pos']}, {'waivers' if top['owner'] == 'WW' else 'free agent'}), "
            f"worth <b>{top['lift']:+.1f} expected points a week</b> on top of your best XI ({base:.1f}; your current lock scores {cur_tot:.1f} on the same basis). "
            f"Holds, not drops: injured or returning players are valued at what they score when fit, since the bench holds 7. Drop room is only healthy bench players (2+ of the last 3 games) with the lowest fit value: {drop}."
        )
    return f"""<div class="card">
  <h2>Wire board &mdash; best unowned players by expected points</h2>
  <p class="card-sub">{lead}</p>
  <p class="card-sub">Unowned, 4+ games and 2+ appearances in the last three gameweeks. Expected points = expected FP/G if he plays &times; chance he plays. The first blends the pre-season model with the games so far: a player&rsquo;s own record counts n/(n+K) (K 2&ndash;3), repeatable points (tackles, key passes, clearances, aerials, interceptions, shots on target) at full weight, goals/assists/clean sheets at 25&ndash;60%, and the pre-season prior fades as games accumulate (trusted least for defenders, whose pre-season numbers barely matched results). Chance he plays = how often players with that many appearances in the last three weeks played the next one (0: 6%, 1: 45%, 2: 62%, 3: 89%). Keepers are not ranked: nothing predicted a keeper&rsquo;s next week better than the keeper average. Out-of-sample on GW4&ndash;9 this beats the position average by 0.27 RMSE and the old pre-season blend by 0.06. Lift assumes at most 5 D, 5 M, 3 F. Wire status as of {esc(d["wire_file"][12:22])}, lineup {esc(re.search(r"gw\d+", d["rosters_file"]).group(0).upper())} lock.</p>
  {tbl("D", 6)}{tbl("M", 5)}{tbl("F", 4)}
</div>"""


if __name__ == "__main__":
    s = state_io.load_state(json_path=STATE_PATH)
    print(build_card(s)[:3000])
