"""The test of the currency score (currency_backtest.py, currency_chance.py)
and its section on the Currencies tab (views/currency_backtest.py)."""

from __future__ import annotations

import csv
import json
import math
import re
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, timedelta
from multiprocessing import get_context

import numpy as np
import pytest

from equity_desk import chance as ch
from equity_desk import config, currencies as cu, currency_trace, macro
from equity_desk import currency_backtest as cb
from equity_desk import currency_chance as cc
from equity_desk import holdout as ho
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import currency_backtest as view
from test_currencies import TRADE_WORDS, compute, small  # noqa: F401  (small is a fixture)

SAVED = config.ROOT / "results" / "currency_test.json"


def month(decided: date, days: list[date], top: str, bottom: str, rates: dict, change: dict, gap: dict) -> cb.Month:
    return cb.Month(decided, days[-1], (top, bottom), {top: 1.0, bottom: -1.0}, change, gap, {}, {},
                    tuple(days), rates)


# ------------------------------------------------------------------ two months by hand

def test_two_months_with_two_currencies_by_hand_to_the_cent():
    # One currency a side, $10,000, 0.10% of equity a day per position, 2 bps.
    first = month(date(2019, 12, 31), [date(2020, 1, 1), date(2020, 1, 15), date(2020, 1, 31)], "EUR", "JPY",
                  {"EUR": (1.25, 1.26, 1.275), "JPY": (0.008, 0.00805, 0.0081)},
                  {"EUR": 0.005, "JPY": 0.004}, {"EUR": -1.2, "JPY": -2.4})
    second = month(date(2020, 1, 31), [date(2020, 2, 1), date(2020, 2, 29)], "JPY", "EUR",
                   {"EUR": (1.28, 1.26), "JPY": (0.0081, 0.0080)},
                   {"EUR": 0.008, "JPY": 0.005}, {"EUR": -1.2, "JPY": -2.4})
    r = cb.simulate([first, second], cb.Settings(), side=1)

    def line(p):
        return (p.currency, p.side, p.units, p.value, p.fx, p.interest, p.cost, p.gain)
    # January. 0.10% of 10,000 is $10 a day.
    #   EUR, top: 10 / 0.005 = $2,000, / 1.25 = 1,600 units.
    #     rate 1,600 x (1.275 - 1.25) = +40.00
    #     interest 2,000 x -1.2% x 30/360 = -2.00
    #     cost 2,000 x 0.0002 = 0.40; 1,600 x 1.275 = 2,040 x 0.0002 = 0.408 = 0.41; 0.81
    #   JPY, bottom: 10 / 0.004 = $2,500, / 0.008 = 312,500 units.
    #     rate -312,500 x (0.0081 - 0.008) = -31.25
    #     interest -2,500 x -2.4% x 30/360 = +5.00: the yen is owed, at the lower rate
    #     cost 0.50; 312,500 x 0.0081 = 2,531.25 x 0.0002 = 0.50625 = 0.51; 1.01
    assert line(r.ledger[0]) == ("EUR", 1, 1600.0, 2000.0, 40.0, -2.0, 0.81, 37.19)
    assert line(r.ledger[1]) == ("JPY", -1, 312500.0, 2500.0, -31.25, 5.0, 1.01, -27.26)
    # 15 January, 14 days in: +16.00 - 15.63 (15.625) on the rates, -0.93 + 2.33
    # interest (0.9333, 2.3333), less the 0.90 paid on opening.
    assert r.days[2].equity == 10_000 + 16.00 - 15.63 - 0.93 + 2.33 - 0.90
    # Equity 10,000 + 37.19 - 27.26 = 10,009.93; a day's move is now $10.00993.
    assert r.month_equity[1] == 10_009.93
    # February, the ranking turned round.
    #   JPY, top: 10.00993 / 0.005 = 2,001.986, / 0.0081 = 247,158.765432 units, worth 2,001.99.
    #     rate 247,158.765432 x -0.0001 = -24.72
    #     interest 2,001.99 x -2.4% x 28/360 = -3.737 = -3.74
    #     cost 0.40; 1,977.27 x 0.0002 = 0.395 = 0.40; 0.80
    #   EUR, bottom: 10.00993 / 0.008 = 1,251.24125, / 1.28 = 977.532226 units (cut), worth 1,251.24.
    #     rate -977.532226 x -0.02 = +19.55
    #     interest -1,251.24 x -1.2% x 28/360 = +1.17
    #     cost 0.25; 1,231.69 x 0.0002 = 0.246 = 0.25; 0.50
    assert line(r.ledger[2]) == ("JPY", 1, 247158.765432, 2001.99, -24.72, -3.74, 0.80, -29.26)
    assert line(r.ledger[3]) == ("EUR", -1, 977.532226, 1251.24, 19.55, 1.17, 0.50, 20.22)
    # 10,009.93 - 29.26 + 20.22 = 10,000.89: rate +3.58, interest +0.43, cost 3.12.
    assert r.final == 10_000.89
    assert (r.total("fx"), r.total("interest"), r.total("cost")) == (3.58, 0.43, 3.12)
    assert r.returns == [pytest.approx(0.000993), pytest.approx(10_000.89 / 10_009.93 - 1)]


# ------------------------------------------------------------------ the brake

def _falling(per_day: float, n: int = 10) -> list[cb.Month]:
    """EUR loses `per_day` of its first rate every day, JPY does not move;
    three months of n daily rates. The size is all of the equity (0.5% a day
    over a daily change of 0.5%)."""
    out, start = [], date(2020, 1, 1)
    for _ in range(3):
        days = [start + timedelta(i) for i in range(n)]
        out.append(month(start - timedelta(1), days, "EUR", "JPY",
                         {"EUR": tuple(1 - per_day * i for i in range(n)), "JPY": (0.01,) * n},
                         {"EUR": 0.005, "JPY": 0.005}, {"EUR": 0.0, "JPY": 0.0}))
        start = days[-1] + timedelta(1)
    return out


BRAKED = cb.Settings(cost_bps=0, risk_pct=0.5, half_pct=5, stop_pct=10)


def test_a_falling_rate_halves_and_then_stops_on_the_expected_days():
    # 10,000 units at 1.00, minus 0.03 a day.
    #   2 Jan 9,700 (-3%)
    #   3 Jan 9,400 (-6%): past 5%, halve at the next rate
    #   4 Jan 9,100; half closed at 0.91, 5,000 units left
    #   5 Jan 8,950 (-10.5%): past 10%, close at the next rate
    #   6 Jan 8,800, in cash from here on
    r = cb.simulate(_falling(0.03), BRAKED, side=1)
    assert [d.equity for d in r.days[1:8]] == [10_000, 9_700, 9_400, 9_100, 8_950, 8_800, 8_800]
    assert [(b.kind, b.seen, b.acted) for b in r.brakes] == [
        (cb.HALF, date(2020, 1, 3), date(2020, 1, 4)), (cb.STOP, date(2020, 1, 5), date(2020, 1, 6))]
    eur, jpy = r.ledger
    assert (eur.halved, eur.closed, eur.reason) == (date(2020, 1, 4), date(2020, 1, 6), cb.STOPPED)
    # -5,000 x 0.09 and -5,000 x 0.15.
    assert eur.fx == -450 - 750 and jpy.fx == 0 and jpy.closed == date(2020, 1, 6)
    # Nothing is opened after the stop, though two more months follow.
    assert r.stopped == date(2020, 1, 5) and len(r.ledger) == 2
    assert max(p.opened for p in r.ledger) < r.stopped
    assert r.month_equity == [10_000, 8_800, 8_800, 8_800] and r.final == 8_800


def test_half_size_lasts_until_a_month_end_finds_the_drawdown_smaller():
    # 0.7% a day: 9,370 after nine days. 5% is passed on the ninth rate (-5.6%),
    # when only the month's close is left: no halving, but February opens at half.
    months = _falling(0.007)
    r = cb.simulate(months, replace(BRAKED, stop_pct=50), side=1)
    assert [(b.seen, b.acted) for b in r.brakes][0] == (date(2020, 1, 9), None)
    assert [p.half for p in r.ledger] == [False, False, True, True, True, True]
    assert r.ledger[0].value == 10_000 and r.ledger[2].value == pytest.approx(9_370 / 2, abs=0.01)
    assert r.months_half == 2 and r.traded == pytest.approx(2)
    # With a rising February the drawdown is made good and March opens in full.
    up = replace(months[1], rates={**months[1].rates, "EUR": tuple(1 + 0.02 * i for i in range(10))})
    r = cb.simulate([months[0], up, months[2]], replace(BRAKED, stop_pct=50), side=1)
    assert [p.half for p in r.ledger] == [False, False, True, True, False, False]


def test_the_brake_changes_the_simulation_and_not_only_the_report():
    loose = cb.simulate(_falling(0.03), replace(BRAKED, half_pct=90, stop_pct=95), side=1)
    assert loose.final < 6_000 and not loose.brakes


# ------------------------------------------------------------------ adding up, and many runs at once

def _adds_up(r: cb.Result) -> None:
    assert round(r.total("gain") - (r.final - r.start), 2) == 0
    assert round(r.total("fx") + r.total("interest") - r.total("cost") - r.total("gain"), 2) == 0
    last = r.days[-1]
    assert (last.equity, last.fx, last.interest, last.cost) == (
        r.final, r.total("fx"), r.total("interest"), r.total("cost"))
    for d in r.days:
        assert round(r.start + d.fx + d.interest - d.cost - d.equity, 2) == 0
    for i, m in enumerate(r.months):          # every month too
        gain = round(sum(p.gain for p in r.ledger if p.decided == m.decided), 2)
        assert gain == round(r.month_equity[i + 1] - r.month_equity[i], 2)


SETTINGS = [cb.Settings(), cb.Settings(7, 0.5, 3, 30), cb.Settings(7, 0.5, 5, 12)]


@pytest.mark.parametrize("s", SETTINGS)
def test_the_ledger_adds_up_and_many_runs_equal_one_to_the_cent(wh, s):
    _adds_up(cb.run(wh, s))
    months = cb.load(wh)
    orders = cc.random_orders(months, 15, seed=3)
    for o, m in zip(orders, months):
        assert o.shape == (len(m.ranked), 15) and (np.sort(o, axis=0) == np.arange(len(m.ranked))[:, None]).all()
    many = cc.simulate_many(months, orders, s)
    for j in range(15):
        r = cb.simulate(months, s, order=[[m.ranked[i] for i in o[:, j]] for m, o in zip(months, orders)])
        _adds_up(r)
        assert np.round(many.equity[:, j], 2).tolist() == r.month_equity
        assert many.traded[j] == pytest.approx(r.traded)
    # The score's own order through the many-run code is the run of the ledger.
    own = [np.arange(len(m.ranked))[:, None] for m in months]
    assert np.round(cc.simulate_many(months, own, s).equity[:, 0], 2).tolist() == cb.run(wh, s).month_equity


def test_random_rankings_hold_as_many_positions_and_trade_about_as_much(wh):
    c = cc.place(cb.run(wh))
    assert c.random_traded == pytest.approx(c.base.result.traded, rel=0.05)
    assert len(c.base.random) == 1_000 and len(c.base.result.ledger) == 6 * c.base.result.months_held


# ------------------------------------------------------------------ the stored months

def test_every_line_of_the_ledger_from_the_raw_files(wh):
    """Ranking, size, rates and interest worked out again from the FRED files
    and the second working of the scores (currency_trace.py)."""
    table = {s["currency"]: s for s in macro.series_table() if s["concept"] == "fx"}
    raw = {}
    for c, s in table.items():
        with (config.EXTRACT_DIR / macro.fred_file(s["series_id"])).open() as fh:
            raw[c] = [(date.fromisoformat(r["date"]), float(r["value"]) if s["quote"].startswith("USD")
                       else 1 / float(r["value"]), r["realtime_start"], r["realtime_end"]) for r in csv.DictReader(fh)]
    scored = currency_trace.recompute()
    r = cb.run(wh)
    final = {c: {d: v for d, v, *_ in rows} for c, rows in raw.items()}
    seen = set()
    for p in r.ledger:
        day, (c, until) = str(p.decided), (p.currency, next(m.until for m in r.months if m.decided == p.decided))
        m = scored.months[day]
        able = sorted((x for x in cu.CODES if m.scores[x] is not None and m.factors[x, "carry"].value is not None),
                      key=lambda x: (-m.scores[x], x))
        place = able.index(c)
        assert (p.side, p.rank) == ((1, place + 1) if place < 3 else (-1, place + 1))
        assert place < 3 or place >= len(able) - 3
        assert (p.score, p.gap) == (pytest.approx(m.scores[c]), pytest.approx(m.factors[c, "carry"].value))
        known = [v for _, v, a, b in raw[c] if a <= day <= b][-15:]
        change = sum(abs(y - x) / x for x, y in zip(known, known[1:])) / 14
        held = [d for d in sorted(final[c]) if p.decided < d <= until]
        assert (p.opened, p.closed) == (held[0], held[-1])
        value = p.equity * 0.001 / change * (0.5 if p.half else 1)
        assert p.value == pytest.approx(value, abs=0.011)
        units = value / final[c][p.opened]
        rest = units / 2 if p.halved else units
        gain = p.side * (rest * (final[c][p.closed] - final[c][p.opened])
                         + (units - rest) * (final[c][p.halved or p.closed] - final[c][p.opened]))
        assert p.fx == pytest.approx(gain, abs=0.02)
        days = [(p.closed - p.opened).days, ((p.halved or p.closed) - p.opened).days]
        interest = p.side * p.gap / 100 * (rest * days[0] + (units - rest) * days[1]) * final[c][p.opened] / 360
        assert p.interest == pytest.approx(interest, abs=0.02)
        seen.add(day)
    assert len(r.ledger) == 6 * len(seen) == 612


def test_what_is_left_out_has_a_reason_and_a_short_month_stays_in_cash(wh):
    months = cb.load(wh)
    for m in months:
        assert set(m.ranked) | set(m.left_out) == set(cu.CODES) and not set(m.ranked) & set(m.left_out)
        assert all(m.left_out.values())
    cash = [m for m in months if not m.held]
    assert [str(m.decided) for m in cash] == ["2015-05-31", "2016-01-31", "2019-03-31"]
    r = cb.run(wh)
    assert all(r.returns[r.months.index(m)] == 0 for m in cash)
    # January 2016 had eight scores and no interest rate.
    assert "no interest rate to set against the US one" in cash[1].left_out["EUR"]
    text = vt.text_of(view.missing_panel(months))
    assert "May 2015, January 2016, March 2019" in text and "spent in cash" in text


@pytest.mark.parametrize("cutoff", ["2017-08-31", "2021-03-31"])
def test_any_later_value_changed_leaves_the_decision_as_it_was(small, cutoff):  # noqa: F811
    day = date.fromisoformat(cutoff)

    def decisions():
        return [(m.decided, m.ranked, dict(m.scores), dict(m.change), dict(m.gap), dict(m.left_out))
                for m in cb.load(small) if m.decided <= day]
    before, curve = decisions(), cb.run(small).days
    # Every value a reader did not have on the cutoff: later periods, and later
    # revisions of earlier ones.
    small.execute("CREATE TEMP TABLE late AS SELECT DISTINCT o.series_id, o.period_start, r.realtime_start "
                  "FROM staging.stg_macro_observations o JOIN (SELECT *, row_number() OVER (PARTITION BY series_id, "
                  "period_start ORDER BY realtime_start) AS vintage FROM raw.macro_observations) r "
                  "USING (series_id, period_start, vintage) WHERE o.known_from > CAST(? AS DATE)", [cutoff])
    small.execute("UPDATE raw.macro_observations o SET value = o.value * (0.5 + hash(o.series_id, o.period_start, "
                  "o.realtime_start) % 1000 / 700.0) FROM late l WHERE o.series_id = l.series_id "
                  "AND o.period_start = l.period_start AND o.realtime_start IS NOT DISTINCT FROM l.realtime_start")
    compute(small)
    assert decisions() == before and len(before) > 25
    # It did reach what came after, and the size follows equity and the known changes only.
    after = cb.run(small)
    assert after.days != curve


def test_rates_after_a_day_do_not_change_the_days_before():
    months = cc.simulated(5, 24)
    s = cb.Settings(risk_pct=0.5, half_pct=3, stop_pct=40)
    base = cb.simulate(months, s)
    m = months[12]
    cut = 10
    noisy = replace(m, rates={c: (*v[:cut], *(x * 1.3 for x in v[cut:])) for c, v in m.rates.items()})
    other = cb.simulate([*months[:12], noisy, *months[13:]], s)
    n = 1 + sum(len(x.days) for x in months[:12]) + cut
    assert other.days[:n] == base.days[:n] and other.days[n] != base.days[n]


# ------------------------------------------------------------------ the sealed months

def _shown(con, log) -> str:
    parts = [view.score_test_section(con), *view.test_panel(con, log=log), view.seal_sentence(con, log),
             *view.ledger_panel(cb.run(con), view.ALL)]
    return json.dumps(parts, default=lambda o: o.to_plotly_json() if hasattr(o, "to_plotly_json") else str(o))


def _ruin_from(con, decided: date, until: date) -> None:
    con.execute("UPDATE mart.currency_scores SET score = -score * 7, missing = 'x' WHERE month_end >= ?", [decided])
    con.execute("UPDATE mart.currency_factors SET value = 99 WHERE month_end >= ?", [decided])
    con.execute("UPDATE raw.macro_observations SET value = value * 1e6 WHERE period_start > ?", [until])


def test_no_sealed_month_is_read_before_the_opening(small, tmp_path):  # noqa: F811
    spans = cb.calendar(small)
    n = cb.open_months(len(spans))
    assert (len(spans), n) == (142, 106)                       # 75% of 142 is 106.5
    before = _shown(small, cc.CurrencyLog(tmp_path / "a.sqlite"))
    _ruin_from(small, spans[n][0], spans[n - 1][1])
    assert _shown(small, cc.CurrencyLog(tmp_path / "b.sqlite")) == before
    # The last open month does show.
    _ruin_from(small, spans[n - 1][0], spans[n - 1][0])
    assert _shown(small, cc.CurrencyLog(tmp_path / "c.sqlite")) != before


def test_only_the_opening_can_read_the_sealed_months():
    users = {p.name for p in (config.ROOT / "src").rglob("*.py") if "load_sealed(" in p.read_text()}
    assert users == {"currency_backtest.py", "currency_chance.py"}


def test_the_opening_is_recorded_before_the_sealed_months_are_read(wh, tmp_path, monkeypatch):
    log = cc.CurrencyLog(tmp_path / "log.sqlite")
    read, real = [], cb.load_sealed

    def spy(con):
        read.append(len(log.openings(cc.LOG_NAME)))
        return real(con)
    monkeypatch.setattr(cb, "load_sealed", spy)
    s = cb.Settings(cost_bps=3)
    look = cc.open_holdout(wh, log, s, date(2027, 1, 1))
    assert read == [1] and look.unseen
    assert log.openings(cc.LOG_NAME) == [ho.Opening(cc.LOG_NAME, "score", s, date(2027, 1, 1))]
    assert len(look.result.months) == 36 and look.result.months[0].decided == date(2023, 11, 30)
    assert look.result.start == 10_000
    _adds_up(look.result)
    second = cc.open_holdout(wh, log, cb.Settings(), date(2027, 1, 2))
    assert not second.unseen
    assert "No longer unseen: the sealed months were first opened on 2027-01-01" in vt.text_of(view.look_panel(second))
    assert "Unseen until now." in vt.text_of(view.look_panel(look))

    def refuse(self, o):
        raise OSError("disk full")
    monkeypatch.setattr(ho.RuleLog, "record_opening", refuse)
    with pytest.raises(OSError):
        cc.open_holdout(wh, log, cb.Settings())
    assert len(read) == 2
    assert cc.open_holdout(wh, log, cb.Settings(cost_bps=None)).startswith("Cost per side must be")
    assert len(read) == 2


def test_the_app_opens_them_only_on_a_click_and_counts_each_setting(wh, tmp_path):
    rules = ho.RuleLog(tmp_path / "app.sqlite")
    log = cc.CurrencyLog(rules.path)
    app = create_app(wh, llm=None, rule_log=rules)
    client = app.server.test_client()
    client.get("/")

    def ask(part: str, changed: str, now: dict) -> dict:
        key = next(k for k in app.callback_map if part in k)
        outputs = [{"id": i, "property": p} for i, p in re.findall(r"([\w-]+)\.(\w+)", key)]
        got = client.post("/_dash-update-component", json={
            "output": key, "outputs": outputs if key.startswith("..") else outputs[0], "changedPropIds": [changed],
            "inputs": [{"id": i.split(".")[0], "property": i.split(".")[1], "value": v} for i, v in now.items()]})
        assert got.status_code == 200
        return got.get_json()["response"]

    def boxes(*values) -> dict:
        return {f"{i}.value": v for i, v in zip(view.INPUT_IDS, values)}
    out = ask("ct-holdout.children", "ct-cost-bps.value", {"ct-lock.n_clicks": 0, **boxes(2, 0.1, 10, 20)})
    assert "They have not been opened." in out["ct-seal"]["children"] and out["ct-holdout"]["children"] is None
    out = ask("ct-holdout.children", "ct-lock.n_clicks", {"ct-lock.n_clicks": 1, **boxes(2, 0.1, 10, 20)})
    assert "Unseen until now." in json.dumps(out["ct-holdout"]) and len(log.openings(cc.LOG_NAME)) == 1
    out = ask("ct-holdout.children", "ct-cost-bps.value", {"ct-lock.n_clicks": 1, **boxes(3, 0.1, 10, 20)})
    assert out["ct-holdout"]["children"] is None and len(log.openings(cc.LOG_NAME)) == 1
    assert rules.openings("KO") == []
    # Two distinct settings, one of them twice.
    for cost, words in ((2, "One setting has been tried"), (2, "One setting"), (5, "2 settings have been tried")):
        out = ask("ct-verdict.children", "ct-cost-bps.value",
                  {**boxes(cost, 0.1, 10, 20), "theme-light.value": False, "reduced-motion.data": False})
        assert words in json.dumps(out["ct-box"])
    out = ask("ct-ledger.children", "ct-year.value", {**boxes(2, 0.1, 10, 20), "ct-year.value": 2016})
    assert "66 of 612 positions" in json.dumps(out["ct-ledger"])
    out = ask("ct-verdict.children", "ct-cost-bps.value",
              {**boxes(None, 0.1, 10, 20), "theme-light.value": True, "reduced-motion.data": True})
    assert out["ct-verdict"]["children"] == "Cost per side must be from 0 to 100 bps."


@pytest.mark.parametrize("s, words", [
    (cb.Settings(risk_pct=3), "Daily move per position must be from 0.01 to 0.5 % of equity."),
    (cb.Settings(half_pct=None), "Half size at a drawdown of must be from 1 to 90 %."),
    (cb.Settings(half_pct=20, stop_pct=20), "must be smaller than the one that stops the run")])
def test_a_bad_setting_is_named_not_run(wh, s, words):
    r = cb.run(wh, s)
    assert words in r.problem and not r.ledger
    shown = view.test_panel(wh, s)
    assert shown[0] == r.problem and shown[1] is None and view.ledger_panel(r, 2020) == []


# ------------------------------------------------------------------ is the chance test right?

def test_on_rates_without_a_pattern_about_5_percent_pass_and_a_planted_one_does():
    # 5% of 120 is 6; the tolerance is two standard errors of a count, 6 + 2 x
    # sqrt(120 x 0.05 x 0.95) = 10.8, so at most 10. Seeds are fixed.
    assert cc.most_by_luck(120) == 10
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        null = cc.null_rates(120, 60, n=200, pool=lambda f, jobs: pool.map(f, jobs, chunksize=5))
        planted = cc.null_rates(12, 60, edge=0.15, n=200, pool=pool.map)
    assert null["passed"] <= null["most_allowed"] == 10 and null["told_apart"] <= null["passed"]
    assert planted["passed"] == 12 and planted["told_apart"] == 12


def test_the_simulated_rates_hold_nothing_to_earn():
    # On average over many histories, rate gains take back the interest: every
    # currency held for a month gains 0 within three standard errors.
    gains = []
    for seed in range(40):
        for m in cc.simulated(seed, 24):
            span = (m.days[-1] - m.days[0]).days
            gains += [m.rates[c][-1] / m.rates[c][0] - 1 + m.gap[c] / 100 * span / 360 for c in m.ranked]
    assert abs(np.mean(gains)) < 3 * np.std(gains) / math.sqrt(len(gains))


def test_the_t_statistic_and_the_p_value_by_hand():
    # Monthly returns +1%, -1%, +2%, 0%: mean 0.5%, standard deviation 1.29099%,
    # ratio 0.387298, x sqrt(4) = 0.7746. One of four draws at or above it: (1 + 1) / 5.
    m = ch.moments([100, 101, 99.99, 101.9898, 101.9898])
    p = cc.Placed(cb.Result(cb.Settings(), []), m, np.array([0.1, 0.387, 0.4, -1]))
    assert (p.t, p.as_good, p.p) == (pytest.approx(0.774597, abs=1e-6), 1, 0.4)


# ------------------------------------------------------------------ the page

def test_the_page_says_first_that_it_cannot_be_told_apart_from_luck(wh):
    section = view.score_test_section(wh)
    ids = [c.id for c in vt.walk(section) if isinstance(getattr(c, "id", None), str)]
    assert ids.index("ct-verdict") < ids.index("ct-notice") < ids.index("ct-equity")
    r, c = view.tested(wh, cb.Settings())
    v = ch.judge(c)
    text = view.verdict_sentence(c, v)
    assert text.startswith(f"This result cannot be told apart from luck: {c.base.as_good} of 1,000 random rankings")
    assert f"Over {c.base.m.n} months" in text and "at twice the cost" in text
    top = replace(c, base=replace(c.base, random=np.zeros(1000) - 9), stress=replace(c.stress, random=np.zeros(1000) - 9))
    good = replace(v, dsr=0.99, dsr_stress=0.99, passes=True, passes_stress=True)
    assert view.verdict_sentence(top, good).startswith("This result can be told apart from luck: 0 of 1,000")
    half = replace(good, passes_stress=False, dsr_stress=0.5)
    assert "but not at twice the cost: there the deflated Sharpe ratio is 50.0%" in view.verdict_sentence(top, half)


def test_the_charts_draw_the_run(wh):
    r, c = view.tested(wh, cb.Settings())
    equity, drawdown, split, draws = (f(c) for f in (view.equity_figure, view.drawdown_figure, view.split_figure,
                                                     view.chance_figure))
    assert list(equity.data[0].y) == [d.equity for d in r.days] and equity.data[1].y[-1] == c.stress.result.final
    marks = drawdown.data[1]
    assert list(marks.x) == [str(b.seen) for b in r.brakes]
    # Two limits, and a line at each day the brake was reached.
    assert [s.x0 for s in drawdown.layout.shapes if s.x0 == s.x1] == [str(b.seen) for b in r.brakes]
    sums = {t.name: round(sum(t.y), 2) for t in split.data}
    assert sums == {"Exchange rate": r.total("fx"), "Interest": r.total("interest"), "Cost": -r.total("cost"),
                    "Gain": r.total("gain")}
    assert sum(n for n, d in zip(draws.data[0].y, draws.data[0].customdata) if d[1] == view.AS_GOOD) == c.base.as_good
    assert sum(draws.data[0].y) == 1_000


def test_the_ledger_on_the_page_holds_every_position(wh):
    r = cb.run(wh)

    def lines(year):
        (table,) = [c for c in vt.walk(view.ledger_panel(r, year)) if getattr(c, "id", None) == "ct-ledger-table"]
        return [[vt.text_of(x) for x in tr.children] for tr in table.children[1].children]
    every = lines(view.ALL)
    assert len(every) == len(r.ledger) + 1
    assert sum(len(lines(y)) - 1 for y in range(2015, 2024)) == len(r.ledger)
    for cells, p in zip(every, r.ledger):
        assert cells[:3] == [str(p.decided), p.currency, "top" if p.side > 0 else "bottom"]
        assert cells[-4:] == [view.usd(x) for x in (p.fx, p.interest, p.cost, p.gain)]
    assert every[-1][-1] == view.usd(round(r.final - r.start, 2))


def test_it_is_a_simulation_without_orders_or_current_positions(wh, tmp_path):
    section = view.score_test_section(wh)
    text = vt.text_of(section)
    for words in ("A simulation on past rates", "not advice", "not connected to a broker", "places no orders",
                  "does not say what the score would hold today"):
        assert words in text, words
    for limit in ("interbank rates", "forward points", "one value a day", "Nine currencies", "lacked a factor",
                  "average absolute daily change"):
        assert limit in text, limit
    look = cc.open_holdout(wh, cc.CurrencyLog(tmp_path / "l.sqlite"), cb.Settings())
    r, c = view.tested(wh, cb.Settings())
    shown = [text, vt.text_of(view.test_panel(wh)[:2]), vt.text_of(view.look_panel(look)),
             vt.text_of(view.ledger_panel(r, view.ALL)), *(str(f(c).to_dict()) for f in (
                 view.equity_figure, view.drawdown_figure, view.split_figure, view.chance_figure))]
    banned = re.compile(r"\b(hit rate|win rate|you should|current(ly)?|open positions?|beats?|proves?|guarantee\w*)\b", re.I)
    for t in shown:
        assert TRADE_WORDS.search(t) is None, TRADE_WORDS.search(t)
        assert banned.search(t) is None, banned.search(t)
    # Nothing that could still be running: every position is closed, in a month that
    # a later stored rate shows to be over, before the sealed months and in them.
    newest = wh.execute("SELECT max(period_end) FROM staging.stg_macro_values WHERE concept = 'fx'").fetchone()[0]
    for run in (r, look.result):
        assert all(p.closed is not None and p.closed < newest for p in run.ledger)
        assert all(m.until < newest for m in run.months)
    for name in ("currency_backtest.py", "currency_chance.py"):
        code = (config.ROOT / "src" / "equity_desk" / name).read_text()
        assert not re.search(r"^\s*(import|from)\s+(requests|urllib|http|socket)", code, re.M)


def test_without_macro_files_the_section_still_opens(small):  # noqa: F811
    small.execute("DELETE FROM raw.macro_observations")
    compute(small)
    assert cb.load(small) == [] and "six currencies" in cb.run(small).problem
    view.score_test_section(small)
    assert view.seal_sentence(small, None) == "No stored month, so nothing is sealed."


# ------------------------------------------------------------------ the committed result

def test_the_committed_result_is_this_code_on_the_committed_extract(wh):
    saved = json.loads(SAVED.read_text())
    assert saved["run"]["command"] == "python -m equity_desk.currency_chance --out results/currency_test.json"
    assert saved["run"]["uncommitted_code_or_data"] is False
    assert saved["test"] == json.loads(json.dumps(cc.summary(wh)))
    assert saved["test"]["sealed_opened"] is False and saved["test"]["settings_tried"] == 1
    null, planted = saved["no_pattern"], saved["planted"]
    assert null["histories"] == 400 and null["passed"] <= null["most_allowed"] == cc.most_by_luck(400) == 28
    assert planted["passed"] == planted["histories"]


def test_the_readme_and_the_guide_report_it_whatever_it_is():
    saved = json.loads(SAVED.read_text())
    t, b, d = saved["test"], saved["test"]["base"], saved["test"]["stress"]
    readme = " ".join((config.ROOT / "README.md").read_text(encoding="utf-8").split())
    guide = " ".join((config.ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    told = "can" if t["told_apart"] else "cannot"
    assert f"{told} be told apart from luck" in readme and f"{told} be told apart from luck" in guide
    for text in (readme, guide):
        for words in (f"{t['months']} months", f"t-statistic of {b['t']:.2f}",
                      f"{b['random_as_good']} of 1,000 random rankings", f"${b['final']:,.2f}", f"${d['final']:,.2f}",
                      f"{d['random_as_good']} of 1,000", f"{saved['no_pattern']['passed']} of 400"):
            assert words in text, words
    for limit in ("forward points", "one rate a day", "nine currencies", "a factor was missing"):
        assert limit in readme[readme.index("## Limitations"):].lower(), limit
