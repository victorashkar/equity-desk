/* The navbar's company search (views/company_search.py) in the browser: the
   ARIA combobox pattern with a list popup.

   - The box gets role=combobox, aria-autocomplete=list, aria-controls (the
     listbox) and aria-expanded, which dcc.Input cannot take from Python.
   - '/' pressed anywhere outside a text field focuses the box.
   - Typing opens the popup once the server has sent the matches (or the
     'no company or crypto pair matches' message); the up and down arrows move the active
     option (wrapping round), shown by aria-activedescendant on the box and
     aria-selected on the option; Enter opens the active option, or the
     first when none is active; Escape closes the popup (typing or the
     down arrow opens it again).
   - A click on an option opens it; the popup closes when focus leaves.
   The popup opens and closes with the design system's motion (style.css,
   none under prefers-reduced-motion). Opening the company is the server's
   part: a click on the option is what Dash counts, so Enter clicks it. */
(function () {
  "use strict";

  const BOX = "nav-search", PANEL = "nav-search-panel", LIST = "nav-search-list";
  let active = -1, dismissed = false, wired = null;

  const box = () => document.getElementById(BOX);
  const panel = () => document.getElementById(PANEL);
  const options = () => [...document.querySelectorAll(`#${LIST} [role=option]`)];
  const state = () => {
    const s = document.querySelector(`#${PANEL} [data-state]`);
    return s ? s.getAttribute("data-state") : "idle";
  };

  function set(el, name, value) {
    if (el && el.getAttribute(name) !== value) el.setAttribute(name, value);
  }

  function setOpen(open) {
    const b = box(), p = panel();
    if (!b || !p) return;
    p.classList.toggle("is-open", open);
    set(b, "aria-expanded", String(open && state() === "matches"));
    if (!open) setActive(-1);
  }

  function setActive(i) {
    const opts = options(), b = box();
    active = opts.length ? i : -1;
    opts.forEach((o, j) => {
      set(o, "aria-selected", String(j === active));
      o.classList.toggle("is-active", j === active);
    });
    if (!b) return;
    if (active >= 0) {
      set(b, "aria-activedescendant", opts[active].id);
      opts[active].scrollIntoView({ block: "nearest" });
    } else {
      b.removeAttribute("aria-activedescendant");
    }
  }

  // New matches from the server: nothing is active, and the popup is open
  // when the box has focus, holds text and was not closed with Escape.
  function refresh() {
    const b = box();
    if (!b) return;
    setActive(-1);
    setOpen(document.activeElement === b && !dismissed && state() !== "idle");
  }

  function onKey(e) {
    const opts = options(), open = panel().classList.contains("is-open");
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!opts.length) return;
      e.preventDefault();
      dismissed = false;
      if (!open) setOpen(true);
      const n = opts.length;
      setActive(e.key === "ArrowDown" ? (active + 1) % n : (active <= 0 ? n - 1 : active - 1));
    } else if (e.key === "Enter") {
      if (!open || !opts.length) return;
      e.preventDefault();
      opts[active >= 0 ? active : 0].click();
    } else if (e.key === "Escape") {
      if (open) {
        e.preventDefault();
        dismissed = true;
        setOpen(false);
      }
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  }

  function typing(el) {
    const tag = el && el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (el && el.isContentEditable);
  }

  function onSlash(e) {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
    const b = box();
    if (!b) return;
    e.preventDefault();
    b.focus();
    b.select();
  }

  function wire() {
    const b = box(), p = panel();
    if (!b || !p || wired === b) return false;
    wired = b;
    set(b, "role", "combobox");
    set(b, "aria-autocomplete", "list");
    set(b, "aria-controls", LIST);
    set(b, "aria-expanded", "false");
    b.addEventListener("keydown", onKey);
    b.addEventListener("input", () => { dismissed = false; });
    b.addEventListener("focus", () => { if (!dismissed) refresh(); });
    b.addEventListener("blur", () => setOpen(false));
    // A press on an option keeps the focus in the box, so the click that
    // follows still finds the popup open.
    p.addEventListener("mousedown", (e) => e.preventDefault());
    new MutationObserver(refresh).observe(p, { childList: true, subtree: true });
    return true;
  }

  function start() {
    document.addEventListener("keydown", onSlash);
    if (wire()) return;
    // Dash draws the layout after this file runs; the navbar is never redrawn.
    const watch = new MutationObserver(() => { if (wire()) watch.disconnect(); });
    watch.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
