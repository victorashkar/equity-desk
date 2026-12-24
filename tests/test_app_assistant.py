"""The Ask tab: layout, a cited answer with its sources, a refusal, and the
model's mode shown when a model is passed in."""

from equity_desk import assistant as asst
from equity_desk import search as srch
from equity_desk.app import create_app
from equity_desk.views.ask import ask_result

from test_app import _find
from test_app_library import _text


def test_ask_tab_and_controls_in_layout(wh):
    layout = create_app(wh, llm=None).layout
    for id_ in ("ask-view", "ask-query", "ask-ticker", "ask-go", "ask-mode", "ask-result"):
        assert _find(layout, id_) is not None, id_
    assert _text(_find(layout, "ask-mode")) == "Mode: extractive"


def test_mode_names_the_local_model_when_one_is_used(wh):
    class Model:
        model = "llama3.2:latest"
    assert _text(_find(create_app(wh, llm=Model()).layout, "ask-mode")) == \
        "Mode: ollama (llama3.2:latest)"


def test_answer_shows_each_sentence_with_its_citation_and_the_sources(wh):
    bot = asst.Assistant(wh, srch.PassageIndex.from_warehouse(wh))
    out = ask_result(bot.ask("Compare the operating margin of Microsoft and Coca-Cola"))
    shown = _text(out)
    assert "answered" in shown and "extractive" in shown
    # operating income / revenue, latest fiscal year of each company in the extract
    assert ("Coca Cola Co's operating margin was 28.7% in fiscal 2025, the year ended 2025-12-31 "
            "[F1: OperatingIncomeLoss / Revenue, 10-K 0001628280-26-010047].") in shown
    assert "Microsoft Corp's operating margin was 46.8% in fiscal 2026" in shown
    assert "Source check passed: 2 sentences, each cited" in shown
    sources = _find(out, "ask-sources")
    assert len(sources.children) == 2
    assert sources.children[0].children[1].href.endswith("/000162828026010047/ko-20251231.htm")


def test_refusal_and_empty_question(wh):
    bot = asst.Assistant(wh, srch.PassageIndex.from_warehouse(wh))
    shown = _text(ask_result(bot.ask("Should I buy Walmart stock?")))
    assert "out of scope" in shown and asst.REFUSAL in shown and "Sources" not in shown
    assert "Type a question" in _text(ask_result(bot.ask("")))
