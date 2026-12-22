"""The Memory tab: the similar-case result with its search time, statistics and
small-sample warning, saving an analysis, adding a note, and saving an answer
from the Ask tab."""

import pytest

from equity_desk import cases as cs
from equity_desk import memory as mem
from equity_desk.app import (create_app, memory_action, memory_case_query, memory_items,
                             memory_result)

from test_app import _find
from test_app_library import _text


@pytest.fixture(scope="module")
def indexes(wh):
    return cs.build_indexes(wh)


@pytest.fixture
def store(tmp_path, wh):
    return mem.MemoryStore(tmp_path / "m.sqlite", wh)


def test_memory_tab_and_controls_in_layout(wh, store):
    layout = create_app(wh, llm=None, memory=store).layout
    for id_ in ("memory-view", "mem-kind", "mem-symbol", "mem-date", "mem-go", "mem-save",
                "mem-note", "mem-note-add", "mem-message", "mem-items", "mem-result",
                "ask-save", "ask-save-message"):
        assert _find(layout, id_) is not None, id_
    assert [o["value"] for o in _find(layout, "mem-kind").options] == ["price", "valuation"]
    assert "no order" not in _text(_find(layout, "memory-view")).lower()
    assert "connects to a broker" in _text(_find(layout, "memory-view"))


def test_result_shows_latency_stats_and_the_small_sample_warning(indexes):
    q = memory_case_query(indexes, "valuation", "WMT", None)
    r = indexes.valuation.search(q)
    out = memory_result(r)
    latency = _text(_find(out, "mem-latency"))
    assert latency.startswith(f"Searched {r.eligible} past company-year valuations known by 2026-03-13 in ")
    assert " ms;" in latency
    warnings = _text(_find(out, "mem-warnings"))
    assert warnings.count("read it as a lead, not a result") == 3
    stats = _find(out, "mem-stats")
    rows = stats.children[1].children
    assert [_text(row.children[0]) for row in rows] == ["3-month", "6-month", "12-month"]
    s3 = r.stats["3m"]
    assert _text(rows[0].children[1]) == str(s3.n)
    assert _text(rows[0].children[2]) == f"{s3.mean:+.1%}"
    assert _text(rows[0].children[4]) == f"{s3.win_rate:.0%}"
    assert len(_find(out, "mem-neighbours").children[1].children) == len(r.neighbours)


def test_large_sample_shows_no_warning_for_that_horizon(indexes):
    r = indexes.price.search(memory_case_query(indexes, "price", "MSFT", None))
    assert r.stats["3m"].n == 40 and r.stats["3m"].warning is None
    shown = _text(_find(memory_result(r), "mem-warnings"))
    assert "3-month" not in shown


def test_historical_date_and_outcomes_not_known_then(indexes):
    q = memory_case_query(indexes, "price", "AAPL", "2024-06-15")
    assert q.date.isoformat() == "2024-06-14"          # a Saturday: the Friday close
    out = memory_result(indexes.price.search(q))
    assert "known by 2024-06-14" in _text(_find(out, "mem-latency"))
    assert "not known then" in _text(_find(out, "mem-neighbours"))
    assert "No case" in _text(memory_result(None))


def test_save_analysis_and_note_from_the_tab(store, indexes):
    msg = memory_action(store, indexes, "mem-save", "valuation", "KO", None, None)
    assert msg == "Saved as analysis:1."
    msg = memory_action(store, indexes, "mem-note-add", "valuation", "KO", None,
                        "Beverage margins steady.")
    assert msg == "Added note:2, linked to case:valuation:KO:FY2025, company:KO."
    assert memory_action(store, indexes, "mem-note-add", "price", "SPY", None, "") == \
        "Write something before adding a note."
    # an ETF has no company node: the note goes on the case only
    assert memory_action(store, indexes, "mem-note-add", "price", "SPY", None, "Index near highs.") \
        == "Added note:3, linked to case:price:SPY:2026-12-21."
    shown = _text(memory_items(store, "company:KO"))
    assert "2 notes, 0 saved answers, 1 saved analyses" in shown
    assert "Similar cases for KO FY2025" in shown and "Index near highs" not in shown
    assert "Nothing kept" in _text(memory_items(store, "company:AAPL"))
