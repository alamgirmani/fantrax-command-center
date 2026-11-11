"""
Builds bias_data.json for the rivals bias-map dashboard: per-manager behavioral
bias profile (archetype, evidence, bait tactic, exploitability), current-season
threat level (from the v3 lineup-aware simulation), and the two chart datasets
(waiver quadrant scatter + trade net-value bars). Also EU's own self-pitfalls.
"""
import json

with open('txn_data.json') as f:
    txn = json.load(f)['managers']
with open('sim_results_v3.json') as f:
    sim_raw = json.load(f)['results']
with open('manager_profiles.json') as f:
    profiles = json.load(f)

TEAMS = list(txn.keys())

# sim_results_v3.json uses a curly apostrophe for Goal Digger's XI; txn_data.json (and
# every other data source in this build) uses a straight one. Normalize to straight here.
sim = {k.replace('’', "'"): v for k, v in sim_raw.items()}

# ---------- Chart 1: waiver behavior quadrant scatter ----------
# Precomputed pixel layout (padL=60,padR=60,padT=50,padB=50, plotW=880, plotH=320)
# xDomain=[0,260] moves, yDomain=[0,50] pts/move efficiency (inverted for SVG y-down)
PAD_L, PAD_T, PLOT_W, PLOT_H = 60, 50, 880, 320
X_MAX, Y_MAX = 260, 50

def scale(moves, eff):
    fx = moves / X_MAX
    fy = eff / Y_MAX
    px = PAD_L + fx * PLOT_W
    py = PAD_T + (1 - fy) * PLOT_H
    return round(px, 1), round(py, 1)

LABEL_OFFSETS = {
    'Grey Wardens':        {'dx': -12, 'dy': -12, 'anchor': 'end'},
    'TrustTheProcessFC':   {'dx': 0,   'dy': 20,  'anchor': 'middle'},
    'Emperors United':     {'dx': 0,   'dy': -16, 'anchor': 'middle'},
    'Masters xi':          {'dx': 0,   'dy': -16, 'anchor': 'middle'},
    "Goal Digger's XI":    {'dx': 0,   'dy': 22,  'anchor': 'middle'},
    'Red Pichu1117':       {'dx': -16, 'dy': 18,  'anchor': 'end'},
    'Feviquick 11':        {'dx': 0,   'dy': -16, 'anchor': 'middle'},
    'Pontifex ⚜️':          {'dx': 16,  'dy': 4,   'anchor': 'start'},
    'Building Contrect':   {'dx': -16, 'dy': 4,   'anchor': 'end'},
    'Sutta_Vada_London':   {'dx': 16,  'dy': 6,   'anchor': 'start'},
}

QUADRANT_OF = {
    'Grey Wardens': 'churn', 'TrustTheProcessFC': 'churn', 'Emperors United': 'churn',
    'Masters xi': 'wizard',
    "Goal Digger's XI": 'passive', 'Red Pichu1117': 'passive',
    'Feviquick 11': 'sniper', 'Pontifex ⚜️': 'sniper', 'Building Contrect': 'sniper',
    'Sutta_Vada_London': 'sniper',
}

waiver_scatter = []
for name, m in txn.items():
    moves = m['waiverMoves']
    eff = round(m['netDelta'] / moves, 2) if moves else 0.0
    px, py = scale(moves, eff)
    off = LABEL_OFFSETS[name]
    waiver_scatter.append({
        'team': name, 'moves': moves, 'effPerMove': eff, 'netDelta': m['netDelta'],
        'px': px, 'py': py, 'labelDx': off['dx'], 'labelDy': off['dy'], 'anchor': off['anchor'],
        'quadrant': QUADRANT_OF[name], 'isEU': name == 'Emperors United',
    })

# ---------- Chart 2: trade net value bars ----------
trade_bars = []
for name, m in txn.items():
    trade_bars.append({
        'team': name, 'trades': m['trades'], 'tradeNet': m['tradeNet'],
        'isEU': name == 'Emperors United',
    })
trade_bars.sort(key=lambda r: -r['tradeNet'])

# ---------- Chart 3: 2026-27 threat leaderboard (from v3 sim) ----------
threat = []
for name in TEAMS:
    r = sim[name]
    threat.append({
        'team': name, 'winPct': r['winPct'], 'seasonPts': r['meanSeasonPoints'],
        'meanRank': r['meanRank'], 'isEU': name == 'Emperors United',
    })
threat.sort(key=lambda r: r['meanRank'])

# ---------- Per-manager bias profiles ----------
bias_profiles = {
    'Grey Wardens': {
        'archetype': 'The Compulsive Churner', 'bias': 'Action bias / recency overreaction',
        'threatTier': 'Low',
        'evidence': [
            "247 waiver moves across 2 seasons — nearly 60% more than the next-busiest manager — yet averages only 3.5 pts of value per move, the worst efficiency in the league.",
            "Caoímhín Kelleher and Eli Kroupi were each added and dropped 10 separate times — the clearest single sign of reactive, week-to-week panic management rather than a plan.",
            "8 trades net essentially dead even (-4.0 FPts) — even the trade market hasn't punished or rewarded them; they trade as compulsively as they claim, without a clear edge either way.",
        ],
        'bait': "They cut players after one or two quiet gameweeks — watch their drop list after a bad week and buy the player back cheap once they've moved on. They also say yes to trades often without extracting real value (8 trades, net zero) — a fair-looking offer is likely to get accepted with little pushback.",
    },
    'TrustTheProcessFC': {
        'archetype': "Chases Big Names, Doesn't Always Win Them", 'bias': 'Prestige bias — enters bidding wars for recognizable names and loses them',
        'threatTier': 'Medium',
        'evidence': [
            "Set the league's all-time record auction bid this draft — $476 on Bruno Fernandes, a marquee name at a steep premium over the field.",
            "Repeatedly the runner-up on expensive waiver bidding wars for big names: $207 on Ilkay Gundogan (lost to Feviquick 11's $345), $206 on Randal Kolo Muani (lost to Emperors United's $306), $61 on Jack Grealish (lost badly to Red Pichu1117's $419).",
            "A proposed Kudus+Porro-for-Cole-Palmer trade with Feviquick 11 never actually executed — it was renegotiated down to just Kudus-for-Eberechi-Eze, a real trade that came out roughly break-even (+2.0 net).",
        ],
        'bait': "They'll commit real money to a recognizable name, but the record shows they don't usually have the top bid in them — if you're competing for the same free agent, a moderate premium over their likely range is often enough, no need for a blowout bid.",
    },
    'Masters xi': {
        'archetype': 'Waiver Wizard, Trade Trainwreck', 'bias': 'Overconfidence transfer across domains',
        'threatTier': 'Medium',
        'evidence': [
            "Best waiver value in the league by a wide margin — 100 moves, a 53.8% hit rate, +2,557.8 net FPts, nobody else close.",
            "That same confidence, applied to trading, produced the single most lopsided trade in two seasons of league history: Morgan Gibbs-White (396.5 FPts) and Florian Wirtz (294.5) sent to Feviquick 11 for Cole Palmer (223.5) alone — 691 points given up for 223.5 received.",
            "Only 4 trades total, and the one that mattered went badly wrong — a domain-skill mismatch, not a one-off bad beat.",
        ],
        'bait': "Their read on cheap waiver value is genuinely excellent — don't try to out-scout them there. But they've shown a real blind spot in trades: a headline name (even at a talent discount) can pull real value out of this roster. Approach them for a trade before anyone else does.",
    },
    'Red Pichu1117': {
        'archetype': 'Busy, Underpaid', 'bias': 'Loss-chasing — spends to fix mistakes rather than sitting tight',
        'threatTier': 'Medium',
        'evidence': [
            "2nd-highest waiver spend in the league ($896 combined FAAB) and 2nd-highest miss rate (41.8%) at the same time — paying up on moves that don't pan out, then paying up again.",
            "Draft-day judgment is genuinely strong (best-in-league relative draft ROI historically), which makes the in-season waiver erosion look like a discipline gap rather than a skill gap.",
            "Barely trades (2 events in 2 seasons) — not a trade-market participant either way.",
        ],
        'bait': "Don't try to out-draft them — that's their strength. Watch for FAAB overbids after a rough patch on their roster (a scarcity/panic tell) and let them overpay for a need you don't share; pick off the actual value elsewhere that week.",
    },
    "Goal Digger's XI": {
        'archetype': 'Quietly Efficient', 'bias': 'Risk-averse bidding — avoids auction bidding wars',
        'threatTier': 'High',
        'evidence': [
            "The league's most balanced operator: +1,571 net FPts on waivers (48.9% hit rate), and a +365.8 net across 3 trades — 2nd-best trade record in the league.",
            "Historically the lowest relative draft-day ROI in the league's composite ratings, despite solid absolute returns — consistent with a value-hunting, avoid-the-bidding-war auction style rather than a lack of skill.",
            "Already fixed a roster gap early this preseason with a sharp, cheap move (Robert Sanchez, $3 → +272 FPts over Federico Chiesa) — the sharp-eyed, low-drama style continues into 2026-27.",
        ],
        'bait': "This is the most dangerous team to try to trick — they don't overreact and they negotiate fairly. The one lever: they're historically reluctant to escalate an auction bidding war. If you both want the same free agent, push the price — they're more likely to fold than chase.",
    },
    'Feviquick 11': {
        'archetype': 'Volume Trader, Thin Margins', 'bias': 'Deal-making without a real edge — activity mistaken for skill',
        'threatTier': 'Very High',
        'evidence': [
            "Involved in 10 of the league's 18 real completed trades (once proposals that never actually executed are filtered out) — still the most of any manager by a wide margin, but net -150.5 FPts across them, not the profit it first looked like.",
            "The one genuine blockbuster win (Morgan Gibbs-White + Florian Wirtz from Masters xi for Cole Palmer, +467.5 net) was mostly given straight back days later, flipping Gibbs-White to Pontifex for just Rico Lewis and $400 cash — the single best trade anyone else in the league has made, at Feviquick's expense.",
            "A proposed Wirtz-for-Kolo-Muani swap with Emperors United in Nov 2025 never actually executed — both players stayed exactly where they were, despite appearing in the transaction log.",
        ],
        'bait': "The reputation for winning every trade doesn't hold up once unexecuted proposals are removed — this is the league's most active dealer, not its sharpest. Negotiate with normal confidence rather than defensiveness: they clearly want to deal (10 trades and counting), which is leverage for whoever's willing to hold out for fair value. Their in-season roster strength this year is still real and dangerous (see the threat leaderboard) — this bait is specifically about the trade table, not the scoreboard.",
    },
    'Pontifex ⚜️': {
        'archetype': 'Rare but Ruthless', 'bias': 'Concentration bias — one position, one club, all-in',
        'threatTier': 'Very High',
        'evidence': [
            "Just 1 trade in two seasons — and it's the best-value trade anyone in the league has made (Rico Lewis + $400 cash for Morgan Gibbs-White, +375 net FPts).",
            "71.8% of career auction spend has gone to forwards — the most top-heavy positional bet in the league — with only 13.5% on midfield, the thinnest midfield investment of any manager.",
            "$1,027 of career spend on Man United players alone (2.6x their own per-club average) — a single-club bet larger than any other manager's in the league.",
        ],
        'bait': "They don't overreact and they rarely trade, so don't expect to trick them out of value. The real opening is their roster shape: a midfield/defense built around a EU roster with real depth there can out-score a Pontifex lineup that leans almost entirely on 3 starting forwards in a given week. A bad Man United week also hits them harder than it hits anyone else in the league.",
    },
    'Building Contrect': {
        'archetype': 'Fast Start, Late Fade', 'bias': 'Attention/motivation decay over the season',
        'threatTier': 'Very Low',
        'evidence': [
            "Their first 6 post-draft waiver moves in 2025-26 added +1,006 FPts combined (Ryan Gravenberch and Casemiro were excellent grabs) — a genuinely sharp opening.",
            "The next 30 in-season moves net -379.2 FPts — a full reversal, suggesting engagement (not skill) drops off once the opening month passes.",
            "Both career trades were with Emperors United, and Building Contrect came out behind on paper both times — the two data points EU already has in hand on this manager.",
        ],
        'bait': "The data shows their attention fades hard once the season settles in — target them for a trade in the November-January window specifically, when the historical pattern says their judgment is at its softest. They're also this year's simulated last-place team by a wide margin (16% projected win rate) — the easiest team on the schedule.",
    },
    'Sutta_Vada_London': {
        'archetype': 'Ghost Manager', 'bias': 'Total status-quo bias — sets a roster and never revisits it',
        'threatTier': 'Medium',
        'evidence': [
            "Zero waiver claims and zero trades in all of 2024-25 — a full season with no roster moves at all.",
            "Just 5 total moves in 2025-26, and all 5 were in the opening bench-fill auction — nothing at all once the season started.",
            "No manager in the league has touched their roster less across two full seasons.",
        ],
        'bait': "They will not react to your team's injuries, rotation, or bad form, and they will not compete with you for a waiver-wire pickup — if a player you want is buried on their bench, there's no bidding war coming. They're also unlikely to answer a trade offer at all (0 in 2 seasons), so don't spend much effort pitching one. Worth flagging: this year's 44% simulated win rate assumes a manager who sets an optimal lineup every week — their own history suggests they may not even do that, so their real threat level is likely lower than the model implies.",
    },
}

# ---------- EU self-pitfalls ----------
eu_pitfalls = [
    {
        'title': 'Chasing recognizable names into bidding wars, and still losing them',
        'bias': 'FOMO / prestige bidding',
        'detail': "Three of the highest-profile failed waiver bids in the league's history belong to Emperors United: $300 on Ilkay Gundogan (2024-25, outbid by Feviquick 11's $345), $201 on Nick Woltemade (2025-26, outbid by Masters xi's $243), and $75 on Xavi Simons (2025-26, blown out by Feviquick 11's $707). Each was a recognizable name bid on aggressively and lost anyway — money committed to the chase, not converted into the player.",
    },
    {
        'title': 'Defense funded dead last, three drafts running',
        'bias': 'Comfort-zone bias toward attacking players',
        'detail': "Average draft pick number for defenders (97) and the goalkeeper (113) trail midfielders and forwards (63-67) every single season, including this one — 7.6% of the 2026-27 budget went to defense, the lowest of all three drafts. The league-wide evidence says defense is an allocation/skill outcome, not a budget one (spend correlates r=-0.18 with points allowed) — the fix isn't spending more, it's sequencing the draft differently, and that hasn't changed in 3 years.",
    },
    {
        'title': 'One trade wipes out an otherwise-positive record',
        'bias': 'Single bad decision, not a repeated pattern — worth being honest about the difference',
        'detail': "5 real trades, net -177 FPts overall — but 4 of those 5 actually net +101.5 FPts combined (two wins with Building Contrect, a fair swap with Feviquick 11, a small loss to Masters xi). The entire deficit traces to one trade: selling Kevin Schade to Grey Wardens for just $70 cash in Dec 2025, with no player coming back (-278.5 FPts). That's a real mistake worth not repeating, but it's one decision, not a pattern — don't let it become a story about 'bad trading' that isn't backed by the other four.",
    },
    {
        'title': 'Club-loyalty concentration in a declining side',
        'bias': 'Familiarity/fandom bias overriding value discipline',
        'detail': "5 of 18 rostered players for 2026-27 (Gakpo, Gravenberch, Kerkez, Alisson, Frimpong) are Liverpool players — over a quarter of the roster — and Liverpool are predicted only 7th this season, a real step down. That's correlated risk sitting in one place because of repeated preference for a specific club, not because the value is uniquely there.",
    },
    {
        'title': 'Projection overconfidence — including in this very report',
        'bias': 'Model overconfidence',
        'detail': "Swapping the underlying projection source alone (not a single roster move) shifted Emperors United's own projected finish by 5 full rank spots, from 8th to 3rd. Any single model — including the bait tactics and threat tiers in this report — carries real uncertainty. Treat it as directional intelligence to weigh against what actually happens on the pitch, not a settled verdict.",
    },
]

data = {
    'waiverScatter': waiver_scatter,
    'tradeBars': trade_bars,
    'threat': threat,
    'biasProfiles': bias_profiles,
    'euPitfalls': eu_pitfalls,
}

with open('bias_data.json', 'w') as f:
    json.dump(data, f, indent=2)
print("Wrote bias_data.json")
print(json.dumps(waiver_scatter, indent=2))
