/* =====================================================================
   LABIB — client de l'API backend (FastAPI)
   L'adresse est modifiable dans Settings ; par défaut http://127.0.0.1:8000/api/v1
   Toutes les fonctions renvoient une promesse ; en cas d'échec elles lèvent une Error.
   ===================================================================== */
window.LabibAPI = (function () {
  "use strict";
  const KEY = "ecoroute:backendUrl";
  const DEFAULT = "http://127.0.0.1:8000/api/v1";

  function base() {
    try { return localStorage.getItem(KEY) || DEFAULT; } catch (e) { return DEFAULT; }
  }
  function setBase(url) {
    try { localStorage.setItem(KEY, url.replace(/\/+$/, "")); } catch (e) { /* ignoré */ }
  }

  /** fetch avec délai maximal et message d'erreur lisible */
  async function call(path, options = {}, timeoutMs = 8000, onSelection) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const headers = { ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers };
      const url = path.startsWith("/api/") ? new URL(path, base()) : base() + path;
      const res = await fetch(url, { ...options, signal: ctrl.signal, headers });
      if (res.ok && onSelection && res.headers.get("content-type")?.includes("application/x-ndjson")) {
        return await readRoute(res, onSelection);
      }
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `HTTP ${res.status}`);
      if (data === null) throw new Error("The backend did not return JSON.");
      return data;
    } catch (e) {
      if (e.name === "AbortError" || e instanceof TypeError) {
        throw Object.assign(new Error("Backend unreachable"), { unreachable: true });
      }
      throw e;
    } finally {
      clearTimeout(timer);
    }
  }

  async function readRoute(response, onSelection) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (true) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split("\n");
        buffer = done ? "" : lines.pop();
        for (const line of lines) {
          if (!line.trim()) continue;
          const event = JSON.parse(line);
          if (event.type === "selected") {
            try { onSelection(event.routing); } catch (_) { /* Le chat continue. */ }
          }
          if (event.type === "result") return event.result;
          if (event.type === "error") throw new Error(event.detail);
        }
        if (done) throw new Error("The connection closed before the answer arrived.");
      }
    } finally {
      reader.releaseLock();
    }
  }

  return {
    base, setBase, DEFAULT,
    health: () => call("/health"),
    // Une vraie exécution de LLM peut être longue : 5 minutes maximum
    route: (payload, onSelection) => call("/route", {
      method: "POST", body: JSON.stringify(payload),
      headers: onSelection ? { Accept: "application/x-ndjson" } : {}
    }, 300000, onSelection),
    estimate: (prompt, modelVariant) => call("/api/estimate", {
      method: "POST", body: JSON.stringify({ prompt, model_variant: modelVariant })
    }, 410),
    modelInfo: () => call("/api/model-info"),
    summary: () => call("/analytics/summary"),
    timeseries: (days, model = "all") => call(`/analytics/timeseries?days=${days}&model=${encodeURIComponent(model)}`),
    modelUsage: (days = 30) => call(`/analytics/model-usage?days=${days}`),
    history: (limit = 8) => call(`/analytics/history?limit=${limit}`),
    analyticsModels: () => call("/analytics/models"),
    catalog: (length = 1000) => call(`/catalog?length=${length}`),
    budget: () => call("/budget"),
    updateBudget: (limits) => call("/budget", { method: "PUT", body: JSON.stringify(limits) }),
    simulator: (payload) => call("/simulator", { method: "POST", body: JSON.stringify(payload) }),
  };
})();
