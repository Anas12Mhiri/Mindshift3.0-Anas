/* =====================================================================
   LABIB — tableau de bord (Vanilla JS)

   Sources des chiffres :
   - window.ECO_DATA (data.js) : impacts par modèle et par longueur de
     réponse, scores de benchmarks, latences → extraits du dataset
     MindShift 3.0 nettoyé (médianes des mesures uniques).
   - Trafic du tableau de bord : SIMULÉ (générateur pseudo-aléatoire
     à graine fixe), clairement étiqueté « Demo ».
   En mode Live, le client LabibAPI alimente les vues avec le backend.
   ===================================================================== */
(function () {
  "use strict";

  const D = window.ECO_DATA;
  const MODELS = D.models;
  const LENGTHS = [300, 1000, 1500, 2000];

  /* ---------------------------------------------------------------
     1. Constantes d'affichage
     --------------------------------------------------------------- */
  const TIERS = {
    light: { label: "Light", color: "#617b40", short: "L" },
    medium: { label: "Medium", color: "#0993c1", short: "M" },
    reasoning: { label: "Reasoning", color: "#c98a4b", short: "R" },
    powerful: { label: "Powerful", color: "#6e4630", short: "P" }
  };
  const TIER_ORDER = ["light", "medium", "reasoning", "powerful"];

  // Catégorie de tâche → benchmark de qualité utilisé comme critère
  const CATEGORIES = {
    General: { metric: "ifb", base: 15 },
    Coding: { metric: "code", base: 35 },
    Summarization: { metric: "ifb", base: 10 },
    Translation: { metric: "ifb", base: 8 },
    Reasoning: { metric: "sci", base: 40 }
  };
  const METRIC_LABEL = { code: "LiveCodeBench (coding)", sci: "GPQA Diamond (reasoning)", ifb: "IFBench (instruction following)" };

  const VIEW_TITLES = {
    overview: "Overview", router: "Smart Router", guardian: "Quality Guardian", analytics: "Impact Analytics",
    budget: "Eco-Budget", whatif: "What-if Simulator", settings: "Settings"
  };

  /* ---------------------------------------------------------------
     2. Stockage local (protégé : peut être indisponible)
     --------------------------------------------------------------- */
  const store = {
    get(key, fallback) {
      try { const v = localStorage.getItem("ecoroute:" + key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; }
    },
    set(key, value) { try { localStorage.setItem("ecoroute:" + key, JSON.stringify(value)); } catch (e) { /* ignoré */ } },
    clear() { try { Object.keys(localStorage).filter((k) => k.startsWith("ecoroute:")).forEach((k) => localStorage.removeItem(k)); } catch (e) { /* ignoré */ } }
  };

  const DEFAULT_SETTINGS = { threshold: 70, priority: "eco", baseline: "GPT-5 (high)", local: "allow", badges: true, sources: true };
  let settings = Object.assign({}, DEFAULT_SETTINGS, store.get("settings", {}));

  /* ---------------------------------------------------------------
     3. Utilitaires de format et d'accès aux modèles
     --------------------------------------------------------------- */
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf = (v, d = 0) => Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  /** Pourcentage d'économie : une décimale au-delà de 99 % pour ne jamais afficher un trompeur « −100 % » */
  const pctTxt = (ratio) => { const p = ratio * 100; return p > 99 ? nf(Math.min(p, 99.9), 1) : nf(p, 0); };

  /** Formate une quantité en choisissant l'unité la plus lisible. kind = E (Wh), C (g), W (mL) */
  function fmtQty(kind, v, compact) {
    const units = {
      E: [[1e6, "MWh"], [1e3, "kWh"], [1, "Wh"]],
      C: [[1e6, "t CO₂e"], [1e3, "kg CO₂e"], [1, "g CO₂e"]],
      W: [[1e6, "m³"], [1e3, "L"], [1, "mL"]]
    }[kind];
    const [div, unit] = units.find(([d]) => Math.abs(v) >= d) || units[units.length - 1];
    const x = v / div;
    const digits = Math.abs(x) >= 100 ? 0 : Math.abs(x) >= 10 ? 1 : 2;
    return compact ? { value: nf(x, digits), unit } : `${nf(x, digits)} ${unit}`;
  }
  const METRIC_NAME = { E: "Energy", C: "Carbon", W: "Water" };
  const IMPACT_KEYS = { E: "energy_wh", C: "carbon_g", W: "water_ml" };
  const quantities = (values, divisor = 1) => Object.fromEntries(
    Object.entries(IMPACT_KEYS).map(([unit, key]) => [unit, values[key] / divisor])
  );
  const titleCase = (s) => s.charAt(0).toUpperCase() + s.slice(1);

  const modelByName = (name) => MODELS.find((m) => m.name === name);
  const impactOf = (m, L) => m.byLength[String(L)];
  /** Temps total estimé : délai avant le 1er token + génération des L tokens */
  const latencyOf = (m, L) => m.ttft + L / m.tps;
  const bestScore = (metric) => Math.max(...MODELS.map((m) => m[metric] || 0));

  /* ---------------------------------------------------------------
     4. Analyse du prompt (heuristique transparente)
     --------------------------------------------------------------- */
  const KW_REASON = ["why", "explain", "prove", "proof", "derive", "analy", "compare", "optimi", "debug", "step by step", "trade-off",
    "architecture", "design", "strategy", "algorithm", "edge case", "complexity", "too slow", "performance", "evaluate"];
  const KW_SIMPLE = ["typo", "translate", "rephrase", "rewrite", "summarize", "summary", "bullet", "list ", "define", "correct", "spell", "shorten"];
  const RE_CODE = /```|\bdef\s|\bfunction\b|\bclass\s|=>|\breturn\b|;\s*$|\{[\s\S]*\}|\bSELECT\b|\bimport\s/m;
  const RE_MATH = /\b(theorem|integral|derivative|equation|matrix|probability|square root|irrational|prime|lemma)\b|[∫∑√π]|\d+\s*[\^*/=]\s*\d+/i;

  function analyzePrompt(text, category, lengthChoice) {
    const t = text.trim();
    const lower = t.toLowerCase();
    const words = t ? t.split(/\s+/).length : 0;
    const signals = [];
    let score = CATEGORIES[category].base;
    signals.push(`${category} task (base ${CATEGORIES[category].base})`);

    const lenPts = Math.min(20, words / 15);
    score += lenPts;
    if (words > 60) signals.push(`long input (${words} words)`);

    if (RE_CODE.test(t)) { score += 15; signals.push("contains code"); }
    if (RE_MATH.test(t)) { score += 12; signals.push("maths / formal reasoning"); }

    const reasonHits = KW_REASON.filter((k) => lower.includes(k));
    score += Math.min(24, reasonHits.length * 8);
    if (reasonHits.length) signals.push(`reasoning cues: ${reasonHits.slice(0, 3).join(", ")}`);

    if ((t.match(/\?/g) || []).length > 1) { score += 5; signals.push("several questions"); }

    const simpleHits = KW_SIMPLE.filter((k) => lower.includes(k));
    score -= Math.min(20, simpleHits.length * 10);
    if (simpleHits.length) signals.push(`simple-task cues: ${simpleHits.slice(0, 3).join(", ")}`);

    score = Math.max(0, Math.min(100, Math.round(score)));
    const level = score < 35 ? "Low" : score < 62 ? "Medium" : "High";

    // Longueur de réponse attendue (catégories du dataset)
    let length = 1000;
    if (lengthChoice !== "auto") length = Number(lengthChoice);
    else if (/\b(bullet|brief|short|one sentence|tl;?dr|in \d+ (words|sentences|bullets?|points?))\b/i.test(t)) length = 300;
    else if (/\b(detailed|in depth|in-depth|essay|article|report|comprehensive|complete guide|step by step)\b/i.test(t)) length = 1500;
    else if ((category === "Summarization" || category === "Translation") && words < 400) length = 300;
    else if (category === "General" && level === "Low") length = 300;
    else if (level === "High") length = 1500;

    // Barre de qualité : % du meilleur score disponible pour ce benchmark
    const metric = CATEGORIES[category].metric;
    const best = bestScore(metric);
    const pct = level === "High" ? settings.threshold : level === "Medium" ? Math.max(0, settings.threshold - 20) : 0;
    const required = Math.round((pct / 100) * best * 10) / 10;

    return { text: t, words, category, score, level, signals, length, metric, best, pct, required };
  }

  /* ---------------------------------------------------------------
     5. Routage : choisir le modèle le plus léger qui passe la barre
     --------------------------------------------------------------- */
  function eligibleModels(a) {
    return MODELS.filter((m) => {
      if (settings.local === "deny" && m.local) return false;
      if (a.level === "Low") return m.ttft <= 3;            // tâche simple : pas besoin de « réfléchir »
      const v = m[a.metric];
      return v != null && v >= a.required;
    });
  }

  function routeRequest(a, priority) {
    const L = a.length;
    let pool = eligibleModels(a);
    if (!pool.length) pool = MODELS.filter((m) => m[a.metric] != null);   // garde-fou : jamais vide
    const carbon = (m) => impactOf(m, L).C;

    let ranked;
    if (priority === "quality") {
      ranked = pool.slice().sort((x, y) => (y[a.metric] || 0) - (x[a.metric] || 0) || carbon(x) - carbon(y));
    } else if (priority === "balanced") {
      // score combiné : 65 % empreinte, 35 % latence (normalisées en log)
      const lc = pool.map((m) => Math.log(carbon(m))), ll = pool.map((m) => Math.log(latencyOf(m, L)));
      const nrm = (arr, v) => { const mn = Math.min(...arr), mx = Math.max(...arr); return mx === mn ? 0 : (v - mn) / (mx - mn); };
      const s = (m) => 0.65 * nrm(lc, Math.log(carbon(m))) + 0.35 * nrm(ll, Math.log(latencyOf(m, L)));
      ranked = pool.slice().sort((x, y) => s(x) - s(y));
    } else {
      ranked = pool.slice().sort((x, y) => carbon(x) - carbon(y));
    }
    const chosen = ranked[0];

    // Alternative « forte » de référence (paramétrable)
    let strong = modelByName(settings.baseline) || modelByName("GPT-5 (high)");
    if (strong.name === chosen.name) strong = MODELS.filter((m) => m.name !== chosen.name).sort((x, y) => carbon(y) - carbon(x))[0];

    const ci = impactOf(chosen, L), si = impactOf(strong, L);
    const saving = 1 - ci.C / si.C;

    // Explications lisibles
    const reasons = [];
    reasons.push(`Detected a <b>${a.level.toLowerCase()}-complexity ${a.category.toLowerCase()}</b> request (score ${a.score}/100).`);
    if (a.level === "Low") reasons.push("Simple task: no benchmark minimum, only fast non-reasoning models are considered (first token in ≤ 3 s).");
    else reasons.push(`Quality bar: ≥ <b>${a.required}</b> on ${METRIC_LABEL[a.metric]} (${a.pct} % of the best available score, ${a.best}). ${esc(chosen.name)} scores <b>${chosen[a.metric]}</b>.`);
    reasons.push(priority === "quality"
      ? `Best quality among ${pool.length} eligible models, then lowest footprint.`
      : priority === "balanced"
        ? `Best footprint/speed balance among ${pool.length} eligible models.`
        : `Lowest estimated footprint among ${pool.length} eligible models: <b>${fmtQty("C", ci.C)}</b> per request.`);
    if (chosen.local) reasons.push("Open model that can run <b>locally</b> on your machine. Impact shown uses the dataset's cloud estimate as a proxy — measure your own hardware for real figures.");
    reasons.push(`Expected response time ≈ <b>${nf(latencyOf(chosen, L), 1)} s</b> (${nf(chosen.ttft, 1)} s before the first token, then generation).`);

    const alternatives = ranked.slice(1, 5);
    return { analysis: a, chosen, strong, saving, reasons, alternatives, poolSize: pool.length, priority, length: L, at: Date.now() };
  }

  /* ---------------------------------------------------------------
     6. Trafic de démonstration (pseudo-aléatoire, graine fixe)
     --------------------------------------------------------------- */
  function mulberry32(a) {
    return function () { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }
  // Répartition simulée des requêtes routées par LABIB (hypothèse de démo)
  const DEMO_MIX = {
    "Llama 3.1 8B": 18, "Llama 3.2 3B": 9, "GPT-4.1 nano": 10, "Mistral NeMo": 4,
    "GPT-4.1 mini": 10, "GPT-4o mini": 6, "GPT-5 mini (minimal)": 8, "Claude 3.5 Haiku": 3,
    "Grok 3 mini Reasoning (high)": 7, "Gemini 2.5 Pro Vertex": 6, "Claude 3.7 Sonnet": 4, "o4-mini (high)": 3, "GPT-5 (low)": 3,
    "GPT-5 mini (medium)": 4, "Claude 4 Opus": 2, "GPT-5 (high)": 2, "DeepSeek V3.2": 1
  };
  const DEMO_LENGTHS = { 300: 0.35, 1000: 0.40, 1500: 0.18, 2000: 0.07 };

  let TRAFFIC = null;
  function buildTraffic() {
    const rnd = mulberry32(20261206);
    const days = [];
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const base = modelByName(settings.baseline) || modelByName("GPT-5 (high)");
    for (let d = 29; d >= 0; d--) {
      const date = new Date(today); date.setDate(today.getDate() - d);
      const weekday = date.getDay();
      const volume = Math.round((weekday === 0 || weekday === 6 ? 620 : 1180) * (0.9 + rnd() * 0.25) * (1 + (29 - d) * 0.006));
      const perModel = {};
      for (const [name, w] of Object.entries(DEMO_MIX)) {
        const m = modelByName(name);
        const count = Math.max(0, Math.round((volume * w) / 100 * (0.9 + rnd() * 0.2)));
        const acc = { count, E: 0, C: 0, W: 0, bE: 0, bC: 0, bW: 0 };
        for (const [L, share] of Object.entries(DEMO_LENGTHS)) {
          const n = count * share, im = impactOf(m, L), ib = impactOf(base, L);
          acc.E += n * im.E; acc.C += n * im.C; acc.W += n * im.W;
          acc.bE += n * ib.E; acc.bC += n * ib.C; acc.bW += n * ib.W;
        }
        perModel[name] = acc;
      }
      days.push({ date, label: date.toLocaleDateString("en-US", { month: "short", day: "numeric" }), perModel });
    }
    TRAFFIC = days;
  }

  /** Agrège le trafic sur les n derniers jours, éventuellement pour un seul modèle */
  function aggregate(nDays, modelName) {
    const slice = TRAFFIC.slice(-nDays);
    const series = slice.map((day) => {
      const t = { count: 0, E: 0, C: 0, W: 0, bE: 0, bC: 0, bW: 0 };
      for (const [name, v] of Object.entries(day.perModel)) {
        if (modelName && modelName !== "all" && name !== modelName) continue;
        for (const k in t) t[k] += v[k];
      }
      return { label: day.label, ...t };
    });
    const total = series.reduce((a, s) => { for (const k in a) a[k] += s[k]; return a; }, { count: 0, E: 0, C: 0, W: 0, bE: 0, bC: 0, bW: 0 });
    return { series, total };
  }

  function fromTimeseries(json) {
    const values = (s) => ({
      count: s.count, E: s.energy_wh, C: s.carbon_g, W: s.water_ml,
      bE: s.baseline_energy_wh, bC: s.baseline_carbon_g, bW: s.baseline_water_ml
    });
    return { series: json.series.map((s) => ({ label: s.label, ...values(s) })), total: values(json.total) };
  }

  function tierShares(nDays) {
    const out = { light: 0, medium: 0, reasoning: 0, powerful: 0 };
    TRAFFIC.slice(-nDays).forEach((day) => {
      for (const [name, v] of Object.entries(day.perModel)) out[modelByName(name).tier] += v.count;
    });
    return out;
  }

  /* ---------------------------------------------------------------
     7. Décisions récentes (exemples démo + exécutions réelles du routeur)
     --------------------------------------------------------------- */
  const EXAMPLES = [
    { label: "Fix typos", category: "General", text: "Fix the typos in this sentence: \"Their going too the meating tomorow at ten.\"" },
    { label: "Summarize", category: "Summarization", text: "Summarize the following article in 3 bullet points for a busy manager: The city council approved a new cycling plan that adds 40 km of protected lanes over two years, funded by the regional transport budget..." },
    { label: "Translate", category: "Translation", text: "Translate this email to French: Hi Sarah, thanks for the update. Can we move our call to Thursday at 3 pm? Best, Karim" },
    { label: "Debug code", category: "Coding", text: "Debug this Python function. It should return the n-th Fibonacci number but it is too slow for n > 40. Explain the problem and propose an optimized version.\n```python\ndef fib(n):\n    if n < 2:\n        return n\n    return fib(n-1) + fib(n-2)\n```" },
    { label: "Prove", category: "Reasoning", text: "Prove step by step that the square root of 2 is irrational, then explain why the same argument works for the square root of any prime number." }
  ];
  const savedRuns = store.get("runs", []);
  let liveRuns = Array.isArray(savedRuns) ? savedRuns.filter((entry) => entry && typeof entry === "object")
    .map(({ prompt, ...entry }) => entry) : [];
  if (Array.isArray(savedRuns) && savedRuns.some((entry) => entry && Object.hasOwn(entry, "prompt"))) store.set("runs", liveRuns);
  let lastRun = null;
  const savedLiveRun = store.get("lastLiveRun", null);
  let lastLiveRun = savedLiveRun ? { base: savedLiveRun.base, response: savedLiveRun.response } : null;
  if (savedLiveRun?.text !== undefined) store.set("lastLiveRun", lastLiveRun);

  function fromHistory(row) {
    const iso = row.created_at;
    const date = new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : iso + "Z");
    return {
      when: date.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }),
      category: titleCase(row.task_type), level: titleCase(row.complexity),
      model: row.model, tier: row.tier, C: row.carbon_g,
      saving: row.baseline_carbon_g > 0 ? 1 - row.carbon_g / row.baseline_carbon_g : null
    };
  }

  function demoDecisions() {
    const ago = [3, 9, 17, 26, 41, 58];
    const samples = [EXAMPLES[1], EXAMPLES[3], EXAMPLES[0], EXAMPLES[4], EXAMPLES[2],
      { category: "Coding", text: "Write a SQL query that returns the 5 customers with the highest total order value in 2025." }];
    return samples.map((ex, i) => {
      const r = routeRequest(analyzePrompt(ex.text, ex.category, "auto"), "eco");
      return { when: `${ago[i]} min ago`, demo: true, prompt: ex.text, category: ex.category, level: r.analysis.level,
        model: r.chosen.name, tier: r.chosen.tier, C: impactOf(r.chosen, r.length).C, saving: r.saving };
    });
  }

  /* ---------------------------------------------------------------
     8. Navigation (hash), barre latérale mobile, modale, toast
     --------------------------------------------------------------- */
  let currentView = "overview";
  function showView(name) {
    if (!VIEW_TITLES[name]) name = "overview";
    currentView = name;
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + name));
    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
    $("#viewTitle").textContent = VIEW_TITLES[name];
    $("#crumbName").textContent = VIEW_TITLES[name];
    document.title = `LABIB — ${VIEW_TITLES[name]}`;
    closeSidebar();
    renderView(name);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  function go(name) { if (location.hash === "#" + name) showView(name); else location.hash = name; }

  function renderView(name) {
    if (name === "overview") loadView(name, () => Promise.all([
      LabibAPI.timeseries(30), LabibAPI.modelUsage(30), LabibAPI.history(8)
    ]), renderOverview);
    if (name === "router") {
      setViewBadges("router", false);
      if (liveMode) checkBackend(true);
    }
    if (name === "guardian") loadGuardian();
    if (name === "analytics") loadAnalytics();
    if (name === "budget") loadBudget();
    if (name === "whatif") renderWhatIf();
    if (name === "settings") loadView(name, () => LabibAPI.catalog(1000), renderSettings);
  }

  function closeSidebar() { $("#sidebar").classList.remove("open"); $("#menuToggle").setAttribute("aria-expanded", "false"); }

  let toastTimer = null;
  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg; t.classList.add("show");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
  }

  const originalBadges = new Map();
  function setViewBadges(view, live, label = "Live data") {
    const root = $("#view-" + view);
    const badges = [$(".topbar-right .badge"), ...$$(".view-intro .badge-demo, .card-head .badge-demo", root)];
    if (view === "whatif") badges.push($("#view-whatif .view-intro .badge"));
    for (const badge of badges) {
      if (badge.id === "routerModeBadge") continue;
      if (!originalBadges.has(badge)) originalBadges.set(badge, badge.textContent);
      badge.textContent = live && view === "budget" && badge.closest(".view-intro") ? label
        : live ? "Live data" : originalBadges.get(badge);
    }
  }

  function showFallback(error) {
    const message = error.unreachable ? "Backend unreachable — showing simulation" : error.message + " — showing simulation";
    if ($("#toast").textContent !== message || !$("#toast").classList.contains("show")) toast(message);
  }

  let viewRequest = 0;
  function loadView(name, request, draw, delay = 0) {
    const version = ++viewRequest;
    const base = LabibAPI.base();
    const current = () => liveMode && currentView === name && version === viewRequest && base === LabibAPI.base();
    if (!liveMode) {
      setViewBadges(name, false);
      draw();
      return;
    }
    const load = async () => {
      if (!current()) return;
      try {
        const data = await request();
        if (current()) {
          const label = draw(data);
          setViewBadges(name, Boolean(data) && label !== false, label);
        }
      } catch (error) {
        if (current()) {
          setViewBadges(name, false);
          draw();
          showFallback(error);
        }
      }
    };
    return delay ? setTimeout(load, delay) : load();
  }

  /* ---------------------------------------------------------------
     9. OVERVIEW
     --------------------------------------------------------------- */
  function kpiCard(label, qty, delta, hero, badge) {
    return `<div class="card kpi ${hero ? "hero-kpi" : ""}">
      <div class="label">${label}${badge || ""}</div>
      <div class="value">${qty.value}<small>${qty.unit}</small></div>
      <div class="delta">${delta}</div></div>`;
  }

  function renderOverview(data) {
    const [timeline, usage, history] = data || [];
    const baseline = timeline?.baseline_model || settings.baseline;
    $("#ovBaselineName").textContent = baseline;
    const { series, total } = timeline ? fromTimeseries(timeline) : aggregate(30);
    const pct = (k) => {
      const b = total["b" + k];
      if (!b || (timeline?.total.baseline_counts && timeline.total.baseline_counts["baseline_" + IMPACT_KEYS[k]] !== total.count)) return "—";
      const saved = (1 - total[k] / b) * 100;
      return `<b>${data && saved < 0 ? "+" + nf(-saved, 0) : "−" + nf(saved, 0)} %</b> vs baseline`;
    };
    const localShare = usage ? usage.local_share_pct : 100 / total.count * TRAFFIC.reduce(
      (a, d) => a + Object.entries(d.perModel).filter(([n]) => modelByName(n).local).reduce((s, [, v]) => s + v.count, 0), 0
    );
    $("#ovKpis").innerHTML =
      kpiCard("Requests processed", { value: nf(total.count), unit: "" }, `<b>${nf(localShare, 0)} %</b> eligible for local execution`, true) +
      kpiCard("Estimated energy", fmtQty("E", total.E, true), pct("E")) +
      kpiCard("Estimated carbon", fmtQty("C", total.C, true), pct("C")) +
      kpiCard("Estimated water", fmtQty("W", total.W, true), pct("W"));

    Charts.line($("#ovLine"), {
      labels: series.map((s) => s.label),
      series: [
        { name: "LABIB", color: "#0993c1", values: series.map((s) => s.C / 1000) },
        { name: `Baseline (${esc(baseline)})`, color: "#a9b0a6", values: series.map((s) => s.bC / 1000), dashed: true }
      ],
      format: (v, axis) => axis ? nf(v, v < 10 ? 1 : 0) + " kg" : nf(v, 2) + " kg CO₂e",
      ariaLabel: "Daily carbon emissions, LABIB versus baseline"
    });

    const shares = usage ? usage.tiers : tierShares(30);
    const sum = Object.values(shares).reduce((a, b) => a + b, 0);
    Charts.donut($("#ovDonut"), {
      items: TIER_ORDER.map((k) => ({ label: TIERS[k].label + (k === "light" ? " (incl. local)" : ""), value: shares[k], color: TIERS[k].color })),
      centerValue: nf(sum ? ((shares.light + shares.medium) / sum) * 100 : 0, 0) + " %", centerLabel: "light + medium"
    });

    renderRecentTable(history?.map(fromHistory));
  }

  function renderRecentTable(backendRows) {
    const rows = backendRows || liveRuns.slice(0, 5).map((r) => ({ ...r, demo: false })).concat(demoDecisions()).slice(0, 8);
    $("#ovTable").innerHTML = `<thead><tr><th>When</th><th>Request</th><th>Category</th><th>Complexity</th><th>Routed to</th><th class="num">CO₂e / req.</th><th class="num">vs baseline</th></tr></thead><tbody>` +
      rows.map((r) => `<tr>
        <td class="small muted">${esc(r.when)} ${r.demo ? '<span class="badge badge-demo">Demo</span>' : '<span class="badge badge-data">Your run</span>'}</td>
        <td class="prompt-cell" title="${esc(r.prompt || "Requête")}">${esc(r.prompt || "Requête")}</td>
        <td>${esc(r.category)}</td>
        <td><span class="cx-${r.level.toLowerCase()}">●</span> ${r.level}</td>
        <td><span class="tier-dot" style="background:${TIERS[r.tier]?.color || "#a9b0a6"}"></span>${esc(r.model)}</td>
        <td class="num">${fmtQty("C", r.C)}</td>
        <td class="num">${r.saving > 0 ? "−" + pctTxt(r.saving) + " %" : "—"}</td></tr>`).join("") + "</tbody>";
  }

  /* ---------------------------------------------------------------
     9b. LABIB — mascotte de statut
     États : idle · thinking · local · datacenter · done · limit
     L'image fournie est animée en CSS (voir styles.css, section LABIB).
     --------------------------------------------------------------- */
  const Labib = (function () {
    let timer = null;
    const stage = () => $("#labibStage");

    /**
     * Change l'état de Labib.
     * info = { model, host, local, saving } selon l'état.
     */
    function set(state, info = {}) {
      const st = stage(); if (!st) return;
      clearTimeout(timer);
      // Relance les animations « une fois » (saut, feuilles) même si l'état ne change pas
      st.dataset.state = "idle"; void st.offsetWidth;
      st.dataset.state = state;
      const dir = state === "local" ? "local" : state === "datacenter" ? "cloud"
        : (state === "done" || state === "limit") && info.model ? (info.local ? "local" : "cloud") : "none";
      st.dataset.dir = dir;

      const where = info.local ? "on your PC" : `in the datacenter${info.host ? " (" + info.host + ")" : ""}`;
      const text = {
        idle: "Ready — waiting for a request",
        thinking: "Analyzing the request…",
        local: `Working locally · ${info.model || ""}`,
        datacenter: `Working in the datacenter · ${info.model || ""}`,
        done: info.model ? `Done · ${info.saving > 0 ? "−" + pctTxt(info.saving) + " % CO₂e" : "answer delivered"}` : "Done",
        limit: "Eco-budget alert — limit reached"
      }[state];
      $("#labibStatus").textContent = text;

      const model = $("#labibModel");
      if (state === "idle") model.innerHTML = "No model selected yet.";
      else if (state === "thinking") model.innerHTML = "Estimating complexity, reply length and the quality bar…";
      else if (state === "limit") model.innerHTML = `Monthly carbon budget would be exceeded${info.model ? " by <b>" + esc(info.model) + "</b>" : ""}. LABIB suggests a lighter model or asks for approval.`;
      else model.innerHTML = `Model: <b>${esc(info.model || "—")}</b> · ${esc(info.tier || "")} tier${info.familyLabel ? " · " + esc(info.familyLabel) : ""} · runs <b>${esc(where)}</b>`;

      $$("#labibPreview .chip").forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.ls === state)));
    }

    /** Enchaînement après un routage : travail (local ou datacenter), puis « terminé » */
    function play(r) {
      const info = { model: r.chosen.name, host: r.chosen.host, local: r.chosen.local, tier: TIERS[r.chosen.tier].label, saving: r.saving };
      set(r.chosen.local ? "local" : "datacenter", info);
      timer = setTimeout(() => set("done", info), 2400);
    }

    function init() {
      const local = modelByName("Llama 3.1 8B"), cloud = modelByName("Grok 3 mini Reasoning (high)");
      const demo = {
        idle: {}, thinking: {},
        local: { model: local.name, local: true, tier: "Light" },
        datacenter: { model: cloud.name, host: cloud.host, local: false, tier: "Reasoning" },
        done: { model: cloud.name, host: cloud.host, local: false, tier: "Reasoning", saving: 1 - impactOf(cloud, 1000).C / impactOf(modelByName("GPT-5 (high)"), 1000).C },
        limit: { model: "GPT-5 (high)", local: false }
      };
      const labels = { idle: "Ready", thinking: "Analyzing", local: "Local", datacenter: "Datacenter", done: "Done", limit: "Budget alert" };
      $("#labibPreview").innerHTML = Object.keys(labels).map((k) => `<button type="button" class="chip" data-ls="${k}" aria-pressed="${k === "idle"}">${labels[k]}</button>`).join("");
      $("#labibPreview").addEventListener("click", (e) => {
        const b = e.target.closest("[data-ls]"); if (!b) return;
        set(b.dataset.ls, demo[b.dataset.ls]);
      });
      set("idle");
    }
    return { set, play, init };
  })();

  /* ---------------------------------------------------------------
     10. SMART ROUTER
     --------------------------------------------------------------- */
  let selectedCategory = "General";

  function initRouter() {
    // Puces de catégorie
    const chips = $("#categoryChips");
    chips.innerHTML = Object.keys(CATEGORIES).map((c) => `<button type="button" class="chip" aria-pressed="${c === selectedCategory}" data-cat="${c}">${c}</button>`).join("");
    chips.addEventListener("click", (e) => {
      const b = e.target.closest("[data-cat]"); if (!b) return;
      selectedCategory = b.dataset.cat;
      $$("[data-cat]", chips).forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    });
    // Exemples
    $("#examples").innerHTML = EXAMPLES.map((ex, i) => `<button type="button" class="example-btn" data-ex="${i}">${ex.label}</button>`).join("");
    $("#examples").addEventListener("click", (e) => {
      const b = e.target.closest("[data-ex]"); if (!b) return;
      const ex = EXAMPLES[Number(b.dataset.ex)];
      $("#promptInput").value = ex.text; updateCount();
      selectedCategory = ex.category;
      $$("[data-cat]").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.cat === ex.category)));
      $("#promptInput").focus();
    });
    const updateCount = () => ($("#charCount").textContent = nf($("#promptInput").value.length));
    $("#promptInput").addEventListener("input", updateCount);
    $("#priorityRouter").value = settings.priority;

    $("#clearBtn").addEventListener("click", () => {
      liveRouteVersion++;
      $("#promptInput").value = ""; updateCount(); $("#formMsg").textContent = "";
      $("#routerResult").innerHTML = ""; $("#routerResult").hidden = true; Labib.set("idle"); $("#promptInput").focus();
    });
    $("#routerForm").addEventListener("submit", (e) => {
      e.preventDefault();
      if ($("#routeBtn").disabled) return;
      const text = $("#promptInput").value.trim();
      if (text.length < 8) { $("#formMsg").textContent = "Please write a request of at least a few words (or pick an example)."; $("#promptInput").focus(); return; }
      if (text.length > 20000) { $("#formMsg").textContent = "Le texte est limité à 20 000 caractères."; return; }
      $("#formMsg").textContent = "";
      if (liveMode) runLive(text); else runRouting(text);
    });
  }

  function emptyRouterState() {
    return `<div class="empty"><div><img src="assets/labib.png" alt=""><h3>Ready when you are</h3>
      <p>Write a request or pick an example, choose a category, then press <b>Analyze &amp; Route</b>.</p></div></div>`;
  }

  /** Animation de chargement en 3 étapes, puis affichage du résultat */
  function runRouting(text) {
    const btn = $("#routeBtn");
    btn.disabled = true;
    const a = analyzePrompt(text, selectedCategory, $("#lengthRouter").value);
    const r = routeRequest(a, $("#priorityRouter").value);
    const values = impactOf(r.chosen, r.length);
    LabibFootprint.finish(LabibFootprint.start(), {
      energy_wh: values.E, carbon_g: values.C, water_ml: values.W, model_variant: r.chosen.name, simulated: true
    });
    Labib.set("thinking");
    const steps = ["Reading the request", "Estimating complexity & reply length", "Matching models against the quality bar"];
    const box = $("#routerResult");
    box.hidden = false;
    box.innerHTML = `<div class="loader">${steps.map((s, i) => `<div class="loader-step" data-step="${i}"><span class="dot"></span>${s}</div>`).join("")}</div>`;
    const fast = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let i = 0;
    const tick = () => {
      $$(".loader-step", box).forEach((el, k) => { el.classList.toggle("done", k < i); el.classList.toggle("doing", k === i); });
      if (i < steps.length) { i++; setTimeout(tick, fast ? 0 : 480); }
      else {
        lastRun = { ...r, analysis: { ...a, text: "Dernière requête", noise: (hash(text) - 0.5) * 12 } };
        liveRuns.unshift({ when: "just now", category: a.category, level: a.level, model: r.chosen.name, tier: r.chosen.tier, C: values.C, saving: r.saving });
        liveRuns = liveRuns.slice(0, 10).map((x, k) => (k === 0 ? x : { ...x, when: x.when === "just now" ? "earlier" : x.when }));
        store.set("runs", liveRuns);
        renderRouterResult(r);
        Labib.play(r);
        btn.disabled = false;
      }
    };
    tick();
  }

  function renderRouterResult(r) {
    const a = r.analysis, c = r.chosen, s = r.strong, L = r.length;
    const ci = impactOf(c, L), si = impactOf(s, L);
    const tier = TIERS[c.tier];
    const lenLabel = { 300: "Short · ~300 tokens", 1000: "Medium · ~1,000", 1500: "Long · ~1,500", 2000: "Extra long · ~2,000" }[L];

    const cmp = (kind, label, a1, b1, fmt) => {
      const max = Math.max(a1, b1);
      return `<div class="cmp-row"><div class="name">${label}</div><div class="cmp-bars">
        <div class="cmp-bar"><div class="track"><div class="fill" data-w="${(a1 / max) * 100}" style="background:${tier.color}"></div></div><div class="val">${fmt(a1)}</div></div>
        <div class="cmp-bar"><div class="track"><div class="fill" data-w="${(b1 / max) * 100}" style="background:#a9b0a6"></div></div><div class="val">${fmt(b1)}</div></div>
      </div></div>`;
    };

    const altRows = r.alternatives.map((m) => {
      const im = impactOf(m, L);
      return `<tr><td><span class="tier-dot" style="background:${TIERS[m.tier].color}"></span>${esc(m.name)}${m.local ? ' <span class="badge badge-plain badge-ok">local</span>' : ""}</td>
        <td>${TIERS[m.tier].label}</td><td class="num">${m[a.metric] ?? "—"}</td><td class="num">${fmtQty("E", im.E)}</td>
        <td class="num">${fmtQty("C", im.C)}</td><td class="num">${fmtQty("W", im.W)}</td><td class="num">${nf(latencyOf(m, L), 1)} s</td></tr>`;
    }).join("");

    const estNote = ci.est || si.est ? " Values marked as derived were scaled from the 1,000-token median (the model was not measured at this length)." : "";

    $("#routerResult").innerHTML = `
      <div class="analysis-strip">
        <div class="mini"><div class="k">Category</div><div class="v">${esc(a.category)}</div></div>
        <div class="mini"><div class="k">Complexity</div><div class="v cx-${a.level.toLowerCase()}">${a.level} · ${a.score}/100</div><div class="meter"><i style="width:0" data-w="${a.score}"></i></div></div>
        <div class="mini"><div class="k">Reply length</div><div class="v">${lenLabel}</div></div>
        <div class="mini"><div class="k">Quality bar</div><div class="v">${a.level === "Low" ? "Fast model" : "≥ " + a.required}</div><div class="hint">${a.level === "Low" ? "no benchmark minimum" : METRIC_LABEL[a.metric].split(" (")[0]}</div></div>
      </div>
      <p class="small muted" style="margin:-.4rem 0 1rem">Signals: ${a.signals.map(esc).join(" · ")}</p>

      <div class="reco">
        <div class="tier-ico" style="background:${tier.color}">${tier.short}</div>
        <div><div class="small muted">Recommended model</div><h3>${esc(c.name)}</h3>
          <div class="meta">${tier.label} tier · ${esc(c.company)} · ${c.local ? "runs locally" : "hosted on " + esc(c.host)}</div></div>
        <span class="badge ${c.local ? "badge-ok" : "badge-data"}">${c.local ? "Local" : "Datacenter"}</span>
      </div>

      ${r.saving > 0.005 ? `<div class="saving-banner"><span class="pct">−${pctTxt(r.saving)} %</span><span>estimated CO₂e for this request compared with ${esc(s.name)}<br><span class="small" style="font-weight:500">${fmtQty("C", ci.C)} instead of ${fmtQty("C", si.C)}</span></span></div>` : ""}

      <h4 style="font-size:.95rem;margin:.2rem 0 .6rem">Why this model?</h4>
      <ul class="why">${r.reasons.map((x) => `<li><span>${x}</span></li>`).join("")}</ul>

      <div class="route-diagram">${routeDiagram(c, a)}</div>

      <h4 style="font-size:.95rem;margin:.2rem 0 .5rem">Recommended vs stronger alternative</h4>
      <div class="cmp-legend"><span><i style="background:${tier.color}"></i>${esc(c.name)}</span><span><i style="background:#a9b0a6"></i>${esc(s.name)}</span></div>
      <div class="compare">
        ${cmp("E", "Energy", ci.E, si.E, (v) => fmtQty("E", v))}
        ${cmp("C", "Carbon", ci.C, si.C, (v) => fmtQty("C", v))}
        ${cmp("W", "Water", ci.W, si.W, (v) => fmtQty("W", v))}
        ${cmp("T", "Latency", latencyOf(c, L), latencyOf(s, L), (v) => nf(v, 1) + " s")}
      </div>

      <h4 style="font-size:.95rem;margin:1rem 0 .4rem">Alternatives that also clear the bar</h4>
      ${r.alternatives.length ? `<div class="table-wrap"><table><thead><tr><th>Model</th><th>Tier</th><th class="num">${a.metric === "code" ? "Code" : a.metric === "sci" ? "GPQA" : "IFBench"}</th><th class="num">Energy</th><th class="num">CO₂e</th><th class="num">Water</th><th class="num">Time</th></tr></thead><tbody>${altRows}</tbody></table></div>`
        : `<p class="muted small">No other model clears this bar — the recommendation is the only option.</p>`}

      <div style="display:flex;gap:.6rem;flex-wrap:wrap;margin-top:1.2rem">
        <button class="btn btn-accent" type="button" id="toGuardian">Check with Quality Guardian</button>
        <button class="btn btn-ghost" type="button" id="routeAnother">Route another request</button>
      </div>
      ${settings.sources ? `<p class="disclaimer"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>
        Demonstration: no LLM was called. Impacts are medians from the MindShift 3.0 dataset (Sep 2025 – May 2026) for a reply of this length; benchmark scores come from the same dataset.${estNote}</p>` : ""}`;

    // Animation des barres
    requestAnimationFrame(() => $$("#routerResult [data-w]").forEach((el) => (el.style.width = Math.max(2, Number(el.dataset.w)) + "%")));
    $("#toGuardian").addEventListener("click", () => { guardianScenario = "last"; go("guardian"); });
    $("#routeAnother").addEventListener("click", () => { window.scrollTo({ top: 0, behavior: "smooth" }); setTimeout(() => $("#promptInput").focus({ preventScroll: true }), 400); });
  }

  /** Schéma SVG : prompt → analyse → 4 niveaux, le niveau choisi est mis en évidence */
  function routeDiagram(chosen, a) {
    const ys = { light: 30, medium: 80, reasoning: 130, powerful: 180 };
    const tierBoxes = TIER_ORDER.map((k) => {
      const on = k === chosen.tier;
      return `<g opacity="${on ? 1 : 0.55}">
        <rect x="430" y="${ys[k] - 18}" width="150" height="36" rx="10" fill="#fff" stroke="${TIERS[k].color}" stroke-width="${on ? 2.5 : 1}"/>
        <circle cx="448" cy="${ys[k]}" r="5" fill="${TIERS[k].color}"/>
        <text x="460" y="${ys[k] + 4}" font-size="12" font-weight="${on ? 700 : 500}" fill="#1f2a22">${TIERS[k].label}${k === "light" ? " · local" : ""}</text>
      </g>
      <path d="M300 105 C 360 105, 370 ${ys[k]}, 430 ${ys[k]}" fill="none" stroke="${on ? TIERS[k].color : "#e7e2d8"}" stroke-width="${on ? 3 : 1.5}" ${on ? 'class="flow-active"' : ""}/>`;
    }).join("");
    return `<svg viewBox="0 0 600 210" role="img" aria-label="Routing decision: ${esc(chosen.name)} in the ${TIERS[chosen.tier].label} tier" font-family="Segoe UI, system-ui, sans-serif">
      <rect x="10" y="80" width="120" height="50" rx="12" fill="#fdf9f3" stroke="#e7e2d8"/>
      <text x="70" y="102" font-size="11" text-anchor="middle" fill="#7a857d" font-weight="700">REQUEST</text>
      <text x="70" y="119" font-size="11.5" text-anchor="middle" fill="#1f2a22">${a.words} words</text>
      <path d="M130 105 L 180 105" stroke="#1f2a22" stroke-width="2" class="flow-active"/>
      <rect x="180" y="75" width="120" height="60" rx="14" fill="#1f2a22"/>
      <text x="240" y="100" font-size="11" text-anchor="middle" fill="#f7c799" font-weight="700">ANALYSIS</text>
      <text x="240" y="119" font-size="11.5" text-anchor="middle" fill="#fff">${a.level} complexity</text>
      ${tierBoxes}
      <text x="430" y="205" font-size="10.5" fill="#4c5a50">→ ${esc(chosen.name)}</text>
    </svg>`;
  }

  /* ---------------------------------------------------------------
     10b. MODE « LIVE BACKEND » : appel réel de l'API LABIB (FastAPI)
     Le backend analyse le prompt, choisit local (Ollama / FreeToken) ou
     datacenter (API cloud), exécute le LLM, contrôle la réponse et
     renvoie l'impact avec sa source (mesure GPU, dataset ou approximation).
     --------------------------------------------------------------- */
  let liveMode = store.get("liveMode", false);
  let liveRouteVersion = 0;
  const TASK_OF = { General: "general", Coding: "coding", Summarization: "summarization", Translation: "translation", Reasoning: "reasoning" };
  const SOURCE_LABEL = {
    measured_gpu: "Measured on your GPU", dataset_profile: "Dataset median (datacenter)",
    dataset_proxy: "Proxy: same model in the dataset", cluster_proxy: "Estimation à partir de la famille la plus sobre"
  };

  function syncModeControls() {
    const mode = liveMode ? "live" : "sim";
    $$("#modeSeg [data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    markRouterMode(false);
    if (!liveMode) {
      const b = $("#backendBadge");
      b.className = "badge"; b.textContent = "Simulation (dataset values, no LLM call)";
    }
  }

  function markRouterMode(connected) {
    const mb = $("#routerModeBadge");
    mb.className = connected ? "badge badge-data" : "badge badge-demo";
    mb.textContent = connected ? "Live data" : "Simulation — no LLM API is called";
  }

  function setMode(mode) {
    const next = mode === "live";
    if (liveMode !== next) {
      liveRouteVersion++;
      $("#routerResult").hidden = true;
      Labib.set("idle");
    }
    liveMode = next;
    store.set("liveMode", liveMode);
    syncModeControls();
    renderView(currentView);
  }

  let healthVersion = 0;
  async function checkBackend(forRouter = false) {
    const version = ++healthVersion, base = LabibAPI.base();
    const current = () => version === healthVersion && base === LabibAPI.base() && (!forRouter || liveMode);
    const badge = $("#backendBadge");
    badge.className = "badge"; badge.textContent = "Backend: checking…";
    try {
      const h = await LabibAPI.health();
      if (!current()) return h;
      const local = h.local_engine === "freetoken" ? h.freetoken_available : h.ollama_available;
      badge.className = "badge badge-ok";
      badge.textContent = `Backend online · ${h.local_engine} ${local ? "✓" : "✗"} · cloud ${h.cloud_configured ? "✓" : "✗"} · GPU meter ${h.gpu_measurement ? "✓" : "✗"}`;
      if (forRouter) {
        markRouterMode(true);
        if (currentView === "router") setViewBadges("router", true);
      }
      return h;
    } catch (e) {
      if (!current()) return null;
      badge.className = "badge badge-crit";
      badge.textContent = "Backend offline — start it or switch to Simulation";
      if (forRouter) {
        markRouterMode(false);
        if (currentView === "router") { setViewBadges("router", false); showFallback(e); }
      }
      return null;
    }
  }

  function initLive() {
    $("#modeSeg").addEventListener("click", (e) => { const b = e.target.closest("[data-mode]"); if (b) setMode(b.dataset.mode); });
    syncModeControls();
  }

  function estimateForRoute(text, routing) {
    const variant = routing?.catalog_variant || routing?.model;
    return variant ? LabibAPI.estimate(text, variant).catch(() => null) : Promise.resolve(null);
  }

  async function completedFootprint(text, response, initial) {
    const routing = response.routing;
    const impact = response.environmental_impact;
    const reference = impact ? { ...impact, model_variant: routing.catalog_variant, cluster: routing.family,
      retried: routing.fallback_used } : null;
    if (!routing.fallback_used) return (await (initial || estimateForRoute(text, routing))) || reference;

    const [first, retry] = await Promise.all([
      initial || estimateForRoute(text, routing.first_attempt), estimateForRoute(text, routing)
    ]);
    if (!first || !retry) return retry && reference ? { ...reference, cluster: retry.cluster } : reference;
    return {
      ...retry, intervalle: null, retried: true,
      energy_wh: first.energy_wh + retry.energy_wh, water_ml: first.water_ml + retry.water_ml,
      carbon_g: first.carbon_g + retry.carbon_g, extrapolated: first.extrapolated || retry.extrapolated
    };
  }

  async function runLive(text) {
    const btn = $("#routeBtn"), box = $("#routerResult");
    const version = ++liveRouteVersion, base = LabibAPI.base();
    const current = () => liveMode && version === liveRouteVersion && base === LabibAPI.base();
    const footprint = LabibFootprint.start();
    let fallback = false;
    btn.disabled = true; box.hidden = false;
    Labib.set("thinking");
    box.innerHTML = `<div class="loader">
      <div class="loader-step done"><span class="dot"></span>Request sent to the LABIB backend</div>
      <div class="loader-step doing"><span class="dot"></span>Analyzing, routing and running the model — a real LLM call can take a while</div></div>`;
    const payload = {
      prompt: text, task_type: TASK_OF[selectedCategory] || "auto", priority: $("#priorityRouter").value,
      reply_length: $("#lengthRouter").value, execution_preference: "auto"
    };
    try {
      const resp = await LabibAPI.route(payload, (routing) => {
        if (current()) LabibFootprint.preview(footprint, estimateForRoute(text, routing));
      });
      if (!current()) { LabibFootprint.cancel(footprint); return; }
      renderLiveResult(resp);
      markRouterMode(true);
      if (currentView === "router") setViewBadges("router", true);
      const ro = resp.routing || {};
      const saving = resp.savings_vs_baseline_pct ? resp.savings_vs_baseline_pct.carbon_g / 100 : 0;
      const info = { model: ro.model || "—", host: ro.engine === "cloud" ? (ro.host || "cloud") : ro.engine,
        local: ro.execution_mode === "local", tier: TIERS[ro.tier]?.label, familyLabel: ro.family?.nom, saving };
      if (ro.execution_mode === "local" || ro.execution_mode === "cloud") {
        Labib.set(ro.execution_mode === "local" ? "local" : "datacenter", info);
        setTimeout(() => { if (current()) Labib.set("done", info); }, 1800);
      } else Labib.set("idle");
      if (resp.executed) {
        LabibFootprint.finish(footprint, completedFootprint(text, resp, footprint.initial));
        lastLiveRun = { base, response: {
          routing: ro, quality_guardian: resp.quality_guardian,
          environmental_impact: resp.environmental_impact, baseline: resp.baseline
        } };
        store.set("lastLiveRun", lastLiveRun);
        guardianScenario = "last";
        if (currentView === "guardian" || currentView === "overview" || currentView === "analytics" || currentView === "budget") renderView(currentView);
        liveRuns.unshift({ when: "just now", category: titleCase(resp.analysis.task_type), level: titleCase(resp.analysis.complexity),
          model: ro.model, tier: ro.tier,
          C: resp.environmental_impact.carbon_g, saving });
        liveRuns = liveRuns.slice(0, 10); store.set("runs", liveRuns);
      } else LabibFootprint.cancel(footprint);
    } catch (e) {
      LabibFootprint.cancel(footprint);
      if (!current()) return;
      markRouterMode(false);
      if (currentView === "router") setViewBadges("router", false);
      showFallback(e);
      fallback = true;
      runRouting(text);
    } finally {
      if (!fallback) btn.disabled = false;
    }
  }

  function readableRouteReason(reason, names) {
    const groups = (reason.match(/\bC[1-4]\b/g) || []).map((id) => names[id] || id);
    if (reason.startsWith("Allowed clusters for this complexity:")) return `Familles envisagées · ${groups.join(", ")}`;
    if (reason.startsWith("Cluster search widened")) return `La recherche a été élargie à la famille « ${groups[0]} ».`;
    if (reason.startsWith("Classified the local measurement as")) {
      return `Les mesures rapprochent le modèle local de la famille « ${groups[0]} ».`;
    }
    if (reason === "The trained clustering export is unavailable for measurement classification.") {
      return "La famille du modèle local reste indéterminée à partir des mesures.";
    }
    return reason.replace(/\bC[1-4]\b/g, (id) => names[id] || id);
  }

  function renderLiveResult(r) {
    const a = r.analysis, ro = r.routing || {}, env = r.environmental_impact, base = r.baseline, d = r.decision || {};
    const local = ro.execution_mode === "local";
    const level = a.complexity[0].toUpperCase() + a.complexity.slice(1);
    const sav = r.savings_vs_baseline_pct;
    const src = env ? env.source.split("+")[0] : "";
    const sourceLabel = env ? env.source.split("+").map((key) => SOURCE_LABEL[key] || key).join(" + ") : "";
    const qg = r.quality_guardian;
    const familyNames = d.family_names || {};
    const altRows = (d.alternatives || []).map((m) => `<tr><td>${esc(m.variant)}</td><td>${esc(m.host)}</td><td>${esc(familyNames[m.cluster_id] || "Non classé")}</td>
      <td class="num">${m.score ?? "—"}</td><td class="num">${fmtQty("E", m.energy_wh)}</td><td class="num">${fmtQty("C", m.carbon_g)}</td><td class="num">${fmtQty("W", m.water_ml)}</td></tr>`).join("");

    $("#routerResult").innerHTML = `
      <div class="analysis-strip">
        <div class="mini"><div class="k">Task</div><div class="v">${esc(a.task_type)}</div></div>
        <div class="mini"><div class="k">Complexity</div><div class="v cx-${a.complexity}">${level} · ${a.complexity_score}/100</div><div class="meter"><i style="width:${a.complexity_score}%"></i></div></div>
        <div class="mini"><div class="k">Reply length</div><div class="v">~${nf(a.expected_tokens)} tokens</div></div>
        <div class="mini"><div class="k">Quality bar</div><div class="v">${a.complexity === "low" ? "Fast model" : "≥ " + a.required_score}</div><div class="hint">${a.complexity === "low" ? "no benchmark minimum" : esc(a.quality_metric.split(" (")[0])}</div></div>
      </div>
      <p class="small muted" style="margin:-.4rem 0 1rem">Signals: ${a.signals.map(esc).join(" · ")}</p>

      ${ro.execution_mode === "none" ? `<div class="alert warn">No engine available (start Ollama / FreeToken or add a cloud API key). Decision only — best option in the catalogue: <b>${esc(d.ideal_model ? d.ideal_model.variant : "—")}</b>.</div>` : `
      <div class="reco">
        <div class="tier-ico" style="background:${local ? "#617b40" : "#0993c1"}">${local ? "L" : "C"}</div>
        <div><div class="small muted">Executed with</div><h3>${esc(ro.model)}${ro.reasoning_effort ? ` <span class="small muted">(effort: ${esc(ro.reasoning_effort)})</span>` : ""}</h3>
          <div class="meta">Dataset profile: ${esc(ro.catalog_variant)} · ${esc(ro.family?.nom || "Non classé")} · engine ${esc(ro.engine)}${ro.fallback_used ? " · <b>escalated</b>" : ""}</div></div>
        <span class="badge ${local ? "badge-ok" : "badge-data"}">${local ? "Local" : "Datacenter"}</span>
      </div>`}

      ${sav && sav.carbon_g > 0 ? `<div class="saving-banner"><span class="pct">−${pctTxt(sav.carbon_g / 100)} %</span><span>estimated CO₂e compared with ${esc(base.model)}<br><span class="small" style="font-weight:500">${fmtQty("C", env.carbon_g)} instead of ${fmtQty("C", base.carbon_g)}</span></span></div>` : ""}

      <h4 style="font-size:.95rem;margin:.2rem 0 .6rem">Why this route?</h4>
      <ul class="why">${(d.reasons || []).map((x) => `<li><span>${esc(readableRouteReason(x, familyNames))}</span></li>`).join("")}</ul>

      ${r.executed ? `<h4 style="font-size:.95rem;margin:1rem 0 .5rem">Answer <span class="small muted">· ${nf(r.latency_ms / 1000, 1)} s${r.completion_tokens ? " · " + nf(r.completion_tokens) + " tokens" : ""}</span></h4>
      <div class="answer-box">${esc(r.answer || "")}</div>
      <h4 style="font-size:.95rem;margin:.2rem 0 .3rem">Quality Guardian <span class="badge ${qg.passed ? "badge-ok" : "badge-warn"}">${qg.passed ? "passed" : "needs escalation"} · ${qg.score}</span></h4>
      <div class="checks">${Object.entries(qg.checks).map(([k, v]) => `<span class="badge ${v ? "badge-ok" : "badge-crit"} badge-plain">${v ? "✓" : "✗"} ${esc(k.replace(/_/g, " "))}</span>`).join("")}</div>` : ""}

      ${env ? `<h4 style="font-size:.95rem;margin:.6rem 0 .5rem">Environmental impact <span class="source-tag ${src === "measured_gpu" ? "measured" : ""}">${esc(sourceLabel)}</span></h4>
      <div class="cmp-legend"><span><i style="background:${local ? "#617b40" : "#0993c1"}"></i>This request</span><span><i style="background:#a9b0a6"></i>${esc(base ? base.model : "baseline")}</span>${env.same_model_in_datacenter ? `<span><i style="background:#c98a4b"></i>Same model in a datacenter (dataset)</span>` : ""}</div>
      <div class="compare">${["E", "C", "W"].map((k) => {
        const key = { E: "energy_wh", C: "carbon_g", W: "water_ml" }[k];
        const vals = [env[key], base ? base[key] : 0, env.same_model_in_datacenter ? env.same_model_in_datacenter[key] : null].filter((v) => v != null);
        const max = Math.max(...vals) || 1;
        const bar = (v, c, label) => v == null ? "" : `<div class="cmp-bar"><div class="track"><div class="fill" style="width:${Math.max(1.5, v / max * 100)}%;background:${c}"></div></div><div class="val">${label ? label + " · " : ""}${fmtQty(k, v)}</div></div>`;
        return `<div class="cmp-row"><div class="name">${METRIC_NAME[k]}</div><div class="cmp-bars">${bar(env[key], local ? "#617b40" : "#0993c1")}${bar(base ? base[key] : null, "#a9b0a6")}${env.same_model_in_datacenter ? bar(env.same_model_in_datacenter[key], "#c98a4b") : ""}</div></div>`;
      }).join("")}</div>
      <p class="disclaimer"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>${esc(env.warning || "")}</p>` : ""}

      ${altRows ? `<h4 style="font-size:.95rem;margin:1rem 0 .4rem">Other models that clear the bar (catalogue)</h4>
      <div class="table-wrap"><table><thead><tr><th>Model</th><th>Host</th><th>Famille</th><th class="num">Score</th><th class="num">Energy</th><th class="num">CO₂e</th><th class="num">Water</th></tr></thead><tbody>${altRows}</tbody></table></div>` : ""}
      <p class="disclaimer"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>
        Live result from the LABIB backend (${esc(LabibAPI.base())}). Model profiles come from the reference catalogue.</p>`;
  }

  /* ---------------------------------------------------------------
     11. QUALITY GUARDIAN
     --------------------------------------------------------------- */
  let guardianScenario = liveMode && lastLiveRun?.base === LabibAPI.base() ? "last" : "simple";
  const GUARDIAN_CASES = {
    simple: { label: "Simple summary", category: "Summarization", text: EXAMPLES[1].text, priority: "eco" },
    strict: { label: "Strict instructions (escalates)", category: "General", text: "Write a formal complaint letter to our internet provider. Follow every constraint: exactly 3 paragraphs, under 180 words, mention contract number AB-2291, compare the promised and the measured speed, explain the business impact, propose a resolution strategy, and end with a polite deadline.", priority: "eco" },
    proof: { label: "Mathematical proof", category: "Reasoning", text: EXAMPLES[4].text, priority: "eco" }
  };

  /** Petit hachage déterministe : même prompt → même « bruit » simulé */
  function hash(str) { let h = 2166136261; for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return (h >>> 0) / 4294967296; }

  /** Score de qualité SIMULÉ : score du benchmark (en % du meilleur) − pénalité de complexité ± bruit */
  function simulatedQuality(model, a, noise) {
    const penalty = { Low: 0, Medium: 10, High: 18 }[a.level];
    const base = a.level === "Low" ? 86 : (100 * (model[a.metric] || 0)) / a.best;
    return Math.max(0, Math.min(100, Math.round(base - penalty + noise)));
  }

  function guardianRun() {
    let r;
    if (guardianScenario === "last" && lastRun) r = lastRun;
    else {
      const cs = GUARDIAN_CASES[guardianScenario] || GUARDIAN_CASES.simple;
      r = routeRequest(analyzePrompt(cs.text, cs.category, "auto"), cs.priority);
    }
    const a = r.analysis;
    const noise = a.noise ?? (hash(a.text) - 0.5) * 12;       // entre −6 et +6
    const first = simulatedQuality(r.chosen, a, noise);
    const threshold = settings.threshold;
    const pass = first >= threshold;
    let escalated = null, second = null;
    if (!pass) {
      // Modèle le plus sobre dont le score ATTENDU dépasse le seuil avec une marge de 2 points
      const L = r.length;
      const cands = MODELS.filter((m) => m.name !== r.chosen.name && m[a.metric] != null && simulatedQuality(m, a.level === "Low" ? { ...a, level: "Medium" } : a, 0) >= threshold + 2)
        .filter((m) => settings.local === "allow" || !m.local)
        .sort((x, y) => impactOf(x, L).C - impactOf(y, L).C);
      escalated = cands[0] || modelByName("GPT-5 (high)");
      second = Math.min(100, simulatedQuality(escalated, a.level === "Low" ? { ...a, level: "Medium" } : a, Math.abs(noise) / 2));
    }
    return { r, first, threshold, pass, escalated, second };
  }

  function guardianFromRoute(run) {
    const { response } = run;
    const q = response.quality_guardian, routing = response.routing;
    const attempt = routing.first_attempt;
    const first = attempt?.quality || q;
    return {
      live: true, r: { analysis: { text: "Dernière requête" }, chosen: { name: attempt?.model || routing.model, tier: attempt?.tier || routing.tier },
        strong: response.baseline ? { name: response.baseline.model } : null },
      first: Math.round(first.score * 100), pass: first.passed, threshold: q.threshold * 100,
      score: Math.round(q.score * 100), passed: q.passed, checks: q.checks,
      escalated: routing.fallback_used ? { name: routing.model } : null,
      second: routing.fallback_used ? Math.round(q.score * 100) : null,
      path: quantities(response.environmental_impact), direct: response.baseline ? quantities(response.baseline) : null
    };
  }

  function loadGuardian() {
    return loadView("guardian", async () => {
      await LabibAPI.health();
      return { run: lastLiveRun?.base === LabibAPI.base() ? lastLiveRun : null };
    }, renderGuardian);
  }

  function gaugeSVG(score, threshold, ok) {
    const ang = (v) => Math.PI * (1 - v / 100);
    const pt = (v, rad) => `${110 + rad * Math.cos(ang(v))},${110 - rad * Math.sin(ang(v))}`;
    const arc = (v0, v1, color, w) => `<path d="M${pt(v0, 90)} A90,90 0 0 1 ${pt(v1, 90)}" stroke="${color}" stroke-width="${w}" fill="none" stroke-linecap="round"/>`;
    return `<svg viewBox="0 0 220 125" aria-hidden="true">
      ${arc(0, 100, "#f0ebe2", 16)}
      ${arc(0, Math.max(1, score), ok ? "#2e8540" : "#c0392b", 16)}
      <line x1="${pt(threshold, 72).split(",")[0]}" y1="${pt(threshold, 72).split(",")[1]}" x2="${pt(threshold, 106).split(",")[0]}" y2="${pt(threshold, 106).split(",")[1]}" stroke="#1f2a22" stroke-width="2.5"/>
      <text x="${pt(threshold, 118).split(",")[0]}" y="${Number(pt(threshold, 118).split(",")[1]) + 2}" font-size="10" text-anchor="middle" fill="#4c5a50">${threshold}</text>
    </svg><div class="g-val"><div><b>${score}</b><span class="small muted">quality score</span></div></div>`;
  }

  function renderGuardian(data) {
    const sc = $("#guardianScenarios");
    const available = data ? data.run : lastRun;
    const opts = [["last", available ? "My last router run" : "My last router run (none yet)"], ...Object.entries(GUARDIAN_CASES).map(([k, v]) => [k, v.label])];
    if (guardianScenario === "last" && !available) guardianScenario = "simple";
    sc.innerHTML = opts.map(([k, l]) => `<button type="button" class="chip" data-gs="${k}" aria-pressed="${k === guardianScenario}" ${k === "last" && !available ? "disabled" : ""}>${l}</button>`).join("");

    const g = data?.run && guardianScenario === "last" ? guardianFromRoute(data.run) : guardianRun();
    const r = g.r, a = r.analysis, L = r.length;
    const score = g.live ? g.score : g.first, passed = g.live ? g.passed : g.pass;
    const checks = g.live ? Object.entries(g.checks).map(([k, v]) => (v ? "✓ " : "✗ ") + esc(k.replace(/_/g, " "))).join(" · ") : "";
    const choice = g.escalated ? "Escalate to " + esc(g.escalated.name) : g.pass ? "Deliver the answer" : "Escalation needed";
    $("#gSubtitle").textContent = `“${a.text.slice(0, 80)}${a.text.length > 80 ? "…" : ""}”`;
    $("#gStatus").innerHTML = passed ? '<span class="badge badge-ok">Verified</span>' : '<span class="badge badge-warn">Escalation needed</span>';
    $("#gGauge").innerHTML = gaugeSVG(score, g.threshold, passed);
    $("#gDetails").innerHTML = `
      <div class="grid" style="gap:.6rem">
        <div class="mini"><div class="k">First model</div><div class="v">${esc(r.chosen.name)}</div></div>
        <div class="mini"><div class="k">Quality threshold</div><div class="v">${g.threshold} / 100</div><div class="hint">${g.live ? "" : "set in Settings"}</div></div>
        <div class="mini"><div class="k">Verification</div><div class="v ${passed ? "cx-low" : "cx-high"}">${passed ? "Meets the bar" : "Below the bar (" + score + " < " + g.threshold + ")"}${checks ? " · " + checks : ""}</div></div>
        <div class="mini"><div class="k">Decision</div><div class="v">${choice}</div>${g.escalated ? `<div class="hint">${g.live ? "re-check" : "simulated re-check"}: ${g.second}/100</div>` : ""}</div>
      </div>`;

    // Coûts : chemin LABIB (avec éventuelle escalade) vs aller directement au modèle fort
    const strong = r.strong;
    const path = g.live ? g.path : { C: impactOf(r.chosen, L).C + (g.escalated ? impactOf(g.escalated, L).C : 0) };
    const direct = g.live ? g.direct : impactOf(strong, L);
    const items = [{ label: "LABIB path", sub: g.escalated ? "2 calls (with escalation)" : "1 call", value: path.C, color: "#0993c1" }];
    if (direct) items.push({ label: "Straight to strong", sub: esc(strong.name), value: direct.C, color: "#a9b0a6" });
    Charts.hbars($("#gCost"), {
      items,
      format: (v) => fmtQty("C", v)
    });
    if (direct?.C) {
      const diff = 1 - path.C / direct.C;
      $("#gCost").insertAdjacentHTML("beforeend", `<p class="small" style="margin-top:.6rem">${diff > 0
        ? `Even ${g.escalated ? "with the escalation, " : ""}this path emits <b>${nf(diff * 100, 0)} % less</b> CO₂e than sending the request straight to ${esc(strong.name)}.`
        : `Here ${g.live && !g.escalated ? "the path" : "the escalation"} costs <b>${nf(-diff * 100, 0)} % more</b> than going straight to ${esc(strong.name)}${g.live ? "." : " — the Guardian learns from such cases to route similar requests higher next time."}`}</p>`);
    }

    // Flux d'escalade
    const steps = [
      { t: "Route", d: `${esc(r.chosen.name)} (${TIERS[r.chosen.tier]?.label || "—"})`, cls: "on" },
      { t: "Check", d: `Score ${g.first} vs threshold ${g.threshold}`, cls: g.pass ? "pass" : "fail" },
      { t: "Escalate", d: g.escalated ? `Re-run on ${esc(g.escalated.name)} → ${g.second}/100` : g.pass ? "Not needed — skipped" : "Escalation needed", cls: g.escalated ? "on" : "skip" },
      { t: "Deliver", d: g.live && !passed ? "Below the bar" : g.escalated ? "Answer from the stronger model" : "Answer from the light path", cls: g.live && !passed ? "fail" : "pass" }
    ];
    $("#gFlow").innerHTML = steps.map((s, i) => `<div class="esc-step ${s.cls}"><div class="n">${i + 1}</div><b>${s.t}</b><span class="muted">${s.d}</span></div>`).join("");
    return Boolean(g.live);
  }

  /* ---------------------------------------------------------------
     12. IMPACT ANALYTICS
     --------------------------------------------------------------- */
  const an = { range: 30, model: "all", liveModel: "all", metric: "C", showingLive: false };

  function updateModelFilter(names, model) {
    const sel = $("#modelFilter");
    sel.innerHTML = `<option value="all">All models</option>` + names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
    sel.value = model;
  }

  function initAnalytics() {
    const sel = $("#modelFilter");
    updateModelFilter(Object.keys(DEMO_MIX), an.model);
    sel.addEventListener("change", () => {
      if (an.showingLive) an.liveModel = sel.value;
      else an.model = sel.value;
      loadAnalytics();
    });
    $("#rangeSeg").addEventListener("click", (e) => {
      const b = e.target.closest("[data-range]"); if (!b) return;
      an.range = Number(b.dataset.range);
      $$("[data-range]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      loadAnalytics();
    });
    $("#metricSeg").addEventListener("click", (e) => {
      const b = e.target.closest("[data-metric]"); if (!b) return;
      an.metric = b.dataset.metric;
      $$("[data-metric]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      loadAnalytics();
    });
  }

  function loadAnalytics() {
    const range = an.range, requestedModel = an.liveModel;
    return loadView("analytics", async () => {
      let [timeline, names, catalogue] = await Promise.all([
        LabibAPI.timeseries(range, requestedModel), LabibAPI.analyticsModels(), LabibAPI.catalog(1000)
      ]);
      const model = names.includes(requestedModel) ? requestedModel : "all";
      if (model !== requestedModel) timeline = await LabibAPI.timeseries(range, model);
      return { timeline, names, catalogue, model };
    }, renderAnalytics);
  }

  function catalogueModels(data) {
    return data.models.map((profile) => ({
      name: profile.variant, tier: profile.tier,
      byLength: { 1000: quantities(profile) }
    }));
  }

  function renderAnalytics(data) {
    const model = data ? data.model : an.model;
    an.showingLive = Boolean(data);
    if (data) an.liveModel = model;
    updateModelFilter(data ? data.names : Object.keys(DEMO_MIX), model);
    const k = an.metric, bk = "b" + k;
    const baseline = data?.timeline.baseline_model || settings.baseline;
    const { series, total } = data ? fromTimeseries(data.timeline) : aggregate(an.range, model);
    const saved = total[bk] - total[k];
    const pct = total[bk] ? (saved / total[bk]) * 100 : 0;
    const baselineCounts = data?.timeline.total.baseline_counts;
    const canCompare = !baselineCounts || baselineCounts["baseline_" + IMPACT_KEYS[k]] === total.count;
    const name = METRIC_NAME[k];
    const badge = data ? '<span class="badge badge-demo">Live data</span>' : '<span class="badge badge-demo">Demo</span>';
    $("#anKpis").innerHTML =
      kpiCard(`${name} — LABIB`, fmtQty(k, total[k], true), `${nf(total.count)} requests · last ${an.range} days`, false, badge) +
      kpiCard(`${name} — baseline`, fmtQty(k, total[bk], true), `same requests on ${esc(baseline)}`) +
      kpiCard(`${name} avoided`, canCompare ? fmtQty(k, saved, true) : { value: "—", unit: "" },
        canCompare ? `<b>${data && pct < 0 ? "+" + nf(-pct, 0) : "−" + nf(pct, 0)} %</b> vs baseline` : "—", true);

    const div = 1000;
    const unit = { E: "kWh", C: "kg CO₂e", W: "L" }[k];
    $("#anLineTitle").textContent = `${name} over time${model !== "all" ? " — " + model : ""}`;
    Charts.line($("#anLine"), {
      labels: series.map((s) => s.label),
      series: [
        { name: "LABIB", color: "#0993c1", values: series.map((s) => s[k] / div) },
        { name: `Baseline (${esc(baseline)})`, color: "#a9b0a6", values: series.map((s) => s[bk] / div), dashed: true }
      ],
      format: (v, axis) => (axis ? nf(v, v < 10 ? 1 : 0) : nf(v, 2)) + " " + unit,
      ariaLabel: `${name} over time`
    });

    // Comparaison modèle par modèle (données du dataset, réponse de 1 000 tokens)
    const models = data ? catalogueModels(data.catalogue) : MODELS;
    const items = models.map((m) => ({
      label: esc(m.name), sub: (TIERS[m.tier]?.label || "—") + (m.local ? " · local" : "") + (m.name === model ? " · selected" : ""),
      value: impactOf(m, 1000)[k], color: !data && m.name === model ? "#1f2a22" : TIERS[m.tier]?.color || "#a9b0a6"
    })).sort((x, y) => x.value - y.value);
    Charts.hbars($("#anBars"), { items, format: (v) => fmtQty(k, v) });
  }

  /* ---------------------------------------------------------------
     13. ECO-BUDGET
     --------------------------------------------------------------- */
  const MONTH_DAY = 22, MONTH_LEN = 30;
  function monthUsage() {
    const { total } = aggregate(MONTH_DAY);
    return { E: total.E / 1000, C: total.C / 1000, W: total.W / 1000 };   // kWh, kg, L
  }
  function suggestedBudgets() {
    const u = monthUsage(), f = MONTH_LEN / MONTH_DAY;
    // Suggestions de démo : énergie et eau avec marge, carbone volontairement serré pour montrer une alerte
    return { E: Math.ceil(u.E * f * 1.25), C: Math.ceil(u.C * f * 0.95), W: Math.ceil(u.W * f * 1.4) };
  }
  let budgets = store.get("budgets", null);
  let budgetDirty = false;
  let budgetIsLive = false;
  let budgetSaving = false;

  function initBudget() {
    if (!budgets) budgets = suggestedBudgets();
    initBudgetValues();
    $$("#budgetForm input").forEach((input) => input.addEventListener("input", () => { budgetDirty = true; }));
    $("#budgetForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const vals = { E: Number($("#bE").value), C: Number($("#bC").value), W: Number($("#bW").value) };
      if (Object.values(vals).some((v) => !(v > 0 && Number.isFinite(v)))) { $("#budgetMsg").textContent = "Each budget must be a positive number."; return; }
      saveBudget(vals);
    });
    $("#budgetReset").addEventListener("click", () => saveBudget(null));
  }

  async function saveBudget(values) {
    if (budgetSaving) return;
    const message = values ? "Budgets saved" : "Suggested budgets restored";
    const base = LabibAPI.base();
    const saveSimulation = () => {
      budgets = values || suggestedBudgets();
      store.set("budgets", budgets);
      budgetDirty = false;
      $("#budgetMsg").textContent = "";
      if (currentView === "budget") { setViewBadges("budget", false); renderBudget(); }
    };
    if (!liveMode) {
      saveSimulation();
      toast(message);
      return;
    }

    budgetSaving = true;
    const buttons = $$("#budgetForm button");
    buttons.forEach((button) => { button.disabled = true; });
    try {
      const payload = values ? Object.fromEntries(Object.entries(IMPACT_KEYS).map(([k, field]) => [field, values[k] * 1000]))
        : (await LabibAPI.budget()).suggested_limits;
      if (!liveMode || base !== LabibAPI.base()) return;
      await LabibAPI.updateBudget(payload);
      if (!liveMode || base !== LabibAPI.base()) return;
      budgetDirty = false;
      $("#budgetMsg").textContent = "";
      toast(message);
      if (currentView === "budget") await loadBudget();
    } catch (error) {
      if (!liveMode || base !== LabibAPI.base()) return;
      if (currentView === "budget") ++viewRequest;
      saveSimulation();
      showFallback(error);
    } finally {
      budgetSaving = false;
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  function loadBudget() {
    return loadView("budget", LabibAPI.budget, (data) => {
      renderBudget(data);
      if (data) return `Live data · Day ${data.day_of_month} of ${data.days_in_month}`;
    });
  }

  function renderBudget(data) {
    const u = data ? quantities(data.used, 1000) : monthUsage();
    const limits = data ? quantities(data.limits, 1000) : budgets;
    const projected = data ? quantities(data.projection, 1000) : null;
    const remaining = data ? quantities(data.remaining, 1000) : null;
    const days = data?.days_in_month || MONTH_LEN;
    const amount = data ? (v) => v.toLocaleString("en-US", { maximumFractionDigits: 5 }) : (v) => nf(v, 0);
    if (!budgetDirty || budgetIsLive !== Boolean(data)) {
      initBudgetValues(limits);
      budgetDirty = false;
    }
    budgetIsLive = Boolean(data);
    const defs = [
      { k: "E", name: "Energy", unit: "kWh", color: "#617b40" },
      { k: "C", name: "Carbon", unit: "kg CO₂e", color: "#0993c1" },
      { k: "W", name: "Water", unit: "L", color: "#c98a4b" }
    ];
    $("#budgetBars").innerHTML = defs.map((d) => {
      const used = u[d.k], budget = limits[d.k], proj = projected ? projected[d.k] : used * (MONTH_LEN / MONTH_DAY);
      const ratio = used / budget, pratio = proj / budget;
      const limitStatus = data ? data.status[IMPACT_KEYS[d.k]]
        : ratio >= 1 ? "over" : pratio >= 1 ? "projected_to_exceed" : ratio >= 0.8 ? "approaching" : "ok";
      let status, cls, msg;
      if (limitStatus === "over") { status = "Over budget"; cls = "crit"; msg = `Limit exceeded by ${amount(used - budget)} ${d.unit}. Route more requests to light models or raise the budget.`; }
      else if (limitStatus === "projected_to_exceed") { status = "Projected to exceed"; cls = "warn"; msg = `At the current pace you will reach ${amount(proj)} ${d.unit} by day ${days} (${nf(pratio * 100, 0)} % of the limit).`; }
      else if (limitStatus === "approaching") { status = "Approaching limit"; cls = "warn"; msg = `${nf(ratio * 100, 0)} % of the limit already used.`; }
      else { status = "On track"; cls = "ok"; msg = `Projected end of month: ${amount(proj)} ${d.unit} (${nf(pratio * 100, 0)} % of the limit).`; }
      const barColor = cls === "crit" ? "#c0392b" : cls === "warn" ? "#b7791f" : d.color;
      const available = remaining ? remaining[d.k] : Math.max(0, budget - used);
      return `<div class="budget">
        <div class="budget-top"><div><b>${d.name}</b> <span class="badge badge-${cls}">${status}</span></div>
          <div class="amount">${amount(used)} <small>/ ${amount(budget)} ${d.unit}</small></div></div>
        <div class="progress" role="progressbar" aria-label="${d.name} budget used" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(ratio * 100)}">
          <div class="bar" data-w="${Math.min(100, ratio * 100)}" style="background:${barColor}"></div>
          <div class="proj" style="left:${Math.min(100, pratio * 100)}%"></div>
        </div>
        <div class="budget-stats"><span>Used: ${nf(ratio * 100, 0)} % · <span class="muted">| marker = end-of-month projection</span></span><span>Remaining: ${amount(available)} ${d.unit}</span><span>Projection: ${amount(proj)} ${d.unit}</span></div>
        <div class="alert ${cls}">${msg}</div>
      </div>`;
    }).join("");
    requestAnimationFrame(() => $$("#budgetBars .bar").forEach((b) => (b.style.width = b.dataset.w + "%")));
  }

  /* ---------------------------------------------------------------
     14. WHAT-IF SIMULATOR
     --------------------------------------------------------------- */
  // Facteurs par niveau (médianes des groupes issus du clustering du dataset, réponse de 1 000 tokens)
  const WI_TIERS = {
    light: { label: "Lightweight", color: "#617b40", f: D.tiers.light },
    medium: { label: "Medium", color: "#0993c1", f: D.tiers.mediumCombined },
    powerful: { label: "Powerful", color: "#6e4630", f: D.tiers.powerful }
  };
  let mix = store.get("mix", { light: 50, medium: 40, powerful: 10 });
  let whatIfTimer;

  function demoMixPreset() {
    const s = tierShares(30), tot = s.light + s.medium + s.reasoning + s.powerful;
    const l = Math.round((s.light / tot) * 100), p = Math.round((s.powerful / tot) * 100);
    return { light: l, medium: 100 - l - p, powerful: p };
  }

  /** Quand un curseur bouge, les deux autres se rééquilibrent proportionnellement pour garder 100 % */
  function setShare(key, value) {
    value = Math.max(0, Math.min(100, Math.round(value)));
    const others = Object.keys(mix).filter((k) => k !== key);
    const rest = 100 - value;
    const sumOthers = others.reduce((a, k) => a + mix[k], 0);
    let a = sumOthers ? Math.round((mix[others[0]] / sumOthers) * rest) : Math.round(rest / 2);
    a = Math.max(0, Math.min(rest, a));
    mix[key] = value; mix[others[0]] = a; mix[others[1]] = rest - a;
  }

  function initWhatIf() {
    $("#mix").innerHTML = Object.entries(WI_TIERS).map(([k, t]) => `
      <div class="mix-row">
        <label class="lbl" for="mix-${k}"><span class="tier-dot" style="background:${t.color}"></span>${t.label}<span class="hint">${nf(t.f.E, 2)} Wh/req.</span></label>
        <input type="range" id="mix-${k}" min="0" max="100" step="1" data-mix="${k}" aria-describedby="out-${k}">
        <output id="out-${k}" for="mix-${k}"></output>
      </div>`).join("");
    $$("[data-mix]").forEach((inp) => inp.addEventListener("input", () => { setShare(inp.dataset.mix, Number(inp.value)); store.set("mix", mix); updateWhatIf(); }));
    const presets = [
      ["All powerful", { light: 0, medium: 0, powerful: 100 }],
      ["Heavy default (illustrative)", { light: 10, medium: 30, powerful: 60 }],
      ["LABIB demo mix", null]
    ];
    $("#presets").innerHTML = presets.map(([l], i) => `<button type="button" class="btn btn-ghost btn-sm" data-preset="${i}">${l}</button>`).join("");
    $("#presets").addEventListener("click", (e) => {
      const b = e.target.closest("[data-preset]"); if (!b) return;
      const p = presets[Number(b.dataset.preset)][1] || demoMixPreset();
      mix = { ...p }; store.set("mix", mix); updateWhatIf();
    });
    $("#volume").addEventListener("input", updateWhatIf);
    $("#baselineMix").addEventListener("change", updateWhatIf);
  }

  function renderWhatIf() { updateWhatIf(); }

  function updateWhatIf() {
    Object.keys(mix).forEach((k) => { $(`#mix-${k}`).value = mix[k]; $(`#out-${k}`).textContent = mix[k] + " %"; });
    $("#mixStack").innerHTML = Object.entries(WI_TIERS).map(([k, t]) => `<span style="flex:0 0 ${mix[k]}%;background:${t.color}" title="${t.label} ${mix[k]} %"></span>`).join("");

    const N = Math.max(0, Number($("#volume").value) || 0);
    const baseKey = $("#baselineMix").value;
    clearTimeout(whatIfTimer);
    whatIfTimer = loadView("whatif", () => LabibAPI.simulator({
      requests_count: Math.trunc(N), reply_length: 1000,
      lightweight_pct: mix.light, medium_pct: mix.medium, powerful_pct: mix.powerful
    }), (data) => drawWhatIf(N, baseKey, data), liveMode ? 250 : 0);
  }

  function drawWhatIf(volume, baseKey, data) {
    const N = data ? data.requests_count : volume;
    const factors = data?.tier_factors_per_request;
    const t = factors ? Object.fromEntries(Object.entries(WI_TIERS).map(([key, tier]) => [
      key, { ...tier, f: quantities(factors[key]) }
    ])) : WI_TIERS;
    for (const [key, tier] of Object.entries(t)) {
      $("#mix label[for='mix-" + key + "'] .hint").textContent = `${nf(tier.f.E, 2)} Wh/req.`;
    }
    const after = { E: 0, C: 0, W: 0 }, before = { E: 0, C: 0, W: 0 };
    for (const k of ["E", "C", "W"]) {
      after[k] = data ? data.scenario[IMPACT_KEYS[k]]
        : N * Object.entries(t).reduce((a, [tk, tier]) => a + (mix[tk] / 100) * tier.f[k], 0);
      before[k] = data && baseKey === "powerful" ? data.baseline_all_powerful[IMPACT_KEYS[k]] : N * t[baseKey].f[k];
    }
    const sav = (k) => (before[k] ? 1 - after[k] / before[k] : 0);
    $("#wiSubtitle").textContent = `${nf(N)} requests / month · ${nf(data?.reply_length || 1000)}-token replies`;
    const s = sav("C");
    $("#wiBanner").innerHTML = s >= 0
      ? `<span class="pct">−${nf(s * 100, 0)} %</span><span>estimated CO₂e vs ${baseKey === "powerful" ? "100 % powerful" : "100 % medium"}<br><span class="small" style="font-weight:500">${fmtQty("C", before.C - after.C)} avoided per month</span></span>`
      : `<span class="pct">+${nf(-s * 100, 0)} %</span><span>this mix emits more than the comparison strategy</span>`;
    $("#wiBanner").style.background = s >= 0 ? "" : "var(--warn-bg)";

    $("#wiBA").innerHTML = ["E", "C", "W"].map((k) => {
      const max = Math.max(before[k], after[k]) || 1;
      return `<div class="ba-item"><div class="t">${METRIC_NAME[k]}<div class="hint">${sav(k) >= 0 ? "−" : "+"}${nf(Math.abs(sav(k)) * 100, 0)} %</div></div><div class="rows">
        <div class="cmp-bar"><div class="track"><div class="fill" style="width:${(before[k] / max) * 100}%;background:#a9b0a6"></div></div><div class="val">Before · ${fmtQty(k, before[k])}</div></div>
        <div class="cmp-bar"><div class="track"><div class="fill" style="width:${(after[k] / max) * 100}%;background:#0993c1"></div></div><div class="val">After · ${fmtQty(k, after[k])}</div></div>
      </div></div>`;
    }).join("");

    const shares = data?.distribution_pct || mix;
    const provenance = factors
      ? `<span class="c">// Tier factors from the dataset · ${Object.entries(factors).map(([key, value]) =>
        `${t[key].label}: ${esc(value.cluster_ids.join(" + "))} (catalogue)`
      ).join(" · ")}</span>`
      : `<span class="c">// Tier factors = median of each model family in the dataset</span><br>` +
        `<span class="c">// (log energy, log latency, log throughput, coding & reasoning scores) — Lightweight: ${t.light.f.n} models,</span><br>` +
        `<span class="c">// Medium: ${t.medium.f.n} models (medium + efficient-reasoning groups), Powerful: ${t.powerful.f.n} models.</span>`;
    $("#formula").innerHTML =
      `<span class="c">// Impact per month = N × Σ (share of tier × median impact of tier)</span><br>` +
      `Energy = ${nf(N)} × (${shares.light}% × ${t.light.f.E} + ${shares.medium}% × ${t.medium.f.E} + ${shares.powerful}% × ${t.powerful.f.E}) Wh = <b>${fmtQty("E", after.E)}</b><br>` +
      `Carbon = ${nf(N)} × (${shares.light}% × ${t.light.f.C} + ${shares.medium}% × ${t.medium.f.C} + ${shares.powerful}% × ${t.powerful.f.C}) g = <b>${fmtQty("C", after.C)}</b><br>` +
      `Water&nbsp; = ${nf(N)} × (${shares.light}% × ${t.light.f.W} + ${shares.medium}% × ${t.medium.f.W} + ${shares.powerful}% × ${t.powerful.f.W}) mL = <b>${fmtQty("W", after.W)}</b><br><br>` +
      provenance;
  }

  /* ---------------------------------------------------------------
     15. SETTINGS
     --------------------------------------------------------------- */
  function initSettings() {
    $("#sThreshold").addEventListener("input", () => ($("#sThresholdVal").textContent = $("#sThreshold").value));
    $("#testBackend").addEventListener("click", async () => {
      const previous = LabibAPI.base();
      LabibAPI.setBase($("#sBackend").value.trim() || LabibAPI.DEFAULT);
      const h = await checkBackend();
      $("#backendTestMsg").textContent = h ? `Online · ${h.catalog_models} models in the catalogue · local engine: ${h.local_engine}` : "Unreachable — check that the backend is running.";
      if (!h) LabibAPI.setBase(previous);
    });
    $("#saveSettings").addEventListener("click", () => {
      settings = {
        threshold: Number($("#sThreshold").value), priority: $("#sPriority").value, baseline: $("#sBaseline").value,
        local: $("#sLocal").value, badges: $("#sBadges").checked, sources: $("#sSources").checked
      };
      LabibAPI.setBase($("#sBackend").value.trim() || LabibAPI.DEFAULT);
      store.set("settings", settings);
      applySettings();
      buildTraffic();
      $("#settingsMsg").textContent = "Saved. All views now use these settings.";
      toast("Settings saved");
    });
    $("#resetAll").addEventListener("click", () => {
      store.clear();
      settings = { ...DEFAULT_SETTINGS }; liveRuns = []; lastRun = null; lastLiveRun = null;
      budgets = suggestedBudgets(); mix = { light: 50, medium: 40, powerful: 10 }; budgetDirty = false;
      applySettings(); buildTraffic(); setMode("sim"); initBudgetValues();
      $("#settingsMsg").textContent = "Demo data and settings reset.";
      toast("Reset complete");
    });
  }
  function initBudgetValues(limits = budgets) { $("#bE").value = limits.E; $("#bC").value = limits.C; $("#bW").value = limits.W; }

  function renderSettings(data) {
    const models = data ? catalogueModels(data) : MODELS;
    $("#sBaseline").innerHTML = models.slice().sort((a, b) => impactOf(b, 1000).C - impactOf(a, 1000).C)
      .map((m) => `<option value="${esc(m.name)}">${esc(m.name)} — ${fmtQty("C", impactOf(m, 1000).C)}</option>`).join("");
    $("#sThreshold").value = settings.threshold; $("#sThresholdVal").textContent = settings.threshold;
    $("#sPriority").value = settings.priority;
    $("#sBaseline").value = models.some((m) => m.name === settings.baseline) ? settings.baseline : data?.baseline_model || DEFAULT_SETTINGS.baseline;
    $("#sLocal").value = settings.local;
    $("#sBadges").checked = settings.badges; $("#sSources").checked = settings.sources;
    $("#sBackend").value = LabibAPI.base();
  }
  function applySettings() {
    document.body.classList.toggle("hide-demo-badges", !settings.badges);
    $("#priorityRouter").value = settings.priority;
  }

  /* ---------------------------------------------------------------
     16. Initialisation
     --------------------------------------------------------------- */
  function init() {
    LabibFootprint.init();
    buildTraffic();
    initRouter(); Labib.init(); initLive(); initAnalytics(); initBudget(); initWhatIf(); initSettings();
    applySettings();

    // Navigation
    $$(".nav-item").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));
    document.addEventListener("click", (e) => { const g = e.target.closest("[data-goto]"); if (g) go(g.dataset.goto); });
    $("#guardianScenarios").addEventListener("click", (e) => {
      const b = e.target.closest("[data-gs]"); if (!b || b.disabled) return;
      guardianScenario = b.dataset.gs; loadGuardian();
    });
    window.addEventListener("hashchange", () => showView(location.hash.slice(1)));

    // Barre latérale mobile
    $("#menuToggle").addEventListener("click", () => {
      const open = $("#sidebar").classList.toggle("open");
      $("#menuToggle").setAttribute("aria-expanded", String(open));
    });

    // Modale « À propos des données »
    $("#aboutList").innerHTML = [
      `<b>Model impacts</b> — ${esc(D.source.name)}; ${esc(D.source.period)}. ${esc(D.source.basis)}.`,
      `<b>Nature of the figures</b> — ${esc(D.source.note)}`,
      `<b>Familles</b> — Les modèles sont regroupés d’après leur consommation, leurs capacités et leur vitesse.`,
      `<b>Traffic, budgets, quality scores</b> — simulated for this demo and labelled “Demo”.`,
      `<b>Local models</b> — impacts use the dataset's cloud figure for the same model as a proxy; real local consumption must be measured.`,
      `<b>No LLM API</b> is called by this prototype.`
    ].map((x) => `<li>${x}</li>`).join("");
    const modal = $("#aboutModal");
    const openModal = () => { modal.classList.add("open"); $("#aboutClose").focus(); };
    const closeModal = () => { modal.classList.remove("open"); $("#aboutDataBtn").focus(); };
    $("#aboutDataBtn").addEventListener("click", openModal);
    $("#aboutClose").addEventListener("click", closeModal);
    modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && modal.classList.contains("open")) closeModal(); });

    // Re-dessin des graphiques au redimensionnement
    let rt = null;
    window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => renderView(currentView), 200); });

    showView(location.hash.slice(1) || "overview");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
