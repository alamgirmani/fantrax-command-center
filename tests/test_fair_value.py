"""Historical market-pricing reads in kbp.analytics.fair_value, run against small synthetic reference files."""

import pytest

from kbp.ingest import loaders


def _write(path, header, rows):
    path.write_text("\n".join([",".join(header), *(",".join(map(str, r)) for r in rows)]) + "\n", encoding="utf-8")


@pytest.fixture
def ref(tmp_path, monkeypatch):
    monkeypatch.setattr(loaders, "REFERENCE", tmp_path)
    return tmp_path
