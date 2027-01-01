"""How much of a country's revenue change is the exchange rate
(exchange_rates.py, mart.fiscal_year_rates, mart.currency_effects).

Worked by hand
--------------
Eli Lilly, Japan, fiscal 2025 (10-K 0000059478-26-000013, Note 2, geographic
table, $m: "Japan | 2,132.0 | 1,815.0 | 1,673.0"). Calendar fiscal years, so
the quarter ends are the calendar ones. Yen per dollar, copied from
fx/rates_of_exchange.csv (record_date = effective_date):

    2023-12-31 141.47   2024-03-31 151.34   2024-06-30 160.63
    2024-09-30 142.47   2024-12-31 156.85   2025-03-31 149.36
    2025-06-30 144.3    2025-09-30 148.0    2025-12-31 156.61

    FY2024 average = (141.47/2 + 151.34 + 160.63 + 142.47 + 156.85/2) / 4
                   = (70.735 + 454.44 + 78.425) / 4 = 603.6 / 4 = 150.9
    FY2025 average = (156.85/2 + 149.36 + 144.3 + 148.0 + 156.61/2) / 4
                   = (78.425 + 441.66 + 78.305) / 4 = 598.39 / 4 = 149.5975
    local sales      1,815 x 150.9 = 273,883.5   2,132 x 149.5975 = 318,941.87
    local effect     (318,941.87 - 273,883.5) / 150.9 = 298.5975
    currency effect  2,132 - 1,815 - 298.5975 = 18.4025   (a slightly firmer yen)

An amendment of 2024-09-16 (140.04) falls between two quarter ends and is not
read.

AMD, Japan, fiscal 2022: $4,177m (10-K 0000002488-25-000012), after $2,381m
(10-K 0000002488-24-000012).
Fiscal 2022 ran from 2021-12-26 to 2022-12-31. On 2021-12-25 the rate in force is still that of 2021-09-30, and
on 2022-06-25 it is the amendment of 2022-06-15:

    FY2022: 112.01, 115.04, 134.46 (amended), 136.27, 131.83
"""

from __future__ import annotations

import csv
import json
import re

import duckdb
import pytest

from equity_desk import config, pipeline
from equity_desk import evaluation as E
from equity_desk import exchange_rates as er
from equity_desk import view_trace as vt
from equity_desk.transform import load_models, render
from equity_desk.views import segments as sgv


def effect(con, ticker, year, country):
    return next(r for r in er.effects(con, ticker)
                if (r["fiscal_year"], r["country"]) == (year, country))


def test_lilly_japan_2025_worked_by_hand(wh):
    raw = {(r["record_date"], r["effective_date"]): r["exchange_rate"]
           for r in er.read(config.EXTRACT_DIR / er.FILE)
           if (r["country"], r["currency"]) == ("Japan", "Yen")}
    days = ["2023-12-31", "2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31",
            "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]
    yen = [141.47, 151.34, 160.63, 142.47, 156.85, 149.36, 144.3, 148.0, 156.61]
    assert [float(raw[d, d]) for d in days] == yen
    assert float(raw["2024-06-30", "2024-09-16"]) == 140.04

    r = effect(wh, "LLY", 2025, "Japan")
    assert (r["revenue"], r["prior_revenue"], r["currency"]) == (2_132e6, 1_815e6, "JPY")
    assert r["accession"] == r["prior_accession"] == "0000059478-26-000013"
    assert r["prior_average_rate"] == pytest.approx(150.9, abs=1e-9)
    assert r["average_rate"] == pytest.approx(149.5975, abs=1e-9)
    assert r["local_effect"] == pytest.approx(298.5975e6, abs=100)
    assert r["currency_effect"] == pytest.approx(18.4025e6, abs=100)
    assert r["currency_effect"] + r["local_effect"] == pytest.approx(317e6, abs=0.01)
    rates = er.year_rates(wh, "LLY")
    assert [q["rate"] for q in rates[2024, "JPY"]] == yen[:5]
    assert [q["rate"] for q in rates[2025, "JPY"]] == yen[4:]


def test_amd_japan_2022_reads_the_amended_yen(wh):
    r = effect(wh, "AMD", 2022, "Japan")
    assert (r["revenue"], r["prior_revenue"]) == (4_177e6, 2_381e6)
    assert (r["accession"], r["prior_accession"]) == ("0000002488-25-000012", "0000002488-24-000012")
    got = er.year_rates(wh, "AMD")[2022, "JPY"]
    assert [q["rate"] for q in got] == [112.01, 115.04, 134.46, 136.27, 131.83]
    # 2021-12-25 still reads the third quarter's rate; 2022-06-25 the amendment.
    assert (got[0]["quarter_end"], got[0]["effective_date"]) == ("2021-12-25", "2021-09-30")
    assert (got[2]["quarter_end"], got[2]["effective_date"]) == ("2022-06-25", "2022-06-15")
    # (112.01/2 + 115.04 + 134.46 + 136.27 + 131.83/2) / 4 = 507.69 / 4
    assert r["average_rate"] == pytest.approx(126.9225, abs=1e-9)
    assert r["prior_average_rate"] == pytest.approx(108.30375, abs=1e-9)
    # (4,177 x 126.9225 - 2,381 x 108.30375) / 108.30375 = 2,514.08
    assert r["local_effect"] == pytest.approx(2_514.08e6, abs=5e3)
    assert r["currency_effect"] == pytest.approx(-718.08e6, abs=5e3)


# --------------------------------------------------------------- a toy company
#: Yen per dollar: 90 through 2020, then 110, 100, 100 and 90. FY2021 averages
#: (90/2 + 110 + 100 + 100 + 90/2) / 4 = 100, against 90 the year before.
YEN = [("2019-12-31", 90), ("2020-03-31", 90), ("2020-06-30", 90), ("2020-09-30", 90),
       ("2020-12-31", 90), ("2021-03-31", 110), ("2021-06-30", 100), ("2021-09-30", 100),
       ("2021-12-31", 90)]


def toy(revenue, rates=None, places=None):
    """The three models run on hand-made tables. revenue: (year, member, $,
    accession[, kind]); rates: (currency, record_date, effective_date, rate);
    places: (ticker, member, country, currency, from, to)."""
    con = duckdb.connect()
    for s in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA {s}")
    con.execute("CREATE TABLE raw.segment_facts (ticker VARCHAR, fiscal_year INTEGER, member VARCHAR, "
                "label VARCHAR, kind VARCHAR, value DOUBLE, accession VARCHAR, filed DATE, "
                "period_start DATE, period_end DATE, counted BOOLEAN, measure VARCHAR, axis VARCHAR)")
    for year, member, value, accession, *kind in revenue:
        con.execute("INSERT INTO raw.segment_facts VALUES ('TOY', ?, ?, ?, ?, ?, ?, ?, ?, ?, true, "
                    "'revenue', 'geography')",
                    [year, member, member, kind[0] if kind else "segment", value, accession,
                     f"{accession[-4:]}-02-01", f"{year}-01-01", f"{year}-12-31"])
    # The newest 10-K that prints a year, as the real staging view picks it.
    con.execute("CREATE TABLE staging.stg_segment_revenue AS SELECT * FROM raw.segment_facts "
                "QUALIFY filed = max(filed) OVER (PARTITION BY ticker, fiscal_year)")
    con.execute("CREATE TABLE staging.fiscal_quarters (ticker VARCHAR, fiscal_year INTEGER, "
                "fiscal_quarter INTEGER, period_start DATE, period_end DATE)")
    con.execute("CREATE TABLE raw.exchange_rates (record_date DATE, effective_date DATE, "
                "country VARCHAR, currency VARCHAR, exchange_rate DOUBLE, source_line INTEGER, "
                "source_url VARCHAR, retrieved_at VARCHAR)")
    rates = rates if rates is not None else [("JPY", d, d, v) for d, v in YEN]
    for i, (cur, rec, eff, v) in enumerate(rates):
        con.execute("INSERT INTO raw.exchange_rates VALUES (?, ?, ?, ?, ?, ?, 'u', 't')",
                    [rec, eff, cur, cur, v, i])
    con.execute("CREATE TABLE raw.treasury_rate_names AS SELECT DISTINCT currency, "
                "lower(currency) AS plural, country AS treasury_country, currency AS treasury_currency "
                "FROM raw.exchange_rates")
    con.execute("CREATE TABLE raw.country_currencies (ticker VARCHAR, member VARCHAR, country VARCHAR, "
                "currency VARCHAR, valid_from DATE, valid_to DATE, note VARCHAR)")
    for row in places or [(None, "country:JP", "Japan", "JPY"), (None, "country:US", "United States", "USD"),
                          (None, "toy:ChinaAndHongKongMember", "China", None)]:
        start, end = row[4:] or ("1900-01-01", "9999-12-31")
        con.execute("INSERT INTO raw.country_currencies VALUES (?, ?, ?, ?, ?, ?, NULL)",
                    [*row[:4], start, end])
    models = load_models()
    for name in ("stg_exchange_rates", "fiscal_year_rates", "currency_effects"):
        m = models[name]
        con.execute(f"CREATE TABLE {m.schema}.{name} AS {render(m, models, {})}")
    return con


def toy_row(con, member, year=2021):
    return next(r for r in er.effects(con, "TOY") if (r["member"], r["fiscal_year"]) == (member, year))


def test_a_ten_percent_currency_fall_with_flat_local_sales_is_all_currency():
    """The yen goes from 90 to 100 a dollar, so one yen is worth 10% less
    (1/100 against 1/90). Sales of 90,000 yen in both years are $1,000 and
    then $900: the whole -$100 is the currency."""
    r = toy_row(toy([(2020, "country:JP", 1000, "K-2021"), (2021, "country:JP", 900, "K-2022")]),
                "country:JP")
    assert (r["prior_average_rate"], r["average_rate"]) == (90, 100)
    assert (r["change"], r["reason"]) == (-100, None)
    assert r["currency_effect"] == pytest.approx(-100, abs=1e-9)
    assert r["local_effect"] == pytest.approx(0, abs=1e-9)


def test_flat_rates_leave_every_dollar_with_local_sales():
    flat = [("JPY", d, d, 90) for d, _ in YEN]
    r = toy_row(toy([(2020, "country:JP", 1000, "K-2021"), (2021, "country:JP", 1300, "K-2022")], flat),
                "country:JP")
    assert (r["currency_effect"], r["local_effect"]) == (pytest.approx(0, abs=1e-9), pytest.approx(300))


def test_every_other_part_has_its_reason_and_no_effect():
    members = {"country:US": "US dollars", "srt:EuropeMember": "not one country",
               "us-gaap:EMEAMember": "not one country", "srt:AsiaPacificMember": "not one country",
               "toy:ChinaAndHongKongMember": "more than one currency",
               "country:ZZ": "country not in the currency map"}
    rows = [(y, m, 100, f"K-{y + 1}") for y in (2020, 2021) for m in members]
    rows += [(2021, "country:JP", 50, "K-2022"), (2020, "toy:Elim", -5, "K-2021", "elimination"),
             (2021, "toy:Elim", -5, "K-2022", "elimination")]
    con = toy(rows)
    want = {**members, "country:JP": "no prior year", "toy:Elim": "elimination or corporate item"}
    for member, reason in want.items():
        r = toy_row(con, member)
        assert r["reason"] == reason, member
        assert reason in er.REASONS
        assert [r[k] for k in ("currency_effect", "local_effect", "average_rate",
                               "prior_average_rate")] == [None] * 4, member
    # A region's own change is not repeated here; a mapped country's is.
    assert toy_row(con, "srt:EuropeMember")["change"] is None
    assert toy_row(con, "country:US")["change"] == 0


def test_a_missing_quarter_end_means_no_rate_rather_than_a_shorter_average():
    late = [("JPY", d, d, v) for d, v in YEN if d > "2020-01-01"]       # none on 2019-12-31
    con = toy([(2020, "country:JP", 1000, "K-2021"), (2021, "country:JP", 900, "K-2022")], late)
    r = toy_row(con, "country:JP")
    assert (r["reason"], r["currency_effect"]) == ("no exchange rate", None)


def test_an_amended_rate_counts_only_from_the_day_it_takes_effect():
    revenue = [(2020, "country:JP", 1000, "K-2021"), (2021, "country:JP", 900, "K-2022")]
    base = [("JPY", d, d, v) for d, v in YEN]
    # Amended on 2021-05-20, between two quarter ends whose own rates follow:
    # neither 2021-03-31 (not in force yet) nor 2021-06-30 (replaced) reads it.
    con = toy(revenue, base + [("JPY", "2021-03-31", "2021-05-20", 500)])
    assert [q["rate"] for q in er.year_rates(con, "TOY")[2021, "JPY"]] == [90, 110, 100, 100, 90]
    assert con.execute("SELECT count(*) FROM staging.stg_exchange_rates WHERE amended").fetchone() == (1,)
    # With no row of its own for 2021-06-30, that day reads the amendment.
    con = toy(revenue, [r for r in base if r[1] != "2021-06-30"]
              + [("JPY", "2021-03-31", "2021-05-20", 120)])
    assert [q["rate"] for q in er.year_rates(con, "TOY")[2021, "JPY"]] == [90, 110, 120, 100, 90]


def test_croatia_is_not_split_across_the_euro_and_is_split_after_it():
    places = [(None, "country:HR", "Croatia", "HRK", "1900-01-01", "2022-12-31"),
              (None, "country:HR", "Croatia", "EUR", "2023-01-01", "9999-12-31")]
    ends = [f"{y}-{md}" for y in range(2020, 2025) for md in ("03-31", "06-30", "09-30", "12-31")]
    rates = ([("HRK", d, d, 7.5) for d in ends if d < "2023"]
             + [("EUR", d, d, 0.8 if d < "2024" else 1.0) for d in ends])
    con = toy([(y, "country:HR", 100, f"K-{y + 1}") for y in (2021, 2022, 2023, 2024)], rates, places)
    got = {y: toy_row(con, "country:HR", y) for y in (2021, 2022, 2023, 2024)}
    assert {y: (r["currency"], r["reason"]) for y, r in got.items()} == {
        2021: ("HRK", "no prior year"), 2022: ("HRK", None),
        2023: ("EUR", "currency changed"), 2024: ("EUR", None)}
    # FY2023 averages 0.8; FY2024 (0.8/2 + 1 + 1 + 1 + 1/2) / 4 = 0.975, so
    # flat dollars are (97.5 - 80) / 0.8 = 21.875 more euros of sales.
    assert got[2024]["local_effect"] == pytest.approx(21.875)
    assert got[2024]["currency_effect"] == pytest.approx(-21.875)
    # The committed map says the same.
    rows = [r for r in er.read(er.COUNTRY_FILE) if r["member"] == "country:HR"]
    assert [(r["currency"], r["valid_from"], r["valid_to"]) for r in rows] == [
        ("HRK", "", "2022-12-31"), ("EUR", "2023-01-01", "")]


def test_the_year_before_comes_from_the_same_10k_when_it_prints_it():
    """The later 10-K restates 2020 from 1,000 to 800, so the change is 100."""
    con = toy([(2020, "country:JP", 1000, "K-2021"), (2021, "country:JP", 900, "K-2022"),
               (2020, "country:JP", 800, "K-2022")])
    r = toy_row(con, "country:JP")
    assert (r["prior_revenue"], r["prior_accession"], r["change"]) == (800, "K-2022", 100)
    # (900 x 100 - 800 x 90) / 90 = 200, and 100 - 200 = -100
    assert (r["local_effect"], r["currency_effect"]) == (pytest.approx(200), pytest.approx(-100))


def test_a_company_row_wins_over_the_general_one():
    con = toy([(2020, "country:CN", 10, "K-2021"), (2021, "country:CN", 12, "K-2022")],
              [("CNY", d, d, 7) for d, _ in YEN],
              [(None, "country:CN", "China", "CNY"), ("TOY", "country:CN", "China", None)])
    assert toy_row(con, "country:CN")["reason"] == "more than one currency"


# ------------------------------------------------------- the map and the mart
def test_the_map_covers_every_country_in_the_stored_10ks(wh):
    """Every country: member has an entry, no currency is without a Treasury
    name (the New Zealand dollar is named for mart.macro_fx_check only), and a China line whose own label says more than mainland China has
    no single currency."""
    assert wh.execute("SELECT DISTINCT member FROM raw.segment_facts WHERE axis = 'geography' "
                      "AND kind = 'segment' AND member LIKE 'country:%' AND member NOT IN "
                      "(SELECT member FROM raw.country_currencies)").fetchall() == []
    named = {r["currency"] for r in er.read(er.NAMES_FILE)}
    used = {r["currency"] for r in er.read(er.COUNTRY_FILE)} - {"", "USD"}
    assert used | {"NZD"} == named
    broad = wh.execute(
        "SELECT ticker, fiscal_year, label, reason FROM mart.currency_effects WHERE country = 'China' "
        "AND (label ILIKE '%hong kong%' OR label ILIKE '%region%' OR label ILIKE '%greater%' "
        "OR label ILIKE '%taiwan%') AND label NOT ILIKE '%excluding hong kong%'").fetchall()
    assert broad and all(r[3] == "more than one currency" for r in broad), broad


def test_the_committed_effects_are_those_quoted(wh):
    assert dict(wh.execute("SELECT coalesce(reason, 'split'), count(*) FROM mart.currency_effects "
                           "GROUP BY 1").fetchall()) == {
        "split": 617, "not one country": 1334, "US dollars": 512, "no prior year": 104,
        "more than one currency": 53, "elimination or corporate item": 22}
    n, worst = wh.execute("SELECT count(DISTINCT ticker), max(abs(change - currency_effect - "
                          "local_effect)) FROM mart.currency_effects WHERE reason IS NULL").fetchone()
    assert n == 29 and worst < 1


# ----------------------------------------------------------- fetch and validate
class PagedSession:
    """Two rows a page; `total` is what the API says there are."""
    def __init__(self, rows, total=None):
        self.rows, self.total, self.urls = rows, len(rows) if total is None else total, []

    def get(self, url, headers, timeout):
        self.urls.append(url)
        page = int(re.search(r"page\[number\]=(\d+)", url)[1])
        body = json.dumps({"data": self.rows[2 * page - 2:2 * page],
                           "meta": {"total-count": self.total,
                                    "total-pages": (len(self.rows) + 1) // 2}}).encode()
        return type("Resp", (), {"status_code": 200, "content": body})()


def api_row(country, day, rate, effective=None, line="1"):
    return {"record_date": day, "country": country, "currency": "Yen", "exchange_rate": rate,
            "effective_date": effective or day, "src_line_nbr": line, "country_currency_desc": "x"}


def test_fetch_reads_every_page_and_lists_the_file(tmp_path):
    from equity_desk.fetch import fetch_exchange_rates
    from equity_desk.ingest import PoliteClient
    extract = tmp_path / "extract"
    extract.mkdir()
    kept = {"file": "sec/x.json", "url": "u", "retrieved_at": "t", "licence": "l"}
    (extract / "manifest.json").write_text(json.dumps({"generated_at": "g", "files": [kept]}))
    rows = [api_row("Japan", "2024-06-30", "160.63"), api_row("Japan", "2024-03-31", "151.340"),
            api_row("Japan", "2024-06-30", "140.04", "2024-09-16")]
    session = PagedSession(rows)
    client = PoliteClient(tmp_path / "raw", "test", session=session, sleep=lambda s: None)
    m = fetch_exchange_rates(extract, client=client)
    assert session.urls == [er.page_url(1), er.page_url(2)]
    # As published (151.340 keeps its zero), in date order whatever the pages' order.
    assert (extract / er.FILE).read_text().splitlines() == [
        "record_date,country,currency,exchange_rate,effective_date,src_line_nbr",
        "2024-03-31,Japan,Yen,151.340,2024-03-31,1", "2024-06-30,Japan,Yen,160.63,2024-06-30,1",
        "2024-06-30,Japan,Yen,140.04,2024-09-16,1"]
    files = {f["file"]: f for f in m["files"]}
    assert files["sec/x.json"] == kept
    assert files[er.FILE]["url"] == er.page_url(1) and files[er.FILE]["retrieved_at"]
    stats = json.loads((extract / "fetch_stats.json").read_text())["exchange_rates"]
    assert stats == {"rows": 3, "first_record_date": "2024-03-31", "last_record_date": "2024-06-30",
                     "amended": 1}


@pytest.mark.parametrize("rows,total", [([api_row("Japan", "2024-06-30", "160.63")], 2), ([], 0)])
def test_a_short_download_is_refused(tmp_path, rows, total):
    from equity_desk.ingest import PoliteClient
    client = PoliteClient(tmp_path / "raw", "test", session=PagedSession(rows, total),
                          sleep=lambda s: None)
    with pytest.raises(ValueError, match="rows read, the API lists"):
        er.download(client)


def test_validate_names_a_bad_or_unlisted_rate_file(extract_copy):
    path = extract_copy / er.FILE
    assert pipeline.validate(extract_copy)["exchange_rates_to"] == "2026-09-30"
    rows = er.read(path)
    yen = [r for r in rows if (r["country"], r["currency"]) == ("Japan", "Yen")]
    yen[0]["exchange_rate"], yen[1]["effective_date"] = "0", "soon"
    rows = [r for r in rows if r["country"] != "Brazil"]
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=er.FIELDS)
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    text = " | ".join(e.value.errors)
    assert "Japan Yen has 2 rows with an unreadable date or a rate that is not positive" in text
    assert "Brazil Real has no row" in text


# ------------------------------------------------------------------- the card
def text(node) -> str:
    if node is None or isinstance(node, (str, int, float)):
        return "" if node is None else str(node)
    if isinstance(node, (list, tuple)):
        return " ".join(text(n) for n in node)
    return text(getattr(node, "children", None))


def test_the_block_draws_two_bars_a_country_with_the_rates_in_the_hover(wh):
    style, options, year, control, fig, box, summary, table = sgv.fx_panel(
        wh, "LLY", "geography", None, True)
    assert (style, control, box, year) == ({}, {}, {}, 2025)
    assert options[0] == {"label": "FY2025", "value": 2025}
    bars = {t.name: dict(zip(t.y, t.x)) for t in fig.data}
    assert bars[sgv.CURRENCY_TRACE]["Japan"] == pytest.approx(18.4025, abs=1e-4)
    assert bars[sgv.LOCAL_TRACE]["Japan"] == pytest.approx(298.5975, abs=1e-4)
    hover = fig.data[0].customdata[list(fig.data[0].y).index("Japan")]
    assert hover[3] == "yen per US$: average 150.90 in FY2024, 149.60 in FY2025"
    assert hover[4] == ("FY2024: 141.47 (2023-12-31), 151.34 (2024-03-31), 160.63 (2024-06-30), "
                        "142.47 (2024-09-30), 156.85 (2024-12-31)")
    assert summary.startswith("FY2025 against FY2024: revenue in ")
    printed = text(table)
    assert "Japan" in printed and "not available" in printed and er.REASONS["US dollars"] in printed


def test_the_block_shows_only_with_the_geography_split(wh):
    for ticker, axis in (("LLY", "product"), ("LLY", None), (None, "geography")):
        assert sgv.fx_panel(wh, ticker, axis, None, True)[0] == {"display": "none"}


def test_a_company_with_nothing_to_split_gets_reasons_and_no_chart(wh):
    style, options, year, control, _, box, summary, table = sgv.fx_panel(
        wh, "AAPL", "geography", None, False)
    hide = {"display": "none"}
    assert (style, options, year, control, box) == ({}, [], None, hide, hide)
    assert summary.startswith("No change here can be split")
    assert "Hong Kong and Taiwan" in text(table)


def test_the_card_says_what_the_arithmetic_leaves_out():
    note = " ".join(text(sgv.fx_section()).split())
    for words in ("arithmetic on published exchange rates", "assumes every sale was made in the "
                  "country's own currency", "ignores hedges and sales priced in US dollars",
                  "not the company's own constant-currency figure"):
        assert words in note


@pytest.mark.parametrize("value,want", [(149.5975, "149.60"), (0.885125, "0.88513"),
                                        (4117.26, "4,117.3"), (None, "not available")])
def test_rate_text(value, want):
    assert sgv.rate_text(value) == want


# ------------------------------------------------ the checks catch a wrong value
def test_the_view_trace_catches_a_moved_bar_and_a_changed_cell(wh):
    ctx = vt.context(wh, config.EXTRACT_DIR, E.load_raw(), None)

    def failures(panel):
        ledger = vt.Ledger()
        vt.check_currency(vt.Card(ledger, "LLY", "exchange rate"), ctx.sources("LLY"), *panel)
        assert ledger.checked > 50
        return [f["where"] for f in ledger.failures]
    panel = list(sgv.fx_panel(wh, "LLY", "geography", 2025, True))
    assert failures(panel) == []
    bar = panel[4].data[1]
    bar.x = [x + 1 if y == "Japan" else x for x, y in zip(bar.x, bar.y)]
    assert failures(panel) == ["exchange rate FY2025 Exchange rate Japan"]
    panel = list(sgv.fx_panel(wh, "LLY", "geography", 2025, True))
    row = next(r for r in panel[7].children[1].children if text(r.children[0]) == "Japan")
    row.children[3].children = "$19m"
    assert failures(panel) == ["exchange rate FY2025 table Japan currency_effect"]


def test_the_evaluation_catches_an_altered_effect_and_rate(wh):
    con, raw = wh.cursor(), E.load_raw()
    before = E.currency_checks(con, raw, config.EXTRACT_DIR)
    assert before.checked == before.passed == 18_947
    con.execute("BEGIN")
    try:
        # Moved between the two effects, so their sum still holds.
        con.execute("UPDATE mart.currency_effects SET currency_effect = currency_effect + 1e6, "
                    "local_effect = local_effect - 1e6 WHERE ticker = 'LLY' AND fiscal_year = 2025 "
                    "AND country = 'Japan'")
        con.execute("UPDATE raw.exchange_rates SET exchange_rate = 1 WHERE country = 'Japan' "
                    "AND effective_date = '2024-12-31'")
        after = E.currency_checks(con, raw, config.EXTRACT_DIR)
    finally:
        con.execute("ROLLBACK")
    assert after.checked - after.passed == 3
