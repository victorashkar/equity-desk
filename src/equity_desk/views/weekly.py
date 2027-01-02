"""The weekly research report (weekly_report.py) as a printable page with its
own address, /weekly/2024-W18, and the list of stored weeks at /weekly.

The page draws the stored file and works nothing out. Before drawing, the file
goes through the report's own check again, so a figure changed by hand gives a
page that says so instead of the report. Like the company summary it is plain
HTML with its styles inlined, and it prints in the light theme's colours.
"""

from __future__ import annotations

import re
from datetime import date
from functools import lru_cache
from html import escape
from pathlib import Path

from .. import weekly_report as wr
from ..weekly_inputs import Week
from . import theme
from .summary import DEFAULT_THEME, THEMES, print_tokens_css

WEEKLY_CSS = Path(__file__).with_name("weekly.css")
COMMAND = "python -m equity_desk.weekly_report"
NO_OBJECTION = ("The skeptic's rules found nothing to object to. They look for the faults listed in the guide "
                "and for no others.")
IDEAS_NOTE = ("Each idea was tested on the prices before the sealed part of its history. Surviving means that it "
              "failed none of the five checks there, and no more than that. Dropped ideas get the same lines.")


@lru_cache(maxsize=1)
def stylesheet() -> str:
    return "\n".join([theme.TOKENS_CSS.read_text(encoding="utf-8"), WEEKLY_CSS.read_text(encoding="utf-8"),
                      print_tokens_css()])


def document(title: str, body: str, theme_name: str) -> str:
    return f"""<!doctype html>
<html lang="en" data-bs-theme="{theme_name}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} - equity-desk</title>
<style>
{stylesheet()}
</style>
</head>
<body class="weekly-page">
<div class="wk-wrap">
{body}
</div>
</body>
</html>"""


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def linked(text: str) -> str:
    """The sentence with each citation a link to its source below."""
    def links(m: re.Match) -> str:
        return ('<span class="wk-cite">['
                + ", ".join(f'<a href="#{i}">{i}</a>' for i in re.findall(r"F\d+", m[0])) + "]</span>")
    return re.sub(r"\[F\d+(?:, F\d+)*\]", links, escape(text))


def controls(theme_name: str, links: list[tuple[str, str]], printable: bool = True) -> str:
    other = "dark" if theme_name == "light" else "light"
    items = [f'<a href="{href}{f"?theme={theme_name}" if href != "/" else ""}">{escape(label)}</a>'
             for href, label in links]
    if printable:
        items.append('<button type="button" onclick="window.print()">Print or save as PDF</button>')
    items.append(f'<a href="?theme={other}">{other.capitalize()} theme</a>')
    return f'<nav class="wk-controls" aria-label="Report controls">{"".join(items)}</nav>'


def reader_card(r: dict, reworded_by: str | None) -> str:
    rows = []
    for s in r["statements"]:
        lacking = s["state"] != wr.SAID
        tag = f'<span class="wk-tag">{s["state"].capitalize()}</span>' if lacking else ""
        rows.append(f'<li{" class=wk-lacking" if lacking else ""}>{tag}{linked(s.get("reworded") or s["text"])}</li>')
    body = f'<ul class="wk-list">{"".join(rows)}</ul>' if rows else f"<p>{escape(r['nothing'])}</p>"
    model = (f' Some sentences were reworded by the local model {escape(reworded_by)}; the figures and citations '
             "are the originals." if reworded_by and any("reworded" in s for s in r["statements"]) else "")
    return (f'<section class="wk-card" id="wk-{r["key"]}"><h3>{wr.TITLES[r["key"]]}</h3>'
            f'<p class="wk-muted">{escape(wr.SEES[r["key"]])}{model}</p>{body}</section>')


def skeptic_card(objections: list[dict]) -> str:
    rows = "".join(f'<li><span class="wk-tag">{escape(o["kind"])}</span>{linked(o["text"])}</li>'
                   for o in objections)
    body = f'<ul class="wk-list">{rows}</ul>' if rows else f"<p>{escape(NO_OBJECTION)}</p>"
    return (f'<section class="wk-card" id="wk-skeptic"><h3>Skeptic</h3><p class="wk-muted">Sees only the three '
            f"readers' sentences and the results of the week's ideas, and lists what weakens them.</p>{body}</section>")


def idea_block(c: dict) -> str:
    lines = "".join(f"<dt>{escape(name)}</dt>" + "<dd>" + "<br>".join(linked(t) for t in texts) + "</dd>"
                    for name, texts in c["lines"])
    return (f'<article class="wk-idea"><h3>Idea {c["id"]} on {escape(c["symbol"])} '
            f'<span class="wk-tag">{escape(c["fate"].capitalize())}</span></h3><dl>{lines}</dl></article>')


def sources_card(sources: list[dict]) -> str:
    rows = []
    for s in sources:
        link = (f' <a href="{escape(s["url"])}">source<span class="wk-cite"> of {s["id"]}</span></a>'
                if s["url"] else "")
        rows.append(f'<li id="{s["id"]}"><strong>{s["id"]}</strong> {escape(s["cite"])}{link}</li>')
    return (f'<section class="wk-card" id="wk-sources"><h2>Sources</h2><ol class="wk-sources">{"".join(rows)}'
            "</ol></section>")


def page(report: dict, theme_name: str = DEFAULT_THEME, weeks: list[str] = ()) -> str:
    """The report, or what is wrong with the file."""
    found = wr.faults(report)
    if found:
        items = "".join(f"<li>{escape(f)}</li>" for f in found)
        return document("Report not shown", controls(theme_name, [("/weekly", "All weeks")], False)
                        + "<main><h1>Report not shown</h1><p>The stored file fails the source check, so it is not "
                          f"drawn. Build the week again with <code>{COMMAND} --week {escape(report['week'])}</code>."
                          f"</p><ul>{items}</ul></main>", theme_name)
    links = [("/", "Back to the app"), ("/weekly", "All weeks")]
    order = sorted(weeks)
    if report["week"] in order:
        at = order.index(report["week"])
        links += [(f"/weekly/{order[i]}", f"{name} ({order[i]})")
                  for i, name in ((at - 1, "Earlier"), (at + 1, "Later")) if 0 <= i < len(order)]
    ideas = report["ideas"]
    readers = "".join(reader_card(r, report.get("reworded_by")) for r in report["readers"])
    return document(f"Week {report['week']}", f"""{controls(theme_name, links)}
<main>
<h1>Research report, week {report["week"]}</h1>
<p class="wk-muted">{day(report["start"])} to {day(report["end"])}. Written from what was known by the end of the
  last day.</p>
<p class="wk-notice" role="note">{escape(report["notice"])}</p>
<section aria-labelledby="wk-h-read"><h2 id="wk-h-read">What the readers saw</h2>
<p class="wk-muted">Three readers, each with its own data and without the others' sentences. The skeptic comes
  after them.</p>
{readers}{skeptic_card(report["objections"])}</section>
<section class="wk-card" id="wk-ideas" aria-labelledby="wk-h-ideas"><h2 id="wk-h-ideas">Ideas of the week</h2>
<p>{linked(ideas["summary"])}</p>
{f'<p class="wk-muted">{escape(IDEAS_NOTE)}</p>' if ideas["cards"] else ""}
{"".join(idea_block(c) for c in ideas["cards"])}</section>
{sources_card(report["sources"])}
</main>""", theme_name)


def index(weeks: list[str], theme_name: str = DEFAULT_THEME, asked: str | None = None) -> str:
    """Every stored week, the newest first; `asked` is a week that is not among them."""
    def row(key: str) -> str:
        w = Week.parse(key)
        return (f'<li><a href="/weekly/{key}?theme={theme_name}">{key}</a> {day(w.start.isoformat())} to '
                f"{day(w.end.isoformat())}</li>")
    missing = (f'<p class="wk-notice" role="note">No report is stored for {escape(asked)}.</p>' if asked else "")
    body = (f'<ul class="wk-list">{"".join(row(k) for k in weeks)}</ul>' if weeks
            else "<p>No week is stored yet.</p>")
    return document("Weekly reports", f"""{controls(theme_name, [("/", "Back to the app")], False)}
<main><h1>Weekly reports</h1>{missing}
<section class="wk-card">{body}</section>
<p class="wk-muted">Build a week with <code>{COMMAND} --week 2024-W18</code>, or the current one without
  <code>--week</code>.</p>
<p class="wk-muted">{escape(wr.NOTICE)}</p></main>""", theme_name)


def link():
    """The Watchlist tab's way to the reports."""
    from dash import html
    return html.P([html.A("Weekly research reports", href="/weekly", id="weekly-link"),
                   ": the week's prices of a list, filings and macro data, with a skeptic and the ideas tested."],
                  className="small mt-3 mb-0")


def register(app) -> None:
    """GET /weekly and /weekly/<week>, each with ?theme=light|dark."""
    from flask import request

    def asked_theme() -> str:
        t = request.args.get("theme", DEFAULT_THEME)
        return t if t in THEMES else DEFAULT_THEME

    headers = {"Content-Type": "text/html; charset=utf-8"}

    @app.server.route("/weekly")
    def _weeks():
        return index(list(wr.stored()), asked_theme()), 200, headers

    @app.server.route("/weekly/<week>")
    def _week(week: str):
        weeks = wr.stored()
        if week not in weeks:      # only a key of the list is ever opened as a file
            return index(list(weeks), asked_theme(), week), 404, headers
        return page(wr.read(weeks[week]), asked_theme(), list(weeks)), 200, headers
