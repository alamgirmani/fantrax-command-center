import pandas as pd, numpy as np, json

# ============================================================================
# Consolidated manager profile builder for the live-auction assistant.
# Pulls together every behavioral finding from this project's three prior
# analyses (transaction-behavior-analysis.md, emperors-united-swot-2627.md,
# draft-tracker-notes.md / auction_data.json, fair_value_v3) into one
# structured JSON per manager: quantitative bias sliders the bid-prediction
# engine can use directly, plus the qualitative archetype/bait-tactic text
# already verified in those docs, plus a `custom_notes` field the user can
# freely append to inside the app.
# ============================================================================

MGR_ORDER = ['Emperors United', 'Feviquick 11', "Goal Digger's XI", 'Grey Wardens', 'Masters xi',
             'Pontifex ⚜️', 'Red Pichu1117', 'Sutta_Vada_London', 'TrustTheProcessFC', 'Building Contrect']

ratings = pd.read_csv('manager_ratings.csv').set_index('Manager')
with open('manager_profiles.json') as f:
    mp = json.load(f)
with open('sim_results_v3.json') as f:
    sim = json.load(f)['results']
with open('auction_data.json') as f:
    ad = json.load(f)
fv3 = pd.read_csv('fair_value_v3_manager_summary.csv').set_index('Manager')
fv3_players = pd.read_csv('fair_value_v3_full.csv')
repeat = pd.read_csv('repeat_ledger_full.csv')
budget_pacing = {r['manager']: r for r in ad['budgetPacing']}
club_conc = {}
for r in ad['clubConcentration']:
    club_conc.setdefault(r['manager'], []).append(r)
marquee = ad.get('marqueeTier', [])

# ---- hand-authored archetype/bait text, verified against the two behavioral docs read this session ----
ARCHETYPE = {
    'Grey Wardens': {
        'archetype': 'The Compulsive Churner / Action-Bias Overreactor',
        'bias_text': "247 waiver moves in two seasons (60% more than #2) for a below-average per-move return; churns the same players repeatedly (Kelleher, Kroupi each added/dropped 10x). Auction behavior matches: v3 fair-value net +$441 (worst in the league this draft), Rayan Cherki ($273 vs $101 fair) and Patrick Dorgu ($139 vs $27 fair) both large premiums with little history behind them. Most front-loaded budget pacing is NOT their pattern (68.3% in Q1, mid-pack) but they panic-drop after bad weeks and will often sell cheap or accept trades without extracting value.",
        'bait_tactic': "Nominate players they've recently panic-dropped or soured on; they'll often bid low or not at all on a name they just gave up on, even at a discount. In trades, they accept without much resistance — approach them directly for value.",
        'threat_note': 'Low simulated threat (33.7% win rate) but the most volatile bidder at the table.',
    },
    'TrustTheProcessFC': {
        'archetype': 'Chases Big Names, Doesn’t Always Win Them (Prestige Bias)',
        'bias_text': "Repeatedly enters bidding wars on recognizable names on the waiver wire and loses ($207 Gundogan lost to $345, $206 Kolo Muani lost to EU's $306, $61 Grealish lost to $419) — a name/prestige premium that costs FAAB without landing the player. At auction this bias shows up as landing (not losing) the marquee names: set the league's all-time record bid this draft ($476, Bruno Fernandes) and paid $302 for Antoine Semenyo (v3 fair $147) — the two picks alone account for more than their entire v3 net overpay (+$355, 2nd/3rd-worst in the league). Most front-loaded budget pacer in the league (88.6% of 3-season spend in the first quarter of picks) — goes big and early, then goes quiet.",
        'bait_tactic': "A moderate premium over their likely fair-value range is often enough to win a shared target outright — no need for a blowout bid, they set the ceiling themselves early and rarely have room to chase you late. Their late-draft budget is thin by construction; target the same tier of player once their early money is gone.",
        'threat_note': 'Medium simulated threat (46.8% win rate).',
    },
    'Masters xi': {
        'archetype': 'Waiver Wizard, Trade Trainwreck, Chelsea-Obsessed at Auction',
        'bias_text': "Best waiver value in the league (53.8% hit rate, +2,557.8 net FPts) but the worst trade in league history on paper (-483.8 net FPts across 4 trades — gave up Gibbs-White + Wirtz for Cole Palmer). At auction: 40.4% of ALL 3-season spend on Chelsea players ($1,207 of $2,991) — the most extreme single-club concentration in the league. v3 fair-value net +$413 (2nd-worst) driven by Joao Pedro Junqueira de Jesus, $398 vs $184 fair — the single largest overpay of the entire 2026-27 auction by any manager, and a Chelsea player.",
        'bait_tactic': "Approach them for a trade before anyone else does — they'll undervalue what they're giving up. At auction, if a Chelsea player is on the board and they're active, expect them to go well past fair value; let them.",
        'threat_note': 'Medium-low simulated threat (39.2% win rate).',
    },
    'Red Pichu1117': {
        'archetype': 'Great Drafter, Erratic In-Season, Loss-Chaser',
        'bias_text': "2nd-highest waiver spend in the league (94 moves, $896 combined FAAB) for a middling return and 2nd-highest miss rate (41.8%) — classic loss-chasing after a bad patch. But the league's best historical draft-day ROI (377 pts/$100, 2nd only to Pontifex) and the most patient/balanced auction spender (61.2% of 3-season spend in Q1, saves the most for mid-to-late auction). v3 fair-value net +$147 (3rd-best) — Alexander Isak is a real but moderate overpay ($250 vs $145 fair, priced on reputation off a 2024-25 peak) but Viktor Gyokeres ($86 vs $200 fair) is the single best value pick in the entire 2026-27 draft, more than offsetting it.",
        'bait_tactic': "Let them overpay on FAAB after a rough patch — don't compete, let the price run. At auction they're a genuinely sharp bidder early/mid-draft; the exploitable window is late, when patience can tip into desperation for the last roster spots.",
        'threat_note': 'Medium simulated threat (46.5% win rate).',
    },
    "Goal Digger's XI": {
        'archetype': 'Quietly Efficient, Risk-Averse, Reputation Holds Up Everywhere',
        'bias_text': "Unflashy: 94 waiver moves for +1,571 net FPts, 3 trades for +365.8 net — solid value without volume or noise. The ONLY manager whose good reputation holds up across all three fair-value models run this project (v1, v2, v3) — v3 net -$46, the only manager net UNDER fair value in the whole league. Risk-averse bidder who avoids auction wars — most likely to fold rather than escalate when pushed.",
        'bait_tactic': "The most dangerous team to try to trick on transactions (efficient, hard to exploit) — but push auction prices on shared targets specifically, since they're more likely to fold than escalate in a bidding war. Don't expect a bargain; expect a fair fight you can still win by being willing to go one increment further.",
        'threat_note': 'High simulated threat (51.0% win rate) on roster strength, but the safest team at the auction table to negotiate against.',
    },
    'Feviquick 11': {
        'archetype': 'Volume Trader Without a Real Edge, Explosive Bidder When Engaged',
        'bias_text': "Involved in more real trades than anyone (10 of 18 league-wide) but net negative on them (-150.5 FPts) — deal-making without a real edge. On waivers: biggest spender in the league ($1,339, +2,176.5 net) and capable of blowout bids when they want a player ($707 on Xavi Simons, $345 on Gundogan) — confirmation they'll go well past a \"fair\" number when engaged. v3 fair-value net +$297 (mid-table) — no single catastrophic auction decision, a broad pattern of paying a bit over the line.",
        'bait_tactic': "Negotiate trades with normal confidence, not deference — most active dealer, not the sharpest. At auction, if they're competing on a name they clearly want, expect them to blow past fair value rather than fold — don't bid them up further than necessary, just let them win it if the price is already past your own ceiling.",
        'threat_note': 'Very high simulated threat (79.9% win rate) — one of the two clear title favorites.',
    },
    'Pontifex ⚜️': {
        'archetype': 'Rare But Ruthless, Manchester United-Obsessed, Best Historical Drafter',
        'bias_text': "Just 1 trade in two seasons — and it's the best-value trade anyone has made in the league (+375 net FPts). Best historical draft-day ROI in the league (391 pts/$100). 71.8% of career auction spend in forwards; $1,027 (34.8%) of all 3-season spend on Manchester United alone — the single most extreme club concentration outside Masters xi's Chelsea obsession. v3 fair-value net +$99 (2nd-best, essentially break-even) — Bukayo Saka ($400 vs $309 fair) is their one real premium, offset by Amad Diallo ($71 vs $132 fair) as a genuine steal.",
        'bait_tactic': "Don't try to trick them in trades — they rarely bite, and win big when they do. Exploit their thin midfield/defense in head-to-head lineups instead of the transaction market. At auction, a Manchester United player or a forward will draw a real premium from them almost every time.",
        'threat_note': 'Very high simulated threat (85.5% win rate) — the clear favorite.',
    },
    'Sutta_Vada_London': {
        'archetype': 'Ghost Manager — Total Status-Quo Bias',
        'bias_text': "Most inactive roster in the league: zero waiver claims and zero trades in all of 2024-25, just 5 total moves in 2025-26 (all in the opening bench-fill auction). Nobody has touched their roster less in two seasons — but auction day itself is the one day a year they're fully engaged, and v3 fair-value net +$345 (mid-table) shows real spend concentrated in two marquee buys: Erling Haaland ($465 vs $291 fair) and Gabriel Magalhaes ($200 vs $25 fair, the single largest dollar overpay of any defender in the 2026-27 draft).",
        'bait_tactic': "Won't compete for waivers or answer trade offers after draft day — don't bother trying in-season. Their simulated 44% win rate likely overstates their real threat, since the model assumes an engaged manager who manages a lineup weekly. At auction itself, expect real spend on 1-2 marquee names, then near-total disengagement on the rest of the board.",
        'threat_note': 'Medium simulated threat on paper (44.0%) but likely overstated given total in-season inactivity.',
    },
    'Building Contrect': {
        'archetype': 'Fast Start, Late Fade, Liverpool-Heavy, Weakest Auction Reader',
        'bias_text': "Newest franchise (joined 2025-26). First 6 post-draft moves: +1,006 FPts combined (Gravenberch, Casemiro were great grabs). Next 30 in-season moves: -379.2 FPts — attention/motivation decay is real and repeated. Both real trades (both with Emperors United) lost value on paper. 35.5% of 3-season spend on Liverpool alone. v3 fair-value net +$222 (mid-table) — Florian Wirtz ($304 vs $202 fair) is the headline premium, for a newly-arrived signing with no price history to anchor against.",
        'bait_tactic': "Target them again in the Nov-Jan window — easiest team on the 2026-27 schedule and the one whose engagement visibly fades fastest after the opening weeks. At auction, their reads on unproven/newly-arrived signings (no price history) are the least reliable in the league — a good spot to hold back and let them set a number, or to nominate a proven name they'll have no framework to price.",
        'threat_note': 'Very low simulated threat (16.3% win rate) — the weakest team in the league on paper.',
    },
}

profiles = {}
for m in MGR_ORDER:
    mprof = mp.get(m, {})
    simres = sim.get(m, {})
    fv = fv3.loc[m] if m in fv3.index else None
    bp = budget_pacing.get(m, {})
    rp = ad['repeatSummary'].get(m, {})
    clubs = sorted(club_conc.get(m, []), key=lambda r: -r['pct'])[:3]
    repeats = repeat[repeat['manager'] == m]
    fav_players = repeats['player'].value_counts()
    fav_players = [p for p in fav_players.index[:8]]
    rating = ratings.loc[m] if m in ratings.index else None

    # bidding-tendency slider derived from v3 net value: positive net (overpay) -> star_premium;
    # negative net (underpay) -> value_hunter. Scaled roughly against the league range (-46 to +493 seen in v3).
    net = float(fv['net']) if fv is not None else 0.0
    star_premium = max(0.0, min(1.0, (net + 50) / 500))       # 0 at net<=-50, 1 at net>=450
    value_hunter = max(0.0, min(1.0, (50 - net) / 500))        # inverse

    a = ARCHETYPE.get(m, {})
    profiles[m] = {
        'manager': m,
        'is_user': m == 'Emperors United',
        'archetype': a.get('archetype', ''),
        'bias_text': a.get('bias_text', ''),
        'bait_tactic': a.get('bait_tactic', ''),
        'threat_note': a.get('threat_note', ''),
        'custom_notes': '',   # user-editable free text, appended to bias_text at prediction time
        'sim_win_pct': round(simres.get('winPct', 0), 1),
        'sim_mean_rank': round(simres.get('meanRank', 0), 2),
        'ratings': {
            'draft': float(rating['Draft']) if rating is not None else None,
            'waiver': float(rating['Waiver']) if rating is not None else None,
            'trade': float(rating['Trade']) if rating is not None else None,
            'overall': float(rating['Overall']) if rating is not None else None,
        } if rating is not None else None,
        'pos_mix_career': mprof.get('posMix', {}),
        'top3_share_career': mprof.get('top3Share'),
        'avg_pick_career': mprof.get('avgPick'),
        'draft_roi_career': mprof.get('roi'),
        'favorite_clubs': [{'club': c['club'], 'pct_of_spend': c['pct'], 'spend': c['spend']} for c in clubs],
        'favorite_players': fav_players,
        'repeat_activity': {'total': int(rp.get('total', 0)), 'smart': int(rp.get('smart', 0)), 'mistake': int(rp.get('mistake', 0))},
        'budget_pacing_q1_pct': bp.get('Q1'),
        'fair_value_v3_net': round(net, 1) if fv is not None else None,
        'bias_sliders': {
            'star_premium': round(star_premium, 2),      # 0-1: tendency to pay ABOVE fair value on high-profile/marquee names
            'value_hunter': round(value_hunter, 2),        # 0-1: tendency to pay UNDER fair value / find bargains
            'aggression_early': round((bp.get('Q1', 70) - 60) / 40, 2) if bp.get('Q1') else 0.3,  # front-loads spend
            'trade_willingness': 0.5,   # placeholder, structured but not yet quantified per-manager beyond archetype text
        },
    }

with open('manager_profiles_v2.json', 'w') as f:
    json.dump(profiles, f, indent=2, ensure_ascii=False)
print('Wrote manager_profiles_v2.json,', len(profiles), 'managers')
for m, p in profiles.items():
    print(f"{m:20s} star_premium={p['bias_sliders']['star_premium']:.2f}  value_hunter={p['bias_sliders']['value_hunter']:.2f}  fav_clubs={[c['club'] for c in p['favorite_clubs']]}  fav_players={p['favorite_players'][:3]}")
