"""
build_bias_map_live.py — builds tab_bias.html, the LIVE-computed replacement
for the old static, upload-based Bias Map (added 2026-09-03).

The user's ask, verbatim: "I don't see much use for static content there
like 'projections mean Pontifex and Feviquick are clearly ahead of the
pack', those statements have no meaning in live season. I would like you to
really tell me what I can't see or what I am missing. Find real patterns
and intentions. This can happen when the live data becomes the source and
bias map becomes part of the acyclic graph."

What changed: the old tab_bias.html (still on disk, no longer built or
linked from anywhere — see the note at the bottom of this docstring) was
preseason archetype prose plus a static projected-win% chart, refreshed by
hand. This page has NO hand-typed verdicts and NO upload UI. Every card
below is a PURE FUNCTION of live-season-state.json + manager_profiles_v2.json
(the preseason archetype/bias profiles), computed fresh on every rebuild —
same build model as build_swot_behavior.py / build_player_movement.py /
build_fairvalue_efficiency.py / build_player_intelligence.py, joining them
as the 5th tab in that "rebuild together whenever live-season-state.json
changes" group.

The page's actual thesis (not a bolt-on card): each manager's PRESEASON
ARCHETYPE LABEL is a hypothesis, and every section here tests a different
piece of it against what that manager is actually doing this season —
waiver/trade pace, drop discipline, reactive pickups, bid-loss patterns,
live vs. projected trajectory, and two new checks (bid timing by season
stage, and value-tier composition vs. what the label implies). A handful of
sections are genuinely new pattern-finding rather than archetype-testing
(copycat watch, trade behavior) — flagged as such, and honestly caveated
where the signal is speculative or the sample is still small.

Superseded, left on disk untouched (this project's standing convention —
never delete, just stop calling):
  - build_bias_map.py / bias_map.html — the ORIGINAL standalone preseason
    tool (its own full HTML doc, own theme system, never wired into the
    command-center shell's build). Was already dead before this round.
  - tab_bias.html's PREVIOUS content (the static preseason-archetype +
    threat-chart fragment, built by hand rather than by any script on
    disk) — this file now overwrites that path with the live version below,
    reusing the same tab_bias.html / #tab-bias / initTab_bias id so the
    command-center's nav wiring doesn't need to change. build_historical_page.py
    no longer includes a Bias Map fragment at all (it moved to the live
    shell) — see that file's own updated NAV list.
"""
import os
import live_pipeline as lp
import build_live_state as bls
from render_utils import esc, fmt1, money, dpp, eu_row

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))

# Keyword hints for "does this manager's ARCHETYPE LABEL make a churn-
# frequency claim at all" — same idea as build_swot_behavior.py's HOT_HINTS/
# COLD_HINTS (kept as an independent local copy, same convention every
# builder file already uses for esc/fmt1/money — no shared helper module),
# extended to match manager_profiles_v2.json's real archetype text (the
# behavior-table on SWOT was checking against the OLD bias_data.json
# archetype strings; this page uses the richer v2 labels directly, per the
# user's brief).
#
# IMPORTANT: whole distinctive words/phrases only. A naive substring hint
# already produced one false positive this round — 'Star' silently matched
# inside Building Contrect's "Fast Start" in engine_archetype_mismatch()
# (live_pipeline.py) before being caught by inspecting real output. Verify
# any new hint against every real label below before adding it.
BIAS_HOT_HINTS = ['Churn', 'Wizard', 'Volume', 'Compulsive', 'Explosive', 'Fast Start', 'Loss-Chaser', 'Action-Bias']
BIAS_COLD_HINTS = ['Ghost', 'Passive', 'Rare', 'Quietly', 'Risk-Averse', 'Status-Quo']



def you_tag(name):
    return ' (you)' if name == lp.USER_MGR else ''


def short_archetype(label, n=60):
    if not label:
        return '&mdash;'
    label = esc(label)
    return label if len(label) <= n else label[:n].rsplit(' ', 1)[0] + '&hellip;'


# ---------------------------------------------------------------------------
# per-manager verdict helpers (thin wrappers around live_pipeline output —
# the actual computation lives there; this is presentation logic only)
# ---------------------------------------------------------------------------

def pace_archetype_verdict(pace_row, archetype_label):
    """Tests the archetype label's IMPLIED churn frequency (if it makes one
    at all) against this manager's live waiver pace vs. their own 2-season
    historical average, prorated by elapsed gameweeks (waiver_pace_table,
    already computed). Returns {tag, label, detail} — detail always carries
    the real ratio, per the user's brief: 'labeled Churner, running at 0.4x
    historical pace' rather than a bare adjective."""
    label = archetype_label or ''
    expects_hot = any(h.lower() in label.lower() for h in BIAS_HOT_HINTS)
    expects_cold = any(h.lower() in label.lower() for h in BIAS_COLD_HINTS)
    expected = pace_row.get('expected')
    live = pace_row['liveWaiver']
    ratio = (live / expected) if expected else None

    if not expects_hot and not expects_cold:
        return {'tag': 'no-signal', 'label': 'no clear pace signal in this label',
                'detail': "This archetype doesn't make a churn-frequency claim to test against live waiver pace — see the other sections below for what it DOES imply."}
    if ratio is None:
        return {'tag': 'early', 'label': 'too early to say',
                'detail': 'No usable historical waiver baseline for this manager yet.'}
    if expects_hot and ratio >= 1.0:
        return {'tag': 'holding', 'label': 'archetype holding',
                'detail': f'Labeled a high-churn archetype — running at {ratio:.1f}&times; their own historical waiver pace so far, which matches.'}
    if expects_cold and ratio <= 0.6:
        return {'tag': 'holding', 'label': 'archetype holding',
                'detail': f'Labeled a low-churn archetype — running at {ratio:.1f}&times; their own historical pace, quieter than the league, which matches.'}
    if expects_hot and ratio < 0.5:
        return {'tag': 'diverging', 'label': 'diverging &mdash; quieter than usual',
                'detail': f'Labeled a high-churn archetype, but only running at {ratio:.1f}&times; their own historical pace so far.'}
    if expects_cold and ratio > 1.5:
        return {'tag': 'diverging', 'label': 'diverging &mdash; busier than usual',
                'detail': f'Labeled a low-churn archetype, but running at {ratio:.1f}&times; their own historical pace &mdash; well above their own history.'}
    return {'tag': 'mixed', 'label': 'partial match',
            'detail': f'Running at {ratio:.1f}&times; historical pace &mdash; not a clean confirm or diverge yet.'}


PACE_VERDICT_COLOR = {
    'holding': 'var(--status-good)', 'diverging': 'var(--status-critical)',
    'mixed': 'var(--text-secondary)', 'no-signal': 'var(--text-muted)', 'early': 'var(--text-muted)',
}


def most_lost_to(misses):
    """From a manager's failed_bid_summary misses list, tally how often each
    winner beat them and return (rival, count, total_misses_with_a_winner)
    if any rival shows up 2+ times (a real 'consistently losing to the same
    rival' tell), else None."""
    from collections import Counter
    winners = [m['wonBy'] for m in misses if m.get('wonBy')]
    if not winners:
        return None
    c = Counter(winners)
    rival, count = c.most_common(1)[0]
    if count < 2:
        return None
    return rival, count, len(winners)


# ---------------------------------------------------------------------------
# headline findings — cross-manager scan for the sharpest concrete findings
# this rebuild, same spirit as build_swot_behavior's dynamic bullets but
# league-wide rather than Emperors-United-only, since Bias Map's whole job
# is judging EVERY manager, not just the user's own team.
# ---------------------------------------------------------------------------

def build_headline_findings(pace_rows, profiles, blended, drop_summary, reactive_rows, misses_summary, engine_mismatches, schedule_luck=None):
    bullets = []

    # --- real schedule luck outlier (added 2026-09-03) — a manager whose
    # actual W-D-L diverges hardest from what an all-play-all read of their
    # own real FPts would predict, in either direction. This is exactly the
    # "what a manager's raw stats don't show" pattern Bias Map exists for. ---
    if schedule_luck:
        candidates = [r for r in schedule_luck if r['manager'] != lp.USER_MGR]
        if candidates:
            top_luck = max(candidates, key=lambda r: abs(r['luckPts']))
            if abs(top_luck['luckPts']) >= 1.5:
                if top_luck['luckPts'] > 0:
                    bullets.append(f"<b>{esc(top_luck['manager'])}</b> is {top_luck['w']}-{top_luck['d']}-{top_luck['l']} in real head-to-head but their own FPts output only supports an expected {fmt1(top_luck['expWins'])} wins against the full field &mdash; winning matchups their scoring doesn't back up yet.")
                else:
                    bullets.append(f"<b>{esc(top_luck['manager'])}</b> is only {top_luck['w']}-{top_luck['d']}-{top_luck['l']} despite FPts output that would predict {fmt1(top_luck['expWins'])} wins against the full field &mdash; the unluckiest schedule in the league so far, real production not yet showing in the record.")

    # --- biggest archetype divergence (busier-than-labeled is the more
    # interesting/exploitable case -- a manager acting against a passive
    # label is a real behavior change worth watching) ---
    diverging = []
    for row in pace_rows:
        m = row['manager']
        if m == lp.USER_MGR:
            continue
        v = pace_archetype_verdict(row, profiles.get(m, {}).get('archetype'))
        if v['tag'] == 'diverging' and row.get('expected'):
            ratio = row['liveWaiver'] / row['expected']
            diverging.append((ratio if 'busier' in v['label'] else -ratio, m, v, ratio))
    if diverging:
        diverging.sort(key=lambda t: -abs(t[0]))
        _, m, v, ratio = diverging[0]
        arch = profiles.get(m, {}).get('archetype', '')
        bullets.append(f"<b>{esc(m)}</b> is behaving against type: labeled &ldquo;{short_archetype(arch, 45)}&rdquo;, but running waiver activity at {ratio:.1f}&times; their own historical early-season pace &mdash; {v['label'].split('&mdash;')[-1].strip() if '&mdash;' in v['label'] else v['label']}.")

    # --- cleanest archetype confirmation (a manager doing EXACTLY what
    # their label says, in the most extreme way -- useful because it means
    # the label is safe to bank on for baiting them) ---
    holding = [(row, profiles.get(row['manager'], {}).get('archetype', '')) for row in pace_rows
               if row['manager'] != lp.USER_MGR]
    zero_ghost = next((row for row, arch in holding if row['liveWaiver'] == 0 and 'ghost' in arch.lower()), None)
    if zero_ghost:
        bullets.append(f"<b>{esc(zero_ghost['manager'])}</b> has made zero waiver claims all season &mdash; the cleanest archetype confirmation on the board for a manager labeled &ldquo;Ghost Manager.&rdquo;")

    # --- live vs. projected trajectory outlier (biggest overperform) ---
    if blended:
        rivals = [r for r in blended if r['team'] != lp.USER_MGR and r.get('liveRank')]
        if rivals:
            best = min(rivals, key=lambda r: r['liveRank'] - r['projRank'])
            gap = best['projRank'] - best['liveRank']
            if gap >= 3:
                article = 'an' if str(gap).startswith(('8', '11', '18')) else 'a'
                bullets.append(f"<b>{esc(best['team'])}</b> projected {best['projRank']}{_ord(best['projRank'])} of 10 preseason, sits {best['liveRank']}{_ord(best['liveRank'])} live &mdash; {article} {gap}-spot jump this early is worth tracking as a real trajectory change, not just small-sample noise.")
            worst = max(rivals, key=lambda r: r['liveRank'] - r['projRank'])
            wgap = worst['liveRank'] - worst['projRank']
            if wgap >= 3:
                bullets.append(f"<b>{esc(worst['team'])}</b> projected {worst['projRank']}{_ord(worst['projRank'])} preseason, sits {worst['liveRank']}{_ord(worst['liveRank'])} live &mdash; the earliest sign a preseason &ldquo;favorite&rdquo; or &ldquo;safe mid-table&rdquo; tag might not hold this year.")

    # --- biggest reactive-pickup premium paid league-wide ---
    if reactive_rows:
        top = reactive_rows[0]
        bullets.append(f"<b>{esc(top['manager'])}</b> paid {money(top['bid'])} for {esc(top['name'])} after {top['gapPts']} pts were ALREADY on the board before the claim &mdash; the single biggest known-production premium paid by anyone this season so far.")

    # --- repeat bid-loss rival (a real, actionable tell) ---
    for m, d in (misses_summary or {}).items():
        mlt = most_lost_to(d['misses'])
        if mlt:
            rival, count, total = mlt
            bullets.append(f"<b>{esc(m)}</b> has lost {count} of {total} contested bid(s) specifically to <b>{esc(rival)}</b> so far &mdash; a repeat pattern, not a coincidence yet, but worth watching.")
            break  # one is enough for the headline strip; the full pattern is in the bid-loss card

    # --- engine/archetype mismatch ---
    for m, res in (engine_mismatches or {}).items():
        if m == lp.USER_MGR or not res or res.get('flag') != 'mismatch':
            continue
        arch = profiles.get(m, {}).get('archetype', '')
        bullets.append(f"<b>{esc(m)}</b>'s live points don't match their label: &ldquo;{short_archetype(arch, 40)}&rdquo;, but {res['premiumShare']:.0f}% of their production is Premium-tier this season. {res['note'].split('. ')[-1] if '. ' in res['note'] else ''}")
        break

    return bullets[:6]


def _ord(n):
    if 10 <= n % 100 <= 20:
        return 'th'
    return {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')


# ---------------------------------------------------------------------------
# section builders
# ---------------------------------------------------------------------------

def build_intro(state):
    weeks_loaded = ', '.join(state['meta']['weeks_loaded']) or 'none yet'
    return f"""
<div class="card">
  <h2>Bias Map is now live &mdash; testing archetypes, not restating projections</h2>
  <p class="card-sub">This page used to be static preseason prose about the projection model's title favorites that meant less every week the season ran. It's rebuilt: every card below is a pure function of {esc(weeks_loaded)}'s live state plus each manager's preseason archetype label (<code>manager_profiles_v2.json</code>) &mdash; nothing hand-typed, nothing that can go stale, all recomputed on every rebuild. The archetype label is treated as a HYPOTHESIS from before a ball was kicked, tested here against what each manager is actually doing this season. {esc(lp.USER_MGR)} through {esc(weeks_loaded)}, {state['meta']['elapsed_gw']} gameweek(s) elapsed &mdash; every verdict below says plainly when the sample is still too small to trust, rather than overclaiming off one or two weeks.</p>
</div>
"""


def build_headline_card(bullets):
    if not bullets:
        return ''
    lis = ''.join(f'<li>{b}</li>' for b in bullets)
    return f"""
<div class="card bias-headline-card">
  <h2>This week's sharpest findings</h2>
  <p class="card-sub">Auto-scanned across all 10 managers every rebuild &mdash; the biggest archetype breaks, trajectory swings, and repeat patterns on record right now. Nothing here is hand-picked; it's whatever scores highest on each check below.</p>
  <ul>{lis}</ul>
</div>
"""


def build_scorecard(pace_rows, profiles, blended_by_team, drop_summary, engine_mismatches):
    blended_by_team = blended_by_team or {}
    rows_html = []
    for row in pace_rows:
        m = row['manager']
        arch = profiles.get(m, {}).get('archetype', '')
        pv = pace_archetype_verdict(row, arch)
        d = drop_summary.get(m, {'numDrops': 0, 'numAdds': 0, 'regretDrops': []})
        dv, _ = lp.manager_verdict(d, 0)  # cold-hold count folded in separately below, on the dossier card
        b = blended_by_team.get(m)
        traj = '&mdash;'
        if b and b.get('liveRank'):
            delta = b['projRank'] - b['liveRank']
            traj = f"{'&#9650;' if delta > 0 else ('&#9660;' if delta < 0 else '&#9679;')} live {b['liveRank']} vs. proj {b['projRank']}"
        em = engine_mismatches.get(m)
        em_flag = em['flag'] if em else 'no live data yet'
        rows_html.append(
            f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td>'
            f'<td style="font-size:11.5px;color:var(--text-secondary);" title="{esc(arch)}">{short_archetype(arch)}</td>'
            f'<td><span style="color:{PACE_VERDICT_COLOR.get(pv["tag"], "var(--text-secondary)")};font-weight:700;" title="{esc(pv["detail"].replace("&times;","x"))}">{pv["label"]}</span></td>'
            f'<td><span style="color:{lp.VERDICT_COLOR.get(dv, "var(--text-secondary)")};font-weight:600;">{esc(dv)}</span></td>'
            f'<td style="font-size:12px;">{traj}</td>'
            f'<td style="font-size:11.5px;color:var(--text-secondary);">{esc(em_flag)}</td></tr>'
        )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th>Archetype (preseason)</th>'
        '<th>Pace vs. archetype</th><th>Drop personality</th><th>Live vs. proj.</th><th>Engine vs. archetype</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Archetype scorecard &mdash; all 10 managers</h2>
  <p class="card-sub">One row per manager, every column computed fresh this rebuild. Hover a pace verdict for the exact ratio; hover an archetype for the full label. Full detail on each axis is in the cards below.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_drop_personality_card(drop_summary, watch):
    cold_by_mgr = {}
    for r in watch.get('rows', []):
        cold_by_mgr[r['owner']] = cold_by_mgr.get(r['owner'], 0) + 1

    rows_html = []
    for m in lp.MGR_ORDER:
        d = drop_summary.get(m, {'numDrops': 0, 'totalHeldPts': 0.0, 'totalPostDropPts': 0.0,
                                   'avgPostDropPts': None, 'regretDrops': [], 'numAdds': 0, 'totalAddedPts': 0.0})
        cold = cold_by_mgr.get(m, 0)
        verdict, note = lp.manager_verdict(d, cold)
        color = lp.VERDICT_COLOR.get(verdict, 'var(--text-secondary)')
        worst = d['regretDrops'][0] if d['regretDrops'] else None
        worst_str = f"{esc(worst['name'])} &mdash; {worst['postPts']} pts after leaving" if worst else '&mdash;'
        rows_html.append(
            f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td>'
            f'<td><span style="color:{color};font-weight:700;" title="{esc(note)}">{esc(verdict)}</span></td>'
            f'<td class="num">{d["numDrops"]}</td><td class="num">{fmt1(d["totalPostDropPts"])}</td>'
            f'<td style="font-size:11.5px;color:var(--text-secondary);">{worst_str}</td></tr>'
        )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th>Verdict</th>'
        '<th class="num">Drops</th><th class="num">Regret (pts after drop)</th><th>Worst single cut</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Drop-pattern personality &mdash; a real bait signal</h2>
  <p class="card-sub">Reuses Player Movement's drop-discipline verdicts (Impatient cutter / Clean cutter / Sunk-cost risk / Passive / Barely churns) &mdash; a manager who churns fast and regrets it is bait-able: their own history says they'll likely cut again after a quiet week, so a cheap buy-back is often one bad gameweek away. "Cold holds" = currently-rostered players who clear all of the holding-too-long watch's bars: real money paid, trending down, AND already out-produced by the best free agent sitting at their position right now &mdash; not just "trending down" on its own. Needs 3+ loaded gameweeks to activate; shows 0 for everyone until then.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_reactive_card(reactive_rows):
    if not reactive_rows:
        return (
            '<div class="card"><h2>Reactive-pickup tendency</h2>'
            '<p class="card-sub">No claim so far has followed a meaningful free-agent hot streak from the player it picked up.</p></div>'
        )
    body = ''.join(
        f'<tr{eu_row(r["manager"])}><td>{esc(r["manager"])}{you_tag(r["manager"])}</td>'
        f'<td>{esc(r["name"])}</td><td>{esc(r["pos"])}</td><td class="num">{money(r["bid"])}</td>'
        f'<td class="num">{fmt1(r["gapPts"])}</td>'
        f'<td>{esc(r["droppedBy"]) if r["droppedBy"] else "Never drafted"}</td></tr>'
        for r in reactive_rows[:15]
    )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th>Player</th><th>Pos</th>'
        '<th class="num">Bid</th><th class="num">Pts already banked before claim</th><th>Originally dropped by</th></tr></thead>'
        f'<tbody>{body}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Reactive-pickup tendency &mdash; who pays for proven production</h2>
  <p class="card-sub">Who chases a result that was already visible before they claimed it, and what they paid for it in real dollars. The flip side of a hidden gem: fully knowable at claim time, not hindsight (production happened strictly BEFORE the claim's own gameweek). Not automatically a mistake &mdash; but a manager who does this repeatedly is one who can be out-scouted, not just outbid. Sorted worst first, league-wide.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_bidloss_card(misses_summary):
    if not misses_summary:
        return (
            '<div class="card"><h2>Bid-loss pattern</h2>'
            '<p class="card-sub">No failed waiver claims on record yet.</p></div>'
        )
    rows_html = []
    for m, d in sorted(misses_summary.items(), key=lambda kv: -kv[1]['totalBidOnMisses']):
        mlt = most_lost_to(d['misses'])
        if mlt:
            rival, count, total = mlt
            tell = f'{count} of {total} losses to <b>{esc(rival)}</b> &mdash; a real tell'
        else:
            tell = 'no repeat rival yet' if d['misses'] else '&mdash;'
        rows_html.append(
            f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td><td class="num">{d["numMisses"]}</td>'
            f'<td class="num">{money(d["totalBidOnMisses"])}</td><td style="font-size:12px;">{tell}</td></tr>'
        )
    for m in lp.MGR_ORDER:
        if m not in misses_summary:
            rows_html.append(f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td><td class="num">0</td><td class="num">$0</td><td style="font-size:12px;color:var(--text-muted);">no misses on record</td></tr>')
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Misses</th>'
        '<th class="num">$ bid on losses</th><th>Pattern</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Bid-loss pattern &mdash; who keeps losing, and to whom</h2>
  <p class="card-sub">Failed waiver claims (Fantrax marks these with a blank Gameweek). "A real tell" fires only once a manager has lost 2+ contested bids to the SAME rival &mdash; consistently losing to one specific manager is knowable and actionable (they'll likely keep bidding that manager up, or that manager will keep beating them to the same type of player); a single loss to a different rival each time isn't a pattern yet.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_trajectory_card(blended):
    if not blended:
        return (
            '<div class="card"><h2>Live vs. projected trajectory</h2>'
            '<p class="card-sub">No live standings loaded yet.</p></div>'
        )
    rows = sorted(blended, key=lambda r: r['blendedRank'])
    rows_html = ''.join(
        f'<tr{eu_row(r["team"])}><td>{esc(r["team"])}{you_tag(r["team"])}</td>'
        f'<td class="num" style="font-weight:600;">{r["blendedPos"]}</td>'
        f'<td class="num">{r["projRank"]}</td><td class="num">{r["liveRank"] if r["liveRank"] else "&mdash;"}</td>'
        f'<td>{"&#9650; overperforming proj." if (r["liveRank"] and r["liveRank"] < r["projRank"]) else ("&#9660; underperforming proj." if (r["liveRank"] and r["liveRank"] > r["projRank"]) else "on pace")}</td></tr>'
        for r in rows
    )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th>'
        f'<th class="num" title="(K&#183;proj_rank + elapsed_GW&#183;live_rank)/(K+elapsed_GW), K={lp.TEAM_RANK_SHRINKAGE_GW} &#8212; same blend SWOT uses">Blended rank</th>'
        '<th class="num">Proj. rank</th><th class="num">Live rank</th><th>Read</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Live vs. projected trajectory</h2>
  <p class="card-sub">Replaces the old static "who's the clear preseason favorite" framing with an actual current answer, updated every rebuild. Same blended-rank model as the SWOT tab (K={lp.TEAM_RANK_SHRINKAGE_GW} shrinkage toward live standings as gameweeks accumulate &mdash; live output now dominates almost immediately, projections kept only as a reference column) &mdash; the single canonical copy of this table lives on SWOT; this is the same numbers, sorted for a league-wide read rather than an Emperors-United-centric one.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_schedule_luck_card(schedule_luck):
    """Real head-to-head schedule luck (added 2026-09-03, real matchup data
    for the first time — see live_pipeline.real_schedule_luck's docstring).
    Exactly the kind of thing Bias Map exists to surface: a manager's real
    W-D-L record can diverge from what their own FPts output "should" have
    earned against the full field, and that gap is invisible on the raw
    standings table or FPts totals alone."""
    if not schedule_luck:
        return ''
    rows = sorted(schedule_luck, key=lambda r: r['luckPts'], reverse=True)
    rows_html = ''.join(
        f'<tr{eu_row(r["manager"])}><td>{esc(r["manager"])}{you_tag(r["manager"])}</td>'
        f'<td class="num">{r["w"]}-{r["d"]}-{r["l"]}</td>'
        f'<td class="num">{fmt1(r["expWins"])}</td>'
        f'<td class="num" style="font-weight:700;color:{"var(--status-good)" if r["luckPts"] > 0 else ("var(--status-critical)" if r["luckPts"] < 0 else "var(--text-secondary)")};">'
        f'{"+" if r["luckPts"] > 0 else ""}{fmt1(r["luckPts"])}</td></tr>'
        for r in rows
    )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Actual W-D-L</th>'
        '<th class="num" title="All-play-all win-equivalent off the same real weekly FPts, summed across weeks">Expected wins</th>'
        '<th class="num">Luck (league pts)</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Real schedule luck &mdash; who's winning despite their numbers</h2>
  <p class="card-sub">New as of this week: the plain Standings export now carries real Away/Home matchup pairs, so genuine head-to-head luck is finally computable instead of approximated. A manager consistently beating their expected record is either getting soft matchups or timing their peaks well &mdash; either way, their real W-D-L is winning them more of the league than their FPts output alone would. The reverse (outscoring the expectation but under .500) is the manager to trade with, not fear &mdash; their output is real even if the standings don't show it yet.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_bid_timing_card(state, players):
    rows_html = []
    any_ready = False
    for m in lp.MGR_ORDER:
        prof = lp.manager_bid_timing_profile(m, state['claim_pairs'], state['player_weeks'])
        if prof['readyForVerdict']:
            any_ready = True
        early = prof['byBucket'].get('early (GW1-9)', {})
        rows_html.append(
            f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td>'
            f'<td class="num">{early.get("n", 0)}</td>'
            f'<td class="num">{dpp(early.get("dollarsPerPt"))}</td>'
            f'<td style="font-size:12px;">{esc(prof["verdict"])}</td>'
            f'<td style="font-size:11.5px;color:var(--text-secondary);">{prof["note"]}</td></tr>'
        )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Early-window claims</th>'
        '<th class="num">Early $/pt (own)</th><th>Verdict</th><th>Detail</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )
    disclaimer = (
        '' if any_ready else
        '<p style="font-size:12px;color:var(--status-warning,#b45309);margin:0 0 10px;"><b>Small sample, honestly disclosed:</b> nobody has 5+ PRICED early-window claims yet (most GW1-2 claims are &ldquo;for&rdquo; a gameweek whose live stats haven&rsquo;t loaded, so points_since_acquisition correctly reports 0 for now) &mdash; every verdict below reads &ldquo;insufficient data&rdquo; this week by design, not by bug. This sharpens fast: check back after GW2-3 stats land.</p>'
    )
    return f"""
<div class="card">
  <h2>Early-season bid timing &mdash; who pays the panic tax</h2>
  <p class="card-sub">The league's own 2-season history proves an early-window (GW1-9) waiver dollar buys far fewer points than the same dollar spent late &mdash; this is the per-manager version of that check: THIS manager's own early-window $/pt vs. the league's historical early baseline. Flags whether a specific manager is the one paying that tax, or is patient by comparison.</p>
  {disclaimer}
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_engine_mismatch_card(engine_mismatches, profiles):
    rows_html = []
    for m in lp.MGR_ORDER:
        res = engine_mismatches.get(m)
        if not res:
            rows_html.append(f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td><td colspan="3" style="color:var(--text-muted);font-size:12px;">No live engine data yet.</td></tr>')
            continue
        color = 'var(--status-critical)' if res['flag'] == 'mismatch' else ('var(--text-muted)' if 'untested' in res['flag'] else 'var(--status-good)')
        rows_html.append(
            f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td>'
            f'<td class="num">{res["premiumShare"]:.0f}%</td>'
            f'<td><span style="color:{color};font-weight:700;">{esc(res["flag"])}</span></td>'
            f'<td style="font-size:11.5px;color:var(--text-secondary);">{res["note"]}</td></tr>'
        )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th><th class="num">Premium-tier share of live pts</th>'
        '<th>Flag</th><th>Note</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Engine vs. archetype &mdash; does the label match what's actually producing?</h2>
  <p class="card-sub">Cross-checks each manager's real live value-tier composition (Player Intelligence's Manager Engines: Premium/Mid/Value/Waiver-Trade share of live points) against what their preseason archetype label implies. A "big-spender" label whose real engine is cheap waiver finds, or a "waiver wizard" label riding a Premium pick, is a genuine finding &mdash; either the label's wrong, or the manager is playing against type this season. Deliberately a simple keyword heuristic against a small (10-label) set, not a fitted model &mdash; a label with no clear spend-tier claim is honestly reported as untested, not stretched into a false read.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


# "Copycat watch" cut outright 2026-09-17 -- user's call, "doesn't hold up
# for me". Different from this project's usual "never delete, just stop
# calling" convention: that convention is for refactor-orphaned code whose
# underlying analysis is still valid. Here the user judged the underlying
# ANALYSIS invalid, not just misplaced -- the same "cut outright" precedent
# already used for SWOT's build_behavior_table() (2026-09-10, a genuinely
# diverging duplicate). Function removed entirely; do not silently bring
# this back.


def build_category_leak_card(state, players):
    """Added 2026-09-17, direct answer to 'something deeper, not visible on
    surface level' -- rolls up two category-level scoring leaks (discipline
    cards, clean-sheet equity split by GK vs. outfield-defender) that sit
    buried inside the per-category breakdown and are never surfaced as a
    manager-level pattern anywhere else on the app. Diagnostic only; the
    matching fix (cross-referencing a leaking manager's weak axis against
    real available free agents) lives on Player Intelligence's
    consolidated suggestions card instead -- this project's "one canonical
    home per computation" split between diagnosis and fix."""
    disc = {r['manager']: r for r in lp.discipline_leak_summary(state, players)}
    cs = {r['manager']: r for r in lp.clean_sheet_equity_summary(state)}
    if not disc or not cs:
        return (
            '<div class="card"><h2>Category leak scorecard &mdash; discipline &amp; clean sheets</h2>'
            '<p class="card-sub">Not enough standings data loaded yet.</p></div>'
        )
    rows_html = []
    for m in lp.MGR_ORDER:
        d, c = disc.get(m), cs.get(m)
        if not d or not c:
            continue
        d_color = 'var(--status-critical)' if d['leak'] else 'var(--text-secondary)'
        c_color = 'var(--status-critical)' if c['leak'] else 'var(--text-secondary)'
        rate_str = f"{d['cardsPer100Gp']:.1f}" if d['cardsPer100Gp'] is not None else '&mdash;'
        rows_html.append(
            f'<tr{eu_row(m)}><td>{esc(m)}{you_tag(m)}</td>'
            f'<td class="num" style="color:{d_color};">{d["ptsLost"]:.1f}</td>'
            f'<td class="num">{d["ycCount"]:.0f}/{d["rcCount"]:.0f}/{d["sycCount"]:.0f}</td>'
            f'<td class="num">{rate_str}</td>'
            f'<td class="num">{c["gkCsPts"]:.1f}</td>'
            f'<td class="num">{c["ofCsPts"]:.1f}</td>'
            f'<td class="num" style="color:{c_color};">{c["totalCsPts"]:.1f}</td></tr>'
        )
    table = (
        '<table class="data-table"><thead><tr><th>Manager</th>'
        '<th class="num">Pts lost to cards</th><th class="num">YC/RC/SYC</th>'
        '<th class="num">Cards/100 GP</th><th class="num">GK-CS pts</th>'
        '<th class="num">OF-CS pts</th><th class="num">Total CS pts</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Category leak scorecard &mdash; discipline &amp; clean sheets</h2>
  <p class="card-sub">Two category-level leaks, buried inside the per-category breakdown, rolled up per manager. <b>Discipline:</b> real points lost to YC/RC/SYC this league's scoring rulebook (RC=-7, YC=-2 at every position) actually charges &mdash; a red pts-lost figure marks the 3 worst leakers. <b>Clean sheets:</b> GK-position CS (worth 8) and outfield-defender CS (worth 7) are scored as two SEPARATE categories in this league &mdash; easy to read as one number but a real gap can hide on just one axis while the total looks fine. Red total marks a manager in the bottom 3 on either the GK or the OF axis alone, not just the combined total.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


def build_trade_card(state):
    events = state.get('trade_events') or []
    if not events:
        return (
            '<div class="card"><h2>Trade behavior</h2>'
            '<p class="card-sub">No trades executed yet this season &mdash; nothing to analyze. This section activates automatically (no rebuild logic needed) the moment a real trade lands, using the same asset-timeline machinery Player Movement already has for waiver churn. An honest placeholder beats a fabricated signal.</p></div>'
        )
    # Not yet exercised against a real trade this season -- kept intentionally
    # simple (count + teams involved) rather than over-building a feature
    # against zero real examples. Extend once real trade data exists to see
    # what's actually worth showing.
    rows_html = ''.join(
        f"<tr><td>{esc(e.get('dt'))}</td><td>{esc(' &harr; '.join(e.get('teams', [])))}</td>"
        f"<td>{len(e.get('assets', []))} asset(s)</td></tr>"
        for e in events
    )
    table = (
        '<table class="data-table"><thead><tr><th>Date</th><th>Teams</th><th>Assets</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table>'
    )
    return f"""
<div class="card">
  <h2>Trade behavior</h2>
  <p class="card-sub">{len(events)} trade(s) on record this season.</p>
  <div style="overflow-x:auto;">{table}</div>
</div>
"""


SHELL_EXTRA_CSS = """
#tab-bias .bias-headline-card ul { margin: 0; padding-left: 18px; }
#tab-bias .bias-headline-card li { font-size: 13px; line-height: 1.6; margin-bottom: 8px; }
#tab-bias .bias-headline-card li:last-child { margin-bottom: 0; }
"""


def build_page(state_path=os.path.join(FANTRAX_DIR, 'live-season-state.json')):
    import json as _json
    state = lp.load_state(json_path=state_path) if os.path.exists(state_path) else lp.build_empty_state()

    players_orig = lp.build_players_index()
    players = lp.build_players_index()
    lp.apply_ownership_updates(players, state['claim_pairs'], state.get('trade_events'))
    lp.refresh_positions_from_live_stats(players, state.get('player_weeks'))

    with open(os.path.join(FANTRAX_DIR, 'manager_profiles_v2.json')) as f:
        profiles = _json.load(f)

    from build_live_state import _load_mgr_txn
    mgr_txn = _load_mgr_txn()
    pace_rows = lp.waiver_pace_table(state['claim_pairs'], state['trade_events'], state['standings_weeks'], mgr_txn)

    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    elapsed_gw = state['meta']['elapsed_gw']
    live_standings = lp.live_standings_with_real_rank(state['standings_weeks'], state.get('matchups', {})) if state['standings_weeks'] else {}
    blended = lp.blended_team_ranks(lp.PROJECTED, live_standings, elapsed_gw) if elapsed_gw else []
    blended_by_team = {r['team']: r for r in blended}

    timeline = lp.build_asset_timeline(state, players_orig, players)
    drop_summary = lp.drop_pattern_summary(timeline)
    reactive_rows = lp.reactive_pickup_watch(timeline, state['player_weeks'])
    misses_summary = lp.failed_bid_summary(state.get('failed_bids'), state['claim_pairs'])
    traits_result = lp.player_traits(state['player_weeks'], players)
    # Same shared replacement-level gate Player Movement uses (see
    # lp.holding_too_long_watch's docstring) -- this call site was found
    # 2026-09-09 still on the pre-fix 2-arg signature (silently stale since
    # the cost/replacement-level redesign only touched build_player_movement.py
    # at first), meaning every manager's drop-personality verdict below had
    # been computed off the old 63-false-positive cold-holds count. Fixed by
    # moving the shared implementation to live_pipeline.py so both builders
    # can only ever call the same, current version.
    replacement_fpg_by_pos = lp.replacement_fpg_by_position(bls._load_free_agents(), latest_week, players)
    watch = lp.holding_too_long_watch(timeline, traits_result, state['player_weeks'], replacement_fpg_by_pos)

    engines = lp.manager_engines(players, latest_week, player_weeks=state['player_weeks']) if latest_week else {}
    engine_mismatches = {
        m: lp.engine_archetype_mismatch(m, engines.get(m), profiles.get(m, {}).get('archetype'))
        for m in lp.MGR_ORDER
    }

    schedule_luck = lp.real_schedule_luck(state['matchups'], state['standings_weeks']) if state.get('matchups') else []

    headline_bullets = build_headline_findings(pace_rows, profiles, blended, drop_summary, reactive_rows, misses_summary, engine_mismatches, schedule_luck)

    holding_count = sum(1 for row in pace_rows for _ in [pace_archetype_verdict(row, profiles.get(row['manager'], {}).get('archetype'))] if _['tag'] == 'holding')
    diverging_count = sum(1 for row in pace_rows for _ in [pace_archetype_verdict(row, profiles.get(row['manager'], {}).get('archetype'))] if _['tag'] == 'diverging')
    mismatch_count = sum(1 for res in engine_mismatches.values() if res and res.get('flag') == 'mismatch')

    kpi_tiles = [
        {'label': 'Archetypes holding', 'value': str(holding_count), 'sub': 'of 10 managers, on pace vs. their own label'},
        {'label': 'Archetypes diverging', 'value': str(diverging_count), 'sub': 'behaving against their preseason label'},
        {'label': 'Engine/archetype mismatches', 'value': str(mismatch_count), 'sub': 'value-tier composition contradicts the label'},
        {'label': 'Trades this season', 'value': str(len(state.get('trade_events') or [])), 'sub': 'trade-behavior section activates once real data exists'},
    ]
    kpi_html = ''.join(
        f'<div class="stat-tile"><div class="tile-label">{esc(t["label"])}</div>'
        f'<div class="tile-value">{esc(t["value"])}</div><div class="tile-sub">{esc(t["sub"])}</div></div>'
        for t in kpi_tiles
    )

    weeks_loaded = ', '.join(state['meta']['weeks_loaded']) or 'none yet'
    section = f"""<style>
{SHELL_EXTRA_CSS}
</style>
<section id="tab-bias">
  <div style="font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-bottom:4px;">Bias Map &middot; live through {esc(weeks_loaded)}</div>
  <h1 style="font-size:19px;margin:0 0 10px;">Testing every manager's preseason archetype against what they're actually doing</h1>

  <div class="kpi-row">{kpi_html}</div>

  {build_headline_card(headline_bullets)}
  {build_intro(state)}
  {build_scorecard(pace_rows, profiles, blended_by_team, drop_summary, engine_mismatches)}
  {build_drop_personality_card(drop_summary, watch)}
  {build_reactive_card(reactive_rows)}
  {build_bidloss_card(misses_summary)}
  {build_trajectory_card(blended)}
  {build_schedule_luck_card(schedule_luck)}
  {build_bid_timing_card(state, players)}
  {build_engine_mismatch_card(engine_mismatches, profiles)}
  {build_category_leak_card(state, players)}
  {build_trade_card(state)}

  <p style="font-size:11.5px;color:var(--text-muted);text-align:center;margin-top:16px;">Computed by Claude from the files sent in chat &mdash; regenerated every Tuesday/Thursday (or ad hoc for trades/FA moves). No upload UI on this page by design.</p>
</section>
<script>
(function(){{
  window.initTab_bias = function(){{ /* fully static — nothing to do on activate */ }};
}})();
</script>
"""
    return section


if __name__ == '__main__':
    section = build_page()
    out_path = os.path.join(FANTRAX_DIR, 'tab_bias.html')
    with open(out_path, 'w') as f:
        f.write(section)
    print(f'Wrote {out_path}, {os.path.getsize(out_path)/1024:.1f} KB')
