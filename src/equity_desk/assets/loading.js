/* The Company view while a company's figures are on their way.

   Choosing a company runs some thirty callbacks. Until a section's own ones
   have finished, the section (one per entry of the section menu) shows one
   loading state, a skeleton: aria-busy="true", which style.css draws as grey
   lines in place of the content, at the height the section has when full.
   Those heights are measured by scripts/measure_heights.py for every company
   at 375, 768 and 1280 px, stored in views/card_heights.json and passed on in
   #company-view's data-heights, so the page does not jump when the figures
   arrive. scripts/layout_check.py measures the difference and states the
   tolerance.

   A section is shown when Dash has marked something in it as loading, all of
   it has then been idle for QUIET looks in a row (looks, not milliseconds:
   none is taken while the browser is busy drawing), its result is there and
   its charts are drawn; after GIVE_UP ms it is shown whatever its state, so a
   failed callback cannot hide it. The DCF and residual income cards swap at
   once, not when the server says which one the company has.
   Moving a slider starts none of this. #company-loading, a polite live
   region, says when the loading starts and when it is over. */
(function () {
  "use strict";
  const TICK = 50, QUIET = 6, UNSEEN = 40, GIVE_UP = 30000;
  let table;                       // the parsed heights
  let timer = null;
  let run = null;                  // {ticker, since, sections: Map(el -> {index, seen, idle})}

  const view = () => document.getElementById("company-view");

  function heights() {
    if (table === undefined && view()) {
      try { table = JSON.parse(view().dataset.heights); } catch (e) { table = null; }
    }
    return table;
  }

  // The height of section i of a company at this window width: linear
  // between 375 and 768 px, one column to 1199 px, two from 1200.
  function height(ticker, i) {
    const t = heights(), rows = t && t.heights[ticker];
    if (!rows) return null;
    const [small, medium, large] = rows.map((r) => r[i]);
    const [w0, w1] = t.widths, w = document.documentElement.clientWidth;
    if (w >= 1200) return large;
    if (small === null || w >= w1) return medium;
    return w <= w0 ? small : Math.round(small + (medium - small) * (w - w0) / (w1 - w0));
  }

  function say(text) {
    const live = document.getElementById("company-loading");
    if (live && live.textContent !== text) live.textContent = text;
  }

  function size() {
    if (!run) return;
    for (const [el, s] of run.sections) {
      const h = height(run.ticker, s.index);
      el.style.height = h === null ? "" : h + "px";
    }
  }

  function show(el) {
    el.setAttribute("aria-busy", "false");
    el.style.height = "";
    run.sections.delete(el);
  }

  function filled(el) {
    return !el.querySelector('[id$="-result"]:empty') && [...el.querySelectorAll(".dash-graph")].every((g) =>
      !g.checkVisibility() || g.querySelector(".main-svg"));
  }

  function tick() {
    const late = Date.now() - run.since > GIVE_UP;
    for (const [el, s] of [...run.sections]) {
      const busy = el.dataset.dashIsLoading === "true" ||
        el.querySelector('[data-dash-is-loading="true"]');
      s.seen = s.seen || !!busy;
      s.idle = busy ? 0 : s.idle + 1;
      if (late || (s.idle >= (s.seen ? QUIET : UNSEEN) && filled(el))) show(el);
    }
    if (run.sections.size) return;
    clearInterval(timer);
    timer = null;
    const name = document.querySelector("#overview h2");
    say((name ? name.textContent + " (" + run.ticker + ")" : run.ticker) + " is loaded.");
    run = null;
  }

  function start(ticker) {
    const t = heights();
    if (!t || !ticker) return;
    // On the first load the address may name another company than the
    // dropdown's first one: its heights are the ones to hold.
    if (!run && !start.ran) {
      const asked = (new URLSearchParams(location.search).get("ticker") || "").toUpperCase();
      if (t.heights[asked]) ticker = asked;
    }
    start.ran = true;
    run = {ticker: ticker, since: Date.now(), sections: new Map()};
    t.sections.forEach((id, index) => {
      const el = document.getElementById(id);
      if (!el) return;
      const has = !t.heights[ticker] || height(ticker, index) !== null;
      const box = el.closest('[id$="-card-box"]');
      if (box) box.style.display = has ? "" : "none";
      if (!has) return show(el);
      run.sections.set(el, {index: index, seen: false, idle: 0});
      el.setAttribute("aria-busy", "true");
    });
    size();
    say("Loading " + ticker + ".");
    if (!timer) timer = setInterval(tick, TICK);
  }

  window.addEventListener("resize", size);
  const dc = (window.dash_clientside = window.dash_clientside || {});
  dc.loading = {start: start};
})();
