"""The stylesheet the page and the simulator share."""

from kbp.paths import DESIGN_CSS


def extract_shared_css() -> str:
    """design_system.css, the one source of every tab's look."""
    return DESIGN_CSS.read_text(encoding="utf-8")
