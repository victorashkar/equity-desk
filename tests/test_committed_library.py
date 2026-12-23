"""The data behind the screenshots and the full-library results is committed.

The README's Library screenshot searches 97,203 passages and its Graph
pictures show 2,964 filings. The passages come from data/library (the text of
the latest 10-K and 10-Q of all 100 companies); the filings are filing records
from the committed submissions lists and company facts, not filing text. Both
counts are recomputed here from files in the repository, so a fresh clone can
rebuild what the pictures show.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from equity_desk import config, memory
from equity_desk.library import SUMMARY_FILE, passage_files, read_passage_file
from equity_desk.warehouse import build

from conftest import FIXED_TODAY

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "data" / "library"
FIXTURE_FILINGS = ROOT / "data" / "extract" / "filings"
SUMMARY = json.loads((FIXTURE_FILINGS / SUMMARY_FILE).read_text())["documents"]
README = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())


@pytest.fixture(scope="module")
def library_files():
    out = {}
    for path in passage_files([LIBRARY]):
        doc, rows = read_passage_file(path)
        out[path.name] = (doc, rows)
    return out


def test_library_is_in_the_repository_and_not_ignored():
    gitignore = (ROOT / ".gitignore").read_text().split()
    assert "data/library/" not in gitignore and "data/library" not in gitignore


def test_library_holds_every_summarised_filing(library_files):
    # 100 companies, one latest 10-K and one latest 10-Q each.
    assert len(library_files) == 200
    docs = [d for d, _ in library_files.values()]
    assert {d["accession"] for d in docs} == {d["accession"] for d in SUMMARY}
    assert Counter(d["form"] for d in docs) == {"10-K": 100, "10-Q": 100}
    assert len({d["ticker"] for d in docs}) == 100
    # Each file has the passage count the summary records for its filing.
    per_file = {d["accession"]: len(rows) for d, rows in library_files.values()}
    assert per_file == {d["accession"]: d["passages"] for d in SUMMARY}
    assert sum(per_file.values()) == 97_203


def test_fixture_filings_are_the_same_files_as_in_the_library():
    fixture = sorted(FIXTURE_FILINGS.glob("*.jsonl.gz"))
    assert len(fixture) == 10
    for path in fixture:
        assert path.read_bytes() == (LIBRARY / path.name).read_bytes(), path.name


def test_warehouse_from_committed_files_has_the_readme_counts():
    """Built from the repository alone: 97,203 passages with the library,
    3,708 without it, and 2,964 filings in the memory graph either way."""
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY, library_dir=LIBRARY)
    try:
        assert con.execute("SELECT count(*) FROM raw.filing_documents").fetchone()[0] == 200
        assert con.execute("SELECT count(*) FROM raw.filing_passages").fetchone()[0] == 97_203
        # Filing records listed in the 100 submissions files (latest 40 10-K/10-Q each)...
        assert con.execute("SELECT count(*) FROM raw.filings").fetchone()[0] == 2_839
        # ...plus the older 10-Ks named by the stored facts give the graph's filings.
        m = memory.measure(con)
        assert m["nodes"]["filing"] == 2_964
        assert m["nodes"]["company"] == 100
    finally:
        con.close()


def test_fixture_only_warehouse_has_the_same_filings(wh):
    assert wh.execute("SELECT count(*) FROM raw.filing_passages").fetchone()[0] == 3_708
    assert memory.measure(wh)["nodes"]["filing"] == 2_964


def test_readme_names_the_committed_sources_of_the_counts():
    shots = README[README.index("## Screenshots"):README.index("## Problem")]
    assert "data/library" in shots
    assert "97,203 passages" in shots
    assert "2,964 filings" in shots
    assert "not committed" not in shots
