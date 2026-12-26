import pandas as pd

from equity_desk.prices import check_series, load_prices, load_splits


def frame(symbol, asset_class, rows):
    """Small hand-made series (synthetic, for unit tests only)."""
    df = pd.DataFrame(rows, columns=["date", "close"])
    df["date"] = pd.to_datetime(df["date"])
    df.insert(0, "symbol", symbol)
    df["asset_class"] = asset_class
    return df


def test_weekend_is_not_a_gap_but_a_week_is():
    df = frame("TOY", "stock", [("2024-01-05", 10), ("2024-01-08", 10.1),   # Fri -> Mon
                                ("2024-01-16", 10.2)])
    # Tue 9 to Fri 12 January missing; Monday 15 is Martin Luther King Day.
    assert [(i.kind, i.date, i.detail) for i in check_series(df)] == [
        ("gap", "2024-01-16", "4 business days missing since 2024-01-08")]


def test_crypto_needs_every_day():
    df = frame("BTCUSDT", "crypto", [("2024-01-01", 1), ("2024-01-02", 1), ("2024-01-04", 1)])
    assert [(i.kind, i.date) for i in check_series(df)] == [("gap", "2024-01-04")]


def test_unexplained_jump_is_flagged():
    df = frame("TOY", "stock", [("2024-01-02", 100), ("2024-01-03", 55)])   # -45%
    issues = check_series(df)
    assert issues[0].kind == "jump" and "-45.0%" in issues[0].detail


def test_split_day_unadjusted_series_is_detected():
    split = [{"date": "2024-02-26", "numerator": 3, "denominator": 1}]
    raw = frame("TOY", "stock", [("2024-02-23", 171), ("2024-02-26", 57)])
    adjusted = frame("TOY", "stock", [("2024-02-23", 57.0), ("2024-02-26", 58.0)])
    assert "not adjusted" in check_series(raw, split)[0].detail
    assert "already adjusted" in check_series(adjusted, split)[0].detail


def test_walmart_extract_is_split_adjusted():
    df = load_prices("WMT")
    issues = check_series(df, load_splits("WMT"))
    split_issues = [i for i in issues if i.kind == "split"]
    assert [(i.date, i.detail) for i in split_issues] == [
        ("2024-02-26", "3-for-1 split, close already adjusted")]
    assert not [i for i in issues if i.kind == "jump"]


def test_extract_series_load_with_asset_class():
    assert load_prices("SPY")["asset_class"].iloc[0] == "etf"
    btc = load_prices("BTCUSDT")
    assert btc["asset_class"].iloc[0] == "crypto"
    assert not [i for i in check_series(btc) if i.kind == "gap"]
