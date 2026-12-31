"""Cited research assistant: answers only from stored facts and filing passages.

Steps for one question
  1. scope    A question that asks for guidance, a forecast, a prediction or
              investment advice gets the fixed REFUSAL text and nothing else.
  2. parse    Companies (ticker or name), figures (revenue, operating margin,
              ...) and fiscal years named in the question are recognised by
              word lists, not by a model.
  3. retrieve Facts: the stored value of each named figure for each named
              company and year (staging.fundamentals for statement lines,
              mart.ratios for ratios). Passages: the filing library ranked by
              BM25 with a boost for the section the question points to
              (search.py), kept only when a passage holds at least half of the
              question's words, each counted by its rarity (MIN_WORD_COVERAGE)
              and also found as one of its written synonyms (search.SYNONYMS).
              The best 50 are then ordered again by their best sentence
              (sentence_pass). A question that asks for a figure gets a
              sentence with a figure.
              Every item gets an id: F1, F2 ... for facts, P1, P2 ... for passages.
  4. answer   Extractive mode (no model): one sentence per fact built from a
              template, and for each passage its sentence closest to the
              question, quoted word for word. Ollama mode: a local model gets
              only the numbered items and the rules below, and writes the answer.
  5. check    Every sentence must cite at least one retrieved id; every number
              in a sentence (form names and item numbers aside) must appear in
              a source that sentence cites; every
              quotation of four or more words must appear in a cited passage.
              A model answer that fails is thrown away and the extractive
              answer is shown, with the reason.

If nothing relevant is stored the answer is NOT_FOUND. A citation id resolves
to the fact's XBRL tag (or ratio formula) and accession number, or to the
passage's accession number and filing section.

The model is used only when Ollama runs on this machine (OLLAMA_HOST, default
http://127.0.0.1:11434) and has a model pulled; EQUITY_DESK_OLLAMA_MODEL picks
one (default: the first installed). EQUITY_DESK_ASSISTANT=extractive turns the
model off.

Run:  python -m equity_desk.assistant "What was Apple's revenue in fiscal 2024?"
      python -m equity_desk.assistant --evaluate   (hand-written questions, on the
                                                    committed extract, without a model)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

from . import config, queries
from . import search as srch
from .concepts import CONCEPTS

REFUSAL = ("Out of scope: this assistant only reports what the stored filings and figures say. "
           "It does not give guidance, forecasts, predictions or investment advice.")
NOT_FOUND = "Not in the stored data."

MIN_PASSAGE_SCORE = 0.10    # TF-IDF cosine of question and passage
MIN_TERM_COVERAGE = 0.6     # share of the question's own words found in the passage
OLD_RANKING = srch.Ranking("tfidf")     # the first one, kept as a baseline
PREVIOUS_RANKING = srch.Ranking("bm25", sections=True, figures=True)     # until issue #197
# Chosen on the two old halves of data/passage_questions.json (passage_benchmark.py);
# the new held-back set was scored after this was set.
RANKING = srch.Ranking("bm25", sections=True, figures=True, synonyms=True, sentences=True)
MIN_WORD_COVERAGE = 0.5     # the same share with each word counted by its rarity
MIN_UNNAMED_COVERAGE = 0.75  # the same for a question that names no company
CANDIDATES = 10             # passages looked at for each company
SENTENCE_CANDIDATES = 50    # passages whose sentences the sentence pass scores
SENTENCE_WEIGHT = 0.5       # of the sentence's score beside the passage's
FORM_BONUS = 1.0            # for a sentence with the count or price asked for (answer_form)
PASSAGES_PER_COMPANY = 2
MAX_PASSAGES = 3
MAX_QUOTE_WORDS = 70
MIN_CHECKED_QUOTE_WORDS = 4

# -- 1. scope ---------------------------------------------------------------
# Each pattern names one kind of out-of-scope question. Questions about the
# future are refused even when a filing discusses it, because a filing's
# forward-looking statement is not a stored fact.
OUT_OF_SCOPE = [
    ("advice", r"\bshould\s+(?:i|we|you|one)\b"),
    ("advice", r"\b(?:buy|sell|hold|short)(?:ing)?\s+(?:the\s+|its\s+|their\s+)?"
               r"(?:stock|shares?|it|now|position)\b"),
    ("advice", r"\b(?:good|bad|safe|smart|great|better)\s+(?:investment|buy|stock|bet)\b"),
    ("advice", r"\binvest(?:ing|ed)?\s+in\b"),
    ("advice", r"\brecommend"),
    ("advice", r"\b(?:undervalued|overvalued|worth\s+buying|worth\s+investing)\b"),
    ("advice", r"\b(?:stock|shares?)\s+(?:look\s+|too\s+|so\s+|really\s+|currently\s+|still\s+)*"
               r"(?:cheap|expensive|pricey|overpriced|underpriced|fairly\s+(?:valued|priced)|a\s+bargain)\b"),
    ("advice", r"\b(?:cheap|expensive|pricey|overpriced|underpriced|fairly\s+(?:valued|priced)|a\s+bargain)"
               r"\s+(?:at|right\s+now|today|now|stock|shares?)\b"),
    ("advice", r"\b(?:price\s+target|target\s+price|portfolio)\b"),
    ("guidance", r"\bguidance\b"),
    ("guidance", r"\boutlook\b"),
    ("guidance", r"\bexpect(?:s|ed)?\b.{0,40}\bto\s+(?:be|grow|rise|fall|increase|decrease|reach)\b"),
    # "What revenue does Intel expect for fiscal 2026?"
    ("guidance", r"\b(?:does|do|is|are)\b.{1,60}\bexpect(?:ing)?\b.{0,30}\b(?:for|in)\s+(?:the\s+)?"
                 r"(?:fiscal|fy|20\d\d|coming|full\s+year)"),
    ("prediction", r"\bpredict"),
    ("prediction", r"\bforecast"),
    ("prediction", r"\bprojections?\b"),
    ("prediction", r"\bwill\b"),
    ("prediction", r"\bgoing\s+to\b"),
    ("prediction", r"\bnext\s+(?:quarter|year|fiscal\s+year|month|week|decade)\b"),
    ("prediction", r"\bin\s+the\s+future\b"),
]
_SCOPE = [(kind, re.compile(p, re.I)) for kind, p in OUT_OF_SCOPE]


def out_of_scope(question: str) -> str | None:
    """The kind of out-of-scope question (advice, guidance, prediction), or None."""
    for kind, pattern in _SCOPE:
        if pattern.search(question):
            return kind
    return None


# -- 2. parse ---------------------------------------------------------------
# Words that name a figure. Longer phrases are matched first and their words
# are then blanked, so "free cash flow" is not also read as "cash".
RATIO_WORDS = {
    "gross_margin": ["gross margin"],
    "operating_margin": ["operating margin", "ebit margin"],
    "net_margin": ["net margin", "net profit margin", "profit margin", "net income margin"],
    "roe": ["return on equity", "roe"],
    "roic": ["return on invested capital", "roic"],
    "revenue_growth": ["revenue growth", "sales growth", "growth in revenue", "growth in sales"],
    "revenue_cagr_3y": ["revenue cagr", "3-year revenue growth", "three-year revenue growth",
                        "compound annual growth"],
    "eps_growth": ["eps growth", "earnings per share growth"],
    "fcf_margin": ["free cash flow margin", "fcf margin"],
    "free_cash_flow": ["free cash flow", "fcf"],
    "debt_to_equity": ["debt to equity", "debt-to-equity", "leverage ratio"],
    "current_ratio": ["current ratio"],
    "interest_cover": ["interest cover", "interest coverage"],
    "provision_to_average_loans": ["provision to average loans", "provision to loans",
                                   "credit cost ratio", "credit costs to loans"],
    "nii_to_average_assets": ["net interest income to average assets",
                              "net interest income to assets", "nii to assets"],
    "net_interest_margin": ["net interest margin", "nim", "net yield on interest-earning assets",
                            "net interest income to average interest-earning assets"],
}
CONCEPT_WORDS = {
    "revenue": ["revenue", "revenues", "net revenue", "net revenues", "net sales", "sales",
                "turnover"],
    "net_interest_income": ["net interest income", "net interest"],
    "provision_for_credit_losses": ["provision for credit losses", "provisions for credit losses",
                                    "credit loss provision", "loan loss provision",
                                    "provision for loan losses"],
    "cost_of_revenue": ["cost of revenue", "cost of sales", "cost of goods sold", "cogs"],
    "gross_profit": ["gross profit"],
    "rnd": ["research and development", "r&d"],
    "sga": ["selling, general and administrative", "sg&a"],
    "operating_income": ["operating income", "operating profit", "ebit"],
    "interest_expense": ["interest expense"],
    "pretax_income": ["pretax income", "pre-tax income", "income before tax", "profit before tax"],
    "income_tax": ["income tax", "tax expense", "income taxes"],
    "net_income": ["net income", "net profit", "net earnings", "profit", "earnings"],
    "depreciation": ["depreciation", "amortization"],
    "eps_diluted": ["diluted eps", "eps", "earnings per share"],
    "shares_diluted": ["diluted shares", "share count", "weighted shares"],
    "operating_cash_flow": ["operating cash flow", "cash from operations",
                            "cash flow from operations", "cash generated by operating activities"],
    "capex": ["capital expenditure", "capital expenditures", "capex"],
    "dividends_paid": ["dividends paid", "dividends", "dividend"],
    "buybacks": ["share repurchases", "buybacks", "buyback", "repurchases"],
    "cash": ["cash and equivalents", "cash and cash equivalents", "cash"],
    "current_assets": ["current assets"],
    "total_assets": ["total assets", "assets"],
    "current_liabilities": ["current liabilities"],
    "total_liabilities": ["total liabilities", "liabilities"],
    "long_term_debt": ["long-term debt", "long term debt"],
    "short_term_debt": ["short-term debt", "short term debt"],
    "loans": ["loans and financing receivables", "total loans", "loans", "loan book"],
    "equity": ["shareholders' equity", "stockholders' equity", "shareholders equity",
               "stockholders equity", "book value", "equity"],
}
_METRIC_PHRASES = sorted(
    [(p, ("ratio", k)) for k, ps in RATIO_WORDS.items() for p in ps]
    + [(p, ("concept", k)) for k, ps in CONCEPT_WORDS.items() for p in ps],
    key=lambda x: -len(x[0]))

# Inputs of each ratio, for the accession numbers its citation names.
RATIO_INPUTS = {
    "gross_margin": ["gross_profit", "revenue", "cost_of_revenue"],
    "operating_margin": ["operating_income", "revenue"],
    "net_margin": ["net_income", "revenue"],
    "roe": ["net_income", "equity"],
    "roic": ["operating_income", "income_tax", "pretax_income", "equity", "long_term_debt",
             "short_term_debt", "cash"],
    "revenue_growth": ["revenue"],
    "revenue_cagr_3y": ["revenue"],
    "eps_growth": ["eps_diluted"],
    "free_cash_flow": ["operating_cash_flow", "capex"],
    "fcf_margin": ["operating_cash_flow", "capex", "revenue"],
    "debt_to_equity": ["long_term_debt", "short_term_debt", "equity"],
    "current_ratio": ["current_assets", "current_liabilities"],
    "interest_cover": ["operating_income", "interest_expense"],
    "provision_to_average_loans": ["provision_for_credit_losses", "loans"],
    "nii_to_average_assets": ["net_interest_income", "total_assets"],
    "net_interest_margin": ["net_interest_income"],
}
# "why" and "how" ask for an explanation, which lives in the filing text;
# "how much" and "how many" ask for a figure.
NARRATIVE = re.compile(r"\b(?:why|how(?!\s+(?:much|many|big|large|high|low))|explain|reason|"
                       r"reasons|drove|driver|drivers|describe|discuss|because)\b", re.I)
_YEAR = re.compile(r"\b(?:fy\s?|fiscal\s+(?:year\s+)?)?((?:19|20)\d{2})\b", re.I)
_FY_SHORT = re.compile(r"\bfy\s?'?(\d{2})\b", re.I)

# Tickers that are also English words or common abbreviations match only as $TICKER.
AMBIGUOUS_TICKERS = {"LOW", "NET", "COST", "ICE", "WELL", "SO", "MA", "MS", "C", "T", "V", "A",
                     "GE", "HD", "PM", "WM", "APP", "NOW", "IT", "ALL"}
_NAME_SUFFIXES = {"inc", "corp", "corporation", "co", "company", "companies", "ltd", "plc",
                  "group", "holdings", "com", "the", "de", "new", "md", "ma", "mn", "oh"}
# First words of company names that are ordinary words, never used alone as a name.
_GENERIC_FIRST = {"advanced", "american", "applovin", "arista", "automatic", "bank", "booking",
                  "cadence", "capital", "coca", "constellation", "duke", "eli", "general",
                  "goldman", "home", "intercontinental", "interactive", "international",
                  "johnson", "lowes", "marsh", "merck", "meta", "morgan", "palo", "philip",
                  "procter", "progressive", "quanta", "royal", "schwab", "simon", "southern",
                  "texas", "thermo", "union", "united", "walt", "waste", "wells", "williams"}
# Everyday names that differ from the registered name.
EXTRA_ALIASES = {"google": "GOOGL", "disney": "DIS", "coke": "KO", "coca-cola": "KO",
                 "coca cola": "KO", "j&j": "JNJ", "johnson & johnson": "JNJ",
                 "johnson and johnson": "JNJ", "lilly": "LLY", "eli lilly": "LLY",
                 "goldman sachs": "GS", "jp morgan": "JPM", "berkshire": "BRK-B",
                 "procter & gamble": "PG", "p&g": "PG", "home depot": "HD", "lowe's": "LOW",
                 "lowes": "LOW", "schwab": "SCHW", "facebook": "META", "meta": "META",
                 "palo alto networks": "PANW", "morgan stanley": "MS", "wells fargo": "WFC",
                 "philip morris": "PM", "american express": "AXP", "bank of america": "BAC",
                 "general electric": "GE", "waste management": "WM", "texas instruments": "TXN",
                 "union pacific": "UNP", "ups": "UPS", "merck": "MRK", "duke energy": "DUK",
                 "at&t": "T", "t-mobile": "TMUS", "verizon": "VZ", "mastercard": "MA", "visa": "V",
                 "booking holdings": "BKNG", "southern company": "SO",
                 "progressive corporation": "PGR"}


def display_name(name: str) -> str:
    """'MICROSOFT CORP' -> 'Microsoft Corp'; '/MA/'-style state suffixes dropped."""
    name = re.sub(r"\s*/[A-Z]{2,3}/?\s*$", "", name).strip()
    return name.title().replace("'S", "'s") if name.isupper() else name


def _clean_name(name: str) -> str:
    words = re.sub(r"[^a-z0-9& ]", " ", display_name(name).lower().replace("-", " ")).split()
    while words and (words[-1] in _NAME_SUFFIXES or words[-1] == "&"):
        words.pop()
    return " ".join(words)


def company_aliases(companies: list[dict]) -> dict[str, str]:
    """Lower-case phrase -> ticker: each registered name without suffixes, its
    first word when that word is distinctive, and EXTRA_ALIASES."""
    aliases: dict[str, str] = {}
    first: dict[str, set[str]] = {}
    for c in companies:
        clean = _clean_name(c["name"])
        if clean and clean not in _GENERIC_FIRST:   # "southern", "progressive" alone are words
            aliases[clean] = c["ticker"]
            w = clean.split()[0]
            if len(w) >= 4 and w not in _GENERIC_FIRST and w not in ENGLISH_STOP_WORDS:
                first.setdefault(w, set()).add(c["ticker"])
    for w, tickers in first.items():
        if len(tickers) == 1:
            aliases.setdefault(w, next(iter(tickers)))
    known = {c["ticker"] for c in companies}
    aliases.update({k: v for k, v in EXTRA_ALIASES.items() if v in known})
    return aliases


@dataclass
class Parsed:
    tickers: list[str]
    metrics: list[tuple[str, str]]     # ("concept" | "ratio", key)
    years: list[int]
    narrative: bool


def parse(question: str, aliases: dict[str, str], tickers: set[str]) -> Parsed:
    found: list[str] = []
    # tickers written as AAPL or $AAPL
    for m in re.finditer(r"(\$)?\b([A-Z]{1,5}(?:-[A-Z])?)\b", question):
        t = m.group(2)
        if t in tickers and (m.group(1) or t not in AMBIGUOUS_TICKERS) and t not in found:
            found.append(t)
    low = " " + re.sub(r"[’‘]", "'", question.lower()).replace("-", " ") + " "
    for alias in sorted(aliases, key=len, reverse=True):
        a = alias.replace("-", " ")
        pat = r"(?<![a-z0-9&])" + re.escape(a) + r"(?:'s)?(?![a-z0-9&])"
        if re.search(pat, low):
            if aliases[alias] not in found:
                found.append(aliases[alias])
            low = re.sub(pat, " ", low)
    metrics: list[tuple[str, str]] = []
    text = re.sub(r"[’‘]", "'", question.lower())
    for phrase, key in _METRIC_PHRASES:
        pat = r"(?<![a-z0-9&])" + re.escape(phrase) + r"(?![a-z0-9&])"
        if re.search(pat, text):
            if key not in metrics:
                metrics.append(key)
            text = re.sub(pat, " ", text)
    years = sorted({int(y) for y in _YEAR.findall(question)}
                   | {2000 + int(y) for y in _FY_SHORT.findall(question)})
    return Parsed(found, metrics, years, bool(NARRATIVE.search(question)))


# -- numbers ----------------------------------------------------------------
_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
# Form names and item references are names, not figures: they are taken out
# of an answer before its numbers are checked.
_NAMES_WITH_DIGITS = re.compile(r"\b(?:Form\s+)?10-[KQ]\b|\b(?:Part\s+[IV]+,?\s+)?Item\s+\d{1,2}[A-C]?\b",
                                re.I)


def norm_number(s: str) -> str | None:
    try:
        d = Decimal(s.replace(",", ""))
    except InvalidOperation:
        return None
    out = format(d.normalize(), "f")
    return out if "." in out else out.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    return {n for n in (norm_number(x) for x in _NUMBER.findall(text)) if n is not None}


def value_forms(value: float, kind: str) -> set[str]:
    """Every way a stored value may be written: as stored, and rounded in the
    units people use (millions and billions for dollars, percent for ratios)."""
    v = abs(value)
    forms: list[tuple[float, int]] = []
    if kind == "usd" or kind == "shares":
        forms = [(v, 0), (v / 1e6, 0), (v / 1e6, 1), (v / 1e9, 0), (v / 1e9, 1), (v / 1e9, 2),
                 (v / 1e12, 1), (v / 1e12, 2)]
    elif kind == "pct":
        forms = [(v * 100, 0), (v * 100, 1), (v * 100, 2), (v, 2), (v, 3), (v, 4)]
    elif kind in ("x", "usd_per_share"):
        forms = [(v, 1), (v, 2)]
    out = {norm_number(f"{x:.{nd}f}") for x, nd in forms}
    if kind != "pct":
        out.add(norm_number(repr(v)) if "e" not in repr(v) else norm_number(f"{v:.0f}"))
    return {x for x in out if x is not None}


# -- 3. sources -------------------------------------------------------------
@dataclass
class Source:
    id: str
    kind: str                 # "fact" or "passage"
    ticker: str
    company: str
    title: str                # one line, for the sources list
    cite: str                 # tag or formula + accession, or accession + section
    text: str                 # what the model is shown
    url: str | None
    numbers: set[str]
    accessions: list[str]
    sentence: str = ""        # extractive sentence, with {id} for the citation
    section: str | None = None
    form: str | None = None
    passage_text: str | None = None


_CONCEPT = {c.key: c for c in CONCEPTS}
_UNIT_KIND = {"USD": "usd", "USD/shares": "usd_per_share", "shares": "shares"}


def _lower_label(label: str) -> str:
    return label if label[:2].isupper() else label[0].lower() + label[1:]


def _fact_source(con, ticker: str, company: str, key: str, year: int) -> Source | None:
    row = con.execute(
        "SELECT f.value, f.tag, f.accession, f.form, f.period_start, f.period_end, f.derived, r.url "
        "FROM staging.fundamentals f LEFT JOIN raw.filings r "
        "  ON r.ticker = f.ticker AND r.accession = f.accession "
        "WHERE f.ticker=? AND f.concept=? AND f.fiscal_year=?", [ticker, key, year]).fetchone()
    if row is None or row[0] is None:
        return None
    value, tag, acc, form, start, end, derived, url = row
    c = _CONCEPT[key]
    kind = _UNIT_KIND[c.unit]
    shown = queries.fmt(value, kind)
    label = _lower_label(c.label)
    if c.kind == "instant":
        sentence = (f"{company} had {label} of {shown} at the end of fiscal {year} "
                    f"({end}) {{id}}.")
        when = f"at {end}"
    else:
        sentence = (f"{company} reported {label} of {shown} for fiscal {year}, the year ended "
                    f"{end} {{id}}.")
        when = f"year {start} to {end}"
    cite = f"{tag}, {form} {acc}"
    text = f"{company} {c.label}, fiscal {year} ({when}): {shown}. XBRL tag {tag}, {form} accession {acc}."
    nums = value_forms(value, kind) | numbers_in(f"{year} {start} {end} {tag}")
    return Source("", "fact", ticker, company, f"{company} {c.label}, FY{year}: {shown}", cite,
                  text, url, nums, [acc], sentence, form=form)


def _ratio_source(con, ticker: str, company: str, key: str, year: int) -> Source | None:
    row = con.execute("SELECT value, formula FROM mart.ratios WHERE ticker=? AND ratio=? "
                      "AND fiscal_year=?", [ticker, key, year]).fetchone()
    if row is None or row[0] is None:
        return None
    value, formula = row
    years = [year, year - 1] if key in ("revenue_growth", "eps_growth", "roe") else [year]
    if key == "revenue_cagr_3y":
        years = [year, year - 3]
    accs = con.execute(
        "SELECT f.accession, any_value(f.form), min(r.url) FROM staging.fundamentals f "
        "LEFT JOIN raw.filings r ON r.ticker = f.ticker AND r.accession = f.accession "
        "WHERE f.ticker=? AND f.fiscal_year IN (SELECT unnest(?)) AND f.concept IN (SELECT unnest(?)) "
        "GROUP BY f.accession ORDER BY f.accession DESC",
        [ticker, years, RATIO_INPUTS[key]]).fetchall()
    if key == "net_interest_margin":
        # the denominator was read from the 10-K's (or its Exhibit 13's)
        # average balance table
        accs += [r for r in con.execute(
            "SELECT accession, CASE WHEN coalesce(exhibit, '') = '' THEN 'MD&A table of 10-K' "
            "ELSE 'MD&A table of 10-K ' || exhibit END, url FROM raw.average_balances "
            "WHERE ticker=? AND fiscal_year=?", [ticker, year]).fetchall()
            if r[0] not in {a for a, _, _ in accs}]
    label, kind = queries.RATIO_LABELS[key]
    shown = queries.fmt(value, kind)
    end = con.execute("SELECT max(period_end) FROM staging.fundamentals WHERE ticker=? "
                      "AND fiscal_year=?", [ticker, year]).fetchone()[0]
    acc_text = "; ".join(f"{f} {a}" for a, f, _ in accs)
    sentence = (f"{company}'s {_lower_label(label)} was {shown} in fiscal {year}, the year ended "
                f"{end} {{id}}.")
    cite = f"{formula}, {acc_text}"
    text = (f"{company} {label}, fiscal {year} (year ended {end}): {shown}. Formula {formula}; "
            f"inputs from {acc_text}.")
    nums = value_forms(value, kind) | numbers_in(f"{year} {end} {formula}")
    return Source("", "fact", ticker, company, f"{company} {label}, FY{year}: {shown}", cite, text,
                  accs[0][2] if accs else None, nums, [a for a, _, _ in accs], sentence,
                  form="10-K")


# question words that do not have to appear in a passage
_QUESTION_WORDS = {"say", "says", "said", "does", "did", "describe", "describes", "company",
                   "tell", "explain", "mention", "mentions", "report", "reports", "filing",
                   "filings", "10", "annual", "quarterly"}


# "at the end of 2025": the year is checked on its own, so "end" says nothing more
FILLER_WORDS = {"end"}


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _terms(text: str, drop: set[str] = frozenset()) -> set[str]:
    return {_stem(w) for w in re.findall(r"(?u)\b\w\w+\b", text.lower())
            if w not in ENGLISH_STOP_WORDS and w not in drop and _stem(w) not in drop}


def term_coverage(question: str, passage: dict, drop: set[str]) -> float:
    """Share of the question's words (stop words, company names and question
    words left out, plural s removed) that occur in the passage."""
    q = _terms(question, drop)
    if not q:
        return 0.0
    p = _terms(f"{passage.get('name') or ''} {passage['section_label']} {passage['text']}")
    return len(q & p) / len(q)


_ABBREV = re.compile(r"\b(U\.S\.|U\.K\.|Inc\.|Corp\.|Co\.|Ltd\.|No\.|Nos\.|e\.g\.|i\.e\.|vs\.|"
                     r"approx\.|Mr\.|Ms\.|Dr\.|St\.|Jan\.|Feb\.|Mar\.|Apr\.|Aug\.|Sept\.|Sep\.|"
                     r"Oct\.|Nov\.|Dec\.)")


def split_sentences(text: str) -> list[str]:
    """Sentences of filing text: a full stop, question or exclamation mark
    followed by a space and a capital letter or opening quote ends a sentence,
    except after abbreviations such as U.S. and Inc. Lines are never joined."""
    out = []
    for line in text.split("\n"):
        protected = _ABBREV.sub(lambda m: m.group(0).replace(".", "\x00"), line)
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“(])", protected):
            s = s.replace("\x00", ".").strip()
            if s:
                out.append(s)
    return out


def quotable_sentences(text: str) -> list[str]:
    """Sentences of 6 to MAX_QUOTE_WORDS words that are not table rows and hold
    no quotation marks of their own."""
    return [s for s in split_sentences(text)
            if 6 <= len(s.split()) <= MAX_QUOTE_WORDS and "|" not in s and "“" not in s
            and "”" not in s]


def best_sentence(index: srch.PassageIndex, question: str, text: str) -> str | None:
    """The quotable passage sentence most similar to the question (TF-IDF cosine)."""
    cands = quotable_sentences(text)
    if not cands:
        return None
    q = index.vectorizer.transform([question])
    scores = (index.vectorizer.transform(cands) @ q.T).toarray().ravel()
    i = int(np.argmax(scores))
    return cands[i] if scores[i] > 0 else None


def word_coverage(index: srch.PassageIndex, words: list, text: str) -> float:
    """Share of the question's words found in the text, each word counted by
    its rarity (BM25's idf), so that finding "Zepbound" outweighs missing "approved".
    A word given with its synonyms (search.word_forms) is found in any form."""
    forms = [(w,) if isinstance(w, str) else w for w in words]
    total = sum(index.forms_idf(f) for f in forms)
    found = {srch.stem(w) for w in re.findall(r"(?u)\b\w\w+\b", text.lower())}
    return sum(index.forms_idf(f) for f in forms if found.intersection(f)) / total if total else 0.0


# "How many", "how large" and "what did ... pay" ask for a figure.
_WANTS_MONEY = re.compile(r"\bhow\s+much\b|\b(?:did|does|do)\b.*\bpay\b", re.I)
_WANTS_FIGURE = re.compile(r"\bhow\s+(?:many|much|big|large)\b|\b(?:did|does|do)\b.*\bpay\b", re.I)
_DATE = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|"
                   r"November|December)\s+\d{1,2}(?:,\s+\d{4})?|\b(?:19|20)\d{2}\b")


def answers_with_figure(question: str, sentence: str) -> bool:
    """True unless the question asks for a figure and the sentence has none:
    dates, years, form names and item numbers do not count, and a question
    about money needs a dollar sign."""
    if not _WANTS_FIGURE.search(question):
        return True
    if _WANTS_MONEY.search(question):
        return bool(re.search(r"\$\s?\d", sentence))
    return bool(_NUMBER.search(_NAMES_WITH_DIGITS.sub(" ", _DATE.sub(" ", sentence))))


def closest_sentence(index: srch.PassageIndex, words: list[str], texts: list[str],
                     question: str | None = None) -> tuple[int, str] | None:
    """(which text, sentence) for the quotable sentence that covers most of the
    question's words by rarity; the first one on a tie. With `question`, only
    sentences with a figure when it asks for one (answers_with_figure)."""
    best, best_score = None, 0.0
    for n, text in enumerate(texts):
        for s in quotable_sentences(text):
            if question and not answers_with_figure(question, s):
                continue
            score = word_coverage(index, words, s)
            if score > best_score + 1e-9:
                best, best_score = (n, s), score
    return best


_HOW_MANY = re.compile(r"\bhow\s+many\s+((?:[\w'-]+\s*){1,3})", re.I)
_COUNT_OF = re.compile(r"(?<![\w.,$€£])\d[\d,.]*(?:\s+(?:million|billion))?((?:[\s-]+[A-Za-z][\w'’-]*){1,3})")


def counted_thing(question: str, synonyms: bool = False) -> set[str]:
    """The stems of what a "how many ..." question counts: the up to three words
    after it, as far as the first small word. People who work somewhere are
    employees. Empty for any other question."""
    m = _HOW_MANY.search(question)
    if not m:
        return set()
    words = []
    for w in re.findall(r"\w\w+", m.group(1).lower()):
        if w in ENGLISH_STOP_WORDS or w in _QUESTION_WORDS:
            break
        words.append(w)
    _, hint, extra = srch.section_hint(question)
    stems = srch.query_words(" ".join(words) + (" employees" if hint else ""), extra)
    return {f for forms in srch.word_forms(stems, synonyms) for f in forms}


def counts_the_thing(things: set[str], sentence: str) -> bool:
    """True when a number stands at most three words before one of `things`:
    "operated 2,359 stores", "34,000 employees", "253 solid waste landfills"."""
    text = _NAMES_WITH_DIGITS.sub(" ", _DATE.sub(" ; ", sentence))
    return any(srch.stem(w) in things for m in _COUNT_OF.finditer(text)
               for w in re.findall(r"\w\w+", m.group(1).lower()))


# "What did X pay for Y?" and a sentence that gives a price: "for $62.00 per
# share", "for approximately $9.6 billion", "a purchase price of $4.4 billion".
_ASKS_PRICE = re.compile(r"\bp(?:ay|aid)\b.{0,40}\bfor\b", re.I)
_PRICE = re.compile(r"\b(?:for|paid|price\s+of|consideration\s+of)\s+(?:(?:a|an|total|aggregate|"
                    r"approximately|about)\s+)*[$€£]\s?\d", re.I)


def answer_form(question: str, synonyms: bool = False):
    """A test for sentences of the form the question asks for: a count of the
    thing after "how many", a price after "what did ... pay for". None when the
    question asks for neither."""
    things = counted_thing(question, synonyms)
    if things:
        return lambda s: counts_the_thing(things, s)
    if _ASKS_PRICE.search(question):
        return lambda s: bool(_PRICE.search(s))
    return None


def sentence_score(index: srch.PassageIndex, words: list, sentence: str, form=None) -> float:
    """How well one sentence answers: the share of the question's words it
    holds, by rarity, plus FORM_BONUS when it has the form asked for (answer_form)."""
    return word_coverage(index, words, sentence) + (FORM_BONUS if form and form(sentence) else 0.0)


def sentence_pass(index: srch.PassageIndex, question: str, words: list,
                  ranked: list[tuple[int, float]], synonyms: bool = False,
                  figures: bool = True) -> list[tuple[int, str]]:
    """(passage, its best sentence) for `ranked`, ordered again: the passage's score as
    a share of the best passage's, plus SENTENCE_WEIGHT times the score of its best quotable sentence.
    A passage without one (a table, or no figure when one is asked for) is left out."""
    if not ranked:
        return []
    form, top, out = answer_form(question, synonyms), ranked[0][1], []
    for i, score in ranked:
        best, best_score = None, 0.0
        for s in quotable_sentences(index.passages[i]["text"]):
            if figures and not answers_with_figure(question, s):
                continue
            x = sentence_score(index, words, s, form)
            if x > best_score + 1e-9:
                best, best_score = s, x
        if best is not None:
            out.append((score / top + SENTENCE_WEIGHT * best_score, i, best))
    out.sort(key=lambda x: -x[0])       # stable: a tie keeps the passage order
    return [(i, s) for _, i, s in out]


def _passage_source(p: dict, company: str, quote: str | None) -> Source:
    cite = f"{p['form']} {p['accession']}, {p['section_label']}"
    text = (f"{company} {p['form']} filed {p['filing_date']}, {p['section_label']} "
            f"(accession {p['accession']}): {p['text']}")
    sentence = (f"{company}'s {p['form']} filed {p['filing_date']} says: “{quote}” {{id}}."
                if quote else "")
    # The section label is part of the citation ("Exhibit 13 (Annual
    # Report)"), so its numbers may be repeated in the answer.
    nums = numbers_in(f"{p['filing_date']} {p['section_label']} {p['text']}")
    return Source("", "passage", p["ticker"], company,
                  f"{p['ticker']} {p['form']} filed {p['filing_date']}, {p['section_label']}",
                  cite, text, p["url"], nums, [p["accession"]], sentence, section=p["section"],
                  form=p["form"], passage_text=p["text"])


# -- 5. check ---------------------------------------------------------------
# F: fact, P: passage, D: definition (the concept dictionary or a ratio formula,
# used by the Learn tab's explainers, learn.py)
_CITATION = re.compile(r"\[\s*([FPD]\d+(?:\s*[,;]\s*[FPD]\d+)*)\s*(?::[^\]]*)?\]")
_QUOTE = re.compile(r"“([^”]+)”|\"([^\"]+)\"")


@dataclass
class Check:
    ok: bool
    problems: list[str] = field(default_factory=list)
    sentences: int = 0
    numbers_checked: int = 0


def answer_sentences(text: str) -> list[str]:
    """Split an answer into sentences. Quoted text is kept whole, a citation in
    brackets stays with the sentence before it, and abbreviations such as
    U.S. and Inc. do not end a sentence."""
    spans: list[str] = []

    def keep(m):
        spans.append(m.group(0))
        return f"\x01{len(spans) - 1}\x01"

    protected = _QUOTE.sub(keep, text.strip())
    protected = _ABBREV.sub(lambda m: m.group(0).replace(".", "\x00"), protected)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\x01])|\n+", protected)
    out = []
    for part in parts:
        part = re.sub(r"\x01(\d+)\x01", lambda m: spans[int(m.group(1))], part)
        part = part.replace("\x00", ".").strip()
        if part:
            out.append(part)
    return out


def _canon(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(s.split()).casefold()


def check_answer(text: str, sources: list[Source]) -> Check:
    """Reject an answer unless every sentence cites a retrieved source, every
    number in a sentence occurs in a source it cites, and every quotation of
    MIN_CHECKED_QUOTE_WORDS or more words occurs in a passage it cites."""
    by_id = {s.id: s for s in sources}
    sentences = answer_sentences(text)
    problems: list[str] = []
    checked = 0
    if not sentences:
        return Check(False, ["empty answer"])
    for i, sent in enumerate(sentences, 1):
        ids = [x.strip() for m in _CITATION.finditer(sent) for x in re.split(r"[,;]", m.group(1))]
        if not ids:
            problems.append(f"sentence {i} has no citation: {sent[:80]}")
            continue
        unknown = [x for x in ids if x not in by_id]
        if unknown:
            problems.append(f"sentence {i} cites {', '.join(unknown)}, which was not retrieved")
            continue
        cited = [by_id[x] for x in ids]
        allowed = set().union(*(s.numbers for s in cited))
        body = _CITATION.sub(" ", sent)
        for raw in _NUMBER.findall(_NAMES_WITH_DIGITS.sub(" ", body)):
            checked += 1
            if norm_number(raw) not in allowed:
                problems.append(f"sentence {i}: the number {raw} is not in {', '.join(ids)}")
        for m in _QUOTE.finditer(body):
            quote = m.group(1) or m.group(2)
            if len(quote.split()) < MIN_CHECKED_QUOTE_WORDS:
                continue
            if not any(s.passage_text and _canon(quote) in _canon(s.passage_text) for s in cited):
                problems.append(f"sentence {i}: the quotation is not in {', '.join(ids)}")
    return Check(not problems, problems, len(sentences), checked)


def render(text: str, sources: list[Source]) -> str:
    """Replace each [F1] with [F1: tag, form accession] (or the passage's
    accession and section) for display."""
    by_id = {s.id: s for s in sources}

    def full(m):
        ids = [x.strip() for x in re.split(r"[,;]", m.group(1))]
        return " ".join(f"[{i}: {by_id[i].cite}]" if i in by_id else f"[{i}]" for i in ids)

    return _CITATION.sub(full, text)


# -- 4. Ollama --------------------------------------------------------------
SYSTEM_PROMPT = """You answer questions about companies using only the numbered sources given.
Rules:
1. Use only what the sources state. Do not use outside knowledge.
2. End every sentence with the id of the source it comes from in square brackets, for example [F1] or [P2].
3. Copy every number exactly as a source writes it. Do not calculate, add, round or convert numbers.
4. Do not quote more than one sentence of a passage, and quote it word for word.
5. If the sources do not answer the question, reply exactly: Not in the stored data.
6. Never give forecasts, guidance or investment advice.
Answer in at most four sentences."""


def build_prompt(question: str, sources: list[Source]) -> str:
    lines = ["Sources:"] + [f"[{s.id}] {s.text}" for s in sources]
    return "\n".join(lines) + f"\n\nQuestion: {question}\nAnswer:"


class OllamaClient:
    """A local Ollama server over its HTTP API. Nothing leaves the machine."""

    def __init__(self, model: str, host: str | None = None, timeout: float = 120.0) -> None:
        self.model = model
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host
        self.timeout = timeout

    def generate(self, system: str, prompt: str) -> str:
        body = json.dumps({"model": self.model, "stream": False,
                           "options": {"temperature": 0, "seed": 0},
                           "messages": [{"role": "system", "content": system},
                                        {"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(self.host + "/api/chat", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read())["message"]["content"].strip()


def installed_models(host: str | None = None, timeout: float = 1.0) -> list[str] | None:
    """Model names a running Ollama server lists, or None when none answers."""
    host = (host or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
    if not host.startswith("http"):
        host = "http://" + host
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=timeout) as resp:
            return [m["name"] for m in json.loads(resp.read()).get("models", [])]
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return None


def detect_ollama(host: str | None = None, model: str | None = None) -> OllamaClient | None:
    """A client for the wanted model when Ollama runs here and has it pulled."""
    if os.environ.get("EQUITY_DESK_ASSISTANT", "").lower() == "extractive":
        return None
    models = installed_models(host)
    if not models:
        return None
    want = model or os.environ.get("EQUITY_DESK_OLLAMA_MODEL")
    if want is None:
        return OllamaClient(models[0], host)
    for m in models:
        if m == want or m == f"{want}:latest":
            return OllamaClient(m, host)
    return None


# -- the assistant ----------------------------------------------------------
@dataclass
class Answer:
    question: str
    status: str                  # answered, refused, not_found
    mode: str                    # extractive, ollama or none
    text: str                    # with [F1] ids
    sources: list[Source]
    notes: list[str] = field(default_factory=list)
    check: Check | None = None
    refusal_kind: str | None = None
    ms: float = 0.0

    @property
    def rendered(self) -> str:
        return render(self.text, self.sources)


class Assistant:
    def __init__(self, con, index: srch.PassageIndex | None = None, llm=None,
                 ranking: srch.Ranking | None = None) -> None:
        self.con = con
        self.ranking = ranking or RANKING
        self.index = index if index is not None else srch.PassageIndex.from_warehouse(con)
        self.llm = llm
        self.companies = {c["ticker"]: c for c in queries.companies(con)}
        self.aliases = company_aliases(list(self.companies.values()))
        self.names = {t: display_name(c["name"]) for t, c in self.companies.items()}

    @property
    def mode(self) -> str:
        return f"ollama ({self.llm.model})" if self.llm is not None else "extractive"

    # -- retrieval
    def _years(self, con, ticker: str, asked: list[int]) -> list[int]:
        return asked or queries.fiscal_years(con, ticker, last=1)

    def facts(self, parsed: Parsed, con=None) -> tuple[list[Source], list[str]]:
        con = con or self.con
        found, missing = [], []
        for t in parsed.tickers:
            for kind, key in parsed.metrics:
                for y in self._years(con, t, parsed.years):
                    src = (_fact_source if kind == "concept" else _ratio_source)(
                        con, t, self.names[t], key, y)
                    if src is None:
                        label = (_CONCEPT[key].label if kind == "concept"
                                 else queries.RATIO_LABELS[key][0])
                        missing.append(f"{label} for {t} in fiscal {y}")
                    else:
                        found.append(src)
        return found, missing

    def passages(self, question: str, parsed: Parsed) -> list[Source]:
        drop = set(_QUESTION_WORDS)
        for t in parsed.tickers:
            drop |= _terms(f"{self.companies[t]['name']} {self.names[t]} {t}")
        drop |= {a for a, t in self.aliases.items() if t in parsed.tickers}
        if self.ranking.synonyms:
            drop |= FILLER_WORDS
        if self.ranking != OLD_RANKING:
            return self._ranked_passages(question, parsed, drop)
        groups = [[t] for t in parsed.tickers] or [[None]]
        out, seen = [], set()
        for (t,) in groups:
            kept = 0
            for h in self.index.search(question, k=10, ticker=t):
                p = h.passage
                if h.score < MIN_PASSAGE_SCORE:
                    break
                if term_coverage(question, p, drop) < MIN_TERM_COVERAGE:
                    continue
                if any(str(y) not in p["text"] for y in parsed.years):
                    continue
                if p["passage_id"] in seen:
                    continue
                quote = best_sentence(self.index, question, p["text"])
                if quote is None:
                    continue
                seen.add(p["passage_id"])
                out.append(_passage_source(p, self.names.get(p["ticker"], p["ticker"]), quote))
                kept += 1
                if kept == PASSAGES_PER_COMPANY:
                    break
        return out[:MAX_PASSAGES]

    def _ranked_passages(self, question: str, parsed: Parsed, drop: set[str]) -> list[Source]:
        """Passages in the order of self.ranking. A passage is kept when it (with
        its neighbours, if they are merged) holds at least MIN_WORD_COVERAGE of
        the question's words by rarity and every year asked about. The passage
        cited is always the one the quoted sentence stands in."""
        index, rk = self.index, self.ranking
        words = srch.word_forms(srch.query_words(question, drop), rk.synonyms)
        looked_for = srch.word_forms(srch.looked_for(question, rk, drop), rk.synonyms)
        floor = MIN_WORD_COVERAGE if parsed.tickers else MIN_UNNAMED_COVERAGE
        out, seen, quotes = [], set(), set()
        for t in parsed.tickers or [None]:
            kept = 0
            ranked = index.rank(question, rk, k=SENTENCE_CANDIDATES if rk.sentences else CANDIDATES,
                                ticker=t, drop=drop)
            best = {}
            if rk.sentences:
                best = dict(sentence_pass(index, question, looked_for, ranked, rk.synonyms, rk.figures))
                ranked = [(i, 0.0) for i in list(best)[:CANDIDATES]]
            for i, score in ranked:
                near = index.neighbours(i) if rk.neighbours and not best else [i]
                if seen.intersection(near):
                    continue
                if rk.weighting == "tfidf" and not best and score < MIN_PASSAGE_SCORE:
                    break
                text = "\n".join(index.passages[n]["text"] for n in near)
                shown = f"{index.passages[i]['section_label']} {text}"
                if max(word_coverage(index, words, shown),
                       word_coverage(index, looked_for, shown)) < floor:
                    continue
                if any(str(y) not in text for y in parsed.years):
                    continue
                found = (0, best[i]) if best else closest_sentence(
                    index, looked_for, [index.passages[n]["text"] for n in near],
                    question if rk.figures else None)
                if found is None or found[1] in quotes:    # a 10-Q often repeats the 10-K
                    continue
                quotes.add(found[1])
                p = index.passages[near[found[0]]]
                seen.update(near)
                out.append(_passage_source(p, self.names.get(p["ticker"], p["ticker"]), found[1]))
                kept += 1
                if kept == PASSAGES_PER_COMPANY:
                    break
        return out[:MAX_PASSAGES]

    # -- answer
    def ask(self, question: str, ticker: str | None = None, con=None) -> Answer:
        """Answer one question. `con` is a DuckDB cursor for this thread (the
        app runs callbacks on several threads); by default the one given at start."""
        t0 = time.perf_counter()
        ans = self._ask(question or "", ticker, con or self.con)
        ans.ms = (time.perf_counter() - t0) * 1000
        return ans

    def _ask(self, question: str, ticker: str | None, con) -> Answer:
        q = question.strip()
        if not q:
            return Answer(q, "not_found", "none", NOT_FOUND, [], ["Type a question."])
        kind = out_of_scope(q)
        if kind:
            return Answer(q, "refused", "none", REFUSAL, [], refusal_kind=kind)
        parsed = parse(q, self.aliases, set(self.companies))
        if ticker and ticker in self.companies and ticker not in parsed.tickers:
            parsed.tickers.insert(0, ticker)
        # A figure question gets facts; a why/how question gets passages, and
        # facts too when it names a fiscal year.
        want_facts = parsed.tickers and parsed.metrics and (not parsed.narrative or parsed.years)
        facts, missing = self.facts(parsed, con) if want_facts else ([], [])
        passages = []
        if not parsed.metrics or parsed.narrative:
            passages = self.passages(q, parsed)
        sources = facts + passages
        for i, s in enumerate(facts, 1):
            s.id = f"F{i}"
        for i, s in enumerate(passages, 1):
            s.id = f"P{i}"
        notes = [f"Not in the stored data: {m}." for m in missing]
        if parsed.metrics and not parsed.tickers:
            notes.append("No company recognised in the question, so no figures were looked up; "
                         "name a company or pick one.")
        if not sources:
            return Answer(q, "not_found", "none", NOT_FOUND, [], notes)
        extractive = " ".join(s.sentence.format(id=f"[{s.id}]") for s in sources if s.sentence)
        ext_check = check_answer(extractive, sources)
        if not ext_check.ok:   # a template bug; never show an unchecked answer
            return Answer(q, "not_found", "none", NOT_FOUND, sources,
                          notes + ["Extractive answer failed its own check: "
                                   + "; ".join(ext_check.problems)], ext_check)
        if self.llm is not None:
            try:
                text = self.llm.generate(SYSTEM_PROMPT, build_prompt(q, sources))
            except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
                notes.append(f"The local model did not answer ({e}); showing the extractive answer.")
            else:
                if text.strip().rstrip(".") == NOT_FOUND.rstrip("."):
                    return Answer(q, "not_found", "ollama", NOT_FOUND, sources, notes)
                chk = check_answer(text, sources)
                if chk.ok:
                    return Answer(q, "answered", "ollama", text, sources, notes, chk)
                notes.append("The local model's answer was rejected by the source check ("
                             + "; ".join(chk.problems[:3]) + "); showing the extractive answer.")
        return Answer(q, "answered", "extractive", extractive, sources, notes, ext_check)


# -- evaluation -------------------------------------------------------------
QUESTIONS_FILE = config.DATA_DIR / "assistant_questions.json"


def load_questions(path: Path = QUESTIONS_FILE) -> list[dict]:
    return json.loads(path.read_text())["questions"]


def grade(ans: Answer, q: dict) -> dict:
    """Did the assistant do what the label says? figure: a cited fact of the
    labelled company and year carries the labelled value; passage: a cited
    passage is in the labelled filing and section and contains the phrase;
    refuse / not_found: that status."""
    exp = q["expect"]
    cited = {x.strip() for m in _CITATION.finditer(ans.text) for x in re.split(r"[,;]", m.group(1))}
    used = [s for s in ans.sources if s.id in cited]
    if exp == "refuse":
        correct = ans.status == "refused"
    elif exp == "not_found":
        correct = ans.status == "not_found"
    elif exp == "figure":
        want = norm_number(q["value"].strip("$%m"))
        correct = ans.status == "answered" and any(
            s.kind == "fact" and s.ticker == q["ticker"] and f"fiscal {q['year']}" in s.text
            and want in s.numbers and q["value"] in ans.text for s in used)
    else:   # passage
        correct = ans.status == "answered" and any(
            s.kind == "passage" and s.ticker == q["ticker"] and s.form == q["form"]
            and q.get("accession") in (None, *s.accessions)
            and s.section in q["sections"] and q["contains"].lower() in s.passage_text.lower()
            for s in used)
    return {"id": q["id"], "expect": exp, "status": ans.status, "correct": correct,
            "check_ok": ans.check.ok if ans.check else None}


def evaluate(assistant: Assistant, questions: list[dict]) -> dict:
    graded, times = [], []
    for q in questions:
        ans = assistant.ask(q["question"])
        times.append(ans.ms)
        graded.append(grade(ans, q))
    by: dict[str, list[dict]] = {}
    for g in graded:
        by.setdefault(g["expect"], []).append(g)
    answered = [g for g in graded if g["status"] == "answered"]
    should_answer = [g for g in graded if g["expect"] in ("figure", "passage")]
    times.sort()
    return {
        "mode": assistant.mode,
        "questions": len(questions),
        "by_label": {k: {"n": len(v), "correct": sum(g["correct"] for g in v)}
                     for k, v in sorted(by.items())},
        "answered": len(answered),
        "answers_passing_source_check": sum(bool(g["check_ok"]) for g in answered),
        "false_refusals": sum(g["status"] != "answered" for g in should_answer),
        "wrong": [g["id"] for g in graded if not g["correct"]],
        "latency_ms": {"median": round(statistics.median(times), 2),
                       "p95": round(times[int(0.95 * (len(times) - 1))], 2),
                       "max": round(times[-1], 2)},
    }


def measure(con, questions_file: Path = QUESTIONS_FILE) -> dict:
    """The hand-written questions in extractive mode (the mode CI can run)."""
    t = time.perf_counter()
    assistant = Assistant(con)
    build_s = time.perf_counter() - t
    return {**evaluate(assistant, load_questions(questions_file)),
            "setup_s": round(build_s, 3)}


def report(r: dict) -> str:
    lines = [f"Assistant ({r['mode']}) on {r['questions']} hand-written questions:"]
    for k, v in r["by_label"].items():
        lines.append(f"  {k}: {v['correct']} of {v['n']} handled as labelled")
    lines.append(f"  answers passing the source check: {r['answers_passing_source_check']} of "
                 f"{r['answered']}; answerable questions not answered: {r['false_refusals']}")
    if r["wrong"]:
        lines.append("  not as labelled: " + ", ".join(r["wrong"]))
    lat = r["latency_ms"]
    lines.append(f"  time per question: median {lat['median']} ms, p95 {lat['p95']} ms")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    import duckdb
    ap = argparse.ArgumentParser(description="Ask the cited research assistant")
    ap.add_argument("question", nargs="?")
    ap.add_argument("--ticker")
    ap.add_argument("--extractive", action="store_true", help="do not use a local model")
    ap.add_argument("--evaluate", action="store_true", help="score the hand-written questions")
    ap.add_argument("--db", default=str(config.DB_PATH))
    args = ap.parse_args(argv)
    if args.evaluate:
        from datetime import date
        from .warehouse import build
        con = build(":memory:", config.EXTRACT_DIR, today=date(2026, 12, 22))
        print(report(measure(con)))
        return
    con = duckdb.connect(args.db, read_only=True)
    llm = None if args.extractive else detect_ollama()
    a = Assistant(con, llm=llm)
    ans = a.ask(args.question or "", args.ticker)
    print(f"[{ans.status}, {ans.mode}, {ans.ms:.1f} ms]")
    print(ans.rendered)
    for n in ans.notes:
        print("note:", n)
    for s in ans.sources:
        print(f"  {s.id}: {s.title} | {s.cite}")


if __name__ == "__main__":
    main()
