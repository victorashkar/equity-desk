"""The Library tab: filing list with dates and links, and passage search."""

from equity_desk import queries
from equity_desk import search as srch
from equity_desk.app import create_app
from equity_desk.views.library import library_filing_list, library_results

from test_app import _find


def _text(component) -> str:
    """All visible text under a Dash component."""
    if isinstance(component, str):
        return component
    if isinstance(component, (list, tuple)):
        return " ".join(_text(c) for c in component)
    children = getattr(component, "children", None)
    return "" if children is None else _text(children)


def test_library_tab_and_controls_in_layout(wh):
    layout = create_app(wh).layout
    for id_ in ("library-view", "lib-query", "lib-go", "lib-ticker", "lib-form", "lib-section",
                "lib-filings", "lib-results"):
        assert _find(layout, id_) is not None, id_


def test_filing_list_marks_which_filings_have_text(wh):
    rows = queries.library_filings(wh, "AAPL")
    assert rows[0]["accession"] == "0000320193-26-000026" and rows[0]["form"] == "10-K"
    assert str(rows[0]["filing_date"]) == "2026-11-03"
    with_text = [r["accession"] for r in rows if r["passages"]]
    assert with_text == ["0000320193-26-000026", "0000320193-26-000020"]   # latest 10-K, latest 10-Q
    shown = _text(library_filing_list(rows))
    assert "AAPL 10-K filed 2026-11-03" in shown and "313 passages" in shown
    assert "text not fetched" in shown                     # older filings are listed with links only
    # without a company: only the filings whose text is in the library
    assert len(queries.library_filings(wh, None)) == 10


def test_search_results_show_filing_section_accession_and_score(wh):
    index = srch.PassageIndex.from_warehouse(wh)
    out = library_results(index, "Epic Games App Store lawsuit", "AAPL", "10-K", "legal")
    shown = _text(out)
    assert "AAPL 10-K filed 2026-11-03" in shown
    assert "Item 3. Legal Proceedings" in shown and "accession 0000320193-26-000026" in shown
    assert "of 3,708 passages" in shown
    card = out.children[1]
    link = card.children.children[0].children[1]
    assert link.href.endswith("/000032019326000026/aapl-20260926.htm")


def test_empty_search_and_no_match_say_so(wh):
    index = srch.PassageIndex.from_warehouse(wh)
    assert "search 3,708 passages" in _text(library_results(index, "", None, "all", None))
    assert "No passage shares a word" in _text(library_results(index, "zzzzqqq", None, "all", None))
