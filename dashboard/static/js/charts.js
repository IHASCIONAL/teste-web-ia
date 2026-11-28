/* Charts — o que o scorecard usa: sparkline com hover, tooltip e tabela.
 * Specs (skill dataviz): linha de 2px na cor de contexto, ponto do período atual no
 * acento com anel de 2px da superfície, referência (meta) tracejada em hairline,
 * alvo de hover maior que a marca, texto sempre em tokens de texto.
 * Todo texto vindo de dados entra via textContent.
 */
const Charts = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const root = document.documentElement;
  const css = (name) => getComputedStyle(root).getPropertyValue(name).trim();

  function svgEl(tag, attrs = {}, parent) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  }
  const linear = (d0, d1, r0, r1) => (v) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0);

  // ---- tooltip -------------------------------------------------------------
  const tip = document.getElementById("tooltip");
  function fillTip(title, rows) {
    tip.replaceChildren();
    if (title) {
      const t = document.createElement("div");
      t.className = "tt-titulo";
      t.textContent = title;
      tip.appendChild(t);
    }
    for (const r of rows) {
      const line = document.createElement("div");
      line.className = "tt-linha";
      const key = document.createElement("span");
      key.className = "tt-key";
      if (r.color) {
        const i = document.createElement("i");
        i.style.background = r.color;
        key.appendChild(i);
      }
      key.appendChild(document.createTextNode(r.key));
      const val = document.createElement("span");
      val.className = "tt-val";
      val.textContent = r.value;
      line.append(key, val);
      tip.appendChild(line);
    }
  }
  function placeTip(cx, cy) {
    tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = cx + 14, y = cy - h - 10;
    if (x + w > innerWidth - 8) x = cx - w - 14;
    if (y < 8) y = cy + 16;
    tip.style.left = `${Math.max(8, x)}px`;
    tip.style.top = `${y}px`;
  }
  function hideTip() { tip.hidden = true; }

  // =========================================================================
  // Sparkline: série mensal, período atual no acento, meta tracejada opcional.
  // o = { points: [{label, v}], ref?: number, fmt: (v) => string, name: string, refLabel?: string, semDados?: string }
  // =========================================================================
  function sparkline(container, o) {
    container.replaceChildren();
    const w = Math.max(120, Math.round(container.clientWidth || 160)), h = 40, pad = 5;
    const svg = svgEl("svg", { width: w, height: h, viewBox: `0 0 ${w} ${h}`, class: "spark", "aria-hidden": "true" }, container);
    const pts = o.points;
    const vals = pts.map((p) => p.v).filter((v) => v != null);
    if (vals.length < 2) return svg;
    const dom = o.ref != null ? [...vals, o.ref] : vals;
    let lo = Math.min(...dom), hi = Math.max(...dom);
    if (hi === lo) { hi += Math.abs(hi) * 0.05 || 1; lo -= Math.abs(lo) * 0.05 || 1; }
    const x = (i) => pad + ((w - 2 * pad) * i) / Math.max(1, pts.length - 1);
    const y = linear(lo, hi, h - pad, pad);

    if (o.ref != null) {
      svgEl("line", { x1: pad, x2: w - pad, y1: y(o.ref), y2: y(o.ref), stroke: css("--baseline"),
        "stroke-width": 1, "stroke-dasharray": "3 3" }, svg);
    }
    // a linha quebra onde falta valor
    let d = "", aberto = false;
    pts.forEach((p, i) => {
      if (p.v == null) { aberto = false; return; }
      d += `${aberto ? "L" : "M"}${x(i)},${y(p.v)}`;
      aberto = true;
    });
    svgEl("path", { d, fill: "none", stroke: css("--deemph"), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
    const last = pts.length - 1;
    if (pts[last].v != null) {
      svgEl("circle", { cx: x(last), cy: y(pts[last].v), r: 4, fill: css("--series-1"), stroke: css("--surface-1"), "stroke-width": 2 }, svg);
    }

    // hover: crosshair + ponto + tooltip no mês mais próximo
    const cross = svgEl("line", { y1: 2, y2: h - 2, stroke: css("--baseline"), "stroke-width": 1, visibility: "hidden" }, svg);
    const dot = svgEl("circle", { r: 4, fill: css("--text-secondary"), stroke: css("--surface-1"), "stroke-width": 2, visibility: "hidden" }, svg);
    const hit = svgEl("rect", { x: 0, y: 0, width: w, height: h, class: "hit" }, svg);
    const esconder = () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); hideTip(); };
    hit.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(last, Math.round(((e.clientX - r.left - pad) / (w - 2 * pad)) * last)));
      const p = pts[i];
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
      if (p.v != null) { dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(p.v)); dot.setAttribute("visibility", "visible"); }
      else dot.setAttribute("visibility", "hidden");
      const rows = [{ key: o.name, value: p.v == null ? (o.semDados || "—") : o.fmt(p.v), color: i === last ? css("--series-1") : css("--deemph") }];
      if (o.ref != null) rows.push({ key: o.refLabel || "Meta", value: o.fmt(o.ref) });
      fillTip(p.label, rows);
      placeTip(e.clientX, e.clientY);
    });
    hit.addEventListener("pointerleave", esconder);
    return svg;
  }

  // =========================================================================
  // Tabela (visão acessível)
  // =========================================================================
  function table(container, cols, rows) {
    container.replaceChildren();
    const t = document.createElement("table");
    const thead = t.createTHead(), tr = thead.insertRow();
    for (const c of cols) {
      const th = document.createElement("th");
      th.textContent = c.label;
      th.scope = "col";
      if (c.num) th.className = "n";
      tr.appendChild(th);
    }
    const tbody = t.createTBody();
    for (const r of rows) {
      const row = tbody.insertRow();
      for (const c of cols) {
        const td = c.header ? document.createElement("th") : row.insertCell();
        if (c.header) { td.scope = "row"; row.appendChild(td); }
        if (c.num) td.className = "n";
        const v = c.render ? c.render(r) : r[c.key];
        if (v instanceof Node) td.appendChild(v); else td.textContent = v ?? "—";
      }
    }
    container.appendChild(t);
  }

  return { sparkline, table, css, hideTip };
})();
