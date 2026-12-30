/* The browser's half of views/address.py: the sliders' address.
   write: puts the address the server worked out into the address bar once the
   sliders have rested for WAIT ms, so a drag adds one history entry.
   read: passes an address on to the sliders, unless the sliders wrote it. */
(function () {
  "use strict";
  const WAIT = 350;
  let timer = null;
  let own = null;                // the address written last, until it comes back

  const dc = (window.dash_clientside = window.dash_clientside || {});
  dc.address = {
    read: function (search) {
      const mine = own !== null && search === own;
      own = null;
      if (mine) return dc.no_update;
      clearTimeout(timer);       // a link or Back wins over a write still waiting
      return search || "";
    },
    write: function (data) {
      clearTimeout(timer);
      const target = data && data.search;
      if (!target) return;
      timer = setTimeout(function () {
        if (target === window.location.search) return;
        own = target;
        dc.set_props("url", { search: target });
      }, WAIT);
    },
  };
})();
