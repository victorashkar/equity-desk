"""Filing document library: 10-K and 10-Q text split into sections and passages.

Steps
  1. fetch   For each company, the primary document of its latest 10-K and
             latest 10-Q (the HTML file named in the SEC submissions list) is
             downloaded from EDGAR Archives through the rate-limited client.
  2. strip   HTML tags are removed. Script, style and the hidden inline-XBRL
             header are dropped; every block element (paragraph, div, table
             row) becomes its own line and the cells of a table row are joined
             with " | ".
  3. split   The text is cut at the item headings ("Item 1A. Risk Factors").
             A filing names every item twice, once in the table of contents
             and once as the real heading, so the split keeps the longest run
             of headings in item order and, among equal runs, the one that
             starts last (the body, not the contents page). Text before the
             first heading is the "Cover" section; a filing with no item
             headings at all is kept whole as one "Full text" section.
  4. chunk   Each section is cut into passages of whole lines, about
             PASSAGE_WORDS words each, never across a section boundary. A
             piece under MIN_PASSAGE_WORDS words (usually a sub-heading) is
             joined to the next passage so it does not stand alone.

Each passage keeps the ticker, form, filing and report dates, accession number,
section and the document URL, so any passage can be cited and opened at the SEC.

Exhibit 13. Some banks (Wells Fargo and BNY in this universe) answer Items 7
and 8 of their 10-K with "see the Annual Report", filed as Exhibit 13 of the
same 10-K. For each latest 10-K the filing index page in EDGAR Archives
(<accession>-index.html, which names every document with its type) is read
through the same rate-limited client and cache; a document of type EX-13 or
EX-13.<n> is fetched, stripped and chunked like the primary document, but kept
whole as one section, "Exhibit 13 (Annual Report)" (an annual report to
shareholders has no item headings). It is stored as a document of its own,
<ticker>_10-K_<accession>_EX-13.jsonl.gz, with the same accession, its own
URL and an "exhibit" field; its passage ids read <accession>:EX-13:<seq>, so
they never collide with the primary document's <accession>:<seq>, and every
citation of one of its passages names the exhibit.

Storage. The full library for all companies goes to data/library, which is
committed so the Library results and screenshots can be rebuilt from a clone.
The passages of the five hand-checked companies are also written to
data/extract/filings, the small extract the fast benchmark and most tests use. The
warehouse loads whichever passage files exist into raw.filing_documents and
raw.filing_passages, and search.py indexes them.

Run:  python -m equity_desk.library            (fetch with the raw cache, write passages)
      python -m equity_desk.library --earlier  (the banks' 10-Ks for fiscal 2019 to 2022)
      python -m equity_desk.library --refresh  (download the documents again)
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import time
from dataclasses import asdict, dataclass, replace
from html.parser import HTMLParser
from pathlib import Path

from . import config
from .ingest import PoliteClient

ARCHIVE_DOC = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"
FILING_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{accession}-index.html"
EXHIBIT_13 = "EX-13"
FORMS = ("10-K", "10-Q")
PASSAGE_WORDS = 150
MIN_PASSAGE_WORDS = 25   # shorter pieces are joined to a neighbour in the same section

# -- section names ---------------------------------------------------------
# Item order and titles from Form 10-K and Form 10-Q (SEC general instructions).
ITEMS_10K = [
    ("1", "Business"), ("1A", "Risk Factors"), ("1B", "Unresolved Staff Comments"),
    ("1C", "Cybersecurity"), ("2", "Properties"), ("3", "Legal Proceedings"),
    ("4", "Mine Safety Disclosures"),
    ("5", "Market for Registrant's Common Equity, Related Stockholder Matters and Issuer "
          "Purchases of Equity Securities"),
    ("6", "[Reserved]"),
    ("7", "Management's Discussion and Analysis of Financial Condition and Results of Operations"),
    ("7A", "Quantitative and Qualitative Disclosures About Market Risk"),
    ("8", "Financial Statements and Supplementary Data"),
    ("9", "Changes in and Disagreements with Accountants on Accounting and Financial Disclosure"),
    ("9A", "Controls and Procedures"), ("9B", "Other Information"),
    ("9C", "Disclosure Regarding Foreign Jurisdictions that Prevent Inspections"),
    ("10", "Directors, Executive Officers and Corporate Governance"),
    ("11", "Executive Compensation"),
    ("12", "Security Ownership of Certain Beneficial Owners and Management and Related "
           "Stockholder Matters"),
    ("13", "Certain Relationships and Related Transactions, and Director Independence"),
    ("14", "Principal Accountant Fees and Services"),
    ("15", "Exhibit and Financial Statement Schedules"), ("16", "Form 10-K Summary"),
]
ITEMS_10Q = [
    ("I-1", "Financial Statements"),
    ("I-2", "Management's Discussion and Analysis of Financial Condition and Results of Operations"),
    ("I-3", "Quantitative and Qualitative Disclosures About Market Risk"),
    ("I-4", "Controls and Procedures"),
    ("II-1", "Legal Proceedings"), ("II-1A", "Risk Factors"),
    ("II-2", "Unregistered Sales of Equity Securities and Use of Proceeds"),
    ("II-3", "Defaults Upon Senior Securities"), ("II-4", "Mine Safety Disclosures"),
    ("II-5", "Other Information"), ("II-6", "Exhibits"),
]
ORDER = {"10-K": [k for k, _ in ITEMS_10K], "10-Q": [k for k, _ in ITEMS_10Q]}
TITLES = {"10-K": dict(ITEMS_10K), "10-Q": dict(ITEMS_10Q)}
COVER = "cover"
FULL_TEXT = "full"


# Section filters in the Library tab: the same topic sits under different item
# numbers in a 10-K and a 10-Q.
SECTION_GROUPS = {
    "business": ("Business", ["1"]),
    "risk": ("Risk factors", ["1A", "II-1A"]),
    "mdna": ("Management's discussion and analysis", ["7", "I-2"]),
    "market_risk": ("Market risk", ["7A", "I-3"]),
    "statements": ("Financial statements and notes", ["8", "I-1"]),
    "legal": ("Legal proceedings", ["3", "II-1"]),
    "cyber": ("Cybersecurity", ["1C"]),
    "controls": ("Controls and procedures", ["9A", "I-4"]),
    "annual_report": ("Annual report exhibit (MD&A and statements)", [EXHIBIT_13]),
}


def section_label(form: str, key: str) -> str:
    """'Item 1A. Risk Factors' for a 10-K, 'Part II, Item 1A. Risk Factors' for a 10-Q."""
    if key == COVER:
        return "Cover and contents"
    if key == FULL_TEXT:
        return "Full text (no item headings found)"
    if key == EXHIBIT_13:
        return "Exhibit 13 (Annual Report)"
    title = TITLES[form].get(key, "")
    if form == "10-Q":
        part, item = key.split("-")
        return f"Part {part}, Item {item}. {title}"
    return f"Item {key}. {title}"


# -- 2. strip HTML ---------------------------------------------------------
BLOCK_TAGS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table",
              "section", "article", "ul", "ol", "center", "title", "hr", "body", "html"}
CELL_TAGS = {"td", "th"}
SKIP_TAGS = {"script", "style", "head", "ix:header"}
VOID_TAGS = {"br", "hr", "img", "meta", "link", "input", "col", "area", "base", "wbr"}
_HIDDEN = re.compile(r"display\s*:\s*none", re.I)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.current: list[str] = []
        self.skip_depth = 0          # >0 while inside a skipped element
        self.stack: list[tuple[str, bool]] = []   # (tag, started a skip)

    def _flush(self) -> None:
        line = " ".join("".join(self.current).split())
        line = re.sub(r"(\s*\|\s*)+", " | ", line).strip(" |")
        # Filings put "$", "%" and a closing ")" in cells of their own.
        line = re.sub(r"\$ \| (?=[\d(])", "$", line)
        line = re.sub(r" \| (?=[%)])", "", line)
        if line:
            self.lines.append(line)
        self.current = []

    def handle_starttag(self, tag, attrs):
        hidden = tag in SKIP_TAGS or any(k == "style" and v and _HIDDEN.search(v) for k, v in attrs)
        if tag not in VOID_TAGS:
            self.stack.append((tag, hidden))
            if hidden:
                self.skip_depth += 1
        if self.skip_depth:
            return
        if tag in BLOCK_TAGS:
            self._flush()
        elif tag in CELL_TAGS:
            self.current.append(" | ")

    def handle_startendtag(self, tag, attrs):
        if not self.skip_depth and tag in BLOCK_TAGS:
            self._flush()

    def handle_endtag(self, tag):
        # Pop to the matching open tag; filings are mostly well formed, and a
        # stray end tag with no match is ignored.
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for _, hidden in self.stack[i:]:
                    if hidden:
                        self.skip_depth -= 1
                del self.stack[i:]
                break
        else:
            return
        if not self.skip_depth and tag in BLOCK_TAGS:
            self._flush()

    def handle_data(self, data):
        if not self.skip_depth:
            self.current.append(data.replace("\xa0", " "))

    def close(self):
        super().close()
        self._flush()


_PAGE_LINE = re.compile(r"^(page\s*)?\d{1,3}$|^table of contents$", re.I)


def html_to_lines(html: str) -> list[str]:
    """Visible text of a filing, one line per block element, page numbers and
    'Table of Contents' running links removed."""
    p = _TextExtractor()
    p.feed(html)
    p.close()
    return [ln for ln in p.lines if not _PAGE_LINE.match(ln)]


# -- 3. split into sections ----------------------------------------------
# "Item 1A.", "ITEM 1A -", "Item 1(A).", or "Item 7" alone on its line.
_ITEM = re.compile(r"^item\s*(\d{1,2})\s*(?:\(([a-c])\)|([a-c]))?\s*(?:[.:\-–—|]|$|\s+[A-Z(\[])",
                   re.I)
_PART = re.compile(r"^part\s+(iv|iii|ii|i)\b(?:\s*[.:\-–—|]|\s*$|\s+[A-Z(\[])", re.I)
HEADING_MAX_CHARS = 200   # a heading line is short; a cross-reference sits in a paragraph


@dataclass(frozen=True)
class Heading:
    line: int
    key: str


def find_headings(lines: list[str], form: str) -> list[Heading]:
    """Every line that looks like an item heading of `form`, with its item key.
    For a 10-Q the key carries the part ("II-1A"), taken from the last PART
    heading above it."""
    order = ORDER[form]
    out, part = [], "I"
    for i, ln in enumerate(lines):
        if len(ln) > HEADING_MAX_CHARS:
            continue
        pm = _PART.match(ln)
        if pm:
            part = pm.group(1).upper()
            rest = ln[pm.end():].lstrip(" .:-|–—,")
            m = _ITEM.match(rest)          # "PART II - ITEM 1A. RISK FACTORS" on one line
            if not m:
                continue
        else:
            m = _ITEM.match(ln)
            if not m:
                continue
        item = (m.group(1) + (m.group(2) or m.group(3) or "")).upper()
        key = f"{part}-{item}" if form == "10-Q" else item
        if key in order:
            out.append(Heading(i, key))
    return out


def best_run(headings: list[Heading], form: str) -> list[Heading]:
    """The longest sequence of headings in strictly increasing item order and
    position; among equally long ones, the one whose first heading is last
    (the body rather than the table of contents). Each chosen heading is
    then moved back to the first of the headings with the same item directly
    before it (a page header repeats the item; the section starts at the first)."""
    rank = {k: i for i, k in enumerate(ORDER[form])}
    n = len(headings)
    if n == 0:
        return []
    # best[i] = (length, first line) of the best chain ending at heading i
    best = [(1, h.line) for h in headings]
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if (rank[headings[j].key] < rank[headings[i].key]
                    and headings[j].line < headings[i].line):
                cand = (best[j][0] + 1, best[j][1])
                if cand > best[i]:
                    best[i], prev[i] = cand, j
    i = max(range(n), key=lambda k: (best[k], headings[k].line))
    chain = []
    while i != -1:
        # Some filers repeat the item at the top of every page ("Item 8.
        # Financial Statements" forty times). The section starts at the first
        # of such a run of headings with the same item, not at a later one.
        first = i
        while first > 0 and headings[first - 1].key == headings[i].key:
            first -= 1
        chain.append(headings[first])
        i = prev[i]
    return chain[::-1]


@dataclass
class Section:
    key: str
    label: str
    lines: list[str]


def split_sections(lines: list[str], form: str) -> list[Section]:
    run = best_run(find_headings(lines, form), form)
    if not run:
        # Some filers (Citigroup and Morgan Stanley in this universe) order
        # their report by topic and give a cross-reference index instead of
        # item headings; their text is kept as one unsplit section.
        return [Section(FULL_TEXT, section_label(form, FULL_TEXT), lines)] if lines else []
    cuts = [(0, COVER)] + [(h.line, h.key) for h in run]
    out = []
    for (start, key), nxt in zip(cuts, cuts[1:] + [(len(lines), None)]):
        body = lines[start:nxt[0]]
        if body:
            out.append(Section(key, section_label(form, key), body))
    return out


# -- 4. passages -----------------------------------------------------------
def chunk(lines: list[str], max_words: int = PASSAGE_WORDS) -> list[str]:
    """Group whole lines into passages of about `max_words` words. A line
    longer than that becomes a passage of its own, cut at sentence ends."""
    out, cur, n = [], [], 0
    for ln in lines:
        w = len(ln.split())
        if w > max_words:
            if cur:
                out.append("\n".join(cur))
                cur, n = [], 0
            out.extend(_split_long(ln, max_words))
            continue
        if n + w > max_words and cur:
            out.append("\n".join(cur))
            cur, n = [], 0
        cur.append(ln)
        n += w
    if cur:
        out.append("\n".join(cur))
    return _merge_short(out)


def _merge_short(passages: list[str], min_words: int = MIN_PASSAGE_WORDS) -> list[str]:
    """A heading cut off before a long paragraph ("MedTech") is joined to the
    passage after it; a short last passage is joined to the one before it."""
    out: list[str] = []
    carry = ""
    for p in passages:
        p = f"{carry}\n{p}" if carry else p
        carry = ""
        if len(p.split()) < min_words:
            carry = p
        else:
            out.append(p)
    if carry:
        if out:
            out[-1] = f"{out[-1]}\n{carry}"
        else:
            out.append(carry)
    return out


def _split_long(text: str, max_words: int) -> list[str]:
    sentences = re.split(r"(?<=[.;])\s+(?=[A-Z(\"“])", text)
    out, cur, n = [], [], 0
    for s in sentences:
        w = len(s.split())
        if n + w > max_words and cur:
            out.append(" ".join(cur))
            cur, n = [], 0
        cur.append(s)
        n += w
    if cur:
        out.append(" ".join(cur))
    return out


@dataclass(frozen=True)
class Filing:
    ticker: str
    cik: int
    form: str
    accession: str
    filing_date: str
    report_date: str
    primary_document: str     # for an exhibit, the exhibit's own file
    exhibit: str = ""         # "EX-13" for the annual report exhibit, "" for the 10-K itself

    @property
    def url(self) -> str:
        return ARCHIVE_DOC.format(cik=self.cik, acc_nodash=self.accession.replace("-", ""),
                                  doc=self.primary_document)

    @property
    def index_url(self) -> str:
        return FILING_INDEX.format(cik=self.cik, acc_nodash=self.accession.replace("-", ""),
                                   accession=self.accession)

    @property
    def file_name(self) -> str:
        """The passage file: <ticker>_<form>_<accession>[_<exhibit>].jsonl.gz."""
        suffix = f"_{self.exhibit}" if self.exhibit else ""
        return f"{self.ticker}_{self.form}_{self.accession}{suffix}.jsonl.gz"


@dataclass(frozen=True)
class Passage:
    passage_id: str
    ticker: str
    form: str
    accession: str
    filing_date: str
    report_date: str
    section: str
    section_label: str
    seq: int
    text: str
    url: str


def passages_for(filing: Filing, html: str) -> tuple[list[Passage], list[Section]]:
    lines = html_to_lines(html)
    if filing.exhibit:
        sections = [Section(EXHIBIT_13, section_label(filing.form, EXHIBIT_13), lines)] if lines else []
    else:
        sections = split_sections(lines, filing.form)
    prefix = f"{filing.accession}:{filing.exhibit}:" if filing.exhibit else f"{filing.accession}:"
    out = []
    for sec in sections:
        for text in chunk(sec.lines):
            seq = len(out)
            out.append(Passage(f"{prefix}{seq}", filing.ticker, filing.form,
                               filing.accession, filing.filing_date, filing.report_date,
                               sec.key, sec.label, seq, text, filing.url))
    return out, sections


# -- 1. choose and fetch documents ---------------------------------------
def latest_filings(submissions: dict, ticker: str, cik: int) -> list[Filing]:
    """The latest original 10-K and latest original 10-Q in a trimmed
    submissions file (amendments are skipped: they often hold one part only)."""
    out = []
    for form in FORMS:
        rows = [f for f in submissions["filings"] if f["form"] == form]
        if rows:
            f = max(rows, key=lambda r: (r["filingDate"], r["accessionNumber"]))
            out.append(Filing(ticker, cik, form, f["accessionNumber"], f["filingDate"],
                              f["reportDate"], f["primaryDocument"]))
    return out


_INDEX_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_INDEX_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


def index_documents(index_html: str) -> list[dict]:
    """The documents a filing index page lists: {seq, description, name, type}.
    The page's document table has the columns Seq, Description, Document,
    Type and Size; an inline XBRL document's name is followed by "iXBRL"."""
    out = []
    for row in _INDEX_ROW.findall(index_html):
        cells = [" ".join(_TAG.sub(" ", c).replace("&nbsp;", " ").split())
                 for c in _INDEX_CELL.findall(row)]
        if len(cells) < 4 or not cells[2]:
            continue
        out.append({"seq": cells[0], "description": cells[1],
                    "name": cells[2].split()[0], "type": cells[3]})
    return out


def exhibit_13(index_html: str) -> dict | None:
    """The annual report exhibit of a 10-K: the first document of type EX-13
    or EX-13.<n> (BNY files it as EX-13.1), or None."""
    for d in index_documents(index_html):
        t = d["type"].upper()
        if t == EXHIBIT_13 or t.startswith(EXHIBIT_13 + "."):
            return d
    return None


def write_passages(path: Path, document: dict, passages: list[Passage]) -> None:
    """One gzipped JSON-lines file per filing: a document header line, then one
    line per passage. No time or file name in the gzip header, so an unchanged
    filing gives the same bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write((json.dumps({"document": document}, sort_keys=True) + "\n").encode())
        for p in passages:
            gz.write((json.dumps(asdict(p), sort_keys=True) + "\n").encode())


def read_passage_file(path: Path) -> tuple[dict, list[dict]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        rows = [json.loads(ln) for ln in fh]
    return rows[0]["document"], rows[1:]


def passage_files(dirs: list[Path]) -> list[Path]:
    """Passage files from `dirs`; a filing found in more than one directory is
    read once (the first directory wins)."""
    seen, out = set(), []
    for d in dirs:
        for p in sorted(Path(d).glob("*.jsonl.gz")):
            if p.name not in seen:
                seen.add(p.name)
                out.append(p)
    return out


def _fetch_document(client: PoliteClient, f: Filing, refresh: bool) -> tuple[dict, list[Passage]]:
    """Download one document through the rate-limited client and cut it into
    passages; the document header names its URL, retrieval date and sections."""
    got = client.get(f.url, use_cache=not refresh)
    html = got.body.decode("utf-8", errors="replace")
    passages, sections = passages_for(f, html)
    document = {**asdict(f), "url": f.url, "retrieved_at": got.retrieved_at,
                "html_bytes": len(got.body),
                "sections": [s.key for s in sections],
                "passages": len(passages),
                "words": sum(len(p.text.split()) for p in passages)}
    if not f.exhibit:
        del document["exhibit"]      # the 10-K's own document: as before
    return document, passages


def _with_exhibit(client: PoliteClient, f: Filing, refresh: bool) -> list[Filing]:
    """A 10-K and, when its filing index lists one, its Exhibit 13."""
    index = client.get(f.index_url, use_cache=not refresh)
    ex = exhibit_13(index.text())
    return [f] + ([replace(f, primary_document=ex["name"], exhibit=EXHIBIT_13)] if ex else [])


def build_library(tickers: dict[str, int] | None = None, extract_dir: Path = config.EXTRACT_DIR,
                  library_dir: Path = config.LIBRARY_DIR, raw_dir: Path = config.RAW_DIR,
                  committed: set[str] | None = None, refresh: bool = False,
                  client: PoliteClient | None = None) -> dict:
    """Fetch the latest 10-K and 10-Q of every company in `tickers` and write
    their passages to `library_dir`; companies in `committed` are also written
    to the committed extract. Returns figures about the run."""
    tickers = tickers if tickers is not None else config.COMPANIES
    committed = set(config.FIXTURE_COMPANIES) if committed is None else committed
    client = client or PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8)
    calls_before = client.network_calls   # a refresh shares the client with the SEC part
    started = time.perf_counter()
    docs, failures = [], []
    for ticker, cik in tickers.items():
        sub = json.loads((extract_dir / "sec" / f"submissions_{ticker}.json").read_text())
        wanted = []
        for f in latest_filings(sub, ticker, cik):
            wanted.append(f)
            if f.form != "10-K":
                continue
            try:
                wanted += _with_exhibit(client, f, refresh)[1:]
            except Exception as exc:
                failures.append({"ticker": ticker, "accession": f.accession,
                                 "error": f"filing index: {exc}"})
        for f in wanted:
            try:
                document, passages = _fetch_document(client, f, refresh)
            except Exception as exc:   # one bad document must not stop the run
                failures.append({"ticker": ticker, "accession": f.accession, "error": str(exc)})
                continue
            write_passages(library_dir / f.file_name, document, passages)
            if ticker in committed:
                write_passages(extract_dir / "filings" / f.file_name, document, passages)
            docs.append(document)
    stats = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "companies": len(tickers),
        "documents": len(docs),
        "failures": failures,
        "passages": sum(d["passages"] for d in docs),
        "network_requests": client.network_calls - calls_before,
        "seconds": round(time.perf_counter() - started, 1),
        "max_requests_in_any_second": client.max_requests_in_any_second(),
        "exhibits": sorted(f"{d['ticker']} {d['exhibit']}" for d in docs if d.get("exhibit")),
    }
    _update_summary(extract_dir / "filings" / SUMMARY_FILE, stats, docs)
    return {"stats": stats, "documents": docs}


# -- earlier 10-Ks of the banks --------------------------------------------
# The library above holds each company's latest 10-K only, which prints three
# years of average balances at most, so a bank's net interest margin could not
# reach back before 2023. For the banks whose latest 10-K has an average
# balance table (average_balances.py), the 10-Ks for fiscal 2019 to 2022 are
# stored as well, with their Exhibit 13 where the annual report is filed as
# one. They go to data/library/earlier, a folder of its own, so the Library
# tab, search and the assistant keep reading the latest filings only; the
# average balance reader (average_balances.py) reads both folders.
EARLIER_DIR = "earlier"
EARLIER_YEARS = (2019, 2022)          # first and last fiscal year of the earlier 10-Ks
EARLIER_INDEX = "earlier_10ks.json"   # in data/library/earlier: what was fetched and from where


def fiscal_year_of(report_date: str) -> int:
    """The fiscal year a 10-K's period end belongs to (an end in the first
    week of January counts for the year before)."""
    y, m, d = (int(x) for x in report_date.split("-"))
    return y - 1 if m == 1 and d <= 7 else y


def earlier_10ks(pages: list[dict], years: tuple[int, int] = EARLIER_YEARS) -> list[dict]:
    """The original 10-K for each fiscal year from years[0] to years[1] in a
    company's EDGAR submission pages (each a dict of parallel lists), oldest
    first; amendments (10-K/A) are skipped, and if two originals report the
    same year the later filed wins."""
    by_year: dict[int, dict] = {}
    for page in pages:
        for acc, filed, report, doc, form in zip(page["accessionNumber"], page["filingDate"],
                                                 page["reportDate"], page["primaryDocument"],
                                                 page["form"]):
            if form != "10-K" or not report:
                continue
            fy = fiscal_year_of(report)
            if years[0] <= fy <= years[1] and (fy not in by_year
                                               or filed > by_year[fy]["filingDate"]):
                by_year[fy] = {"accessionNumber": acc, "filingDate": filed, "reportDate": report,
                               "primaryDocument": doc, "fiscal_year": fy}
    return [by_year[y] for y in sorted(by_year)]


def earlier_banks(extract_dir: Path = config.EXTRACT_DIR) -> dict[str, int]:
    """{ticker: CIK} of the companies whose latest 10-K gave an average balance
    figure (data/extract/average_balances.json): the banks whose earlier 10-Ks
    are worth storing."""
    path = extract_dir / "average_balances.json"
    if not path.exists():
        return {}
    found = {d["ticker"] for d in json.loads(path.read_text())["documents"] if d["found"]}
    return {t: config.COMPANIES[t] for t in sorted(found) if t in config.COMPANIES}


def build_earlier(tickers: dict[str, int] | None = None, extract_dir: Path = config.EXTRACT_DIR,
                  library_dir: Path = config.LIBRARY_DIR, raw_dir: Path = config.RAW_DIR,
                  refresh: bool = False, client: PoliteClient | None = None,
                  years: tuple[int, int] = EARLIER_YEARS) -> dict:
    """Fetch each bank's 10-Ks for fiscal years[0] to years[1] (main document
    and Exhibit 13) through the rate-limited client and write their passages
    to library_dir/earlier, with an index of every filing fetched."""
    from .fetch import SEC_SUBMISSIONS, submission_pages
    tickers = earlier_banks(extract_dir) if tickers is None else tickers
    client = client or PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8)
    out_dir = library_dir / EARLIER_DIR
    started = time.perf_counter()
    filings, failures, docs = [], [], []
    for ticker, cik in tickers.items():
        for row in earlier_10ks(submission_pages(client, cik, not refresh), years):
            f = Filing(ticker, cik, "10-K", row["accessionNumber"], row["filingDate"],
                       row["reportDate"], row["primaryDocument"])
            entry = {"ticker": ticker, "cik": cik, "fiscal_year": row["fiscal_year"],
                     "accession": f.accession, "filing_date": f.filing_date,
                     "report_date": f.report_date, "url": f.url, "index_url": f.index_url,
                     "submissions_url": SEC_SUBMISSIONS.format(cik=cik), "documents": []}
            try:
                wanted = _with_exhibit(client, f, refresh)
            except Exception as exc:
                failures.append({"ticker": ticker, "accession": f.accession,
                                 "error": f"filing index: {exc}"})
                wanted = [f]
            for g in wanted:
                try:
                    document, passages = _fetch_document(client, g, refresh)
                except Exception as exc:
                    failures.append({"ticker": ticker, "accession": g.accession, "error": str(exc)})
                    continue
                write_passages(out_dir / g.file_name, document, passages)
                docs.append(document)
                entry["documents"].append({"file": g.file_name, "exhibit": g.exhibit,
                                           "url": g.url, "retrieved_at": document["retrieved_at"],
                                           "passages": len(passages)})
            filings.append(entry)
    stats = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "companies": len(tickers), "filings": len(filings), "documents": len(docs),
             "passages": sum(d["passages"] for d in docs), "failures": failures,
             "network_requests": client.network_calls,
             "seconds": round(time.perf_counter() - started, 1),
             "max_requests_in_any_second": client.max_requests_in_any_second()}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / EARLIER_INDEX).write_text(json.dumps(
        {"years": list(years), "rule": "the original 10-K of each fiscal year in the company's "
         "full EDGAR submissions (recent list and older pages), the later filed if two report "
         "the same year; its Exhibit 13 when the filing index lists one",
         "stats": stats, "filings": filings}, indent=1, sort_keys=True) + "\n")
    return {"stats": stats, "filings": filings}


def read_earlier_index(library_dir: Path = config.LIBRARY_DIR) -> dict:
    path = library_dir / EARLIER_DIR / EARLIER_INDEX
    return json.loads(path.read_text()) if path.exists() else {"filings": []}


SUMMARY_FILE = "library_summary.json"


def _update_summary(path: Path, stats: dict, docs: list[dict]) -> None:
    """data/extract/filings/library_summary.json lists every fetched document
    (not its text) with the sections found, for all companies, so the section
    split can be measured on the whole universe from the committed files.
    A run over some tickers replaces only their entries."""
    old = json.loads(path.read_text()) if path.exists() else {"runs": [], "documents": []}
    done = {d["ticker"] for d in docs} | {f["ticker"] for f in stats["failures"]}
    kept = [d for d in old["documents"] if d["ticker"] not in done]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "runs": (old["runs"] + [stats])[-5:],
        "documents": sorted(kept + docs, key=lambda d: (d["ticker"], d["form"], d.get("exhibit", ""))),
    }, indent=1, sort_keys=True) + "\n")


def section_coverage(documents: list[dict]) -> dict:
    """How many documents of each form had each key section found."""
    key = {"10-K": ["1", "1A", "7", "7A", "8"], "10-Q": ["I-1", "I-2", "II-1A"]}
    out = {}
    for form, wanted in key.items():
        docs = [d for d in documents if d["form"] == form and not d.get("exhibit")]
        out[form] = {
            "documents": len(docs),
            "found": {k: sum(k in d["sections"] for d in docs) for k in wanted},
            "no_item_headings": sorted(d["ticker"] for d in docs if d["sections"] == [FULL_TEXT]),
        }
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Fetch 10-K and 10-Q documents and split them into passages")
    ap.add_argument("--refresh", action="store_true", help="download the documents again")
    ap.add_argument("--tickers", nargs="*", help="only these companies (default: the universe)")
    ap.add_argument("--earlier", action="store_true",
                    help="store the banks' 10-Ks for fiscal %d to %d in data/library/earlier"
                         % EARLIER_YEARS)
    args = ap.parse_args(argv)
    tickers = ({t: config.COMPANIES[t] for t in args.tickers} if args.tickers else None)
    if args.earlier:
        s = build_earlier(tickers, refresh=args.refresh)["stats"]
        print(f"{s['filings']} earlier 10-Ks of {s['companies']} banks: {s['documents']} documents, "
              f"{s['passages']:,} passages, {s['network_requests']} network requests in "
              f"{s['seconds']} s, at most {s['max_requests_in_any_second']} in any one second")
        for f in s["failures"]:
            print("failed:", f)
        return
    out = build_library(tickers, refresh=args.refresh)
    s = out["stats"]
    print(f"{s['documents']} documents for {s['companies']} companies, {s['passages']:,} passages, "
          f"{s['network_requests']} network requests in {s['seconds']} s, at most "
          f"{s['max_requests_in_any_second']} in any one second (SEC limit: 10)")
    for f in s["failures"]:
        print("failed:", f)
    for d in out["documents"]:
        if len(d["sections"]) < 4:
            print(f"few sections found: {d['ticker']} {d['form']} {d['accession']}: {d['sections']}")


if __name__ == "__main__":
    main()
