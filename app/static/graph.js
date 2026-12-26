// Small dependency-free force-directed graph rendered into an SVG.
(function () {
  const COLORS = {
    subject: "#4f8cff", account: "#e3a72f", breach: "#e5534b", archive: "#9b7bff", document: "#c678dd",
    certificate: "#2fbf71", registration: "#56b6c2", profile: "#f0883e", web: "#7b8794", phone: "#56b6c2",
  };
  const NS = "http://www.w3.org/2000/svg";

  function el(tag, attrs) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  function render(svg, graph, onSelect) {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    const W = 600, H = 520;
    const nodes = graph.nodes.map((n, i) => ({ ...n, x: W / 2 + Math.cos(i) * 150, y: H / 2 + Math.sin(i) * 150, vx: 0, vy: 0 }));
    const idx = Object.fromEntries(nodes.map((n, i) => [n.id, i]));
    const edges = graph.edges.filter(e => e.from in idx && e.to in idx);
    if (!nodes.length) {
      const t = el("text", { x: W / 2, y: H / 2, "text-anchor": "middle", fill: "#8b95a3" });
      t.textContent = "No relationships yet - run some sources.";
      svg.appendChild(t);
      return;
    }
    const ITER = 400;
    for (let it = 0; it < ITER; it++) {
      const temp = 1 - it / ITER;
      for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i], b = nodes[j];
        let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy + 0.01;
        const f = Math.min(400 / d2, 2);
        a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f;
      }
      for (const e of edges) {
        const a = nodes[idx[e.from]], b = nodes[idx[e.to]];
        const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) + 0.01;
        const f = (d - 80) * 0.03;
        a.vx += dx / d * f; a.vy += dy / d * f; b.vx -= dx / d * f; b.vy -= dy / d * f;
      }
      for (const n of nodes) {
        n.vx += (W / 2 - n.x) * 0.01; n.vy += (H / 2 - n.y) * 0.01;
        const sp = Math.hypot(n.vx, n.vy), max = 12 * temp + 0.5;
        if (sp > max) { n.vx *= max / sp; n.vy *= max / sp; }
        n.x = Math.max(20, Math.min(W - 20, n.x + n.vx));
        n.y = Math.max(20, Math.min(H - 20, n.y + n.vy));
        n.vx *= 0.6; n.vy *= 0.6;
      }
    }
    for (const e of edges) {
      const a = nodes[idx[e.from]], b = nodes[idx[e.to]];
      svg.appendChild(el("line", {
        x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: e.status === "verified" ? "#2fbf71" : "#4a525d",
        "stroke-width": e.status === "verified" ? 1.6 : 1, "stroke-dasharray": e.status === "unverified" ? "4 3" : "",
      }));
    }
    for (const n of nodes) {
      const g = el("g", { class: "node" });
      const r = n.group === "subject" ? 10 : 6;
      const c = el("circle", { cx: n.x, cy: n.y, r, fill: COLORS[n.group] || "#8b95a3" });
      const left = n.x > W * 0.62;
      const t = el("text", { x: left ? n.x - r - 3 : n.x + r + 3, y: n.y + 4, fill: "#c9d1d9",
        "text-anchor": left ? "end" : "start", "font-size": n.group === "subject" ? 12 : 10 });
      t.textContent = n.label.length > 26 ? n.label.slice(0, 25) + "…" : n.label;
      const title = el("title", {});
      title.textContent = `${n.label}\n${n.group}${n.status ? " · " + n.status : ""}${n.confidence != null ? " · " + n.confidence : ""}`;
      g.append(c, t, title);
      g.addEventListener("click", () => {
        const e = edges.find(x => x.to === n.id);
        if (e && onSelect) onSelect(e.finding_id);
      });
      svg.appendChild(g);
    }
  }

  window.OsintGraph = { render, COLORS };
})();
