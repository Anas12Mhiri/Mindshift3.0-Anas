/* Notification d'impact et compteur, indépendants de l'envoi du chat. */
window.LabibFootprint = (function () {
  "use strict";

  const config = window.LabibFootprintConfig;
  const copy = config.translations[config.language] || config.translations.fr;
  const el = (id) => document.getElementById(id);
  const format = new Intl.NumberFormat(copy.locale, { maximumFractionDigits: 2 });
  const number = (value) => format.format(value);
  const SESSION_KEY = "labib:session-footprint";
  const TOAST_MS = 8000;

  let current, displayed, timer, startedAt;
  let remaining = TOAST_MS, hovered = false;
  let plotRequest, graph;
  let totals = { energy_wh: 0, water_ml: 0 };

  function renderSession() {
    const session = el("impactSession");
    session.hidden = !totals.energy_wh && !totals.water_ml;
    session.textContent = copy.session(number(totals.energy_wh), number(totals.water_ml));
  }

  function addSession(data) {
    totals.energy_wh += data.energy_wh;
    totals.water_ml += data.water_ml;
    try { sessionStorage.setItem(SESSION_KEY, JSON.stringify(totals)); } catch (_) { /* Accès au stockage facultatif. */ }
    renderSession();
  }

  function pause() {
    if (timer === undefined) return;
    clearTimeout(timer);
    timer = undefined;
    remaining = Math.max(0, remaining - (performance.now() - startedAt));
  }

  function resume() {
    const toast = el("impactToast");
    if (timer !== undefined || toast.hidden || hovered || toast.contains(document.activeElement) || el("impactDetails").open) return;
    startedAt = performance.now();
    timer = setTimeout(dismiss, remaining);
  }

  function dismiss() {
    pause();
    if (current) current.dismissed = true;
    el("impactToast").hidden = true;
    el("impactAnnouncement").textContent = "";
  }

  function start() {
    dismiss();
    hovered = false;
    remaining = TOAST_MS;
    current = { dismissed: false, finished: false };
    return current;
  }

  function render(data) {
    displayed = data;
    const name = data.cluster?.nom || copy.unclassified;
    const message = copy.message(number(data.energy_wh), number(data.water_ml));
    el("impactMessage").textContent = message;
    el("impactEquivalent").textContent = copy.led(number(data.energy_wh * 60 / config.ledWatts), number(config.ledWatts));
    el("impactFamily").textContent = name;
    el("impactAnnouncement").textContent = message + " " + name;
    el("impactToast").hidden = false;
    el("impactContext").textContent = [
      data.simulated ? copy.simulated : data.source === "ml_prediction" ? copy.estimated : copy.catalogue,
      data.retried ? copy.retry : "",
      data.message
    ].filter(Boolean).join(" ");
    el("impactCarbon").textContent = Number.isFinite(data.carbon_g) ? number(data.carbon_g) + " g CO₂e" : "—";
    const interval = data.intervalle;
    el("impactRange").textContent = interval ? copy.range(number(interval.min_energy_wh), number(interval.max_energy_wh)) : copy.noRange;
    el("impactFamilyDetails").textContent = data.model_variant ? `${name} · ${data.model_variant}` : name;
    el("impactFamilyDescription").textContent = data.cluster?.description || "";
    el("impactSuggestion").hidden = !data.suggestion;
    el("impactSuggestion").textContent = data.suggestion
      ? copy.suggestion(data.suggestion.model_variant, number(data.suggestion.energy_savings_pct)) : "";
    el("impactBounds").hidden = !data.extrapolated;
    el("impactBounds").textContent = copy.bounds;
    if (el("impactDetails").open && el("impactExplanation").open) loadPlot();
    resume();
  }

  function valid(data) {
    return data && [data.energy_wh, data.water_ml].every((value) => Number.isFinite(value) && value >= 0);
  }

  function preview(request, promise) {
    request.initial = Promise.resolve(promise).catch(() => null);
    request.initial.then((data) => {
      if (request === current && !request.finished && !request.dismissed && valid(data)) render(data);
    });
  }

  function finish(request, promise) {
    if (request.finished) return;
    request.finished = true;
    Promise.resolve(promise).then((data) => {
      if (!valid(data)) {
        if (request === current) dismiss();
        return;
      }
      if (!data.simulated) addSession(data);
      if (request === current && !request.dismissed && displayed !== data) render(data);
    }).catch(() => { if (request === current) dismiss(); });
  }

  function cancel(request) {
    request.finished = true;
    if (request === current) dismiss();
  }

  function drawPlot() {
    if (!graph || !el("impactDetails").open || !el("impactExplanation").open) return;
    const { points, families } = graph;
    const canvas = el("impactChart");
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    const pixelRatio = window.devicePixelRatio || 1;
    canvas.width = width * pixelRatio;
    canvas.height = height * pixelRatio;
    const ctx = canvas.getContext("2d");
    ctx.scale(pixelRatio, pixelRatio);
    const style = getComputedStyle(canvas);
    const ink = style.getPropertyValue("--impact-ink");
    const line = style.getPropertyValue("--impact-line");
    const xMin = Math.floor(Math.log10(Math.min(...points.map((p) => p.energy_wh))));
    const xMax = Math.max(xMin + 1, Math.ceil(Math.log10(Math.max(...points.map((p) => p.energy_wh)))));
    const yMax = Math.max(20, Math.ceil(Math.max(...points.map((p) => p.intelligence_index)) / 20) * 20);
    const area = { left: 32, top: 24, right: width - 24, bottom: height - 37 };
    const x = (energy) => area.left + (Math.log10(energy) - xMin) / (xMax - xMin) * (area.right - area.left);
    const y = (index) => area.bottom - index / yMax * (area.bottom - area.top);

    ctx.font = "11px system-ui";
    ctx.fillStyle = ink;
    ctx.strokeStyle = line;
    ctx.fillText(copy.chartAbility, 4, 12);
    ctx.textAlign = "right";
    for (let index = 0; index <= yMax; index += 20) {
      ctx.beginPath();
      ctx.moveTo(area.left, y(index));
      ctx.lineTo(area.right, y(index));
      ctx.stroke();
      ctx.fillText(number(index), area.left - 5, y(index) + 4);
    }
    ctx.textAlign = "center";
    for (let exponent = xMin; exponent <= xMax; exponent++) {
      const tick = Math.pow(10, exponent);
      ctx.beginPath();
      ctx.moveTo(x(tick), area.top);
      ctx.lineTo(x(tick), area.bottom);
      ctx.stroke();
      ctx.fillText(number(tick), x(tick), area.bottom + 15);
    }
    ctx.fillText(copy.chartEnergy, (area.left + area.right) / 2, height - 4);

    function point(profile, highlight) {
      ctx.beginPath();
      ctx.arc(x(profile.energy_wh), y(profile.intelligence_index), highlight ? 6 : 3.25, 0, 2 * Math.PI);
      ctx.fillStyle = families[profile.id].couleur;
      ctx.fill();
      if (highlight) {
        ctx.strokeStyle = ink;
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    }
    points.forEach((profile) => point(profile, false));
    const chosen = points.find((profile) => profile.model_variant === displayed?.model_variant);
    if (chosen) point(chosen, true);
  }

  async function loadPlot() {
    const data = displayed;
    const status = el("impactChartStatus"), figure = el("impactFigure");
    if (!data || data.simulated) {
      figure.hidden = true;
      status.textContent = copy.chartUnavailable;
      return;
    }
    status.textContent = copy.chartLoading;
    const base = LabibAPI.base();
    if (plotRequest?.base !== base) {
      const promise = LabibAPI.modelInfo().then((info) => info.family_plot).catch(() => null);
      plotRequest = { base, promise };
    }
    graph = await plotRequest.promise;
    if (!el("impactDetails").open || displayed !== data) return;
    if (!graph?.points.length) {
      plotRequest = null;
      figure.hidden = true;
      status.textContent = copy.chartUnavailable;
      return;
    }

    figure.hidden = false;
    const present = graph.points.some((point) => point.model_variant === data.model_variant);
    el("impactChartCaption").textContent = present ? copy.chartHighlight(data.model_variant) : copy.chartMissing;
    const legend = el("impactChartLegend");
    const families = new Set(graph.points.map((point) => point.id));
    legend.replaceChildren(...Array.from(families, (id) => {
      const item = document.createElement("li");
      const mark = document.createElement("i");
      mark.style.backgroundColor = graph.families[id].couleur;
      item.append(mark, graph.families[id].nom);
      return item;
    }));
    status.textContent = "";
    drawPlot();
  }

  function init() {
    const toast = el("impactToast"), details = el("impactDetails");
    try {
      const saved = JSON.parse(sessionStorage.getItem(SESSION_KEY));
      if (valid(saved)) totals = saved;
    } catch (_) { /* Accès au stockage facultatif. */ }
    renderSession();
    for (const id of ["impactSession", "impactToast", "impactAnnouncement", "impactDetails"]) el(id).lang = config.language;
    el("impactDismiss").setAttribute("aria-label", copy.close);
    el("impactCloseDetails").setAttribute("aria-label", copy.close);
    el("impactMore").textContent = copy.more;
    el("impactTitle").textContent = copy.title;
    el("impactCarbonLabel").textContent = copy.carbon;
    el("impactRangeLabel").textContent = copy.energyRange;
    el("impactFamilyLabel").textContent = copy.family;
    el("impactHowLabel").textContent = copy.how;
    el("impactChart").setAttribute("aria-label", copy.chartLabel);
    el("impactExplanationText").replaceChildren(...copy.explanations.map((text) => {
      const p = document.createElement("p");
      p.className = "impact-note";
      p.textContent = text;
      return p;
    }));

    toast.addEventListener("pointerenter", (event) => { if (event.pointerType !== "touch") { hovered = true; pause(); } });
    toast.addEventListener("pointerleave", () => { hovered = false; resume(); });
    toast.addEventListener("focusin", pause);
    toast.addEventListener("focusout", () => setTimeout(resume, 0));
    el("impactDismiss").addEventListener("click", dismiss);
    el("impactMore").addEventListener("click", () => {
      pause();
      details.showModal();
      if (el("impactExplanation").open) loadPlot();
    });
    el("impactCloseDetails").addEventListener("click", () => details.close());
    details.addEventListener("close", resume);
    el("impactExplanation").addEventListener("toggle", () => {
      if (el("impactExplanation").open) loadPlot();
    });
    if (window.ResizeObserver) new ResizeObserver(drawPlot).observe(el("impactChart"));
  }

  return { init, start, preview, finish, cancel };
})();
