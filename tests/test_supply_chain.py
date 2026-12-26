"""What this repo runs is what was looked at: actions by commit, packages by hash."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_workflows_name_actions_by_commit():
    """A tag can be moved to other code; a commit cannot. The tag stands beside it for a person and for Dependabot."""
    uses = [
        (f.name, line.strip())
        for f in (ROOT / ".github" / "workflows").glob("*.yml")
        for line in f.read_text(encoding="utf-8").splitlines()
        if re.search(r"^\s*(- )?uses:", line)
    ]
    assert uses and [u for u in uses if not re.search(r"@[0-9a-f]{40} # v\d+$", u[1])] == []


def test_every_locked_package_has_its_hashes():
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    packages = re.split(r"\n(?=[A-Za-z0-9])", lock.split("requirements.lock\n", 1)[1])
    assert len(packages) > 50 and [p.split()[0] for p in packages if "--hash=sha256:" not in p] == []
