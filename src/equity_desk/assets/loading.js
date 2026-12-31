/* Loading states (views/loading.py). Every part a callback fills sits in an
   .ed-load box that the server sends with aria-busy="true" and
   data-load="pending". This file moves each box through:

     pending   its skeleton shows, at the height the content will take
     ready     the content is there and nothing is loading it; aria-busy false
     busy      a later refresh has run for over 150 ms; aria-busy true
     failed    on screen and still empty with nothing loading anywhere for
               GIVE_UP ms. A line of text is ready then: an empty note is one
               the callback had nothing to say in

   Dash marks an element data-dash-is-loading="true" while a callback that
   fills it runs; data-watch names the element to look at. A chart counts as
   there once Plotly has drawn a figure with a template, which every figure of
   this app has and the empty plot Dash draws first has not.

   It also opens the tab the address names from the first paint. */
(function () {
  "use strict";

  const REFRESH_DELAY = 150;     // ms: a quicker refresh shows nothing
  const GIVE_UP = 5000;          // ms with no callback running
  const LOADING = '[data-dash-is-loading="true"]';
  const refreshed = new Map();   // box -> when its refresh started, 0 if none
  const waiting = new Map();     // empty box -> since when nothing was loading
  let quietSince = 0;
  let timer = 0;
  let frame = 0;

  const loading = (box) => {
    const el = document.getElementById(box.dataset.watch);
    return !!el && el.getAttribute("data-dash-is-loading") === "true";
  };

  function filled(part) {
    if (part.classList.contains("dash-graph")) {
      const plot = part.querySelector(".js-plotly-plot");
      return !!plot && !!plot.layout && !!plot.layout.template && !!plot.querySelector(".main-svg");
    }
    if (part.querySelector(".dash-spreadsheet")) return !!part.querySelector("td");
    return part.childNodes.length > 0;
  }

  function to(box, state) {
    if (box.dataset.load === state) return;
    box.dataset.load = state;
    box.setAttribute("aria-busy", String(state === "pending" || state === "busy"));
    if (state === "failed") {
      const p = document.createElement("p");
      p.className = "ed-load-failed";
      p.setAttribute("role", "status");
      p.textContent = "This part did not load. Reload the page to try again.";
      box.appendChild(p);
    } else {
      box.querySelectorAll(":scope > .ed-load-failed").forEach((p) => p.remove());
    }
  }

  // The tab the address asks for (?ticker= or ?compare=, views/navigation.py),
  // shown from the first paint. The mark goes once that tab is the active one,
  // the reader picks another, or no callback is left that could open it.
  const root = document.documentElement;
  function opening() {
    const asked = new URLSearchParams(window.location.search);
    const key = asked.get("compare") ? "compare" : asked.get("ticker") ? "company" : null;
    if (!key) return;
    root.dataset.opening = key;
    document.addEventListener("click", (e) => {
      if (e.target.closest && e.target.closest("#main-tab")) delete root.dataset.opening;
    });
  }
  function opened(quietFor) {
    const key = root.dataset.opening;
    if (key && (quietFor > 1000 || document.querySelector(`#main-tab .ed-tab-${key}.active`)
        && document.getElementById("screener-view").style.display === "none")) {
      delete root.dataset.opening;
    }
  }

  function sweep() {
    frame = 0;
    const now = performance.now();
    if (document.querySelector(LOADING)) quietSince = 0;
    else if (!quietSince) quietSince = now;
    let again = !!root.dataset.opening;
    opened(quietSince ? now - quietSince : 0);
    for (const box of document.querySelectorAll(".ed-load")) {
      const running = loading(box), state = box.dataset.load;
      if (state === "pending" || state === "failed") {
        if (!running && filled(box.firstElementChild)) { to(box, "ready"); continue; }
        // A part no one sees yet (another tab, the quarter mode) can wait.
        if (!box.checkVisibility()) { waiting.delete(box); continue; }
        if (!quietSince) { waiting.delete(box); again = true; continue; }
        if (!waiting.has(box)) waiting.set(box, now);
        if (now - waiting.get(box) <= GIVE_UP) again = true;
        else if (state === "pending") {
          to(box, box.querySelector(":scope > .ed-skel-text") ? "ready" : "failed");
        }
      } else if (!running) {
        refreshed.set(box, 0);
        to(box, "ready");
      } else {
        const since = refreshed.get(box) || now;
        refreshed.set(box, since);
        if (now - since >= REFRESH_DELAY) to(box, "busy");
        else again = true;
      }
    }
    clearTimeout(timer);
    if (again) timer = setTimeout(schedule, REFRESH_DELAY);
  }

  function schedule() { if (!frame) frame = requestAnimationFrame(sweep); }

  function start() {
    opening();
    schedule();
    new MutationObserver(schedule).observe(document.body, {
      childList: true, subtree: true, attributes: true, attributeFilter: ["data-dash-is-loading", "style"],
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
