"""Currency risk ahead (positioning.py, mart.currency_exposure,
mart.futures_positioning, mart.dollar_rate_changes).

Worked by hand
--------------
A z-score. The yen's net share of open interest is 10% in 52 weeks and 20% in
52 others, and 30% this week:

    mean      (52 x 0.10 + 52 x 0.20) / 104 = 0.15
    variance  104 x 0.05 x 0.05 / (104 - 1) = 0.26 / 103 = 0.002524272
    sd        0.05024213
    z         (0.30 - 0.15) / 0.05024213 = 2.98554

The yen's report of 28 December 2026, copied from the CFTC (contract 097741):
open interest 372,280; leveraged funds 76,495 long and 117,094 short; asset
managers 81,636 long and 110,965 short.

    leveraged funds  (76,495 - 117,094) / 372,280 = -40,599 / 372,280 = -10.9055%
    asset managers   (81,636 - 110,965) / 372,280 = -29,329 / 372,280 =  -7.8782%

A company. Eli Lilly, fiscal 2025 (10-K 0000059478-26-000013, $m): Japan 2,132
of 65,179 is 3.27%. If the yen falls 10%, 2,132 x 0.10 = 213.2 comes off
revenue. China 1,951, United States 43,481, so the remainder is
65,179 - 2,132 - 1,951 - 43,481 = 17,615 (Europe and the rest of the world).
The yen was 157.09 a dollar on 2026-09-30, 148.0 a year and 149.2 three years
before: 157.09 / 148 - 1 = +6.14%, 157.09 / 149.2 - 1 = +5.29%.
"""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta

import duckdb
import pytest

from equity_desk import config, pipeline
from equity_desk import evaluation as E
from equity_desk import positioning as po
from equity_desk import view_trace as vt
from equity_desk.transform import load_models, render
from equity_desk.views import positioning as pov


# ------------------------------------------------------------- hand-made weeks
def toy(reports):
    """stg_futures_positions and futures_positioning on hand-made yen reports:
    (report date, created, updated, net contracts of 1,000 open)."""
    con = duckdb.connect()
    for s in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA {s}")
    con.execute("CREATE TABLE raw.cftc_contracts AS SELECT 'JPY' AS currency, '097741' AS "
                "contract_code, 'JAPANESE YEN' AS contract, 12500000 AS contract_size")
    con.execute("CREATE TABLE raw.cftc_positions (contract_code VARCHAR, report_date DATE, "
                "created_on DATE, updated_on DATE, open_interest INTEGER, lev_long INTEGER, "
                "lev_short INTEGER, asset_mgr_long INTEGER, asset_mgr_short INTEGER, "
                "source_url VARCHAR, retrieved_at VARCHAR)")
    con.executemany("INSERT INTO raw.cftc_positions VALUES ('097741', ?, ?, ?, 1000, ?, 0, 0, ?, 'u', 't')",
                    [[d, c, u, net, net] for d, c, u, net in reports])
    models = load_models()
    for name in ("stg_futures_positions", "futures_positioning"):
        m = models[name]
        con.execute(f"CREATE TABLE {m.schema}.{name} AS {render(m, models, {})}")
    return con


TUESDAY = date(2024, 1, 2)


def weeks(n, nets=(100, 200), lag=3):
    """n Tuesdays from 2 January 2024, published `lag` days later."""
    out = []
    for i in range(n):
        d = TUESDAY + timedelta(weeks=i)
        out.append((d, d + timedelta(days=lag), d + timedelta(days=lag), nets[i % len(nets)]))
    return out


def then(rows, net):
    """The same weeks with one more, of `net`."""
    d = rows[-1][0] + timedelta(weeks=1)
    return rows + [(d, d + timedelta(days=3), d + timedelta(days=3), net)]


def test_the_z_score_worked_by_hand():
    r = po.latest(toy(then(weeks(104), 300)), "JPY")
    assert (r["reports"], r["reason"], r["lev_share"]) == (104, None, 0.3)
    assert r["lev_mean"] == pytest.approx(0.15, abs=1e-12)      # this week is not in it
    assert r["lev_sd"] == pytest.approx(0.05024213, abs=1e-8)
    assert r["lev_z"] == pytest.approx(2.98554, abs=1e-5)
    # Asset managers hold the mirror image.
    assert r["asset_mgr_share"] == -0.3
    assert r["asset_mgr_z"] == pytest.approx(-2.98554, abs=1e-5)


def test_fewer_than_104_reports_gives_none_with_the_reason():
    r = po.latest(toy(then(weeks(103), 300)), "JPY")
    assert (r["reports"], r["lev_z"], r["asset_mgr_z"]) == (103, None, None)
    assert r["reason"] == "fewer than 104 weekly reports"
    assert r["lev_share"] == 0.3                                # the position itself is known
    assert po.MIN_REPORTS == 104


def test_a_share_that_never_moved_gives_no_score_rather_than_a_division_by_zero():
    r = po.latest(toy(then(weeks(110, nets=(100,)), 300)), "JPY")
    assert (r["lev_z"], r["reason"]) == (None, "no variation")


def test_a_report_is_unknown_until_it_is_published():
    """The week's report describes a Tuesday and comes out on the Friday. Read
    on the Tuesday, Wednesday or Thursday, the newest position is still the
    week before's. A mart that took the Tuesday as the known date would show
    the 30% here three days early."""
    rows = then(weeks(104), 300)
    con, (tuesday, friday, _, _) = toy(rows), rows[-1]
    assert (tuesday.strftime("%A"), friday.strftime("%A")) == ("Tuesday", "Friday")
    for days in (0, 1, 2):
        r = po.latest(con, "JPY", str(tuesday + timedelta(days=days)))
        assert (r["report_date"], r["lev_share"]) == (str(rows[-2][0]), 0.2)
    r = po.latest(con, "JPY", str(friday))
    assert (r["report_date"], r["known_date"], r["lev_share"]) == (str(tuesday), str(friday), 0.3)


def test_an_average_leaves_out_an_earlier_report_that_came_out_later():
    """One old week is corrected after this week's report: as it now reads it
    was not known then, so 103 reports are left and there is no score."""
    rows = then(weeks(104), 300)
    d, created, _, net = rows[50]
    rows[50] = (d, created, rows[-1][1] + timedelta(days=1), net)
    r = po.latest(toy(rows), "JPY", str(rows[-1][1]))
    assert (r["reports"], r["reason"]) == (103, "fewer than 104 weekly reports")


def test_reports_older_than_three_years_drop_out():
    rows = then(weeks(170), 300)
    r = po.latest(toy(rows), "JPY")
    start = rows[-1][0].replace(year=rows[-1][0].year - 3)
    assert r["reports"] == sum(start <= x[0] < rows[-1][0] for x in rows) < 170


def test_two_reports_in_one_week_count_once():
    """Since December 2026: Monday's positions on Wednesday, Wednesday's on Friday."""
    rows = weeks(104)
    monday = rows[-1][0] + timedelta(days=6)
    for day, net in ((monday, 300), (monday + timedelta(days=2), 900)):
        rows.append((day, day + timedelta(days=2), day + timedelta(days=2), net))
    con = toy(rows)
    assert con.execute("SELECT count(*) FROM staging.stg_futures_positions").fetchone() == (106,)
    got = po.history(con, "JPY")
    assert len(got) == 105 and got[-1]["report_date"] == str(monday)
    assert got[-1]["lev_z"] == pytest.approx(2.98554, abs=1e-5)


# --------------------------------------------------------------- the real files
def test_the_yen_s_latest_report_is_the_one_copied_by_hand(wh):
    r = po.latest(wh, "JPY")
    assert (r["report_date"], r["known_date"], r["contract_code"]) == (
        "2026-12-28", "2026-12-30", "097741")
    assert (r["open_interest"], r["lev_net"], r["asset_mgr_net"]) == (372_280, -40_599, -29_329)
    assert r["lev_share"] == pytest.approx(-0.109055, abs=1e-6)
    assert r["asset_mgr_share"] == pytest.approx(-0.078782, abs=1e-6)
    assert r["reports"] == 156


def test_the_known_date_is_the_cftc_s_own_release_date(wh):
    """Against dates read on cftc.gov on 2026-12-31: the release schedule
    (December 2026: 11, 16, 18, 23, 30), a Friday holiday (Juneteenth 2026:
    the Monday) and the catch-up after the 2025 shutdown (19 November 2025
    for the report of 30 September)."""
    want = {"2026-12-08": "2026-12-11", "2026-12-14": "2026-12-16", "2026-12-16": "2026-12-18",
            "2026-12-21": "2026-12-23", "2026-12-28": "2026-12-30", "2026-06-16": "2026-06-22",
            "2025-09-30": "2025-11-19", "2025-12-16": "2025-12-23"}
    got = dict(wh.execute("SELECT CAST(report_date AS VARCHAR), CAST(known_date AS VARCHAR) FROM "
                          "staging.stg_futures_positions WHERE currency = 'JPY'").fetchall())
    assert {d: got[d] for d in want} == want
    assert all(k > d for d, k in got.items())
    # No position was known to the public while the CFTC was shut.
    r = po.latest(wh, "JPY", "2025-11-18")
    assert (r["report_date"], r["known_date"]) == ("2025-09-23", "2025-09-26")


def test_every_currency_has_a_row_a_week_and_no_week_is_missing(wh):
    got = wh.execute("SELECT currency, count(*), count(DISTINCT week), "
                     "date_diff('week', min(week), max(week)) + 1 FROM mart.futures_positioning "
                     "GROUP BY 1 ORDER BY 1").fetchall()
    assert [r[0] for r in got] == sorted(c["currency"] for c in po.contracts())
    assert all(n == w == span == 318 for _, n, w, span in got)
    # Every published score has at least two years of reports behind it, and
    # every one rests on release dates, not on the day the database opened.
    n, first = wh.execute("SELECT count(*), CAST(min(known_date) AS VARCHAR) FROM "
                          "mart.futures_positioning WHERE lev_z IS NOT NULL").fetchone()
    assert n == 8 * 214 and first > po.DATABASE_OPENED


def test_lilly_s_exposure_worked_by_hand(wh):
    rows = {(r["line"], r["currency"]): r for r in po.exposure(wh, "LLY")}
    yen = rows["currency", "JPY"]
    assert (yen["fiscal_year"], yen["revenue"], yen["total"], yen["places"]) == (
        2025, 2_132e6, 65_179e6, "Japan")
    assert yen["share"] == pytest.approx(0.0327099, abs=1e-7)
    assert po.move_effect(yen["revenue"], 10) == pytest.approx(-213.2e6)
    assert (yen["rate"], yen["rate_date"]) == (157.09, "2026-09-30")
    assert yen["change_1y"] == pytest.approx(0.0614189, abs=1e-7)
    assert yen["change_3y"] == pytest.approx(0.0528820, abs=1e-7)
    rest = rows["remainder", None]
    assert (rest["revenue"], rest["regional"], rest["untagged"]) == (17_615e6, 17_615e6, 0)
    assert set(rows) == {("currency", "JPY"), ("currency", "CNY"), ("US dollars", "USD"),
                         ("remainder", None)}


def test_a_region_never_becomes_a_currency(wh):
    """Every member behind a currency line is one country of the written map,
    and a tagged region (Europe, mostly euros) stays in the remainder."""
    wrong = wh.execute(
        "SELECT DISTINCT e.member FROM mart.currency_effects e JOIN mart.currency_exposure x "
        "ON x.ticker = e.ticker AND x.fiscal_year = e.fiscal_year AND x.currency = e.currency "
        "WHERE e.member NOT IN (SELECT member FROM raw.country_currencies "
        "WHERE currency IS NOT NULL)").fetchall()
    assert wrong == []
    europe = wh.execute(
        "SELECT x.ticker, x.regional, e.revenue, e.currency FROM mart.currency_exposure x "
        "JOIN mart.currency_effects e ON e.ticker = x.ticker AND e.fiscal_year = x.fiscal_year "
        "WHERE x.line = 'remainder' AND e.member = 'srt:EuropeMember'").fetchall()
    assert len(europe) >= 5
    assert all(currency is None and regional >= revenue for _, regional, revenue, currency in europe)


def test_a_currency_without_a_contract_has_no_positions(wh):
    for currency in ("CNY", "TWD", "KRW", "BRL", "USD"):
        assert po.latest(wh, currency) is None


# ----------------------------------------------------------- fetch and validate
def api_rows():
    """The first and the last stored report of each contract, as the API sends them."""
    rows = po.read(config.EXTRACT_DIR / po.FILE)
    days = (min(r["report_date_as_yyyy_mm_dd"] for r in rows),
            max(r["report_date_as_yyyy_mm_dd"] for r in rows))
    return [r for r in rows if r["report_date_as_yyyy_mm_dd"] in days]


class Cftc:
    """Answers every request with the same rows and keeps what was sent."""

    def __init__(self, rows=None):
        self.rows, self.sent = api_rows() if rows is None else rows, []

    def get(self, url, headers=None, timeout=None):
        self.sent.append((url, headers))
        return type("R", (), {"status_code": 200, "content": json.dumps(self.rows).encode()})()


def cftc_client(folder, session=None):
    from equity_desk.ingest import PoliteClient
    return PoliteClient(folder, "test", session=session or Cftc(), sleep=lambda s: None)


def test_the_fetch_is_one_cached_request_without_personal_details(tmp_path, monkeypatch):
    from equity_desk import fetch
    monkeypatch.setattr(config, "SEC_USER_AGENT", "A Name a.name@example.com")
    session = Cftc()
    client = fetch._other_client(tmp_path / "raw")
    client.session = session
    for _ in range(2):
        m = fetch.fetch_positioning(tmp_path / "extract", client=client)
    assert len(session.sent) == 1                       # the second came from the cache
    url, headers = session.sent[0]
    assert url == po.url() and url.startswith("https://publicreporting.cftc.gov/")
    assert set(headers) == {"User-Agent", "Accept-Encoding"}
    sent = url + json.dumps(headers)
    assert "@" not in sent and "Name" not in headers["User-Agent"]
    entry = m["files"][0]
    assert (entry["file"], entry["url"]) == (po.FILE, url) and entry["retrieved_at"]
    assert po.read(tmp_path / "extract" / po.FILE) == api_rows()
    stats = json.loads((tmp_path / "extract" / "fetch_stats.json").read_text())["positioning"]
    assert stats == {"rows": 16, "contracts": 8, "first_report_date": "2020-12-01",
                     "last_report_date": "2026-12-28", "last_published": "2026-12-30"}


def test_the_weekly_refresh_fetches_the_positions():
    from equity_desk.fetch import FUNDAMENTALS_PREFIXES, MARKET_PREFIXES
    assert po.FILE.startswith(FUNDAMENTALS_PREFIXES) and not po.FILE.startswith(MARKET_PREFIXES)


def test_a_download_without_a_contract_is_refused(tmp_path):
    rows = [r for r in api_rows() if r["cftc_contract_market_code"] != "095741"]
    with pytest.raises(ValueError, match="no report for MXN"):
        po.download(cftc_client(tmp_path, Cftc(rows)))


def test_validate_names_what_is_wrong_with_a_positions_file(extract_copy):
    path = extract_copy / po.FILE
    rows = po.read(path)
    assert po.problems(rows) == []

    def errors(change):
        changed = [dict(r) for r in rows]
        change({c["currency"]: [r for r in changed if r["cftc_contract_market_code"] == c["contract_code"]]
                for c in po.contracts()})
        with path.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=po.FIELDS)
            w.writeheader()
            w.writerows(changed)
        with pytest.raises(pipeline.ValidationError) as e:
            pipeline.validate(extract_copy)
        assert len(e.value.errors) == 1, e.value.errors
        return e.value.errors[0]

    def too_long(by):
        by["JPY"][5]["lev_money_positions_long"] = "99999999"

    def known_on_its_tuesday(by):
        r = by["EUR"][-9]
        r[":created_at"] = r[":updated_at"] = r["report_date_as_yyyy_mm_dd"]

    def another_contract(by):
        by["GBP"][0]["contract_units"] = "(CONTRACTS OF EUR 125,000)"

    def reloaded(by):
        for r in by["CHF"]:
            r[":updated_at"] = "2027-01-15T00:00:00.000Z"
    assert "JPY 097741 has 1 rows with a position outside the open interest" in errors(too_long)
    assert "EUR 099741 has 1 rows" in errors(known_on_its_tuesday)
    assert "not the futures-only contract of 62,500 GBP" in errors(another_contract)
    assert "the publication dates are lost" in errors(reloaded)


# ------------------------------------------------------------------- the card
def text(node) -> str:
    return " ".join(vt.text_of(node).split())


def table_rows(table) -> dict[str, list[str]]:
    return {text(r[0]): [text(c) for c in r[1:]] for r in vt.rows_of(table)[1]}


def test_the_table_shows_lilly_s_ten_percent_move(wh):
    summary, table = pov.exposure_panel(wh, "LLY", "geography", None)
    rows = table_rows(table)
    assert rows["Yen (Japan)"] == ["$2,132m", "3.3%", "-$213m", "+6.1%", "+5.3%",
                                   "157.09 yen per US$ since 2026-09-30"]
    assert rows["US dollars (United States)"][2] == "no move"
    assert rows[pov.REMAINDER][:3] == ["$17,615m", "27.0%", "not available"]
    # 2,132 + 1,951 = 4,083; a tenth is 408.3, 0.6% of 65,179.
    assert rows["Consolidated revenue"][:3] == ["$65,179m", "100.0%", "-$408m"]
    assert "fell 10% against the dollar, revenue would be $408m lower, 0.6% of the total" in summary
    assert "$17,615m, 27.0% of the total, has no single currency" in summary
    # The slider: 25% of 2,132 is 533.
    assert table_rows(pov.exposure_panel(wh, "LLY", "geography", 25)[1])["Yen (Japan)"][2] == "-$533m"


def test_a_company_without_a_single_currency_country_has_nothing_to_move(wh):
    summary, table = pov.exposure_panel(wh, "AAPL", "geography", 10)
    assert "no revenue is tagged to a country with a single foreign currency" in summary
    assert table_rows(table)["Consolidated revenue"][2] == "not available"
    options, currency, control, _, box, said, rows = pov.positions_panel(wh, "AAPL", "geography", None, True)
    assert (options, currency, said, control, box) == ([], None, "", {"display": "none"}, {"display": "none"})


def test_an_old_split_says_which_year_it_is(wh):
    summary, _ = pov.exposure_panel(wh, "AMT", "geography", 10)
    assert summary.startswith("FY2019: ")
    assert summary.endswith("for FY2025, gives no split by place: FY2019 is the last year with one.")


def test_currencies_without_a_contract_read_no_futures_data(wh):
    options, currency, _, fig, _, summary, table = pov.positions_panel(wh, "LLY", "geography", None, True)
    rows = table_rows(table)
    assert rows["Renminbi"] == ["no futures data"]
    assert rows["Yen"] == ["-10.9%", "+0.19", "-7.9%", "-0.64", "2026-12-28, published 2026-12-30"]
    assert [o["value"] for o in options] == ["JPY"] and currency == "JPY"
    assert "net short 40,599 contracts, 10.9% of open interest" in summary
    assert summary.endswith("No futures data for: renminbi.")
    # Asked for a currency it has no contract for, the chart stays on the yen.
    assert pov.positions_panel(wh, "LLY", "geography", "CNY", True)[1] == "JPY"
    # NVIDIA's only currency is the Taiwan dollar: no chart at all.
    options, currency, _, _, box, summary, _ = pov.positions_panel(wh, "NVDA", "geography", None, True)
    assert (options, currency, box) == ([], None, {"display": "none"})
    assert summary == "There is no futures data for: Taiwan dollars."


def test_the_chart_draws_each_score_on_its_publication_date(wh):
    fig = pov.positions_panel(wh, "LLY", "geography", "JPY", False)[3]
    assert [t.name for t in fig.data] == ["Leveraged funds", "Asset managers"]
    last = fig.data[0].customdata[-1]
    assert (fig.data[0].x[-1], last[0]) == ("2026-12-30", "2026-12-28")
    assert last[2] == "-40,599 of 372,280 contracts"
    assert len(fig.data[0].x) == 214 and None not in fig.data[0].y


def test_a_short_history_prints_its_reason(wh):
    early = po.latest(wh, "JPY", "2022-11-28")
    assert pov._lean(early, "lev", "Leveraged funds").endswith(
        "(z-score not available: fewer than 104 weekly reports in the three years before)")


def test_the_block_shows_only_with_the_geography_split(wh):
    for ticker, axis in (("LLY", "product"), (None, "geography")):
        assert pov.exposure_panel(wh, ticker, axis, 10)[0] == ""
        assert pov.positions_panel(wh, ticker, axis, None, True)[0] == []


def test_the_card_says_what_positions_and_the_slider_are_not():
    note = text(pov.exposure_section())
    for words in ("Positioning describes traders' bets and forecasts nothing",
                  "It ignores hedges, costs in the same currency and sales priced in US dollars",
                  "A region is never given a currency", "This is not investment advice"):
        assert words in note
    slider = next(c for c in vt.walk(pov.exposure_section()) if getattr(c, "id", None) == pov.MOVE_ID)
    assert slider.value == po.DEFAULT_MOVE == 10


# ------------------------------------------------ the checks catch a wrong value
def test_the_view_trace_catches_a_moved_point_and_a_changed_cell(wh):
    src = vt.context(wh, config.EXTRACT_DIR, E.load_raw(), None).sources("LLY")
    parts = vt._currency_rows(wh, "LLY")[0]

    def failures(check, *args):
        ledger = vt.Ledger()
        check(vt.Card(ledger, "LLY", "currency risk"), src, parts, *args)
        assert ledger.checked > 20
        return [f["where"] for f in ledger.failures]
    panel = pov.exposure_panel(wh, "LLY", "geography", 10)
    assert failures(vt.check_exposure, 10, *panel) == []
    yen = next(r for r in panel[1].children[1].children if text(r.children[0]) == "Yen (Japan)")
    yen.children[3].children = "-$214m"
    assert failures(vt.check_exposure, 10, *panel) == ["exposure FY2025 at 10% Yen (Japan) effect"]

    panel = list(pov.positions_panel(wh, "LLY", "geography", None, True))
    assert failures(vt.check_positions, *panel) == []
    line = panel[3].data[1]
    line.y = [*line.y[:-1], line.y[-1] + 0.01]
    assert failures(vt.check_positions, *panel) == ["futures JPY Asset managers 2026-12-30"]
    # The day a report describes, drawn as if it were known then.
    panel = list(pov.positions_panel(wh, "LLY", "geography", None, True))
    line = panel[3].data[0]
    line.x = [*line.x[:-1], "2026-12-28"]
    assert failures(vt.check_positions, *panel) == ["futures JPY Leveraged funds dates"]
    # Another currency's position in the row of one without a contract.
    panel = list(pov.positions_panel(wh, "LLY", "geography", None, True))
    body = panel[6].children[1].children
    row = next(r for r in body if text(r.children[0]) == "Renminbi")
    row.children = [row.children[0], *body[0].children[1:]]
    assert failures(vt.check_positions, *panel) == ["futures table CNY"]


def test_the_evaluation_catches_an_altered_score_date_and_revenue(wh):
    raw = E.load_raw()
    values = E.traced_values(E._facts(wh), raw)
    con = wh.cursor()

    def run():
        return E.risk_ahead_checks(E.Family("currency", "item"), con, values, config.EXTRACT_DIR)
    before = run()
    assert before.checked == before.passed == 15_516
    for change, item in (
            ("UPDATE mart.futures_positioning SET lev_z = lev_z + 0.001 WHERE currency = 'JPY' "
             "AND report_date = '2026-12-28'", "leveraged funds z-score"),
            ("UPDATE mart.futures_positioning SET known_date = report_date WHERE currency = 'EUR' "
             "AND report_date = '2026-12-08'", "reports known that day"),
            ("UPDATE mart.currency_exposure SET revenue = revenue + 1e6 WHERE ticker = 'LLY' "
             "AND currency = 'JPY'", "revenue by currency"),
            ("UPDATE raw.cftc_positions SET lev_long = lev_long + 1 WHERE contract_code = '097741' "
             "AND report_date = '2026-12-28'", "CFTC row"),
            ("UPDATE mart.dollar_rate_changes SET change_1y = -change_1y WHERE currency = 'JPY'",
             "dollar rate change")):
        con.execute("BEGIN")
        try:
            con.execute(change)
            after = run()
        finally:
            con.execute("ROLLBACK")
        assert [f["item"] for f in after.failures] == [item], change
