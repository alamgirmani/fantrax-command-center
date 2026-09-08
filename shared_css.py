"""Tiny shared helper, split out from build_command_center.py so that module
can import fragment-builder functions from build_historical_page.py (and vice
versa) without a circular import — both now import extract_shared_css from
here instead of from each other.

2026-09-09: extract_shared_css() used to scrape the <style> block out of
live_auction_app.html — a BUILD ARTIFACT of build_live_auction_app.py, a tool
every other docstring in this project describes as "completely separate,
not part of this shell, not touched." That was true for writes but not for
reads: the live Command Center's entire design system silently depended on
that unrelated tool's output file existing and being current. Found during
an architecture review the user asked for directly. Fixed at the root:
design_system.css is now the actual canonical source (plain CSS file, no
HTML wrapper), and both build_live_auction_app.py and this function read
it directly. Neither tool reads the other's output anymore."""
import os

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))


def extract_shared_css():
    """The shared design-system CSS lives in design_system.css — the single
    source of truth every tab (live Command Center and the standalone Live
    Auction Assistant alike) reskins into. Both read this same file directly
    at build time, so it can never drift out of sync between the two."""
    with open(os.path.join(FANTRAX_DIR, 'design_system.css')) as f:
        return f.read()
