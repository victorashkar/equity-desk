/* Every Plotly chart on the page follows the width of its card.

   1. Resize: Plotly draws a chart at the width its box has when it is drawn
      and keeps that width. A ResizeObserver on each chart's box redraws it
      at the box's new width (Plotly.Plots.resize keeps the height the
      figure sets), so a phone turned sideways, a window made narrower or the
      two-column grid of style.css never leaves a chart wider than its card.
   2. Compact on a narrow screen (below the --ed-bp-md token, 768 px): a
      vertical legend at the right of the plot takes half a phone's width,
      so it is laid out in rows under the plot, at the smallest type size
      (--ed-text-xs) with shorter samples; and the axes Plotly numbers
      itself get at most 4 ticks across and 5 up, so the labels do not run
      into each other. Axes with tick values the figure sets itself, and
      category axes, keep theirs. Widening the screen again puts back what
      the figure asked for. A new figure from the server is compacted again.

   The figures themselves are built in Python (views/), on the design
   tokens; this file only changes how they are laid out at a narrow width.
   scripts/layout_check.py fails if a chart is wider than its card at 375,
   768 or 1280 px, or if any of its text is below --ed-text-xs. */
(function () {
  "use strict";

  const root = getComputedStyle(document.documentElement);
  const bpMd = parseFloat(root.getPropertyValue("--ed-bp-md")) || 768;
  const narrow = window.matchMedia(`(max-width: ${bpMd - 0.02}px)`);
  const MAX_TICKS = {x: 4, y: 5};
  const pending = new Set();
  let timer = 0;

  function textXs() {
    const r = getComputedStyle(document.documentElement);
    return (parseFloat(r.getPropertyValue("--ed-text-xs")) || 0.75) * parseFloat(r.fontSize);
  }

  function drawn(gd) {
    return !!(window.Plotly && gd && gd._fullLayout && gd.layout && gd.isConnected);
  }

  function get(obj, path) {
    return path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
  }

  // The layout changes for a narrow screen, as Plotly.relayout keys.
  function compactUpdate(gd) {
    const full = gd._fullLayout, update = {};
    if (full.showlegend && full.legend && full.legend.orientation !== "h") {
      Object.assign(update, {"legend.orientation": "h", "legend.x": 0, "legend.xanchor": "left",
                             "legend.y": null, "legend.yanchor": null});
    }
    if (full.showlegend && full.legend) {
      Object.assign(update, {"legend.font.size": textXs(), "legend.itemwidth": 30,
                             "legend.tracegroupgap": 0});
    }
    for (const key of Object.keys(full)) {
      const m = /^([xy])axis\d*$/.exec(key);
      if (!m) continue;
      const ax = full[key];
      if (!ax || ax.visible === false || ax.tickmode !== "auto" || ax.type === "category" ||
          ax.type === "multicategory") continue;
      const most = MAX_TICKS[m[1]];
      if (!ax.nticks || ax.nticks > most) update[`${key}.nticks`] = most;
    }
    return update;
  }

  function apply(gd) {
    if (!drawn(gd)) return;
    const want = narrow.matches;
    // A new figure from the server is a new layout object: forget the old one.
    if (gd.__edLayout !== gd.layout) {
      gd.__edLayout = gd.layout;
      gd.__edSaved = null;
    }
    if (want && !gd.__edSaved) {
      const update = compactUpdate(gd);
      const keys = Object.keys(update);
      if (!keys.length) { gd.__edSaved = {}; return; }
      const saved = {};
      for (const k of keys) {
        const v = get(gd.layout, k);
        saved[k] = v === undefined ? null : v;
      }
      gd.__edSaved = saved;
      window.Plotly.relayout(gd, update);
    } else if (!want && gd.__edSaved) {
      const saved = gd.__edSaved;
      gd.__edSaved = null;
      if (Object.keys(saved).length) window.Plotly.relayout(gd, saved);
    }
  }

  function flush() {
    timer = 0;
    for (const gd of pending) {
      if (!drawn(gd)) continue;
      const box = gd.parentElement;
      const width = box ? box.clientWidth : 0;
      if (width && gd.__edWidth !== width) {
        gd.__edWidth = width;
        // Only a chart that Plotly sizes itself (no width in the figure).
        if (!gd.layout.width) window.Plotly.Plots.resize(gd);
      }
      apply(gd);
    }
    pending.clear();
  }

  function queue(gd) {
    pending.add(gd);
    if (!timer) timer = setTimeout(flush, 120);
  }

  const resized = new ResizeObserver((entries) => {
    for (const e of entries) {
      const gd = e.target.querySelector(":scope > .js-plotly-plot") ||
        (e.target.classList.contains("js-plotly-plot") ? e.target : null);
      if (gd) queue(gd);
    }
  });

  function watch() {
    for (const gd of document.querySelectorAll(".js-plotly-plot")) {
      if (gd.__edWatched || typeof gd.on !== "function") continue;
      gd.__edWatched = true;
      if (gd.parentElement) resized.observe(gd.parentElement);
      gd.on("plotly_afterplot", () => queue(gd));
      queue(gd);
    }
  }

  narrow.addEventListener("change", () => {
    for (const gd of document.querySelectorAll(".js-plotly-plot")) queue(gd);
  });
  let scan = 0;
  new MutationObserver(() => {
    if (!scan) scan = requestAnimationFrame(() => { scan = 0; watch(); });
  }).observe(document.documentElement, {subtree: true, childList: true});
  watch();
})();
