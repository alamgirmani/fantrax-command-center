from base import ROOT, S, np, pd

from kbp.ingest import lineup_log

df = pd.read_pickle("weeks.pkl")
L = pd.read_pickle("leak.pkl")


def corr(a, b):
    return np.corrcoef(a, b)[0, 1]


# ---- decision quality: expected points of the chosen XI vs the best XI by expected points (knowable before the week)
LIM = {"G": 1, "D": (3, 5), "M": (3, 5), "F": (1, 3)}


def best_xi(c):
    best = -1e9
    for d in range(3, 6):
        for m in range(3, 6):
            f = 10 - d - m
            if not 1 <= f <= 3:
                continue
            cap = {"G": 1, "D": d, "M": m, "F": f}
            used = set()
            tot = 0
            for pid, s, v in sorted(c, key=lambda x: -x[2]):
                if pid in used or cap[s] == 0:
                    continue
                cap[s] -= 1
                used.add(pid)
                tot += v
            if not any(cap.values()):
                best = max(best, tot)
    return best


rows = []
for k in range(4, 14):
    prior = df[df.wk < k]
    played = prior[prior.GP > 0]
    posm = played.groupby("pos").pts.mean()
    last = df[df.wk == k - 1].set_index("pid").GP
    lab = f"GW{k}"
    for mgr, roster in S["team_rosters"].get(lab, {}).items():
        xi = S["starting_xi"].get(lab, {}).get(mgr, [])
        slots = S.get("lineup_slots", {}).get(lab, {}).get(mgr, {})
        cands, chosen = [], 0.0
        for pid in roster:
            q = played[played.pid == pid]
            if q.empty:
                continue
            pp = 0.89 if last.get(pid, 0) > 0 else 0.49
            elig = q.elig.iloc[-1].split(",")
            for e in elig:
                if e not in ("G", "D", "M", "F"):
                    continue
                x = pp * (0.6 * q[f"pts_{e}"].mean() + 0.4 * posm.get(e, 0)) if len(q) else 0
                cands.append((pid, e, x))
                if pid in xi and slots.get(pid, elig[0]) == e:
                    chosen += x
        rows.append({"wk": k, "mgr": mgr, "exp_best": best_xi(cands), "exp_chosen": chosen})
D = pd.DataFrame(rows)
D["dleak"] = D.exp_best - D.exp_chosen
print("== decision leak: expected points given away by the chosen XI (knowable before lock), per week")
t = D.groupby("mgr").dleak.mean().round(2).sort_values()
print(t.to_string())
a = D[D.wk <= 8].groupby("mgr").dleak.mean()
b = D[D.wk > 8].groupby("mgr").dleak.mean()
print(f"  stability GW4-8 vs GW9-13: r={corr(a, b[a.index]):.2f}")
a = L[L.wk <= 6].groupby("mgr").leak.mean()
b = L[L.wk > 6].groupby("mgr").leak.mean()
print(f"  hindsight leak stability GW1-6 vs 7-13: r={corr(a, b[a.index]):.2f}")
# ---- timing from the lineup log
log = sorted((ROOT / "data/raw/2026-27").glob("gw*/lineup_log_cumulative.csv"))[-1]
rows = lineup_log.parse_log_rows(log.read_text(encoding="utf-8"))
bt = lineup_log.batch_times((r.week, r.at) for r in rows)
E = pd.DataFrame(
    [{"mgr": r.manager, "at": r.at, "wk": r.week} for r in rows if not lineup_log.is_batch(r.week, r.at, bt)]
)
E["dow"] = E["at"].dt.day_name().str[:3]
E["hour"] = E["at"].dt.hour
sess = E.drop_duplicates(["mgr", "at"])
print("\n== lineup edits: sessions (distinct minutes) per week, and when")
s = sess.groupby("mgr").agg(sessions=("wk", "size"), weeks=("wk", "nunique"))
s["per_wk"] = (s.sessions / 14).round(1)
s["sat_share"] = sess.assign(sat=sess.dow == "Sat").groupby("mgr").sat.mean().round(2)
s["fri_share"] = sess.assign(x=sess.dow == "Fri").groupby("mgr").x.mean().round(2)
s["late_night"] = sess.assign(x=(sess.hour >= 22) | (sess.hour < 2)).groupby("mgr").x.mean().round(2)
s["median_hour"] = sess.groupby("mgr").hour.median()
print(s.sort_values("per_wk").to_string())
dq = D.groupby("mgr").dleak.mean()
print(
    f"  activity vs decision leak r={corr(s.per_wk[dq.index], dq):.2f}; activity vs points/wk r={corr(s.per_wk[L.groupby('mgr').score.mean().index], L.groupby('mgr').score.mean()):.2f}"
)
D.to_pickle("dleak.pkl")
sess.to_pickle("sess.pkl")
