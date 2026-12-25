"""Filing library: HTML stripping, section split, passages, storage and the
committed extract of passages."""

import gzip
import json
from pathlib import Path

import pytest

from equity_desk import config
from equity_desk import library as lib


# ---------------------------------------------------------------- strip HTML

def test_html_to_lines_drops_hidden_xbrl_scripts_and_page_numbers():
    html = """<html><head><title>x</title><style>p {color: red}</style></head><body>
      <div style="display:none"><ix:header><ix:hidden>dei:Secret 123</ix:hidden></ix:header></div>
      <script>var a = 1;</script>
      <p>Item&#160;1A.&nbsp;Risk Factors</p>
      <div><span>The Company </span><span>depends on</span> partners.</div>
      <p>17</p><p>Table of Contents</p>
      <table><tr><td>Net income</td><td>$</td><td>132,175</td><td>(321</td><td>)</td>
                 <td>45.2</td><td>%</td></tr></table>
    </body></html>"""
    assert lib.html_to_lines(html) == [
        "Item 1A. Risk Factors",
        "The Company depends on partners.",
        # one line per table row; "$", "%" and ")" cells joined to their number
        "Net income | $132,175 | (321) | 45.2%",
    ]


# ---------------------------------------------------------------- sections

def _toy_10k() -> list[str]:
    return [
        "FORM 10-K", "Apple Inc.",
        # table of contents
        "Item 1. | Business | 1", "Item 1A. | Risk Factors | 5", "Item 7. | MD&A | 20",
        "Item 8. | Financial Statements | 30",
        # body, with a running page header "Item 1A" repeated on the next page
        "Item 1. Business", "We make phones.",
        "Item 1A. Risk Factors", "Supply may fail.", "Item 1A", "Rates may rise.",
        "The Company discusses risks in Item 7 of this report, which is a long sentence "
        "that is a cross-reference and must not start a section because it is inside a "
        "paragraph of text of more than two hundred characters in length, as here.",
        "Item 7. Management's Discussion and Analysis", "Sales rose.",
        "Item 8. Financial Statements and Supplementary Data", "Net income | $10",
    ]


def test_split_skips_the_contents_page_and_running_headers():
    sections = lib.split_sections(_toy_10k(), "10-K")
    assert [s.key for s in sections] == ["cover", "1", "1A", "7", "8"]
    by_key = {s.key: s for s in sections}
    # The contents page stays in the cover section, not in Item 1.
    assert by_key["cover"].lines[-1] == "Item 8. | Financial Statements | 30"
    # The repeated "Item 1A" page header does not cut Item 1A in two.
    assert by_key["1A"].lines == ["Item 1A. Risk Factors", "Supply may fail.", "Item 1A",
                                  "Rates may rise.", _toy_10k()[12]]
    assert by_key["7"].label == ("Item 7. Management's Discussion and Analysis of Financial "
                                 "Condition and Results of Operations")


def test_page_header_before_the_real_heading_starts_the_section():
    # Microsoft prints "Item 8" at the top of every page; the first one opens Item 8.
    lines = ["Item 7. MD&A", "Sales rose.", "Item 8", "Item 8. Financial Statements",
             "Income statement", "Item 8", "Notes"]
    run = lib.best_run(lib.find_headings(lines, "10-K"), "10-K")
    assert [(h.line, h.key) for h in run] == [(0, "7"), (2, "8")]


def test_10q_items_carry_their_part():
    lines = ["PART I. FINANCIAL INFORMATION", "Item 1. Financial Statements", "x",
             "Item 2. Management's Discussion and Analysis", "x",
             "PART II — OTHER INFORMATION", "Item 1. Legal Proceedings", "x",
             "Item 1A. Risk Factors", "x", "PART II - ITEM 6. EXHIBITS", "x"]
    secs = lib.split_sections(lines, "10-Q")
    assert [s.key for s in secs] == ["cover", "I-1", "I-2", "II-1", "II-1A", "II-6"]
    assert {s.key: s.label for s in secs}["II-1A"] == "Part II, Item 1A. Risk Factors"


def test_item_with_letter_in_brackets():
    # Intercontinental Exchange writes "ITEM 1(A). RISK FACTORS".
    keys = [h.key for h in lib.find_headings(["ITEM 1(A). RISK FACTORS", "Item 1B, 1C"], "10-K")]
    assert keys == ["1A"]   # "Item 1B, 1C" is a combined page header, not one item


def test_filing_without_item_headings_is_kept_whole():
    secs = lib.split_sections(["Citigroup annual report", "Net interest income rose."], "10-K")
    assert [(s.key, s.label) for s in secs] == [("full", "Full text (no item headings found)")]


# ---------------------------------------------------------------- passages

def test_chunk_groups_whole_lines_and_never_drops_words():
    lines = [" ".join(["w"] * 60)] * 5          # five 60-word lines
    out = lib.chunk(lines, max_words=150)
    # 60 + 60 = 120 fits, a third line would make 180 > 150
    assert [len(p.split()) for p in out] == [120, 120, 60]


def test_short_heading_joins_the_next_passage():
    long = ("Sentence one is here. " * 40).strip()        # 160 words, longer than 150
    out = lib.chunk(["MedTech", long], max_words=150)
    assert out[0].startswith("MedTech\nSentence one")
    assert sum(len(p.split()) for p in out) == 1 + 160
    assert all(len(p.split()) >= lib.MIN_PASSAGE_WORDS for p in out)


def test_latest_original_10k_and_10q_are_chosen():
    sub = {"filings": [
        {"accessionNumber": "a1", "form": "10-K", "filingDate": "2025-11-01", "reportDate": "2025-09-27", "primaryDocument": "k25.htm"},
        {"accessionNumber": "a2", "form": "10-K/A", "filingDate": "2026-12-01", "reportDate": "2026-09-26", "primaryDocument": "ka.htm"},
        {"accessionNumber": "a3", "form": "10-K", "filingDate": "2026-11-03", "reportDate": "2026-09-26", "primaryDocument": "k26.htm"},
        {"accessionNumber": "a4", "form": "10-Q", "filingDate": "2026-07-31", "reportDate": "2026-06-27", "primaryDocument": "q.htm"},
    ]}
    got = lib.latest_filings(sub, "AAPL", 320193)
    assert [(f.form, f.accession) for f in got] == [("10-K", "a3"), ("10-Q", "a4")]
    assert got[0].url == "https://www.sec.gov/Archives/edgar/data/320193/a3/k26.htm"


class _FakeSession:
    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def get(self, url, headers, timeout):
        self.urls.append(url)
        class R:
            status_code = 200
            content = self.pages[url].encode()
        return R()


def test_build_library_offline_writes_library_extract_and_summary(tmp_path):
    from equity_desk.ingest import PoliteClient
    extract = tmp_path / "extract"
    (extract / "sec").mkdir(parents=True)
    sub = {"filings": [
        {"accessionNumber": "0000320193-26-000026", "form": "10-K", "filingDate": "2026-11-03",
         "reportDate": "2026-09-26", "primaryDocument": "k.htm"}]}
    (extract / "sec" / "submissions_AAPL.json").write_text(json.dumps(sub))
    (extract / "sec" / "submissions_GOOGL.json").write_text(json.dumps({"filings": []}))
    url = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/k.htm"
    html = ("<p>Item 1. Business</p><p>" + "Apple designs phones. " * 30 + "</p>"
            "<p>Item 1A. Risk Factors</p><p>" + "Suppliers may fail. " * 30 + "</p>")
    index_url = ("https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/"
                 "0000320193-26-000026-index.html")
    index = ("<table><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th></tr>"
             "<tr><td>1</td><td>10-K</td><td><a>k.htm</a></td><td>10-K</td><td>9</td></tr></table>")
    session = _FakeSession({url: html, index_url: index})
    client = PoliteClient(tmp_path / "raw", "test", session=session, sleep=lambda s: None)
    out = lib.build_library({"AAPL": 320193, "GOOGL": 1652044}, extract_dir=extract,
                            library_dir=tmp_path / "library", committed={"AAPL"}, client=client)
    # the filing index is read for an annual report exhibit; this 10-K has none
    assert session.urls == [index_url, url]
    assert out["stats"]["documents"] == 1 and out["stats"]["failures"] == []
    assert out["stats"]["exhibits"] == []
    name = "AAPL_10-K_0000320193-26-000026.jsonl.gz"
    doc, rows = lib.read_passage_file(extract / "filings" / name)
    assert (tmp_path / "library" / name).read_bytes() == (extract / "filings" / name).read_bytes()
    assert doc["sections"] == ["1", "1A"] and doc["url"] == url
    assert {r["accession"] for r in rows} == {"0000320193-26-000026"}
    assert [r["passage_id"] for r in rows] == [f"0000320193-26-000026:{i}" for i in range(len(rows))]
    summary = json.loads((extract / "filings" / lib.SUMMARY_FILE).read_text())
    assert [d["ticker"] for d in summary["documents"]] == ["AAPL"]


# Rows of Wells Fargo's and BNY's 10-K filing index pages in EDGAR Archives
# (0000072971-26-000133-index.html, 0001390777-26-000033-index.html), cut
# to the columns the page prints: Seq, Description, Document, Type, Size.
WFC_INDEX = """<table class="tableFile">
<tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th><th>Size</th></tr>
<tr><td>1</td><td>FORM 10-K</td><td><a href="x">wfc-20251231_d2.htm</a> &nbsp;&nbsp;iXBRL</td><td>10-K</td><td>359609</td></tr>
<tr><td>5</td><td>EXHIBIT 10.K</td><td><a href="x">wfc-1231x2025xex10k.htm</a></td><td>EX-10.K</td><td>17584</td></tr>
<tr><td>6</td><td>EXHIBIT 13</td><td><a href="x">wfc-20251231.htm</a> &nbsp;&nbsp;iXBRL</td><td>EX-13</td><td>11595621</td></tr>
<tr><td>7</td><td>EXHIBIT 21</td><td><a href="x">wfc-1231x2025xex21.htm</a></td><td>EX-21</td><td>11501</td></tr>
</table>"""
BNY_INDEX = """<table class="tableFile">
<tr><td>1</td><td>FORM 10-K</td><td><a href="x">bk-20251231.htm</a> &nbsp;&nbsp;iXBRL</td><td>10-K</td><td>1256889</td></tr>
<tr><td>8</td><td>CERTAIN PORTIONS OF 2025 ANNUAL REPORT TO SHAREHOLDERS</td><td><a href="x">bk-20251231_d2.htm</a> &nbsp;&nbsp;iXBRL</td><td>EX-13.1</td><td>7213727</td></tr>
<tr><td>9</td><td>PERSONAL SECURITIES TRADING POLICY AND PROCEDURES</td><td><a href="x">form10-k_ex191x4q25.htm</a></td><td>EX-19.1</td><td>313093</td></tr>
</table>"""


def test_exhibit_13_is_found_in_the_filing_index():
    wfc = lib.exhibit_13(WFC_INDEX)
    assert (wfc["name"], wfc["type"], wfc["description"]) == ("wfc-20251231.htm", "EX-13", "EXHIBIT 13")
    bny = lib.exhibit_13(BNY_INDEX)
    assert (bny["name"], bny["type"]) == ("bk-20251231_d2.htm", "EX-13.1")
    # EX-10.K and EX-19.1 are not annual reports; a page without EX-13 gives None
    assert lib.exhibit_13(WFC_INDEX.replace("EX-13", "EX-99")) is None
    assert [d["type"] for d in lib.index_documents(WFC_INDEX)] == ["10-K", "EX-10.K", "EX-13", "EX-21"]


def test_exhibit_passages_name_the_exhibit_and_never_share_an_id():
    f = lib.Filing("WFC", 72971, "10-K", "0000072971-26-000133", "2026-02-24", "2025-12-31",
                   "wfc-20251231.htm", lib.EXHIBIT_13)
    html = "<p>Financial Review</p><p>" + "Net interest income decreased in 2025. " * 40 + "</p>"
    passages, sections = lib.passages_for(f, html)
    assert [s.key for s in sections] == ["EX-13"]
    assert {p.section_label for p in passages} == {"Exhibit 13 (Annual Report)"}
    assert [p.passage_id for p in passages] == [
        f"0000072971-26-000133:EX-13:{i}" for i in range(len(passages))]
    assert f.file_name == "WFC_10-K_0000072971-26-000133_EX-13.jsonl.gz"
    assert f.url == "https://www.sec.gov/Archives/edgar/data/72971/000007297126000133/wfc-20251231.htm"
    assert f.index_url.endswith("/000007297126000133/0000072971-26-000133-index.html")


def test_build_library_stores_the_exhibit_13_as_its_own_document(tmp_path):
    from equity_desk.ingest import PoliteClient
    extract = tmp_path / "extract"
    (extract / "sec").mkdir(parents=True)
    acc = "0000072971-26-000133"
    sub = {"filings": [{"accessionNumber": acc, "form": "10-K", "filingDate": "2026-02-24",
                        "reportDate": "2025-12-31", "primaryDocument": "wfc-20251231_d2.htm"}]}
    (extract / "sec" / "submissions_WFC.json").write_text(json.dumps(sub))
    folder = "https://www.sec.gov/Archives/edgar/data/72971/000007297126000133/"
    pages = {folder + f"{acc}-index.html": WFC_INDEX,
             folder + "wfc-20251231_d2.htm": "<p>Item 7. Management's Discussion</p><p>"
                                             + "See the 2025 Annual Report. " * 30 + "</p>",
             folder + "wfc-20251231.htm": "<p>Financial Review</p><p>"
                                          + "Net interest margin decreased. " * 30 + "</p>"}
    session = _FakeSession(pages)
    client = PoliteClient(tmp_path / "raw", "test", session=session, sleep=lambda s: None)
    out = lib.build_library({"WFC": 72971}, extract_dir=extract, library_dir=tmp_path / "library",
                            committed=set(), client=client)
    assert out["stats"]["exhibits"] == ["WFC EX-13"] and out["stats"]["failures"] == []
    doc, rows = lib.read_passage_file(tmp_path / "library" / f"WFC_10-K_{acc}_EX-13.jsonl.gz")
    assert (doc["exhibit"], doc["accession"], doc["url"]) == ("EX-13", acc, folder + "wfc-20251231.htm")
    assert {r["section_label"] for r in rows} == {"Exhibit 13 (Annual Report)"}
    main, _ = lib.read_passage_file(tmp_path / "library" / f"WFC_10-K_{acc}.jsonl.gz")
    assert "exhibit" not in main
    # the exhibit is not a 10-K body: section coverage counts the 10-K once
    assert lib.section_coverage(out["documents"])["10-K"]["documents"] == 1
    # a second run reads every page from the cache
    session.urls.clear()
    lib.build_library({"WFC": 72971}, extract_dir=extract, library_dir=tmp_path / "library",
                      committed=set(), client=client)
    assert session.urls == []


def test_passage_file_bytes_do_not_depend_on_the_time_written(tmp_path):
    doc = {"ticker": "AAPL"}
    p = lib.Passage("acc:0", "AAPL", "10-K", "acc", "2026-11-03", "2026-09-26", "1",
                    "Item 1. Business", 0, "text", "https://www.sec.gov/x")
    lib.write_passages(tmp_path / "a.jsonl.gz", doc, [p])
    lib.write_passages(tmp_path / "b.jsonl.gz", doc, [p])
    assert (tmp_path / "a.jsonl.gz").read_bytes() == (tmp_path / "b.jsonl.gz").read_bytes()
    assert lib.read_passage_file(tmp_path / "a.jsonl.gz") == (doc, [json.loads(
        gzip.decompress((tmp_path / "a.jsonl.gz").read_bytes()).decode().splitlines()[1])])


# ---------------------------------------------------------------- committed extract

FILINGS_DIR = config.EXTRACT_DIR / "filings"


def test_committed_extract_holds_latest_10k_and_10q_of_the_five_companies():
    files = sorted(p.name for p in FILINGS_DIR.glob("*.jsonl.gz"))
    assert len(files) == 10
    assert {f.split("_")[0] for f in files} == set(config.FIXTURE_COMPANIES)
    for p in FILINGS_DIR.glob("*.jsonl.gz"):
        doc, rows = lib.read_passage_file(p)
        sub = json.loads((config.EXTRACT_DIR / "sec" / f"submissions_{doc['ticker']}.json").read_text())
        latest = {f.form: f.accession for f in lib.latest_filings(sub, doc["ticker"], doc["cik"])}
        assert doc["accession"] == latest[doc["form"]]
        assert len(rows) == doc["passages"]
        assert all(r["accession"] == doc["accession"] and r["url"] == doc["url"] for r in rows)
        assert doc["url"].startswith("https://www.sec.gov/Archives/edgar/data/")
        wanted = {"10-K": {"1", "1A", "7", "7A", "8"}, "10-Q": {"I-1", "I-2"}}[doc["form"]]
        assert wanted <= set(doc["sections"]), (doc["ticker"], doc["form"])


def test_apple_10k_income_statement_text_matches_the_xbrl_fact(wh):
    """Hand check: Apple's FY2026 10-K (accession 0000320193-26-000026) prints
    net income of $132,175 million in its income statement under Item 8; the
    XBRL fact the warehouse chose for FY2026 net income is the same figure from
    the same filing."""
    row = wh.execute("""SELECT text FROM raw.filing_passages
        WHERE accession = '0000320193-26-000026' AND section = '8'
          AND text LIKE '%Net income | $132,175 | $112,010 | $93,736%'""").fetchall()
    assert len(row) >= 1
    value, accession = wh.execute("""SELECT value, accession FROM staging.fundamentals
        WHERE ticker = 'AAPL' AND concept = 'net_income' AND fiscal_year = 2026""").fetchone()
    assert (value, accession) == (132_175_000_000, "0000320193-26-000026")


def test_warehouse_tables_keep_accession_section_and_link(wh):
    docs = wh.execute("SELECT count(*), sum(passages) FROM raw.filing_documents").fetchone()
    n = wh.execute("SELECT count(*) FROM raw.filing_passages").fetchone()[0]
    assert docs[0] == 10 and docs[1] == n
    # every stored document is in the company's submissions list
    orphans = wh.execute("""SELECT count(*) FROM raw.filing_documents d
        LEFT JOIN raw.filings f USING (accession) WHERE f.accession IS NULL""").fetchone()[0]
    assert orphans == 0
    nulls = wh.execute("""SELECT count(*) FROM raw.filing_passages WHERE accession IS NULL
        OR section IS NULL OR url IS NULL OR text = ''""").fetchone()[0]
    assert nulls == 0


def test_universe_summary_covers_every_company():
    summary = json.loads((FILINGS_DIR / lib.SUMMARY_FILE).read_text())
    docs = summary["documents"]
    assert len({d["ticker"] for d in docs}) == len(config.COMPANIES)
    cov = lib.section_coverage(docs)
    # Citigroup and Morgan Stanley file without item headings (topic order and
    # a cross-reference index), so their text is one unsplit section.
    assert cov["10-K"]["no_item_headings"] == ["C", "MS"]
    assert cov["10-K"]["found"]["1A"] == 98 and cov["10-K"]["found"]["7"] == 98
