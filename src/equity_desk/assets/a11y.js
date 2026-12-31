/* Accessibility repairs for markup the libraries render without what a
   keyboard or screen reader needs. Dash serves every file in assets/, so this
   runs on every page. Each repair is small, idempotent, and re-applied when
   Dash redraws (a MutationObserver), and scripts/a11y_check.py runs axe-core
   and a keyboard walk over the result.

   1. Tab bars (dash-bootstrap-components Tabs): every tab is rendered with
      tabindex -1, the same generated id and an aria-controls that points at
      nothing, so the bar cannot be reached by Tab. The active tab gets
      tabindex 0 and aria-selected, each tab a unique id and aria-controls
      naming its panel, and the arrow keys, Home and End move between tabs.
   2. Labels: the Python layout gives every slider and dropdown a <label
      for="component id">. Dash 4 puts the focusable part inside the
      component (a slider's thumb and number box, a dropdown's button), so
      that part gets aria-labelledby pointing at the label.
   3. Dropdowns: Dash 4 focuses a hidden, aria-hidden input instead of the
      button that opens the list; the button takes focus instead (Enter or
      Space opens the list, as before).
   4. DataTable pager: the four arrow buttons get names, the page box a label.
   5. A table wider or taller than its box scrolls; the scrolling box gets
      tabindex 0 and a name so it can be scrolled with the arrow keys, and
      data-ed-more while columns are hidden to its right (style.css fades
      that edge). */
(function () {
  "use strict";

  // Tab bar id -> the id of the element its tab with key k controls.
  const PANELS = {
    "main-tab": (key) => key + "-view",
    "statement-tab": () => "statement",
  };
  const PAGER = {
    "first-page": "First page", "previous-page": "Previous page",
    "next-page": "Next page", "last-page": "Last page",
  };
  let counter = 0;

  function set(el, name, value) {
    if (el.getAttribute(name) !== value) el.setAttribute(name, value);
  }

  function ensureId(el) {
    if (!el.id) el.id = "ed-a11y-" + (++counter);
    return el.id;
  }

  function tabKey(tab) {
    const c = [...tab.classList].find((x) => x.startsWith("ed-tab-"));
    return c ? c.slice("ed-tab-".length) : null;
  }

  function tabBars() {
    document.querySelectorAll(".nav-tabs[role=tablist]").forEach((list) => {
      const panelOf = PANELS[list.id];
      let activeId = null;
      list.querySelectorAll("[role=tab]").forEach((tab, i) => {
        const key = tabKey(tab) || String(i);
        set(tab, "id", `${list.id || "tabs"}-${key}`);
        const active = tab.classList.contains("active");
        set(tab, "aria-selected", String(active));
        set(tab, "tabindex", active ? "0" : "-1");
        if (active) activeId = tab.id;
        const panel = panelOf ? document.getElementById(panelOf(key)) : null;
        if (panel) set(tab, "aria-controls", panel.id);
        else tab.removeAttribute("aria-controls");
      });
      // A panel shared by all tabs (the statement table) is named by the active one.
      if (panelOf && activeId) {
        const shared = document.getElementById(panelOf(""));
        if (shared && panelOf("a") === panelOf("b")) {
          set(shared, "role", "tabpanel");
          set(shared, "aria-labelledby", activeId);
        }
      }
      if (!list.dataset.edKeys) {
        list.dataset.edKeys = "1";
        list.addEventListener("keydown", onTabKey);
      }
    });
  }

  function onTabKey(e) {
    const tabs = [...e.currentTarget.querySelectorAll("[role=tab]")];
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    let j = null;
    if (e.key === "ArrowRight") j = (i + 1) % tabs.length;
    else if (e.key === "ArrowLeft") j = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = tabs.length - 1;
    else if (e.key === " ") j = i;
    if (j === null) return;
    e.preventDefault();
    tabs[j].focus();
    tabs[j].click();
  }

  function labels() {
    document.querySelectorAll("label[for]").forEach((label) => {
      const target = document.getElementById(label.htmlFor);
      if (!target) return;
      const lid = ensureId(label);
      if (target.classList.contains("dash-slider-container")) {
        target.querySelectorAll("[role=slider], input").forEach((el) => set(el, "aria-labelledby", lid));
      } else if (target.classList.contains("dash-dropdown")) {
        // The label first, then Dash's own parts in the order they are shown
        // (the chosen values before the 'n selected' count), so the name
        // reads the visible text in order.
        const rest = (target.getAttribute("aria-labelledby") || "").split(/\s+/)
          .filter((x) => x && x !== lid && document.getElementById(x))
          .map((x) => document.getElementById(x))
          .sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1))
          .map((el) => el.id);
        set(target, "aria-labelledby", [lid, ...rest].join(" "));
      } else if (target.matches(".dash-options-list, [role=listbox], [role=radiogroup]")) {
        set(target, "aria-labelledby", lid);
      }
    });
  }

  function dropdowns() {
    document.querySelectorAll(".dash-dropdown-wrapper").forEach((w) => {
      const hidden = w.querySelector(".dash-dropdown-focus-target");
      const button = w.querySelector("button.dash-dropdown");
      if (hidden) set(hidden, "tabindex", "-1");
      if (button) set(button, "tabindex", "0");
    });
  }

  function pagers() {
    document.querySelectorAll(".previous-next-container").forEach((c) => {
      for (const [cls, name] of Object.entries(PAGER)) {
        const b = c.querySelector("button." + cls);
        if (b) set(b, "aria-label", name);
      }
      const page = c.querySelector("input.current-page");
      if (page) set(page, "aria-label", "Page number");
    });
  }

  // A scrolling table's name: its caption, else the nearest heading before
  // it, else its card's header.
  function tableName(box) {
    const caption = box.querySelector("caption");
    if (caption) return caption.textContent;
    for (let el = box; el && el !== document.body; el = el.parentElement) {
      for (let s = el.previousElementSibling; s; s = s.previousElementSibling) {
        if (/^H[1-6]$/.test(s.tagName)) return s.textContent;
      }
      const header = el.classList.contains("card") && el.querySelector(".card-header");
      if (header) return header.textContent;
    }
    return "Table";
  }

  function scrollers() {
    const used = {};
    document.querySelectorAll(".table-responsive").forEach((box) => {
      const more = box.scrollWidth - box.clientWidth - box.scrollLeft > 1;
      if (more !== "edMore" in box.dataset) {
        if (more) box.dataset.edMore = "1"; else delete box.dataset.edMore;
      }
      if (box.scrollWidth > box.clientWidth + 1 || box.scrollHeight > box.clientHeight + 1) {
        let name = "Scrolling table: " + tableName(box).trim().replace(/\s+/g, " ").slice(0, 80);
        used[name] = (used[name] || 0) + 1;
        if (used[name] > 1) name += ` (${used[name]})`;      // landmarks need distinct names
        set(box, "tabindex", "0");
        set(box, "role", "region");
        set(box, "aria-label", name);
        box.dataset.edScroll = "1";
      } else if (box.dataset.edScroll) {
        ["tabindex", "role", "aria-label"].forEach((a) => box.removeAttribute(a));
        delete box.dataset.edScroll;
      }
    });
  }

  function repair() {
    tabBars();
    labels();
    dropdowns();
    pagers();
    scrollers();
  }

  let queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; repair(); });
  }

  function start() {
    repair();
    new MutationObserver(schedule).observe(document.body, {
      childList: true, subtree: true, attributes: true, attributeFilter: ["class", "open"],
    });
    window.addEventListener("resize", schedule);
    // A scroll event does not bubble; it is caught on its way down.
    document.addEventListener("scroll", (e) => {
      if (e.target.classList && e.target.classList.contains("table-responsive")) schedule();
    }, {capture: true, passive: true});
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
