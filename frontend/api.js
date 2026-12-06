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
  async function call(path, options = {}, timeoutMs = 8000) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await fetch(base() + path, { ...options, signal: ctrl.signal, headers: { "Content-Type": "application/json", ...(options.headers || {}) } });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      return data;
    } catch (e) {
      if (e.name === "AbortError") throw new Error("The backend did not answer in time.");
      if (e instanceof TypeError) throw new Error("Backend unreachable — is it running on " + base() + " ?");
      throw e;
    } finally {
      clearTimeout(timer);
    }
  }

  return {
    base, setBase, DEFAULT,
    health: () => call("/health", {}, 4000),
    // Une vraie exécution de LLM peut être longue : 5 minutes maximum
    route: (payload) => call("/route", { method: "POST", body: JSON.stringify(payload) }, 300000),
    summary: () => call("/analytics/summary"),
  };
})();
