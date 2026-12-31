/* The Company view's section menu (views/company.section_menu) and the
   overview's tiles (views/overview.tile), which move the page the same way.

   1. A link moves the page to its section and the keyboard focus with it:
      the section gets tabindex -1 and focus(), so the next Tab continues
      inside it and a screen reader reads from there. The scroll leaves room
      for the sticky menu, and is smooth unless the user asks for reduced
      motion (then it jumps).
   2. As the page scrolls, the link of the section under the menu gets
      aria-current="true" (and the accent underline in style.css), and the
      menu scrolls sideways to keep that link in view on a narrow screen.
   3. A link whose section is not shown (the DCF and Projection cards of a
      bank, the residual income card of any other company) is hidden.

   Dash serves every file in assets/, so this runs on every page; it does
   nothing until the menu is drawn. scripts/layout_check.py presses Enter on
   every link at 375, 768 and 1280 px and fails if the focus does not land
   on the section. */
(function () {
  "use strict";

  const MENU = "company-sections";
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  // While a link's own scroll runs, the spy keeps the clicked link marked
  // (a section near the bottom may never reach the top of the screen).
  let pinned = null;
  let pinnedUntil = 0;
  let frame = 0;

  function menu() { return document.getElementById(MENU); }

  function links() {
    const m = menu();
    return m ? [...m.querySelectorAll("a.ed-sections-link")] : [];
  }

  function target(link) { return document.getElementById(link.dataset.target); }

  function shown(el) {
    return !!el && el.getClientRects().length > 0 &&
      (typeof el.checkVisibility !== "function" || el.checkVisibility());
  }

  // The height the sticky menu covers at the top of the screen, plus a gap.
  function offset() {
    const m = menu();
    if (!m) return 0;
    const root = getComputedStyle(document.documentElement);
    const gap = (parseFloat(root.getPropertyValue("--ed-space-3")) || 0) * parseFloat(root.fontSize);
    return m.getBoundingClientRect().height + gap;
  }

  function hideMissing() {
    for (const a of links()) {
      const hide = !shown(target(a));
      if (a.parentElement.hidden !== hide) a.parentElement.hidden = hide;
    }
  }

  function mark(current) {
    for (const a of links()) {
      if (a === current) {
        if (a.getAttribute("aria-current") !== "true") a.setAttribute("aria-current", "true");
      } else if (a.hasAttribute("aria-current")) {
        a.removeAttribute("aria-current");
      }
    }
    const m = menu();
    if (!current || !m) return;
    const list = m.querySelector(".ed-sections-list");
    const l = current.getBoundingClientRect(), box = list.getBoundingClientRect();
    if (l.left < box.left || l.right > box.right) {
      list.scrollTo({left: list.scrollLeft + l.left - box.left - (box.width - l.width) / 2,
                     behavior: reduced.matches ? "auto" : "smooth"});
    }
  }

  // The current section: the last shown one whose top has passed the line
  // under the menu; the first before any has.
  function spy() {
    frame = 0;
    const m = menu();
    if (!m || !shown(m)) return;
    hideMissing();
    if (pinned && Date.now() < pinnedUntil) { mark(pinned); return; }
    pinned = null;
    const line = offset() + 1;
    let current = null;
    for (const a of links()) {
      const t = target(a);
      if (!shown(t)) continue;
      if (!current || t.getBoundingClientRect().top <= line) current = a;
    }
    mark(current);
  }

  function schedule() { if (!frame) frame = requestAnimationFrame(spy); }

  function go(link) {
    const t = target(link);
    if (!t) return;
    const smooth = !reduced.matches;
    // A tile may name a block inside a section: the nearest menu entry is the
    // one to mark.
    const entry = links().find((a) => a === link || a.dataset.target === link.dataset.target) ||
      links().find((a) => target(a) && target(a).contains(t));
    const top = t.getBoundingClientRect().top + window.scrollY - offset();
    if (!t.hasAttribute("tabindex")) t.setAttribute("tabindex", "-1");
    pinned = entry || null;
    pinnedUntil = Date.now() + (smooth ? 1200 : 100);
    if (entry) mark(entry);
    window.scrollTo({top: Math.max(top, 0), behavior: smooth ? "smooth" : "auto"});
    t.focus({preventScroll: true});
  }

  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("#" + MENU + " a.ed-sections-link, a.ed-jump");
    if (!a || e.defaultPrevented || e.button > 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();      // no #hash in the address: the URL keeps ?ticker= only
    go(a);
  });
  // A user's own scroll (wheel, touch, keys) ends the pin at once.
  for (const kind of ["wheel", "touchstart", "keydown"]) {
    window.addEventListener(kind, (e) => {
      if (kind === "keydown" && e.key !== "PageDown" && e.key !== "PageUp" &&
          e.key !== "Home" && e.key !== "End" && e.key !== " " && !e.key.startsWith("Arrow")) return;
      pinnedUntil = 0;
    }, {passive: true});
  }
  window.addEventListener("scroll", schedule, {passive: true});
  window.addEventListener("resize", schedule);
  // Dash draws the menu after this file runs, and shows and hides the DCF
  // and residual income cards by their style.
  new MutationObserver(schedule).observe(document.documentElement,
    {subtree: true, childList: true, attributes: true, attributeFilter: ["style"]});
})();
