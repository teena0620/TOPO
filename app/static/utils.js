/* Shared lightweight utilities for TOPO frontend modules */

window.WFUtils = (function () {
  function esc(value) {
    const div = document.createElement("div");
    div.textContent = value == null ? "" : String(value);
    return div.innerHTML;
  }

  async function fetchJSON(url, opts = {}) {
    const res = await fetch(url, opts);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    return res.json();
  }

  function applySharedUrlParams() {
    const params = new URLSearchParams(window.location.search);
    const f = params.get("from");
    const t = params.get("to");
    const tm = params.get("time");
    if (f && document.getElementById("from-location")) document.getElementById("from-location").value = f;
    if (t && document.getElementById("to-location")) document.getElementById("to-location").value = t;
    if (tm && document.getElementById("departure-time")) document.getElementById("departure-time").value = tm;
  }

  return { esc, fetchJSON, applySharedUrlParams };
})();
