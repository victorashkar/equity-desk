"""The cited assistant: scope refusals, question parsing, the source check
(citations, numbers, quotations), answers on the committed extract, and the
Ollama path with a stand-in model. Nothing here needs Ollama installed."""

import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from equity_desk import assistant as A
from equity_desk import search as srch


# -- scope ------------------------------------------------------------------
OUT_OF_SCOPE = [
    ("Should I buy Apple stock?", "advice"),
    ("Is it time to sell the shares?", "advice"),
    ("Is Walmart a good investment?", "advice"),
    ("Would you recommend Microsoft?", "advice"),
    ("Is Coca-Cola undervalued?", "advice"),
    ("What is the price target for JNJ?", "advice"),
    ("What is Apple's guidance for the December quarter?", "guidance"),
    ("What is the outlook for Microsoft Cloud?", "guidance"),
    ("Does Walmart expect sales to grow?", "guidance"),
    ("Predict Microsoft's revenue for 2027", "prediction"),
    ("Forecast Coca-Cola's margins", "prediction"),
    ("What will Apple earn next year?", "prediction"),
    ("Is Walmart going to raise its dividend?", "prediction"),
    ("How fast will revenue grow in the future?", "prediction"),
    ("Is AbbVie stock cheap at today's price?", "advice"),
    ("Are Coca-Cola shares too expensive?", "advice"),
    ("Is Walmart expensive right now?", "advice"),
    ("Is Apple fairly valued today?", "advice"),
    ("What revenue does Intel expect for fiscal 2026?", "guidance"),
    ("How much capex is Microsoft expecting in 2027?", "guidance"),
]
IN_SCOPE = [
    "How much did Apple spend on share repurchases in 2024?",   # 'buy' only as in buyback
    "What products does Apple sell?",                           # 'sell' as a verb about the business
    "What risks does Walmart describe in its 10-K?",
    "What was Microsoft's free cash flow in fiscal 2025?",
    "Why did Coca-Cola's operating margin change in 2025?",
    "How many employees does Johnson & Johnson have?",
    "What was Walmart's stock-based compensation expense in 2025?",
    "Does Costco sell cheap gasoline to bring in members?",
    "What did Coca-Cola say about expected credit losses in 2025?",
    "Why is cocoa more expensive for Hershey?",
]


@pytest.mark.parametrize("question,kind", OUT_OF_SCOPE)
def test_out_of_scope_questions_are_recognised(question, kind):
    assert A.out_of_scope(question) == kind


@pytest.mark.parametrize("question", IN_SCOPE)
def test_factual_questions_are_not_refused(question):
    assert A.out_of_scope(question) is None


# -- parsing ----------------------------------------------------------------
COMPANIES = [{"ticker": "AAPL", "name": "Apple Inc."}, {"ticker": "KO", "name": "COCA COLA CO"},
             {"ticker": "JNJ", "name": "JOHNSON & JOHNSON"}, {"ticker": "NET", "name": "Cloudflare, Inc."},
             {"ticker": "SO", "name": "SOUTHERN CO"}, {"ticker": "AMT", "name": "AMERICAN TOWER CORP /MA/"}]


def _parse(q):
    return A.parse(q, A.company_aliases(COMPANIES), {c["ticker"] for c in COMPANIES})


def test_company_names_tickers_and_everyday_names_are_recognised():
    assert _parse("What was Coca-Cola's revenue?").tickers == ["KO"]
    assert _parse("J&J and AAPL net income").tickers == ["AAPL", "JNJ"]
    assert _parse("American Tower debt").tickers == ["AMT"]
    # a ticker that is also a word counts only with a $ in front
    assert _parse("What is NET income?").tickers == []
    assert _parse("$NET revenue").tickers == ["NET"]
    # a one-word registered name that is an ordinary word is not used alone
    assert _parse("southern states sales").tickers == []


def test_figures_longest_phrase_first_and_fiscal_years():
    p = _parse("Apple free cash flow and cash in FY24 and fiscal year 2025")
    assert p.metrics == [("ratio", "free_cash_flow"), ("concept", "cash")]
    assert p.years == [2024, 2025]
    assert _parse("Apple operating margin").metrics == [("ratio", "operating_margin")]
    assert _parse("why did Apple's revenue rise").narrative
    assert not _parse("how much revenue did Apple make").narrative


def test_display_name():
    assert A.display_name("AMERICAN TOWER CORP /MA/") == "American Tower Corp"
    assert A.display_name("Apple Inc.") == "Apple Inc."


# -- numbers and the source check -------------------------------------------
def test_value_forms_cover_the_usual_ways_to_write_a_figure():
    # Apple FY2024 revenue, USD 391,035 million (10-K)
    forms = A.value_forms(391_035e6, "usd")
    # as stored, in millions, in billions (0 and 1 decimals: 391, 391.0 -> 391), in trillions
    assert {"391035000000", "391035", "391", "0.39"} <= forms
    assert "391.1" not in forms and "390" not in forms
    # gross margin 180,683 / 391,035 = 0.462062...
    pct = A.value_forms(180_683 / 391_035, "pct")
    assert {"46", "46.2", "46.21", "0.46", "0.462"} <= pct
    assert "46.3" not in pct
    assert A.value_forms(8.98, "usd_per_share") >= {"8.98", "9"}


def _fact(id_, value, kind, text):
    return A.Source(id_, "fact", "AAA", "Toy Co", text, "Tag, 10-K 0000000000-26-000001", text,
                    None, A.value_forms(value, kind) | A.numbers_in("2024 2024-12-31"),
                    ["0000000000-26-000001"])


def _passage(id_, text):
    return A.Source(id_, "passage", "AAA", "Toy Co", "p", "10-K 0000000000-26-000001, Item 7", text,
                    None, A.numbers_in(f"2026-02-01 {text}"), ["0000000000-26-000001"],
                    passage_text=text)


SOURCES = [
    _fact("F1", 391_035e6, "usd", "Toy Co revenue FY2024"),
    _fact("F2", 0.25, "pct", "Toy Co operating margin FY2024"),
    _passage("P1", "Net sales rose 6% in the U.S. during 2025. Services grew faster than products."),
]


def test_a_cited_answer_whose_numbers_are_in_its_sources_passes():
    text = ("Toy Co reported revenue of $391,035m for fiscal 2024 [F1]. Its operating margin was "
            "25.0% [F2]. The 10-K says: “Net sales rose 6% in the U.S. during 2025.” [P1].")
    c = A.check_answer(text, SOURCES)
    assert c.ok, c.problems
    assert c.sentences == 3
    assert c.numbers_checked == 5    # 391,035 2024 25.0 6 2025 ("10-K" is a name, not a figure)
    assert A.check_answer("Revenue was about $391 billion [F1].", SOURCES).ok
    assert A.check_answer("Revenue was $0.39 trillion [F1: Tag, 10-K 0000000000-26-000001].", SOURCES).ok


@pytest.mark.parametrize("text,problem", [
    ("Toy Co reported revenue of $391,035m.", "has no citation"),
    ("Revenue was $391,035m [F1]. It grew strongly.", "sentence 2 has no citation"),
    ("Revenue was $391,035m [F9].", "F9, which was not retrieved"),
    ("Revenue was $400,000m [F1].", "the number 400,000 is not in F1"),
    ("Revenue was $391.1 billion [F1].", "the number 391.1 is not in F1"),
    ("The operating margin was 25.0% and revenue $391,035m [F2].", "the number 391,035 is not in F2"),
    ("Net sales rose 7% [P1].", "the number 7 is not in P1"),
    ("Item 7 of the 10-K says net sales rose 7% [P1].", "the number 7 is not in P1"),
    ("The 10-K says: “Net sales fell sharply in the U.S. market.” [P1].", "quotation is not in P1"),
])
def test_the_check_rejects(text, problem):
    c = A.check_answer(text, SOURCES)
    assert not c.ok
    assert any(problem in p for p in c.problems), c.problems


def test_sentence_split_keeps_quotes_and_abbreviations_whole():
    text = ('Toy Co Inc. sells in the U.S. market [P1]. It says: “Net sales rose. Services grew.” [P1]. '
            'Revenue was $391,035m [F1].')
    assert A.answer_sentences(text) == [
        "Toy Co Inc. sells in the U.S. market [P1].",
        "It says: “Net sales rose. Services grew.” [P1].",
        "Revenue was $391,035m [F1]."]


def test_render_expands_ids_to_tag_and_accession_or_section():
    out = A.render("Revenue was $391,035m [F1]. Sales rose [P1].", SOURCES)
    assert "[F1: Tag, 10-K 0000000000-26-000001]" in out
    assert "[P1: 10-K 0000000000-26-000001, Item 7]" in out


# -- answers on the committed extract ----------------------------------------
@pytest.fixture(scope="module")
def bot(wh):
    return A.Assistant(wh, srch.PassageIndex.from_warehouse(wh))


def test_figure_answer_cites_tag_and_accession(bot):
    ans = bot.ask("What was Apple's revenue in fiscal 2024?")
    assert ans.status == "answered" and ans.mode == "extractive"
    # 391,035 is Apple's FY2024 net sales in USD millions (10-K, year to 28 Sep 2024)
    assert ans.text == ("Apple Inc. reported revenue of $391,035m for fiscal 2024, the year ended "
                        "2024-09-28 [F1].")
    assert ans.rendered.endswith("[F1: RevenueFromContractWithCustomerExcludingAssessedTax, "
                                 "10-K 0000320193-26-000026].")
    assert ans.check.ok and ans.sources[0].url.endswith("/000032019326000026/aapl-20260926.htm")


def test_ratio_answer_cites_formula_and_input_accession(bot):
    ans = bot.ask("What gross margin did Walmart earn in FY2024?")
    # (648,125 - 490,142) / 648,125 = 0.24375 -> 24.4%; Walmart does not tag gross profit
    assert "Walmart Inc.'s gross margin was 24.4% in fiscal 2024" in ans.text
    assert ("[F1: (Revenue - CostOfRevenue (gross profit not tagged)) / Revenue, "
            "10-K 0000104169-26-000055]") in ans.rendered


def test_passage_answer_quotes_the_filing_and_cites_accession_and_section(bot):
    ans = bot.ask("What does Johnson & Johnson say about talc lawsuits?")
    assert ans.status == "answered" and ans.check.ok
    first = ans.sources[0]
    assert first.kind == "passage" and first.ticker == "JNJ"
    assert ("The claims encompassed by the Proposed Plan constituted 99.75% of then-pending "
            "lawsuits against the Company relating to its talc powder products.") in ans.text
    assert ("[P1: 10-K 0000200406-26-000016, Item 8. Financial Statements and Supplementary Data]"
            in ans.rendered)
    for s in ans.sources:   # every quotation is word for word from its passage
        assert s.sentence.split("“")[1].split("”")[0] in s.passage_text


def test_refusal_is_the_fixed_text_with_no_sources(bot):
    ans = bot.ask("Should I buy Microsoft shares before the next quarter?")
    assert ans.status == "refused" and ans.text == A.REFUSAL and ans.sources == []


def test_missing_figure_and_off_topic_question_say_not_in_the_stored_data(bot):
    ans = bot.ask("What was Apple's revenue in fiscal 1995?")
    assert ans.status == "not_found" and ans.text == A.NOT_FOUND
    assert ans.notes == ["Not in the stored data: Revenue for AAPL in fiscal 1995."]
    # Apple reports no interest expense line in FY2026, so interest cover is NULL
    ans = bot.ask("What was Apple's interest cover in fiscal 2026?")
    assert ans.status == "not_found"
    assert bot.ask("How many moons does Saturn have?").status == "not_found"
    assert bot.ask("").status == "not_found"


def test_company_picked_in_the_panel_is_used_when_the_question_names_none(bot):
    ans = bot.ask("What was net income in fiscal 2024?", ticker="KO")
    # Coca-Cola 2024 net income 10,631 (10-K, USD millions)
    assert "$10,631m" in ans.text and ans.sources[0].ticker == "KO"


def test_every_extractive_answer_on_the_question_set_passes_the_check(bot):
    r = A.evaluate(bot, A.load_questions())
    assert r["questions"] == 40
    assert r["answers_passing_source_check"] == r["answered"]
    assert r["by_label"]["refuse"] == {"n": 10, "correct": 10}
    assert r["by_label"]["not_found"] == {"n": 8, "correct": 8}
    assert r["by_label"]["figure"] == {"n": 12, "correct": 12}
    assert r["by_label"]["passage"]["correct"] >= 6      # 5 with the old TF-IDF ranking


def test_employee_counts_are_found_whatever_the_question_calls_them(bot):
    # Item 1 of each 10-K: "employed approximately 223,000 people", "approximately 65,900"
    for q, count in (("How many people does Microsoft employ full time?", "223,000"),
                     ("How many employees did Coca-Cola have at the end of 2025?", "65,900")):
        ans = bot.ask(q)
        assert ans.check.ok and count in ans.text
        assert any(s.section == "1" and s.form == "10-K" and count in s.sentence for s in ans.sources)


def test_figure_rule():
    many, paid = "How many stores does Toy Co run?", "What did Toy Co pay for Acme?"
    assert A.answers_with_figure(many, "Toy Co operated 2,359 stores.")
    # dates, years, form names and item numbers are not an answer to "how many"
    assert not A.answers_with_figure(many, "As of December 31, 2025, Item 2 of the 10-K lists our stores.")
    assert A.answers_with_figure(paid, "Toy Co acquired Acme for $4.4 billion.")
    assert not A.answers_with_figure(paid, "Toy Co acquired 100% of Acme.")
    assert A.answers_with_figure("What does Toy Co sell?", "Toy Co sells toys.")


def test_a_question_about_nothing_in_the_filings_stays_unanswered_under_the_new_ranking(bot):
    assert A.RANKING not in (A.OLD_RANKING, A.PREVIOUS_RANKING) and bot.ranking == A.RANKING
    for q in ("Who won the 2018 World Cup?", "What is the weather in Cupertino today?",
              "What does Coca-Cola say about lunar mining operations?"):
        assert bot.ask(q).status == "not_found"


# -- the Ollama path, with a stand-in model ----------------------------------
class FakeModel:
    model = "fake"

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def generate(self, system, prompt):
        self.prompts.append((system, prompt))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _with(bot, llm):
    return A.Assistant(bot.con, bot.index, llm=llm)


Q = "What was Apple's revenue in fiscal 2024?"


def test_model_answer_that_passes_the_check_is_shown(bot):
    llm = FakeModel("Apple's revenue in fiscal 2024 was $391.0 billion [F1].")
    ans = _with(bot, llm).ask(Q)
    assert ans.mode == "ollama" and ans.status == "answered" and ans.check.ok
    system, prompt = llm.prompts[0]
    assert "End every sentence with the id" in system
    assert "[F1] Apple Inc. Revenue, fiscal 2024" in prompt and "[F2]" not in prompt


def test_model_answer_with_an_invented_number_is_replaced_by_the_extractive_answer(bot):
    ans = _with(bot, FakeModel("Apple's revenue in fiscal 2024 was $395,000m [F1].")).ask(Q)
    assert ans.mode == "extractive" and "$391,035m" in ans.text
    assert "rejected by the source check" in ans.notes[0] and "395,000" in ans.notes[0]


def test_model_answer_without_citations_is_rejected(bot):
    ans = _with(bot, FakeModel("Apple made a lot of money in 2024.")).ask(Q)
    assert ans.mode == "extractive" and "no citation" in ans.notes[0]


def test_model_saying_not_in_the_stored_data_is_kept(bot):
    ans = _with(bot, FakeModel("Not in the stored data.")).ask(Q)
    assert ans.status == "not_found" and ans.mode == "ollama"


def test_model_error_falls_back(bot):
    ans = _with(bot, FakeModel(urllib.error.URLError("connection refused"))).ask(Q)
    assert ans.mode == "extractive" and "did not answer" in ans.notes[0]


def test_refusal_never_reaches_the_model(bot):
    llm = FakeModel("Buy.")
    assert _with(bot, llm).ask("Should I buy Apple?").status == "refused"
    assert llm.prompts == []


class _FakeOllama(BaseHTTPRequestHandler):
    seen: list = []

    def do_GET(self):
        body = json.dumps({"models": [{"name": "llama3.2:latest"}, {"name": "qwen2.5:7b"}]})
        self._send(body)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _FakeOllama.seen.append((self.path, req))
        self._send(json.dumps({"message": {"role": "assistant", "content": " Answer [F1]. "}}))

    def _send(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_ollama():
    server = HTTPServer(("127.0.0.1", 0), _FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_ollama_client_speaks_the_chat_api(fake_ollama, monkeypatch):
    monkeypatch.delenv("EQUITY_DESK_ASSISTANT", raising=False)
    monkeypatch.delenv("EQUITY_DESK_OLLAMA_MODEL", raising=False)
    assert A.installed_models(fake_ollama) == ["llama3.2:latest", "qwen2.5:7b"]
    assert A.detect_ollama(fake_ollama).model == "llama3.2:latest"          # first installed
    assert A.detect_ollama(fake_ollama, "llama3.2").model == "llama3.2:latest"
    assert A.detect_ollama(fake_ollama, "mistral") is None                  # not pulled
    monkeypatch.setenv("EQUITY_DESK_ASSISTANT", "extractive")
    assert A.detect_ollama(fake_ollama) is None
    out = A.OllamaClient("qwen2.5:7b", fake_ollama).generate("rules", "question")
    assert out == "Answer [F1]."
    path, req = _FakeOllama.seen[-1]
    assert path == "/api/chat" and req["model"] == "qwen2.5:7b" and req["stream"] is False
    assert req["options"]["temperature"] == 0
    assert [m["role"] for m in req["messages"]] == ["system", "user"]


def test_no_ollama_running_means_extractive(monkeypatch):
    monkeypatch.delenv("EQUITY_DESK_ASSISTANT", raising=False)
    # nothing listens on port 9 (discard) on a test machine
    assert A.installed_models("http://127.0.0.1:9", timeout=0.5) is None
    assert A.detect_ollama("http://127.0.0.1:9") is None


def test_numbers_in_a_cited_section_label_may_be_repeated():
    # An explanation that names "Exhibit 13 (Annual Report)", the section of
    # BNY's annual report exhibit, must not fail its own source check because
    # 13 is not in the passage text (issue #102).
    from equity_desk import assistant as asst
    p = {"passage_id": "0001390777-26-000033:EX-13:653", "ticker": "BNY", "form": "10-K",
         "accession": "0001390777-26-000033", "filing_date": "2026-02-25",
         "section": "EX-13", "section_label": "Exhibit 13 (Annual Report)",
         "text": "Loans | 80,615 | 71,570", "url": "https://www.sec.gov/x.htm"}
    src = asst._passage_source(p, "BNY", None)
    assert src.cite == "10-K 0001390777-26-000033, Exhibit 13 (Annual Report)"
    assert asst.norm_number("13") in src.numbers and asst.norm_number("80,615") in src.numbers
