import pandas as pd, numpy as np, json, unicodedata

def norm(s):
    if pd.isna(s):
        return ''
    return unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode('ascii').lower().strip()

# ============================================================================
# PART 1 — historical price+points lookup, keyed by stable Fantrax PlayerID.
# Covers every player auctioned in any of the 3 known drafts (2024-25,
# 2025-26, 2026-27). This is the "market memory" the live app's fair-value
# engine draws on for ANY player in a future raw CSV, the same way v3's
# anchor logic worked — just made permanent/reusable instead of a one-off
# join against a single season's drafted-180.
# ============================================================================
cm = pd.read_csv('combined_manager.csv')
p2425 = pd.read_csv('players_2425.csv')[['PlayerID', 'FPts', 'FP/G']].rename(columns={'FPts': 'FPts_2425', 'FP/G': 'FPG_2425'})
p2526 = pd.read_csv('players_2526.csv')[['PlayerID', 'FPts', 'FP/G']].rename(columns={'FPts': 'FPts_2526', 'FP/G': 'FPG_2526'})
p2425 = p2425.groupby('PlayerID').first().reset_index()
p2526 = p2526.groupby('PlayerID').first().reset_index()

cm = cm.merge(p2425, on='PlayerID', how='left').merge(p2526, on='PlayerID', how='left')
cm['fpts_that_season'] = np.where(cm['Season'] == '2024-25', cm['FPts_2425'],
                          np.where(cm['Season'] == '2025-26', cm['FPts_2526'], np.nan))

hist_lookup = {}
for pid, g in cm.groupby('PlayerID'):
    records = []
    for _, r in g.sort_values('Season').iterrows():
        records.append({'season': r['Season'], 'bid': int(r['Bid']), 'manager': r['Manager'],
                         'fpts': None if pd.isna(r['fpts_that_season']) else round(float(r['fpts_that_season']), 1)})
    hist_lookup[pid] = records
print('Historical price/points lookup:', len(hist_lookup), 'players')

# ============================================================================
# PART 2 — hedonic curve fits (reuse fair_value_v3's per-position coefficients)
# and manager profiles (already built).
# ============================================================================
with open('fair_value_v3_fits.json') as f:
    hedonic_fits = json.load(f)
with open('manager_profiles_v2.json') as f:
    manager_profiles = json.load(f)
with open('real_stats_lookup.json') as f:
    real_stats_lookup = json.load(f)
print('Real per-player stat profiles loaded:', len(real_stats_lookup))

# ============================================================================
# PART 3 — default/demo player pool: the current known 2026-27 universe
# (180 drafted + 759 free agents = 939), pre-enriched with proxy traits.
# This ships embedded in the app as the "practice/replay" dataset so the
# tool is immediately usable for a dry run before the next real auction's
# raw CSV exists. The SAME enrichment function is ported to JS in the app
# so a genuinely new raw CSV (future season) gets identical treatment.
# ============================================================================
drafted = pd.read_csv('projections_2627_v2.csv')
drafted['Manager'] = drafted['Fantasy Team'].str.replace('’', "'", regex=False)
fa = pd.read_csv('free_agent_pool_2627.csv')

repeat = pd.read_csv('repeat_ledger_full.csv')
repeat_counts = repeat.groupby('player')['manager'].nunique()   # how many DISTINCT managers have targeted this player historically
repeat_counts_norm = {norm(k): v for k, v in repeat_counts.items()}

def position_rank_pct(df, pos_col, val_col):
    out = pd.Series(index=df.index, dtype=float)
    for pos, g in df.groupby(pos_col):
        out.loc[g.index] = g[val_col].rank(pct=True)
    return out

def build_pool(df, is_drafted):
    d = df.copy()
    d['use_points'] = pd.to_numeric(d['proj_Points'], errors='coerce').fillna(0).clip(lower=0)
    d['pos_primary'] = d['Pos'].astype(str) if 'Pos' in d.columns else d['PrimaryPos'].astype(str)
    d['pct_in_pos'] = position_rank_pct(d, 'pos_primary', 'use_points')
    d['name_norm'] = d['Player'].apply(norm)
    d['n_managers_targeted_history'] = d['name_norm'].map(repeat_counts_norm).fillna(0).astype(int)
    d['is_drafted_2627'] = is_drafted
    return d

drafted_pool = build_pool(drafted.rename(columns={'Pos': 'Pos'}), True)
fa2 = fa.rename(columns={'PrimaryPos': 'Pos'})
fa_pool = build_pool(fa2, False)

# ----------------------------------------------------------------------------
# Purge: free_agent_pool_2627.csv (759 players) was pulled at a different time
# than the live 2026-27 Fantrax player universe and carries a lot of players
# who are no longer actually in Fantrax's pool for this season (transferred
# out of the tracked leagues, dropped from the game, etc.) — e.g. it still
# listed Salah, Casemiro, Bernardo Silva, Bowen as "available" when they
# aren't part of the live 666-player 26-27 universe at all. players_2627_live.csv
# is the authoritative current list (180 rostered + free agents + waiver,
# pulled live from Fantrax), so free agents get filtered down to only players
# who actually appear there. All 180 drafted players already match it 1:1.
# ----------------------------------------------------------------------------
live_ids = set(pd.read_csv('players_2627_live.csv')['PlayerID'].astype(str))
pre_purge_fa = len(fa_pool)
fa_pool = fa_pool[fa_pool['PlayerID'].astype(str).isin(live_ids)]
print(f'Purged free agents not in live 26-27 pool: {pre_purge_fa} -> {len(fa_pool)}')
missing_from_bundle = live_ids - set(drafted_pool['PlayerID'].astype(str)) - set(fa_pool['PlayerID'].astype(str))
if missing_from_bundle:
    print(f'NOTE: {len(missing_from_bundle)} players in the live 26-27 list have no projection/history row and are still absent from the bundle (not purged, just never had data to include).')

def intensity(pct):
    """Short qualifier word for a trait chip, scaled to how extreme the
    within-position percentile driving it is. e.g. 0.926 -> 'Excellent '."""
    if pct >= 0.93:
        return 'Elite '
    if pct >= 0.80:
        return 'Excellent '
    if pct >= 0.65:
        return 'Strong '
    return ''

def tag(label, detail):
    return {'label': label, 'detail': detail}

def real_stat_tags(pid, pos):
    """Trait tags derived from actual per-player counting stats (goals, assists,
    key passes, tackles, interceptions, clearances, aerials, discipline, GK
    saves/claims/penalty-saves), recency-weighted across the 2024-25 and 2025-26
    seasons, expressed as within-position percentiles. Each tag is a short
    label for the chip plus a longer detail sentence (shown on hover) so the
    chip itself stays scannable. Returns None if this player has no usable
    real-stat sample (falls back to the position proxy)."""
    prof = real_stats_lookup.get(pid)
    if not prof or prof['rates']['gp'] < 5:
        return None
    r, p, kind = prof['rates'], prof['pct'], prof['kind']
    tags = []

    if kind == 'gk':
        if p.get('sv_pg', 0) >= 0.75:
            tags.append(tag(f"{intensity(p['sv_pg'])}Shot-Stopper", f"Faces and saves a high shot volume ({r['sv_pg']:.1f} saves/game, top {round((1-p['sv_pg'])*100)}% at his position)"))
        if p.get('cs_rate', 0) >= 0.75:
            tags.append(tag("Clean Sheet Specialist", f"Keeps a clean sheet in {round(r['cs_rate']*100)}% of games played, well above average for a keeper"))
        if p.get('ga_pg', 1) <= 0.25:
            tags.append(tag("Concedes Sparingly", f"Only {r['ga_pg']:.2f} goals against/game, among the tightest defenses to play behind"))
        if p.get('hcs_pg', 0) >= 0.80:
            tags.append(tag(f"{intensity(p['hcs_pg'])}Box Command", f"High claims rate ({r['hcs_pg']:.1f}/game)"))
        if r.get('pks_total', 0) >= 2:
            tags.append(tag("Penalty Stopper", f"Has saved {r['pks_total']} penalties across the sample"))
        if p.get('cards_pg', 0) >= 0.90:
            tags.append(tag("Card Risk", "Books at an above-average rate for a keeper"))
        if p.get('save_pct', 0) >= 0.80:
            tags.append(tag(f"{intensity(p['save_pct'])}Save Rate", f"Stops {round(r['save_pct']*100)}% of shots faced — high quality regardless of how busy his defense keeps him"))
        if p.get('sm_pg', 0) >= 0.85:
            tags.append(tag(f"{intensity(p['sm_pg'])}Sweeper Keeper", f"Rushes out to smother/claim through-balls more than most keepers ({r['sm_pg']:.1f}/game) — a proactive, high-line style"))
        trend = prof.get('trend')
        if trend:
            if trend['ratio'] >= 1.4:
                tags.append(tag("Trending Up", f"Save rate has climbed from {round(trend['prior_rate']*100)}% to {round(trend['recent_rate']*100)}% season over season"))
            elif trend['ratio'] <= 0.7:
                tags.append(tag("Cooling Off", f"Save rate has dropped from {round(trend['prior_rate']*100)}% to {round(trend['recent_rate']*100)}% season over season"))
        return tags

    # outfield: goals vs assists split — directly answers "gets more points from
    # goals" vs "gets more points from non-goals". Compared in PERCENTILE terms
    # (relative to position peers), not raw totals — a forward with modest raw
    # assists can still be a relative "creator" if assists are unusually high
    # for a forward specifically, even if his own goal tally is nominally bigger.
    g_pct, a_pct = p.get('goals_pg', 0), p.get('assists_pg', 0)
    sample_note = f"{r['goals_total']}g / {r['assists_total']}a over the sample"
    if g_pct - a_pct >= 0.15 and g_pct >= 0.65:
        tags.append(tag(f"{intensity(g_pct)}Goal-Heavy", f"Scoring rate stands out more than his creative output ({sample_note})"))
    elif a_pct - g_pct >= 0.15 and a_pct >= 0.65:
        tags.append(tag(f"{intensity(a_pct)}Playmaker", f"Creative output (assists/key passes) stands out more than his scoring rate ({sample_note})"))
    elif g_pct >= 0.60 and a_pct >= 0.60:
        tags.append(tag(f"{intensity(min(g_pct,a_pct))}Dual Threat", f"Goals and assists both well above average for his position ({sample_note})"))

    if p.get('bcm_pg', 0) >= 0.85:
        tags.append(tag("Wasteful Finisher", "Misses more big chances than most at his position"))
    if p.get('sot_pg', 0) >= 0.88:
        tags.append(tag(f"{intensity(p['sot_pg'])}Shot Volume", "One of the most shot-happy players at his position"))
    if p.get('def_actions_pg', 0) >= 0.80:
        dact_desc = "combined tackles/interceptions" if pos.startswith('F') else "combined tackles/interceptions/clearances"
        tags.append(tag(f"{intensity(p['def_actions_pg'])}Defensive Actions", f"Leads his position in {dact_desc} ({r['def_actions_pg']:.1f}/game)"))
    if pos.startswith('D') and p.get('cs_rate', 0) >= 0.75:
        tags.append(tag("Clean Sheet Master", f"On the pitch for a clean sheet in {round(r['cs_rate']*100)}% of his games"))
    if p.get('aer_pg', 0) >= 0.85:
        tags.append(tag(f"{intensity(p['aer_pg'])}Aerial Threat", "Wins the ball in the air at an elite rate for his position"))
    if p.get('cards_pg', 0) >= 0.88:
        tags.append(tag("Card Risk", "Books at an above-average rate for his position"))

    # Chance creation by PROCESS (key passes), independent of the Playmaker tag
    # above which is finishing-dependent (assists) — a player can create loads of
    # good chances his teammates waste, or vice versa, and this is the difference.
    if p.get('kp_pg', 0) >= 0.85:
        tags.append(tag(f"{intensity(p['kp_pg'])}Chance Creator", f"High key-pass volume for his position ({r['kp_pg']:.1f}/game), regardless of whether teammates finished them"))
    if p.get('dis_pg', 0) >= 0.85:
        tags.append(tag("Turnover Prone", f"Loses possession more than most at his position ({r['dis_pg']:.1f} dispossessions/game) — high-usage, high-risk profile"))

    # Tackles vs. interceptions split — same idea as the goal/assist split above,
    # but for defensive STYLE: front-foot ball-winner vs. anticipation/reading the
    # game. Only fires when one clearly leads the other, to avoid double-counting
    # players already covered by the general "Defensive Actions" tag above.
    tkw_pct, int_pct = p.get('tkw_pg', 0), p.get('int_pg', 0)
    if tkw_pct - int_pct >= 0.15 and tkw_pct >= 0.75:
        tags.append(tag(f"{intensity(tkw_pct)}Ball-Winner", f"Wins the ball through tackles more than reading passing lanes ({r['tkw_pg']:.1f} tackles/game) — an aggressive, front-foot defensive profile"))
    elif int_pct - tkw_pct >= 0.15 and int_pct >= 0.75:
        tags.append(tag(f"{intensity(int_pct)}Reads The Game", f"High interception rate relative to tackles ({r['int_pg']:.1f}/game) — anticipates and cuts out play rather than committing to challenges"))

    if pos.startswith('D') and p.get('clr_pg', 0) >= 0.85:
        tags.append(tag(f"{intensity(p['clr_pg'])}Last-Ditch Defender", f"Clears the ball at an elite rate for his position ({r['clr_pg']:.1f}/game) — a covering, last-man profile"))

    trend = prof.get('trend')
    if trend:
        if trend['ratio'] >= 1.4:
            tags.append(tag("Trending Up", f"Goal+assist rate has jumped from {trend['prior_rate']:.2f}/game to {trend['recent_rate']:.2f}/game season over season"))
        elif trend['ratio'] <= 0.65:
            tags.append(tag("Cooling Off", f"Goal+assist rate has dropped from {trend['prior_rate']:.2f}/game to {trend['recent_rate']:.2f}/game season over season"))
    return tags

def traits_for(row):
    tags = []
    pos = str(row.get('Pos', ''))
    pct = row.get('pct_in_pos', np.nan)
    n_hist = row.get('n_managers_targeted_history', 0)
    pid = row.get('PlayerID')
    hist = hist_lookup.get(pid, [])

    # --- scoring profile: real per-player stats when we have a usable sample,
    # otherwise fall back to the position-based proxy (clearly labeled as such) ---
    real_tags = real_stat_tags(pid, pos)
    if real_tags is not None:
        tags.extend(real_tags)
        if not real_tags:
            tags.append(tag("Balanced Profile", "Real stats on file, but no standout statistical trait for his position"))
    else:
        tags.append(tag("Proxy Read", "No real per-player stat sample on file for this player — trait inferred from position/projection instead"))
        if pos.startswith('G'):
            tags.append(tag("Shot-Stopper", "Clean sheets & saves likely drive most points"))
        elif pos.startswith('D'):
            if not pd.isna(pct) and pct >= 0.75:
                tags.append(tag("Defensive Rock", "High FP/G for the position, clean sheets/defensive actions likely doing the work"))
            elif not pd.isna(pct) and pct <= 0.35:
                tags.append(tag("Depth Defender", "Lower FP/G within position, likely a squad/rotation option"))
        elif pos.startswith('F'):
            tags.append(tag("Attacking Spearhead", "Goal-return driven by position"))
            if not pd.isna(pct) and pct >= 0.85:
                tags.append(tag("Elite Scoring Threat", "Top 15% of forwards by projection"))
        if 'M' in pos:
            if not pd.isna(pct) and pct >= 0.75:
                tags.append(tag("Creative Midfielder", "Likely goal+assist driven"))
            else:
                tags.append(tag("Two-Way Midfielder", "Blended attacking/defensive profile"))

    # --- scarcity ---
    if not pd.isna(pct) and pct >= 0.90:
        tags.append(tag("Positional Scarcity", "Top 10% of position by projection"))

    # --- multi-position flexibility ---
    if ',' in pos:
        tags.append(tag("Multi-Position", "Qualifies at multiple positions"))

    # --- market memory / reputation signal ---
    priced_hist = [h for h in hist if h['fpts'] is not None and h['fpts'] > 10]
    if priced_hist:
        last = priced_hist[-1]
        tags.append(tag("Known Quantity", f"Previously auctioned, delivering a {last['fpts']}-pt season ({last['season']}) — not a first-time unknown"))
    elif hist:
        tags.append(tag("Unproven", "Drafted before but never delivered a real season — price history is unreliable"))
    else:
        tags.append(tag("No Auction History", "Projection-only read"))

    # --- historically fought-over ---
    if n_hist >= 2:
        tags.append(tag(f"Perennial Target ({n_hist}x)", f"{n_hist} different managers have drafted/pursued this player before"))

    return tags

def anchor_price_for(pid, use_points):
    hist = hist_lookup.get(pid, [])
    priced = [h for h in hist if h['fpts'] and h['fpts'] > 10]
    if not priced:
        return None
    if len(priced) >= 2:
        recent, prior = priced[-1], priced[-2]
        baseline_pts = 0.7 * recent['fpts'] + 0.3 * prior['fpts']
    else:
        recent = priced[-1]
        baseline_pts = recent['fpts']
    ratio = use_points / baseline_pts if baseline_pts > 0 else 1.0
    ratio = max(0.6, min(1.8, ratio))
    return round(recent['bid'] * ratio, 1)

records = []
for pool, is_drafted in [(drafted_pool, True), (fa_pool, False)]:
    for _, r in pool.iterrows():
        pid = r.get('PlayerID')
        use_pts = float(r['use_points'])
        anchor = anchor_price_for(pid, use_pts)
        records.append({
            'id': pid, 'player': r['Player'], 'team': r.get('Team', ''), 'pos': str(r.get('Pos', '')),
            'proj_points': round(use_pts, 1),
            'v2_points': (round(float(r['v2_Points']), 1) if is_drafted and pd.notna(r.get('v2_Points')) else None),
            'is_drafted_2627': bool(is_drafted),
            'drafted_by_2627': (r['Manager'] if is_drafted else None),
            'drafted_bid_2627': (int(r['Bid']) if is_drafted else None),
            'anchor_price': anchor,
            'history': hist_lookup.get(pid, []),
            'traits': traits_for(r),
            'n_managers_targeted_history': int(r['n_managers_targeted_history']),
        })

print('Player pool records:', len(records))

bundle = {
    'hedonic_fits': hedonic_fits,
    'manager_profiles': manager_profiles,
    'historical_price_lookup_coverage': len(hist_lookup),
    'real_stats_lookup': real_stats_lookup,
    'real_stats_coverage': len(real_stats_lookup),
    'players': records,
}
with open('app_data_bundle.json', 'w') as f:
    json.dump(bundle, f, ensure_ascii=False)
import os
print('Wrote app_data_bundle.json,', os.path.getsize('app_data_bundle.json') / 1024, 'KB')
