/* Graph tab: draws the research memory exported by graph_view.py with the
   vendored 3d-force-graph build (assets/vendor, loaded on first use, no CDN).

   - 2D and 3D: the same three.js renderer; 2D fixes the layout to a plane and
     looks straight down on it with rotation turned off.
   - Colour by theme: each node carries its group under every colouring and the
     legend gives the light and dark colour of each group.
   - Grow: replays the nodes in their export order (the order they entered the
     memory) with the links whose two ends are already shown.
   - Clicking a node tells the server (graph-selected) so it can list the
     node's links with their reasons. */
(function () {
  "use strict";
  var LIB = "/assets/vendor/3d-force-graph.min.js";
  var state = {graph: null, data: null, mode: null, theme: "industry", dark: true,
               colours: {}, focus: null, timer: null, el: null};
  var loading = null;

  function loadLibrary() {
    if (window.ForceGraph3D) return Promise.resolve();
    if (loading) return loading;
    loading = new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.src = LIB;
      s.onload = function () { resolve(); };
      s.onerror = function () { reject(new Error("could not load " + LIB)); };
      document.head.appendChild(s);
    });
    return loading;
  }

  function colourMap(data, theme, dark) {
    var out = {};
    (data.legends[theme] || []).forEach(function (e) { out[e.key] = dark ? e.dark : e.light; });
    return out;
  }

  function nodeColour(n) {
    if (state.focus && n.id === state.focus) return state.dark ? "#ffffff" : "#000000";
    return state.colours[n.groups[state.theme]] || "#888888";
  }

  function copyLinks(links) {
    return links.map(function (l) {
      return {source: l.source.id || l.source, target: l.target.id || l.target, kind: l.kind};
    });
  }

  function setClock(text) {
    var el = document.getElementById("graph-clock");
    if (el) el.innerText = text;
  }

  function stopGrow() {
    if (state.timer) { clearInterval(state.timer); state.timer = null; }
  }

  function flatCamera(g) {
    if (state.mode !== "2d") return;
    var c = g.controls();
    if (c && "enableRotate" in c) c.enableRotate = false;
    g.cameraPosition({x: 0, y: 0, z: 1400}, {x: 0, y: 0, z: 0}, 0);
  }

  function create(el) {
    if (state.graph) { stopGrow(); state.graph._destructor(); el.innerHTML = ""; }
    var g = new window.ForceGraph3D(el, {controlType: "orbit"})
      .numDimensions(state.mode === "2d" ? 2 : 3)
      .width(el.clientWidth || 900).height(el.clientHeight || 620)
      .nodeId("id")
      .nodeVal(function (n) { return n.id === state.focus ? n.size * 6 : n.size; })
      .nodeColor(nodeColour)
      .nodeLabel(function (n) { return n.name + " (" + n.kind + ", appears " + n.appears + ")"; })
      .nodeOpacity(0.95)
      .linkOpacity(0.35)
      .linkColor(function (l) { return l.kind === "peer" ? (state.dark ? "#d6dde6" : "#333333")
                                                          : (state.dark ? "#4a5a6a" : "#b8c2cc"); })
      .linkWidth(function (l) { return l.kind === "peer" ? 0.6 : 0; })
      .backgroundColor(state.dark ? "#0f1419" : "#ffffff")
      .showNavInfo(false)
      .cooldownTicks(200)
      .onNodeClick(function (n) {
        state.focus = n.id;
        g.nodeColor(nodeColour).nodeVal(g.nodeVal());
        if (window.dash_clientside && window.dash_clientside.set_props) {
          window.dash_clientside.set_props("graph-selected", {data: n.id});
        }
      });
    state.graph = g;
    flatCamera(g);
    return g;
  }

  function render(el, data, mode, theme, dark) {
    state.el = el;
    var recreate = !state.graph || state.mode !== mode || state.dark !== dark;
    var newData = recreate || state.data !== data;
    state.data = data; state.theme = theme; state.dark = dark; state.mode = mode;
    state.colours = colourMap(data, theme, dark);
    if (recreate) create(el);
    stopGrow();
    if (newData) {
      state.graph.graphData({nodes: data.nodes.map(function (n) { return Object.assign({}, n); }),
                             links: copyLinks(data.links)});
      setClock(data.meta.nodes.toLocaleString() + " nodes, " + data.meta.links.toLocaleString() +
               " links; entered " + data.meta.first + " to " + data.meta.last);
    }
    state.graph.nodeColor(nodeColour);
    state.graph.onEngineStop(function () { if (newData) fit(400); newData = false; });
  }

  // Fit the camera to the bulk of the graph: the sphere around the centroid
  // that holds 95% of the nodes (zoomToFit would also fit the few far ones).
  function fit(ms) {
    var g = state.graph, ns = g ? g.graphData().nodes : [];
    if (!ns.length) return;
    var cx = 0, cy = 0, cz = 0;
    ns.forEach(function (n) { cx += n.x || 0; cy += n.y || 0; cz += n.z || 0; });
    cx /= ns.length; cy /= ns.length; cz /= ns.length;
    var d = ns.map(function (n) { return Math.hypot((n.x || 0) - cx, (n.y || 0) - cy, (n.z || 0) - cz); })
      .sort(function (a, b) { return a - b; });
    var r = Math.max(d[Math.floor(0.95 * (d.length - 1))], 30);
    var dist = r / Math.tan((g.camera().fov / 2) * Math.PI / 180) * 1.05;
    var look = {x: cx, y: cy, z: cz};
    if (state.mode === "2d") {
      g.cameraPosition({x: cx, y: cy, z: cz + dist}, look, ms);
    } else {
      var p = g.cameraPosition(), v = [p.x - cx, p.y - cy, p.z - cz], len = Math.hypot(v[0], v[1], v[2]) || 1;
      g.cameraPosition({x: cx + v[0] / len * dist, y: cy + v[1] / len * dist,
                        z: cz + v[2] / len * dist}, look, ms);
    }
  }

  function grow(frames, ms) {
    var g = state.graph, data = state.data;
    if (!g || !data) return;
    stopGrow();
    frames = frames || 150; ms = ms || 60;
    var nodes = data.nodes, step = Math.max(1, Math.ceil(nodes.length / frames));
    var byNode = {};
    data.links.forEach(function (l) {
      (byNode[l.source] = byNode[l.source] || []).push(l);
      (byNode[l.target] = byNode[l.target] || []).push(l);
    });
    // Nodes appear where the settled layout put them and stay pinned until
    // the playback ends, so the picture fills in instead of jumping about.
    var placed = {};
    g.graphData().nodes.forEach(function (n) { placed[n.id] = {x: n.x, y: n.y, z: n.z}; });
    var shown = {}, curN = [], curL = [], i = 0;
    g.graphData({nodes: [], links: []});
    state.timer = setInterval(function () {
      var end = Math.min(nodes.length, i + step);
      for (; i < end; i++) {
        var n = Object.assign({}, nodes[i]), at = placed[n.id];
        if (at && at.x !== undefined) {
          n.x = n.fx = at.x; n.y = n.fy = at.y;
          if (state.mode !== "2d") { n.z = n.fz = at.z; }
        }
        shown[n.id] = true; curN.push(n);
        (byNode[n.id] || []).forEach(function (l) {
          // each link once: when its second end appears
          var other = l.source === n.id ? l.target : l.source;
          if (shown[other]) curL.push({source: l.source, target: l.target, kind: l.kind});
        });
      }
      g.graphData({nodes: curN, links: curL});
      setClock("Grow: " + nodes[i - 1].appears + "  " + i.toLocaleString() + " of " +
               nodes.length.toLocaleString() + " nodes, " + curL.length.toLocaleString() + " links");
      if (i >= nodes.length) {
        stopGrow();
        curN.forEach(function (n) { delete n.fx; delete n.fy; delete n.fz; });
      }
    }, ms);
  }

  function focus(id) {
    var g = state.graph;
    if (!g) return;
    state.focus = id || null;
    g.nodeColor(nodeColour).nodeVal(g.nodeVal());
    if (!id) { fit(800); return; }
    var n = g.graphData().nodes.find(function (x) { return x.id === id; });
    if (!n) return;
    if (state.mode === "2d") {
      g.cameraPosition({x: n.x, y: n.y, z: 300}, {x: n.x, y: n.y, z: 0}, 1200);
    } else {
      var d = Math.hypot(n.x, n.y, n.z) || 1, r = 1 + 220 / d;
      g.cameraPosition({x: n.x * r, y: n.y * r, z: n.z * r}, n, 1200);
    }
  }

  window.equityGraph = {
    load: loadLibrary, render: render, grow: grow, focus: focus, fit: fit, stop: stopGrow,
    state: function () { return state; }
  };

  window.dash_clientside = Object.assign({}, window.dash_clientside, {
    graph: {
      draw: function (data, mode, theme, light, tab) {
        if (!data || tab !== "graph") return window.dash_clientside.no_update;
        var el = document.getElementById("graph-canvas");
        if (!el) return window.dash_clientside.no_update;
        loadLibrary().then(function () {
          render(el, data, mode || "3d", theme || "industry", !light);
          if (window.equityGraph.onDrawn) window.equityGraph.onDrawn();
        }).catch(function (e) { setClock(String(e)); });
        return "";
      },
      grow: function (n) {
        if (n) grow();
        return window.dash_clientside.no_update;
      },
      focus: function (step) {
        if (step && step.node !== undefined) focus(step.node);
        return window.dash_clientside.no_update;
      }
    }
  });
})();
