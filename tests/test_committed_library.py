"""The data behind the screenshots and the full-library results is committed.

The README's Library screenshot searched 100,206 passages: the text of the
latest 10-K and 10-Q of all 100 companies in data/library. Since then the
library also holds the Exhibit 13 (annual report) of four of those 10-Ks,
3,003 passages more, 100,206 in all. The counts are recomputed here from
files in the repository, so a fresh clone can rebuild what the picture shows
by leaving the four *_EX-13 files out.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from equity_desk import config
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
    # 100 companies, one latest 10-K and one latest 10-Q each, and the
    # Exhibit 13 of four of the 10-Ks.
    assert len(library_files) == 204
    docs = [d for d, _ in library_files.values()]
    assert {d["accession"] for d in docs} == {d["accession"] for d in SUMMARY}
    assert Counter((d["form"], d.get("exhibit", "")) for d in docs) == {
        ("10-K", ""): 100, ("10-Q", ""): 100, ("10-K", "EX-13"): 4}
    assert len({d["ticker"] for d in docs}) == 100
    # Each file has the passage count the summary records for its document.
    per_file = {(d["accession"], d.get("exhibit", "")): len(rows) for d, rows in library_files.values()}
    assert per_file == {(d["accession"], d.get("exhibit", "")): d["passages"] for d in SUMMARY}
    assert sum(per_file.values()) == 100_206
    exhibits = {k: v for k, v in per_file.items() if k[1]}
    assert sum(exhibits.values()) == 3_003 and sum(per_file.values()) - 3_003 == 97_203


def test_fixture_filings_are_the_same_files_as_in_the_library():
    fixture = sorted(FIXTURE_FILINGS.glob("*.jsonl.gz"))
    assert len(fixture) == 10
    for path in fixture:
        assert path.read_bytes() == (LIBRARY / path.name).read_bytes(), path.name


def test_warehouse_from_committed_files_has_the_readme_counts():
    """Built from the repository alone: 100,206 passages with the library
    (97,203 of the 200 filings' own documents) and 3,708 without it."""
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY, library_dir=LIBRARY)
    try:
        assert con.execute("SELECT count(*) FROM raw.filing_documents").fetchone()[0] == 204
        assert con.execute("SELECT count(DISTINCT accession) FROM raw.filing_documents").fetchone()[0] == 200
        assert con.execute("SELECT count(*) FROM raw.filing_passages").fetchone()[0] == 100_206
        assert con.execute("SELECT count(*) FROM raw.filing_passages WHERE section = 'EX-13'"
                           ).fetchone()[0] == 3_003
        # Filing records listed in the 100 submissions files (latest 40 10-K/10-Q each).
        assert con.execute("SELECT count(*) FROM raw.filings").fetchone()[0] == 2_839
    finally:
        con.close()


def test_fixture_only_warehouse_has_the_same_filings(wh):
    assert wh.execute("SELECT count(*) FROM raw.filing_passages").fetchone()[0] == 3_708
    assert wh.execute("SELECT count(*) FROM raw.filings").fetchone()[0] == 2_839


def test_readme_names_the_committed_sources_of_the_counts():
    shots = README[README.index("## Screenshots"):README.index("## How it works")]
    assert "data/library" in shots
    assert "100,206 passages" in shots
    assert "not committed" not in shots


# Passages of Wells Fargo's and BNY's Exhibit 13 (the annual report filed
# with the 10-K), which hold their MD&A and statements.
EXHIBITS = {"WFC": ("0000072971-26-000133", "Wells Fargo net interest margin decreased Markets"),
            "BNY": ("0001390777-26-000033", "BNY net interest margin average interest-earning assets")}


@pytest.mark.parametrize("ticker", EXHIBITS)
def test_search_finds_the_exhibit_and_its_citation_names_it(library_files, ticker):
    from equity_desk import assistant
    from equity_desk.search import PassageIndex
    accession, query = EXHIBITS[ticker]
    passages = []
    for name in (f"{ticker}_10-K_{accession}.jsonl.gz", f"{ticker}_10-K_{accession}_EX-13.jsonl.gz"):
        doc, rows = library_files[name]
        passages += [{**r, "name": None} for r in rows]
    index = PassageIndex(passages)
    hits = index.search(query, k=5, ticker=ticker)
    top = hits[0].passage
    assert top["section"] == "EX-13" and top["passage_id"].startswith(f"{accession}:EX-13:")
    # the link opens the exhibit's own file at the SEC, not the 10-K document
    exhibit_doc = library_files[f"{ticker}_10-K_{accession}_EX-13.jsonl.gz"][0]
    assert top["url"] == exhibit_doc["url"] and exhibit_doc["exhibit"] == "EX-13"
    src = assistant._passage_source(top, ticker, None)
    assert src.cite == f"10-K {accession}, Exhibit 13 (Annual Report)"
    # The Library's section filter for the exhibit keeps only its passages.
    only = index.search(query, k=5, ticker=ticker, sections=["EX-13"])
    assert only and all(h.passage["section"] == "EX-13" for h in only)
