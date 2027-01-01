"""The macro layer: G10 rates, growth, inflation and exchange rates, each with
the date it became known (macro.py, mart.macro_monthly).

Figures worked by hand quote the rows of the committed files
(data/extract/macro) in the comments. The key tests use a made-up key and a
fake session: nothing here touches the network.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import date

import pytest

from equity_desk import config, evaluation, fetch, macro, pipeline
from equity_desk.ingest import FetchError, PoliteClient
from equity_desk.views import countries
from equity_desk.warehouse import build

MACRO = config.EXTRACT_DIR / "macro"
DATA_MD = (config.ROOT / "docs" / "DATA.md").read_text(encoding="utf-8")


def rows(path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def cell(con, currency: str, concept: str, month_end: str) -> dict:
    cur = con.execute("SELECT * FROM mart.macro_monthly WHERE currency=? AND concept=? "
                      "AND month_end=CAST(? AS DATE)", [currency, concept, month_end])
    (row,) = cur.fetchall()
    return {d[0]: str(v) if isinstance(v, date) else v for d, v in zip(cur.description, row)}


# ------------------------------------------------------------ one basis, by hand
def test_a_yen_rate_is_turned_over(wh):
    # H.10, 24 December 2026, DEXJPUS: 161.83 yen per US dollar.
    # One yen is 1 / 161.83 = 0.00617932... US dollars.
    c = cell(wh, "JPY", "fx", "2026-12-31")
    assert c["published_value"] == 161.83
    assert c["value"] == pytest.approx(0.0061793, abs=5e-8)
    assert (c["period_end"], c["known_on"]) == ("2026-12-24", "2026-12-28")


def test_a_euro_rate_is_already_dollars_per_euro(wh):
    # H.10, 24 December 2026, DEXUSEU: 1.0711 US dollars per euro, used as it is.
    # Together: one euro is 1.0711 x 161.83 = 173.336 yen.
    c = cell(wh, "EUR", "fx", "2026-12-31")
    assert c["value"] == c["published_value"] == 1.0711
    yen = cell(wh, "JPY", "fx", "2026-12-31")["value"]
    assert c["value"] / yen == pytest.approx(173.336, abs=5e-4)


def test_us_inflation_worked_out_from_the_index(wh):
    # CPIAUCNS: 336.04 in November 2026, 324.122 in November 2025.
    # 336.04 / 324.122 - 1 = 3.6770%, out on 10 December 2026.
    c = cell(wh, "USD", "inflation", "2026-12-31")
    assert c["value"] == pytest.approx(3.6770, abs=5e-5)
    assert (c["period_end"], c["known_on"], c["age_months"]) == ("2026-11-30", "2026-12-10", 1)


def test_euro_growth_divides_two_levels_of_the_same_day(wh):
    # CLVMNACSCAB1GQEA19 as FRED held it on 31 May 2025: 2,848,939.1 for the
    # first quarter of 2025 (from 15 May) and 2,839,574.6 for the quarter
    # before (from 16 April): 2848939.1 / 2839574.6 - 1 = 0.3298%.
    # Today's levels (2,888,503.5 and 2,874,806.4) would give 0.4765%.
    c = cell(wh, "EUR", "gdp_growth", "2025-05-31")
    assert c["value"] == pytest.approx(0.3298, abs=5e-5)
    assert c["known_on"] == "2025-05-15"


# ------------------------------------------------------------ known on
def test_a_gdp_figure_revised_later_is_not_used_for_an_earlier_month(wh):
    # NAEXKP01SEQ657S, Sweden's first quarter of 2024:
    #   -0.0863 from 15 May 2024, 0.7073 from 17 June 2024, ... 3.0709 from
    #   15 December 2026, the figure FRED shows today.
    may, june = (cell(wh, "SEK", "gdp_growth", d) for d in ("2024-05-31", "2024-06-30"))
    assert may["period_end"] == june["period_end"] == "2024-03-31"
    assert may["value"] == pytest.approx(-0.0863, abs=5e-5) and may["known_on"] == "2024-05-15"
    assert june["value"] == pytest.approx(0.7073, abs=5e-5) and june["known_on"] == "2024-06-17"
    # in April nobody had it: the newest was the last quarter of 2023
    assert cell(wh, "SEK", "gdp_growth", "2024-04-30")["period_end"] == "2023-12-31"
    today = [r for r in rows(MACRO / "fred" / "NAEXKP01SEQ657S.csv")
             if r["date"] == "2024-01-01" and r["realtime_end"] == "9999-12-31"]
    assert float(today[0]["value"]) == pytest.approx(3.0709, abs=5e-5)


def test_no_row_uses_a_vintage_from_after_its_month(wh):
    """Every FRED value of the mart against its file: the vintage in force."""
    vintages = {}
    for p in (MACRO / "fred").glob("*.csv"):
        for r in rows(p):
            vintages.setdefault((p.stem, r["date"]), []).append(r)
    got = wh.execute("SELECT series_id, CAST(period_start AS VARCHAR), CAST(month_end AS VARCHAR), "
                     "published_value FROM mart.macro_monthly WHERE provider = 'FRED' "
                     "AND known_basis = 'vintage date'").fetchall()
    assert len(got) > 5000
    for sid, start, month_end, value in got:
        in_force = [float(r["value"]) for r in vintages[sid, start]
                    if r["realtime_start"] <= month_end <= r["realtime_end"]]
        assert in_force == [value], (sid, start, month_end)


def test_a_value_without_a_vintage_takes_the_stated_lag(wh):
    # Japan's inflation of October 2026 comes from the OECD, which gives no
    # vintages: 31 October + 48 days = 18 December. So November's row still
    # shows September (30 September + 48 days = 17 November).
    dec, nov = (cell(wh, "JPY", "inflation", d) for d in ("2026-12-31", "2026-11-30"))
    assert (dec["period_end"], dec["known_on"], dec["known_basis"]) == (
        "2026-10-31", "2026-12-18", "publication lag")
    assert (nov["period_end"], nov["known_on"]) == ("2026-09-30", "2026-11-17")


def test_old_figures_are_never_carried_forward(wh):
    # The UK 3-month rate ends with February 2026: shown (as the newest known)
    # to the end of April, two months later, and not after.
    april, may = (cell(wh, "GBP", "rate_3m", d) for d in ("2026-04-30", "2026-05-31"))
    assert april["period_end"] == "2026-02-28" and april["age_months"] == 2
    assert may["value"] is None and may["period_end"] is None
    assert "February 2026" in may["reason"] and "3 months old" in may["reason"]


@pytest.fixture(scope="module")
def wh_fred_only(tmp_path_factory):
    """The warehouse of an extract without the OECD's file."""
    import shutil
    dst = tmp_path_factory.mktemp("fred_only") / "extract"
    shutil.copytree(config.EXTRACT_DIR, dst)
    (dst / macro.OECD_FILE).unlink()
    m = json.loads((dst / "manifest.json").read_text())
    m["files"] = [f for f in m["files"] if f["file"] != macro.OECD_FILE]
    (dst / "manifest.json").write_text(json.dumps(m))
    con = build(":memory:", dst, today=date(2026, 12, 22))
    yield con
    con.close()


def test_without_the_oecd_recent_inflation_is_not_available(wh_fred_only):
    """FRED's copies alone: Japan's ends in June 2021, New Zealand's in the
    third quarter of 2023, the others early in 2025; none reaches 2026."""
    for cur in ("JPY", "GBP", "CAD", "AUD", "NZD", "CHF", "SEK", "NOK"):
        c = cell(wh_fred_only, cur, "inflation", "2026-12-31")
        assert c["value"] is None and c["reason"], cur
    assert "June 2021" in cell(wh_fred_only, "JPY", "inflation", "2022-06-30")["reason"]
    assert "September 2023" in cell(wh_fred_only, "NZD", "inflation", "2024-06-30")["reason"]
    assert cell(wh_fred_only, "USD", "inflation", "2026-12-31")["value"] is not None


# ------------------------------------------------------------ the written table
def test_the_series_table_says_what_the_files_say():
    meta = json.loads((MACRO / "fred_series.json").read_text())
    oecd = rows(MACRO / "oecd.csv")
    for s in macro.series_table():
        sid = s["series_id"]
        if s["provider"] == "FRED":
            assert s["source_title"] == meta[sid]["title"]
            last = meta[sid]["last_observation"]
        else:
            last = max(r["date"] for r in oecd if r["series_id"] == sid)
        assert s["last_observation"] <= last, sid
        if s["checked"] == "2027-01-01" and meta.get(sid, {}).get("retrieved_at", "2027-01-01")[:10] == s["checked"]:
            assert s["last_observation"] == last, sid
        if s["concept"] == "fx":
            assert s["transform"] == ("none" if s["quote"].startswith("USD per") else "invert")


def test_a_continuation_is_the_same_series():
    """Where the OECD takes over from FRED, the two agree on the periods both
    have: within 0.001 points, but for the two whose new OECD table rounds
    differently (Norway, up to 0.19) or was revised (Australia, 0.09)."""
    oecd = {}
    for r in rows(MACRO / "oecd.csv"):
        oecd.setdefault(r["series_id"], {})[r["date"]] = float(r["value"])
    table, seen = macro.series_table(), 0
    for s in table:
        if s["provider"] != "OECD":
            continue
        before = next(x for x in table if x["provider"] == "FRED"
                      and (x["currency"], x["concept"]) == (s["currency"], s["concept"]))
        fred = {r["date"]: float(r["value"]) for r in rows(MACRO / "fred" / f"{before['series_id']}.csv")
                if r["realtime_end"] == "9999-12-31"}
        gaps = [abs(fred[d] - v) for d, v in oecd[s["series_id"]].items() if d in fred]
        limit = {"NOK": 0.19, "AUD": 0.06, "SEK": 0.012}.get(s["currency"], 0.001)
        assert len(gaps) >= 39 and max(gaps) <= limit, (s["series_id"], max(gaps))
        seen += 1
    assert seen == 10


def test_every_series_is_in_data_md():
    for s in macro.series_table():
        line = next((x for x in DATA_MD.splitlines()
                     if x.startswith(f"| {s['currency']} |") and f"`{s['series_id']}`" in x), None)
        assert line is not None, s["series_id"]
        assert s["last_observation"] in line


# ------------------------------------------------------------ against Treasury
def test_quarter_ends_outside_the_tolerance_are_the_listed_ones(wh):
    got = wh.execute("SELECT currency, CAST(quarter_end AS VARCHAR), h10_rate, treasury_rate, "
                     "difference FROM mart.macro_fx_check WHERE NOT within_tolerance "
                     "ORDER BY quarter_end, currency").fetchall()
    n, currencies = wh.execute("SELECT count(*), count(DISTINCT currency) FROM mart.macro_fx_check").fetchone()
    assert (n, currencies) == (414, 9)
    # Norway, 31 December 2019: H.10 8.7823 kroner per dollar, Treasury
    # 10.243: 8.7823 / 10.243 - 1 = -14.26%.
    nok = next(r for r in got if r[:2] == ("NOK", "2019-12-31"))
    assert nok[2:4] == (pytest.approx(8.7823), 10.243) and nok[4] == pytest.approx(-0.1426, abs=5e-5)
    listed = [x for x in DATA_MD.splitlines() if x.startswith("| ") and "% |" in x and " per dollar" in x]
    assert listed == [f"| {c} | {d} | {h:.4f} per dollar | {t:.4f} | {diff:+.2%} |"
                      for c, d, h, t, diff in got]


# ------------------------------------------------------------ the evaluation family
def test_the_evaluation_recomputes_every_stored_value(wh):
    fam = evaluation.macro_checks(wh, config.EXTRACT_DIR)
    assert fam.failures == [] and fam.passed == fam.checked
    n_obs, n_mart, n_fx = (wh.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in
                           ("raw.macro_observations", "mart.macro_monthly", "mart.macro_fx_check"))
    assert fam.checked == n_obs + n_mart + n_fx


def test_the_evaluation_notices_a_changed_value(wh_fred_only):
    # Its own warehouse, so nothing shared is altered: today's revised figure
    # put into May 2024 is exactly the look-ahead the mart must not have.
    con = wh_fred_only
    con.execute("UPDATE mart.macro_monthly SET value = 3.0708753821 WHERE currency = 'SEK' "
                "AND concept = 'gdp_growth' AND month_end = DATE '2024-05-31'")
    fam = evaluation.macro_checks(con, config.EXTRACT_DIR)
    assert any(f.get("month_end") == "2024-05-31" and f.get("currency") == "SEK"
               for f in fam.failures)


# ------------------------------------------------------------ the key
KEY = "made+up/key0123456789abcdef"
KEY_FORMS = (KEY, "made%2Bup%2Fkey0123456789abcdef", "0123456789abcdef")


class _Answer:
    def __init__(self, status_code=200, content=b"{}"):
        self.status_code, self.content = status_code, content


class _Fred:
    """Answers like the FRED API; the address of every request is kept. An
    error repeats the address, as requests' own exceptions do."""

    def __init__(self, fail=None):
        self.urls, self.fail = [], fail

    def get(self, url, headers=None, timeout=None):
        self.urls.append(url)
        # what urllib3 logs for every request, at DEBUG
        logging.getLogger("urllib3.connectionpool").debug('%s "GET %s HTTP/1.1" 200', "https://api", url)
        if self.fail == "exception":
            raise ConnectionError(f"Max retries exceeded with url: {url}")
        if self.fail == "page":
            return _Answer(400, f"<title>Bad request {url}</title>".encode())
        if "vintagedates" in url:
            doc = {"vintage_dates": ["2013-06-03"]}
        elif "observations" in url:
            doc = {"count": 2, "observations": [
                {"date": "2026-10-01", "value": ".", "realtime_start": "2026-11-16", "realtime_end": "9999-12-31"},
                {"date": "2026-11-01", "value": "2.5", "realtime_start": "2026-12-15", "realtime_end": "9999-12-31"}]}
        else:
            doc = {"request": url, "seriess": [{
                "title": "T", "units": "Percent", "frequency_short": "M", "seasonal_adjustment_short": "NSA",
                "observation_end": "2026-11-01", "last_updated": "2026-12-15"}]}
        return _Answer(200, json.dumps(doc).encode())


class _Oecd:
    def get(self, url, headers=None, timeout=None):
        head = "REF_AREA,FREQ,METHODOLOGY,MEASURE,UNIT_MEASURE,EXPENDITURE,ADJUSTMENT,TRANSFORMATION,TIME_PERIOD,OBS_VALUE\n"
        flow = next(f for f in macro.OECD_FLOWS if f"@{f}," in url)
        out = [head]
        for s in macro.series_table():
            if s["series_id"].startswith(flow + "/"):
                k = s["series_id"].split("/")[1].split(".")
                if flow == "DF_FINMARK":
                    k = [k[0], k[1], "N", k[2], "PA", "", "", ""]
                out.append(",".join(k) + (",2026-Q3" if s["frequency"] == "Q" else ",2026-11") + ",1.5\n")
        return _Answer(200, "".join(out).encode())


def _quick(tmp_path, session, **kw):
    return PoliteClient(tmp_path / "raw" / "other", "t", max_per_second=1e6, session=session, **kw)


def _everything_written(folder) -> str:
    return "\n".join(f"{p.name}\n{p.read_bytes().decode('utf-8', 'replace')}"
                     for p in folder.rglob("*") if p.is_file())


@pytest.fixture
def small_table(monkeypatch):
    table = [s for s in macro.series_table() if s["provider"] == "OECD"
             or s["series_id"] in ("IR3TIB01JPM156N", "DEXJPUS")]
    monkeypatch.setattr(macro, "series_table", lambda: table)


def test_the_key_reaches_no_file_manifest_log_or_message(tmp_path, monkeypatch, caplog, capsys, small_table):
    monkeypatch.setenv(macro.KEY_VARIABLE, KEY)
    caplog.set_level(logging.DEBUG)
    session = _Fred()
    client = macro.fred_client(tmp_path / "raw", session=session, sleep=lambda s: None)
    extract = tmp_path / "extract"
    extract.mkdir()
    stats = fetch.fetch_macro(extract, tmp_path / "raw", fred=client, oecd=_quick(tmp_path, _Oecd()))
    print(fetch.format_macro(stats))
    assert session.urls and all(KEY_FORMS[1] in u for u in session.urls), "the key must be sent"

    written = _everything_written(tmp_path)              # cache, extract files and manifest
    assert "series_id=IR3TIB01JPM156N" in written and "manifest.json" in written
    assert "GET" in caplog.text
    said = capsys.readouterr()
    for form in KEY_FORMS:
        assert form not in written
        assert form not in caplog.text
        assert form not in said.out + said.err
    assert "api_key=" not in json.loads((extract / "manifest.json").read_text())["files"][0]["url"]


@pytest.mark.parametrize("fail", ["exception", "page"])
def test_a_failed_request_does_not_show_the_key(tmp_path, monkeypatch, caplog, fail):
    import traceback
    monkeypatch.setenv(macro.KEY_VARIABLE, KEY)
    caplog.set_level(logging.DEBUG)
    client = macro.fred_client(tmp_path / "raw", session=_Fred(fail), sleep=lambda s: None)
    with pytest.raises(FetchError) as err:
        macro.download_fred(client, "DEXJPUS", "D")
    shown = "".join(traceback.format_exception(err.value)) + repr(err.value)
    assert "series_id=DEXJPUS" in shown and "[api_key removed]" in shown
    for form in KEY_FORMS:
        assert form not in shown and form not in caplog.text and form not in _everything_written(tmp_path)


def test_an_address_with_the_key_in_it_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv(macro.KEY_VARIABLE, KEY)
    client = macro.fred_client(tmp_path, session=_Fred())
    with pytest.raises(ValueError) as err:
        client.get(f"https://api.stlouisfed.org/fred/series?api_key={KEY}")
    assert KEY not in str(err.value)


def test_without_a_key_fred_is_skipped_and_its_files_stay(extract_copy, tmp_path, capsys):
    before = {p.name: p.read_bytes() for p in (extract_copy / "macro" / "fred").glob("*.csv")}
    listed = {f["file"] for f in json.loads((extract_copy / "manifest.json").read_text())["files"]}
    stats = fetch.fetch_macro(extract_copy, tmp_path / "raw", oecd=_quick(tmp_path, _Oecd()))
    said = capsys.readouterr().out
    assert stats["fred_skipped"] and "FRED skipped: FRED_API_KEY is not set" in said
    assert before == {p.name: p.read_bytes() for p in (extract_copy / "macro" / "fred").glob("*.csv")}
    assert listed == {f["file"] for f in json.loads((extract_copy / "manifest.json").read_text())["files"]}


def test_validate_stops_on_a_broken_macro_file(extract_copy):
    assert pipeline.validate(extract_copy)["macro_series"] == "59 of 59"
    path = extract_copy / macro.fred_file("DEXJPUS")
    path.write_text(path.read_text().replace(",161.83,", ",n/a,"))
    (extract_copy / macro.fred_file("DEXUSEU")).write_text(",".join(macro.FRED_COLUMNS) + "\n")
    with pytest.raises(pipeline.ValidationError) as err:
        pipeline.validate(extract_copy)
    assert err.value.errors == [
        "macro/fred/DEXUSEU.csv has no rows",
        "macro/fred/DEXJPUS.csv has 1 rows with an unreadable date or value"]


# ------------------------------------------------------------ the Countries block
def _text(component) -> str:
    if component is None or isinstance(component, (str, int, float)):
        return str(component or "")
    if isinstance(component, (list, tuple)):
        return " ".join(_text(c) for c in component)
    return _text(getattr(component, "children", None))


def test_the_bars_are_the_rates_less_the_us_rate(wh):
    _, fig = countries.block(wh)
    three, ten = fig.data
    # Japan, November 2026: 3 months 1.8529% against 4.19% in the United
    # States = -2.3371 points; 10 years 2.64% against 4.97% = -2.33 points.
    i = list(three.x).index("Japan (JPY)")
    assert three.y[i] == pytest.approx(-2.3371, abs=5e-5)
    assert ten.y[i] == pytest.approx(-2.33, abs=5e-5)
    assert three.customdata[i][:3] == ["1.85%", "4.19%", "November 2026"]
    assert three.customdata[i][3] == ("FRED IR3TIB01JPM156N, known since 15 December 2026, 1 month old")
    assert list(three.x) == list(ten.x) and len(three.x) == 9 and not any("USD" in x for x in three.x)


def test_gaps_and_stand_ins_are_named_on_screen(wh):
    parts, fig = countries.block(wh)
    text = _text(parts)
    i = list(fig.data[0].x).index("United Kingdom (GBP)")
    assert fig.data[0].y[i] is None and fig.data[1].y[i] is not None
    assert "United Kingdom, 3-month: not available" in text and "February 2026" in text
    assert "Germany's series stands for the euro area" in text
    assert "the OECD's own euro area average (20 countries)" in text
    assert "no 2-year bar" in text and "United States only" in text
    assert macro.FRED_NOTICE in text


def test_rates_of_different_months_are_not_subtracted():
    def reading(period_end):
        return macro.Reading("JPY", "rate_3m", "2026-12-31", 1.0, "", period_end, 1, "2026-12-15",
                             "vintage date", "FRED", "X", None)
    assert countries.spread(reading("2026-11-30"), reading("2026-11-30")) == 0
    assert countries.spread(reading("2026-10-31"), reading("2026-11-30")) is None


def test_an_extract_without_macro_files_still_builds(tmp_path):
    """The raw tables are made empty, and the card says so."""
    import duckdb
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA raw")
    macro.load(con, tmp_path, {})
    assert con.execute("SELECT count(*) FROM raw.macro_observations").fetchone()[0] == 0
    con.execute("CREATE SCHEMA mart")
    con.execute("CREATE TABLE mart.macro_monthly (month_end DATE, value DOUBLE)")
    parts, _ = countries.block(con)
    assert "No macro series is stored" in _text(parts)
