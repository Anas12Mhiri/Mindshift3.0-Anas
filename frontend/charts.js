/* =====================================================================
   LABIB — mini-bibliothèque de graphiques en SVG natif
   (aucune dépendance). Trois fonctions :
     Charts.line(el, opts)   courbes avec info-bulle au survol
     Charts.donut(el, opts)  anneau de répartition + légende
     Charts.hbars(el, opts)  barres horizontales comparatives
   ===================================================================== */
window.Charts = (function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";

  /** Crée un élément SVG avec ses attributs. */
  function svgEl(tag, attrs) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    return n;
  }

  /** Graduations « jolies » pour un axe (0 → max). */
  function niceTicks(max, count) {
    if (max <= 0) return [0, 1];
    const raw = max / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const ticks = [];
    for (let v = 0; v <= max + step * 0.001; v += step) ticks.push(v);
    if (ticks[ticks.length - 1] < max) ticks.push(ticks[ticks.length - 1] + step);
    return ticks;
  }

  /**
   * Graphique en courbes.
   * opts = { labels: [...], series: [{name, color, values, dashed}], format: v => string }
   */
  function line(el, opts) {
    el.innerHTML = "";
    const W = Math.max(el.clientWidth || 600, 320);
    const H = opts.height || 260;
    const m = { t: 14, r: 16, b: 30, l: 52 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const n = opts.labels.length;
    const max = Math.max(...opts.series.flatMap((s) => s.values)) * 1.08;
    const ticks = niceTicks(max, 4);
    const top = ticks[ticks.length - 1];
    const x = (i) => m.l + (n === 1 ? iw / 2 : (i / (n - 1)) * iw);
    const y = (v) => m.t + ih - (v / top) * ih;
    const fmt = opts.format || ((v) => v.toFixed(1));

    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.ariaLabel || "Line chart" });

    // Grille et axe Y
    const g = svgEl("g", { class: "grid" });
    const ax = svgEl("g", { class: "axis" });
    ticks.forEach((t) => {
      g.appendChild(svgEl("line", { x1: m.l, x2: W - m.r, y1: y(t), y2: y(t) }));
      const tx = svgEl("text", { x: m.l - 8, y: y(t) + 4, "text-anchor": "end" });
      tx.textContent = fmt(t, true);
      ax.appendChild(tx);
    });
    // Axe X : quelques libellés seulement pour rester lisible
    const every = Math.ceil(n / Math.max(2, Math.floor(iw / 90)));
    opts.labels.forEach((lab, i) => {
      if (i % every !== 0 && i !== n - 1) return;
      const tx = svgEl("text", { x: x(i), y: H - 8, "text-anchor": "middle" });
      tx.textContent = lab;
      ax.appendChild(tx);
    });
    svg.appendChild(g);
    svg.appendChild(ax);

    // Séries : aire légère + ligne de 2 px
    opts.series.forEach((s, si) => {
      const d = s.values.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join(" ");
      if (si === 0 && !s.dashed) {
        const area = svgEl("path", { d: `${d} L${x(n - 1)},${y(0)} L${x(0)},${y(0)} Z`, fill: s.color, opacity: 0.08 });
        svg.appendChild(area);
      }
      const p = svgEl("path", {
        d, fill: "none", stroke: s.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round",
        "stroke-dasharray": s.dashed ? "6 5" : "none"
      });
      // Animation d'apparition du tracé
      const len = 4000;
      p.style.strokeDasharray = s.dashed ? "6 5" : `${len}`;
      if (!s.dashed) { p.style.strokeDashoffset = `${len}`; p.style.transition = "stroke-dashoffset 1.2s ease"; requestAnimationFrame(() => (p.style.strokeDashoffset = "0")); }
      svg.appendChild(p);
    });

    // Couche d'interaction : réticule + info-bulle
    const cross = svgEl("line", { y1: m.t, y2: m.t + ih, stroke: "#1f2a22", "stroke-width": 1, opacity: 0 });
    svg.appendChild(cross);
    const dots = opts.series.map((s) => {
      const c = svgEl("circle", { r: 4.5, fill: s.color, stroke: "#fff", "stroke-width": 2, opacity: 0 });
      svg.appendChild(c);
      return c;
    });
    const hit = svgEl("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent" });
    svg.appendChild(hit);

    const tip = document.createElement("div");
    tip.className = "chart-tip";
    el.appendChild(svg);
    el.appendChild(tip);

    function show(evt) {
      const rect = svg.getBoundingClientRect();
      const px = ((evt.clientX - rect.left) / rect.width) * W;
      const i = Math.max(0, Math.min(n - 1, Math.round(((px - m.l) / iw) * (n - 1))));
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("opacity", 0.25);
      dots.forEach((d, k) => { d.setAttribute("cx", x(i)); d.setAttribute("cy", y(opts.series[k].values[i])); d.setAttribute("opacity", 1); });
      tip.innerHTML = `<b>${opts.labels[i]}</b><br>` + opts.series.map((s) => `<i style="background:${s.color}"></i>${s.name}: ${fmt(s.values[i])}`).join("<br>");
      const left = (x(i) / W) * rect.width;
      tip.style.left = `${Math.min(left + 12, rect.width - tip.offsetWidth - 4)}px`;
      tip.style.top = `${(m.t / H) * rect.height + 6}px`;
      tip.classList.add("show");
    }
    function hide() { cross.setAttribute("opacity", 0); dots.forEach((d) => d.setAttribute("opacity", 0)); tip.classList.remove("show"); }
    hit.addEventListener("mousemove", show);
    hit.addEventListener("mouseleave", hide);
    hit.addEventListener("touchstart", (e) => show(e.touches[0]), { passive: true });

    // Légende
    const leg = document.createElement("div");
    leg.className = "legend";
    leg.innerHTML = opts.series.map((s) => `<span><i style="background:${s.color};${s.dashed ? "background:repeating-linear-gradient(90deg," + s.color + " 0 5px,transparent 5px 8px)" : ""}"></i>${s.name}</span>`).join("");
    el.appendChild(leg);
  }

  /**
   * Graphique en anneau.
   * opts = { items: [{label, value, color}], centerLabel, centerValue }
   */
  function donut(el, opts) {
    el.innerHTML = "";
    const total = opts.items.reduce((a, b) => a + b.value, 0) || 1;
    const S = 170, R = 72, r = 50, cx = S / 2, cy = S / 2;
    const svg = svgEl("svg", { viewBox: `0 0 ${S} ${S}`, width: S, height: S, role: "img", "aria-label": "Donut chart" });
    let a0 = -Math.PI / 2;
    const gap = opts.items.filter((i) => i.value > 0).length > 1 ? 0.025 : 0;
    opts.items.forEach((it) => {
      if (it.value <= 0) return;
      const a1 = a0 + (it.value / total) * Math.PI * 2;
      const s = a0 + gap / 2, e = a1 - gap / 2;
      const large = e - s > Math.PI ? 1 : 0;
      const p = (rad, ang) => `${cx + rad * Math.cos(ang)},${cy + rad * Math.sin(ang)}`;
      const d = `M${p(R, s)} A${R},${R} 0 ${large} 1 ${p(R, e)} L${p(r, e)} A${r},${r} 0 ${large} 0 ${p(r, s)} Z`;
      const path = svgEl("path", { d, fill: it.color });
      const title = svgEl("title", {});
      title.textContent = `${it.label}: ${((it.value / total) * 100).toFixed(1)} %`;
      path.appendChild(title);
      svg.appendChild(path);
      a0 = a1;
    });
    const t1 = svgEl("text", { x: cx, y: cy - 2, "text-anchor": "middle", "font-size": 20, "font-weight": 700, fill: "#1f2a22" });
    t1.textContent = opts.centerValue || "";
    const t2 = svgEl("text", { x: cx, y: cy + 16, "text-anchor": "middle", "font-size": 10.5, fill: "#7a857d" });
    t2.textContent = opts.centerLabel || "";
    svg.append(t1, t2);

    const wrap = document.createElement("div");
    wrap.className = "donut-wrap";
    const holder = document.createElement("div");
    holder.appendChild(svg);
    const leg = document.createElement("div");
    leg.className = "donut-legend";
    leg.innerHTML = opts.items.map((it) =>
      `<div class="row"><i style="background:${it.color}"></i><span>${it.label}</span><b>${((it.value / total) * 100).toFixed(1)} %</b></div>`
    ).join("");
    wrap.append(holder, leg);
    el.appendChild(wrap);
  }

  /**
   * Barres horizontales.
   * opts = { items: [{label, value, color, sub}], format }
   */
  function hbars(el, opts) {
    el.innerHTML = "";
    const max = Math.max(...opts.items.map((i) => i.value)) || 1;
    const fmt = opts.format || ((v) => v.toFixed(2));
    const list = document.createElement("div");
    list.className = "compare";
    opts.items.forEach((it) => {
      const row = document.createElement("div");
      row.className = "cmp-row";
      row.innerHTML = `
        <div class="name" title="${it.label}">${it.label}${it.sub ? `<div class="hint">${it.sub}</div>` : ""}</div>
        <div class="cmp-bar"><div class="track"><div class="fill" style="background:${it.color}"></div></div><div class="val">${fmt(it.value)}</div></div>`;
      list.appendChild(row);
      const fill = row.querySelector(".fill");
      requestAnimationFrame(() => (fill.style.width = `${Math.max(1.5, (it.value / max) * 100)}%`));
    });
    el.appendChild(list);
  }

  return { line, donut, hbars };
})();
