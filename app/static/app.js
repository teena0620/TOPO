/* TOPO — Interactive editorial frontend wired to /api/v1
 * Includes live alias autocomplete (/locations/search) and real-graph
 * multi-modal route generation (/routes/generate).
 */

const API = "/api/v1";

const POPULAR_ROUTES = [
  { from: "Andheri", to: "CSMT", tag: "WR / Metro L3 / Taxi", note: "Crosses into South Mumbai (auto restricted)" },
  { from: "IIT Bombay", to: "Dadar East", tag: "Bus / Auto + Rail / Metro", note: "College to central interchange using alias search" },
  { from: "Bombay Central", to: "Ghatkopar", tag: "Train + Metro L1", note: "Resolves historical alias automatically" },
  { from: "Vashi Railway Station", to: "BKC", tag: "Harbour / Metro / Taxi", note: "Navi Mumbai hub to business district" },
  { from: "Thane", to: "CBD Belapur", tag: "Trans-Harbour / Auto", note: "Auto-rickshaws allowed in both zones" },
  { from: "Kharghar", to: "Panvel", tag: "Harbour / Auto / Walk", note: "Short Navi Mumbai–Panvel corridor" },
];

const CATEGORY_LABELS = {
  rail_station: "Rail",
  metro_station: "Metro",
  bus_stop_best: "BEST Stop",
  bus_stop_nmmt: "NMMT Stop",
  bus_stop_other: "Bus Stop",
  locality: "Locality",
  college: "College",
  office: "Office",
  hospital: "Hospital",
  shopping_centre: "Mall",
  landmark: "Landmark",
};

const MODE_LABELS = {
  local_train: "Local Train",
  metro: "Metro",
  bus: "BEST Bus",
  auto_rickshaw: "Auto",
  kaali_peeli: "Kaali-Peeli",
  app_cab: "App Cab",
  walk: "Walk",
};

const state = {
  zones: [],
  fareRules: [],
  preference: "balanced",
  lastChipTarget: "to-location",
  lastRouteGenData: null,
  debounceTimers: {},
};

const { esc, fetchJSON } = window.WFUtils;

function statusBadge(status) {
  const map = {
    available: ["Available", "badge-green"],
    verified_official: ["Verified", "badge-green"],
    verified_notification: ["Verified Tariff", "badge-green"],
    fully_operational: ["Operational", "badge-green"],
    partial: ["Partial Verified", "badge-blue"],
    partially_operational: ["Partially Open", "badge-blue"],
    geodesic_estimate: ["Straight-Line Est.", "badge-blue"],
    trial_runs: ["Trial Runs", "badge-purple"],
    restricted: ["Auto Restricted", "badge-pink"],
    restricted_zone: ["Restricted Zone", "badge-pink"],
    under_construction: ["Under Construction", "badge-soft"],
    feed_required: ["Feed Required", "badge-purple"],
    api_required: ["API Required", "badge-purple"],
    pending_verification: ["Verify Dynamically", "badge-blue"],
    heuristic_baseline: ["Baseline", "badge-soft"],
    unavailable: ["Unavailable", "badge-soft"],
  };
  const [label, cls] = map[status] || [status || "Unknown", "badge-soft"];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

function fmtMetric(metric, prefix = "") {
  if (!metric || metric.value === null || metric.value === undefined) {
    const labelMap = {
      feed_required: "Feed required",
      api_required: "API required",
      restricted_zone: "Not permitted",
      unavailable: "Unavailable",
    };
    return `<span class="metric-v missing">${esc(labelMap[metric?.status] || "Unavailable")}</span>`;
  }
  const unit = metric.unit && metric.unit !== "INR" ? ` ${metric.unit}` : "";
  const val = typeof metric.value === "number"
    ? metric.value.toLocaleString("en-IN", { maximumFractionDigits: 2 })
    : metric.value;
  return `<span class="metric-v">${esc(prefix)}${esc(val)}${esc(unit)}</span>`;
}

function initDates() {
  const today = new Date().toISOString().split("T")[0];
  const dateInput = document.getElementById("travel-date");
  if (dateInput && !dateInput.value) dateInput.value = today;
}

function attachAutocomplete(inputId, listId) {
  const input = document.getElementById(inputId);
  const list = document.getElementById(listId);

  const hideList = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
  };

  const renderSuggestions = async (query) => {
    const items = await fetchJSON(`${API}/locations/search?q=${encodeURIComponent(query)}&limit=8`);
    if (!items.length) {
      list.innerHTML = `<li class="suggestion-item"><span class="sug-meta">No matching Mumbai location found</span></li>`;
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      return;
    }
    list.innerHTML = items
      .map(
        (loc) => `
        <li class="suggestion-item" role="option" data-name="${esc(loc.name)}">
          <div class="sug-main">
            <span class="sug-name">${esc(loc.name)}</span>
            ${loc.matched_alias ? `<span class="sug-alias">Matched alias: ${esc(loc.matched_alias)}</span>` : ""}
          </div>
          <div class="sug-meta">
            ${esc(CATEGORY_LABELS[loc.category] || loc.category)}
            ${loc.corridors?.length ? `<br>${esc(loc.corridors.slice(0, 3).join(" · "))}` : ""}
          </div>
        </li>`
      )
      .join("");
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");

    list.querySelectorAll(".suggestion-item[data-name]").forEach((li) => {
      li.addEventListener("mousedown", (e) => {
        e.preventDefault();
        input.value = li.dataset.name;
        hideList();
      });
    });
  };

  input.addEventListener("focus", () => {
    state.lastChipTarget = inputId;
    renderSuggestions(input.value.trim()).catch(() => {});
  });

  input.addEventListener("input", () => {
    clearTimeout(state.debounceTimers[inputId]);
    state.debounceTimers[inputId] = setTimeout(() => {
      renderSuggestions(input.value.trim()).catch(() => {});
    }, 160);
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      hideList();
    } else if (e.key === "Enter" && !list.hidden) {
      const first = list.querySelector(".suggestion-item[data-name]");
      if (first) {
        e.preventDefault();
        input.value = first.dataset.name;
        hideList();
      }
    }
  });

  input.addEventListener("blur", () => {
    setTimeout(hideList, 140);
  });
}

async function initLocationsAndPopular() {
  const popular = await fetchJSON(`${API}/locations/popular`);
  document.getElementById("popular-location-chips").innerHTML = popular
    .map((l) => `<button type="button" class="loc-chip" data-loc="${esc(l.name)}">${esc(l.name)}</button>`)
    .join("");

  document.querySelectorAll(".loc-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.getElementById(state.lastChipTarget).value = chip.dataset.loc;
      state.lastChipTarget = state.lastChipTarget === "from-location" ? "to-location" : "from-location";
    });
  });

  attachAutocomplete("from-location", "from-suggestions");
  attachAutocomplete("to-location", "to-suggestions");

  document.getElementById("btn-swap-locations").addEventListener("click", () => {
    const f = document.getElementById("from-location");
    const t = document.getElementById("to-location");
    [f.value, t.value] = [t.value, f.value];
  });

  document.getElementById("popular-routes-grid").innerHTML = POPULAR_ROUTES
    .map(
      (r) => `
      <button type="button" class="route-card" data-from="${esc(r.from)}" data-to="${esc(r.to)}">
        <span class="badge badge-blue">${esc(r.tag)}</span>
        <span class="route-endpoints">${esc(r.from)} → ${esc(r.to)}</span>
        <span class="route-meta">${esc(r.note)}</span>
        <span class="route-cta">Generate multi-modal routes →</span>
      </button>`
    )
    .join("");

  document.querySelectorAll(".route-card").forEach((card) => {
    card.addEventListener("click", () => {
      document.getElementById("from-location").value = card.dataset.from;
      document.getElementById("to-location").value = card.dataset.to;
      activateTool("compare");
      generateRoutes(true);
    });
  });
}

function activateTool(toolName) {
  document.querySelectorAll(".tool-tab").forEach((t) => {
    const active = t.dataset.tool === toolName;
    t.classList.toggle("active", active);
    t.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll(".tool-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tool-${toolName}`);
  });
}

function setupNavAndModals() {
  const toggle = document.getElementById("menu-toggle");
  const nav = document.getElementById("main-nav");
  toggle.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  });
  nav.querySelectorAll("a").forEach((a) =>
    a.addEventListener("click", () => {
      nav.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
    })
  );

  document.querySelectorAll(".tool-tab").forEach((tab) => {
    tab.addEventListener("click", () => activateTool(tab.dataset.tool));
  });

  document.querySelectorAll(".pref-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".pref-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.preference = pill.dataset.pref;
      generateRoutes(false);
    });
  });

  const modal = document.getElementById("login-modal");
  const openBtn = document.getElementById("btn-open-login");
  const closeBtn = document.getElementById("btn-close-login");
  const closeModal = () => {
    modal.hidden = true;
    openBtn.focus();
  };
  openBtn.addEventListener("click", () => {
    modal.hidden = false;
    document.getElementById("login-email").focus();
  });
  closeBtn.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !modal.hidden) closeModal();
  });
}

async function loadHealth() {
  const data = await fetchJSON(`${API}/health`);
  document.getElementById("stat-zones").textContent = data.counts.mmr_zones;
  document.getElementById("stat-agencies").textContent = data.counts.transit_agencies;
  document.getElementById("stat-lines").textContent = data.counts.transit_lines;
  document.getElementById("stat-fares").textContent = data.counts.fare_rules;
}

async function loadZones() {
  state.zones = await fetchJSON(`${API}/zones`);
  const optionsHtml = `<option value="">— Optional —</option>` +
    state.zones.map((z) => `<option value="${esc(z.code)}">${esc(z.name)}${z.auto_rickshaw_allowed ? "" : " (No Autos)"}</option>`).join("");
  document.getElementById("fare-origin").innerHTML = optionsHtml;
  document.getElementById("fare-dest").innerHTML = optionsHtml;
}

async function loadFareRules() {
  state.fareRules = await fetchJSON(`${API}/fares/rules`);
  document.getElementById("fare-rule").innerHTML = state.fareRules
    .map((r) => `<option value="${esc(r.rule_key)}">${esc(r.agency_code)} — ${esc(r.service_class.toUpperCase())} (${esc(r.pricing_model)})</option>`)
    .join("");
}

function renderRouteFareCell(r) {
  if (r.fare_completeness === "complete_verified") {
    return fmtMetric(r.estimated_fare_inr, "₹");
  }
  if (r.fare_completeness === "partial_verified" && r.verified_fare_subtotal_inr !== null) {
    return `<span class="metric-v">₹${r.verified_fare_subtotal_inr.toFixed(2)} + rail/metro*</span>`;
  }
  return fmtMetric(r.estimated_fare_inr, "₹");
}

async function generateRoutes(scrollToSection = false) {
  const origin = document.getElementById("from-location").value.trim();
  const destination = document.getElementById("to-location").value.trim();
  const date = document.getElementById("travel-date").value || null;
  const departure_time = document.getElementById("departure-time").value || "09:00";

  if (scrollToSection) {
    document.getElementById("compare-section").scrollIntoView({ behavior: "smooth" });
  }

  const bannersEl = document.getElementById("compare-banners");
  const resultsEl = document.getElementById("compare-results");

  try {
    const authHdr = window.TopoDashboard ? window.TopoDashboard.getAuthHeader() : {};
    const data = await fetchJSON(`${API}/routes/generate`, {
      method: "POST",
      headers: Object.assign({ "Content-Type": "application/json" }, authHdr),
      body: JSON.stringify({
        origin,
        destination,
        date,
        departure_time,
        preference: state.preference,
      }),
    });
    if (window.TopoDashboard) window.TopoDashboard.refreshRecent();
    state.lastRouteGenData = data;

    const banners = [];
    const oAlias = data.origin.matched_alias ? ` (via "${data.origin.matched_alias}")` : "";
    const dAlias = data.destination.matched_alias ? ` (via "${data.destination.matched_alias}")` : "";
    banners.push(
      `<div class="banner banner-info"><strong>${esc(data.origin.name)}${esc(oAlias)} → ${esc(data.destination.name)}${esc(dAlias)}</strong> · ${data.total_routes_generated} feasible options ranked by <strong>${esc(data.preference.replace("_", " "))}</strong>. *Partial fares show verified road/bus legs only until UTS/Metro matrices are imported.</div>`
    );
    if (data.auto_rickshaw_restricted && data.restriction_notice) {
      banners.push(`<div class="banner banner-err"><strong>Island City Permit Rule:</strong> ${esc(data.restriction_notice)}</div>`);
    }
    if (data.is_night_tariff) {
      banners.push(`<div class="banner banner-warn"><strong>Night Tariff Active (00:00–05:00 IST):</strong> Regulated MMRTA Auto &amp; Kaali-Peeli fares include +25%.</div>`);
    }
    if (data.crosses_bmc_limit) {
      banners.push(`<div class="banner banner-info"><strong>Cross-BMC Trip:</strong> BEST includes +₹2 inter-municipal surcharge.</div>`);
    }
    bannersEl.innerHTML = banners.join("");

    resultsEl.innerHTML = data.routes
      .map((r) => {
        const chainHtml = r.legs
          .map(
            (l, idx) =>
              `${idx > 0 ? `<span class="leg-arrow">→</span>` : ""}<span class="leg-pill leg-${esc(l.mode)}">${esc(l.corridor_name || MODE_LABELS[l.mode] || l.mode)}</span>`
          )
          .join("");

        const legsHtml = r.legs
          .map((l) => {
            const inter = l.intermediate_stops?.length ? ` via ${l.intermediate_stops.join(", ")}` : "";
            const fareTxt =
              typeof l.fare_inr.value === "number"
                ? `₹${l.fare_inr.value.toFixed(2)}`
                : l.fare_inr.status === "restricted_zone"
                ? "Restricted"
                : l.fare_inr.status === "api_required"
                ? "API required"
                : "Feed required";
            return `
              <div class="leg-detail-line">
                <span><strong>${l.leg_order}. ${esc(l.corridor_name || MODE_LABELS[l.mode])}</strong>: ${esc(l.from_name)} → ${esc(l.to_name)}${esc(inter)}</span>
                <span>${l.distance_km.value ?? "—"} km · ${esc(fareTxt)}</span>
              </div>`;
          })
          .join("");

        return `
          <article class="gen-route-card ${esc(r.availability_status)}">
            <div class="gen-route-top">
              <div>
                <h3 class="gen-route-title">${esc(r.title)}</h3>
                <div class="leg-chain" style="margin-top:8px;">${chainHtml}</div>
              </div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                ${statusBadge(r.availability_status)}
                <button type="button" class="btn-map-view" data-route-id="${esc(r.route_id)}">View on Map</button>
              </div>
            </div>

            <div class="route-stats-row">
              <div class="metric-row"><span class="metric-k">Duration</span>${fmtMetric(r.estimated_duration_min)}</div>
              <div class="metric-row"><span class="metric-k">Fare (INR)</span>${renderRouteFareCell(r)}</div>
              <div class="metric-row"><span class="metric-k">Distance</span>${fmtMetric(r.distance_km)}</div>
              <div class="metric-row"><span class="metric-k">Waiting</span>${fmtMetric(r.waiting_time_min)}</div>
              <div class="metric-row"><span class="metric-k">Walking</span>${fmtMetric(r.walking_distance_m)}</div>
              <div class="metric-row"><span class="metric-k">Transfers</span><span class="metric-v">${r.transfers}</span></div>
              <div class="metric-row"><span class="metric-k">Comfort</span>${fmtMetric(r.comfort_score)}</div>
              <div class="metric-row"><span class="metric-k">Reliability</span>${fmtMetric(r.reliability_score)}</div>
            </div>

            <div class="leg-details">${legsHtml}</div>
            ${r.warnings?.length ? `<ul class="card-notes">${r.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
          </article>`;
      })
      .join("");

    // Wire "View on Map" buttons & sync interactive map + timeline
    if (window.TopoMap) {
      window.TopoMap.updateRoutes(data);
    }
    resultsEl.querySelectorAll(".btn-map-view").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (window.TopoMap) {
          window.TopoMap.updateRoutes(data, btn.dataset.routeId);
        }
        document.getElementById("map-section").scrollIntoView({ behavior: "smooth" });
      });
    });

    await loadRecommendations(data);
  } catch (err) {
    bannersEl.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
    resultsEl.innerHTML = "";
  }
}

async function loadRecommendations(routeGenData = null) {
  const activeRouteData = routeGenData || state.lastRouteGenData;
  const origin = document.getElementById("from-location").value.trim();
  const destination = document.getElementById("to-location").value.trim();
  const departure_time = document.getElementById("departure-time").value || "09:00";
  const date = document.getElementById("travel-date").value || null;

  const costW = parseInt(document.getElementById("pref-cost").value, 10) / 100;
  const speedW = parseInt(document.getElementById("pref-speed").value, 10) / 100;
  const comfortW = parseInt(document.getElementById("pref-comfort").value, 10) / 100;
  const relW = parseInt(document.getElementById("pref-reliability").value, 10) / 100;

  const bannerEl = document.getElementById("rec-summary-banner");
  const gridEl = document.getElementById("rec-categories-grid");
  const periodBadge = document.getElementById("rec-period-badge");
  if (!gridEl) return;

  try {
    const rec = await fetchJSON(`${API}/recommendations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        origin,
        destination,
        date,
        departure_time,
        preferences: {
          cost_weight: costW,
          speed_weight: speedW,
          comfort_weight: comfortW,
          reliability_weight: relW,
          avoid_transfers: document.getElementById("pref-avoid-transfers").checked,
          prefer_ac: document.getElementById("pref-ac").checked,
        },
      }),
    });

    if (periodBadge) {
      periodBadge.textContent = `${rec.travel_period.replace("_", " ").toUpperCase()} · ${rec.departure_time_ist} IST`;
    }
    bannerEl.innerHTML = `<div class="banner banner-info">${esc(rec.data_integrity_notice)}</div>`;

    gridEl.innerHTML = rec.categories
      .map((cat) => {
        const p = cat.pick;
        if (!p) {
          return `<article class="rec-card cat-${esc(cat.category)}">
            <span class="rec-cat-label">${esc(cat.label)}</span>
            <p class="muted">${esc(cat.rationale)}</p>
          </article>`;
        }
        const updated = new Date(p.updated_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
        return `
          <article class="rec-card cat-${esc(cat.category)}">
            <div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <span class="rec-cat-label">${esc(cat.label)}</span>
                <span class="conf-pill conf-${esc(p.confidence_level)}">${esc(p.confidence_level)} conf · ${p.confidence_score_pct}%</span>
              </div>
              <h3 class="rec-title">${esc(p.title)}</h3>
              <div class="rec-fare">${esc(p.fare_summary)} · ${p.distance_km ?? "—"} km · ${p.transfers} transfer(s)</div>
            </div>

            <div class="score-strip">
              <div class="score-box"><span>Comfort</span><strong>${p.comfort_score.toFixed(1)}/10</strong></div>
              <div class="score-box"><span>Reliability</span><strong>${p.reliability_score.toFixed(1)}/10</strong></div>
              <div class="score-box score-overall"><span>Overall</span><strong>${p.overall_score.toFixed(0)}/100</strong></div>
            </div>

            ${p.why_recommended.length ? `<ul class="rec-bullets">${p.why_recommended.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
            ${p.caveats.length ? `<ul class="rec-caveats">${p.caveats.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}

            <div class="rec-meta-footer">
              <span><strong>Sources:</strong> ${esc(p.data_sources.join(", "))}</span>
              <span><strong>Updated:</strong> ${esc(updated)} IST · <strong>Interchange:</strong> ${esc(p.interchange_complexity)}</span>
              ${activeRouteData ? `<button type="button" class="btn-map-view rec-map-btn" data-route-id="${esc(p.route_id)}" style="margin-top:4px;align-self:flex-start;">Show on Map</button>` : ""}
            </div>
          </article>`;
      })
      .join("");

    if (activeRouteData) {
      gridEl.querySelectorAll(".rec-map-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          if (window.TopoMap) window.TopoMap.updateRoutes(activeRouteData, btn.dataset.routeId);
          document.getElementById("map-section").scrollIntoView({ behavior: "smooth" });
        });
      });
    }
  } catch (err) {
    bannerEl.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
  }
}

async function runFareCalc(e) {
  e.preventDefault();
  const payload = {
    rule_key: document.getElementById("fare-rule").value,
    distance_km: parseFloat(document.getElementById("fare-distance").value),
    is_night: document.getElementById("fare-night").checked,
    crosses_bmc_limit: document.getElementById("fare-bmc").checked,
    origin_zone_code: document.getElementById("fare-origin").value || null,
    destination_zone_code: document.getElementById("fare-dest").value || null,
  };
  const out = document.getElementById("fare-output");
  try {
    const res = await fetchJSON(`${API}/fares/calculate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    out.innerHTML = `
      <div class="mode-header">
        <div>
          <h3>${esc(res.agency_code)} · ${esc(res.service_class.toUpperCase())}</h3>
          <div class="muted">${res.distance_km} km · Effective ${esc(res.provenance.effective_from || "")}</div>
        </div>
        ${statusBadge(res.provenance.verification_status)}
      </div>
      <div class="fare-total">₹${res.total_fare_inr.toFixed(2)}</div>
      <ul class="breakdown-list">
        ${res.breakdown.map((b) => `<li><span>${esc(b.label)}</span><strong>₹${b.amount_inr.toFixed(2)}</strong></li>`).join("")}
      </ul>
      ${res.warnings.map((w) => `<div class="banner ${res.permit_restricted ? "banner-err" : "banner-warn"}">${esc(w)}</div>`).join("")}
      <p class="muted" style="margin-top:10px;">Source: ${esc(res.provenance.source_name)}</p>`;
  } catch (err) {
    out.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
  }
}

async function loadLines() {
  const lines = await fetchJSON(`${API}/lines`);
  document.getElementById("lines-list").innerHTML = lines
    .map(
      (l) => `
      <article class="line-card" style="border-left-color:${esc(l.color_hex || "#17213B")}">
        <div class="mode-header">
          <h4>${esc(l.name)}</h4>
          ${statusBadge(l.operational_status)}
        </div>
        <p class="muted">${esc(l.termini_summary || "")}</p>
        <p class="muted" style="font-size:0.78rem;margin-top:6px;">${esc(l.status_detail || "")}</p>
      </article>`
    )
    .join("");
}

async function verifyMetro() {
  const out = document.getElementById("verify-output");
  out.innerHTML = `<div class="banner banner-info">Checking Mumbai Metro status registry…</div>`;
  const results = await fetchJSON(`${API}/metro/verify`, { method: "POST" });
  out.innerHTML = `<div class="banner banner-ok">Verified ${results.length} Mumbai Metro lines and recorded audit logs. ${esc(results[0]?.probe_outcome || "")}</div>`;
  await loadLines();
}

async function loadProviders() {
  const [providers, integrations] = await Promise.all([
    fetchJSON(`${API}/providers`),
    fetchJSON(`${API}/integrations/status`),
  ]);
  document.getElementById("providers-table").innerHTML = `
    <table>
      <thead><tr><th>Code</th><th>Provider</th><th>Mode</th><th>Ready</th><th>Status</th></tr></thead>
      <tbody>
        ${providers.map((p) => `
          <tr>
            <td><strong>${esc(p.code)}</strong></td>
            <td>${esc(p.name)}</td>
            <td>${esc(p.primary_mode)}</td>
            <td>${p.runtime_ready ? statusBadge("available") : statusBadge("api_required")}</td>
            <td>${statusBadge(p.data_status)}</td>
          </tr>`).join("")}
      </tbody>
    </table>`;

  const intEl = document.getElementById("integrations-table");
  if (intEl && integrations?.providers) {
    intEl.innerHTML = `
      <table>
        <thead><tr><th>Integration</th><th>Role</th><th>Configured</th><th>Enabled</th><th>Verified Coverage Note</th></tr></thead>
        <tbody>
          ${integrations.providers.map((ip) => `
            <tr>
              <td><strong>${esc(ip.name)}</strong></td>
              <td>${esc(ip.role)}</td>
              <td>${ip.configured ? statusBadge("available") : statusBadge("api_required")}</td>
              <td>${ip.enabled ? statusBadge("verified_official") : statusBadge("unavailable")}</td>
              <td>${esc(ip.coverage_caveat)}</td>
            </tr>`).join("")}
        </tbody>
      </table>`;
  }
}

async function uploadFeed(e, endpoint, agencyId, fileId, resultId) {
  e.preventDefault();
  const fileEl = document.getElementById(fileId);
  const resEl = document.getElementById(resultId);
  if (!fileEl.files.length) return;
  const fd = new FormData();
  fd.append("agency_code", document.getElementById(agencyId).value);
  fd.append("file", fileEl.files[0]);
  try {
    const rec = await fetchJSON(`${API}${endpoint}`, { method: "POST", body: fd });
    const cls = rec.status === "imported" ? "banner-ok" : "banner-err";
    resEl.innerHTML = `<div class="banner ${cls}"><strong>${esc(rec.status)}</strong> · Stops: ${rec.stops_imported}, Routes: ${rec.routes_imported}, Trips: ${rec.trips_imported}, Stop times: ${rec.stop_times_imported}</div>`;
    await Promise.all([loadHealth(), loadProviders()]);
    if (window.TopoMap) await window.TopoMap.reloadLayers();
  } catch (err) {
    resEl.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
  }
}

async function init() {
  window.WFUtils.applySharedUrlParams();
  initDates();
  setupNavAndModals();

  document.getElementById("hero-search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    activateTool("compare");
    generateRoutes(true);
  });
  document.getElementById("fare-form").addEventListener("submit", runFareCalc);
  document.getElementById("btn-verify-metro").addEventListener("click", verifyMetro);

  const prefPairs = [
    ["pref-cost", "val-cost"],
    ["pref-speed", "val-speed"],
    ["pref-comfort", "val-comfort"],
    ["pref-reliability", "val-reliability"],
  ];
  prefPairs.forEach(([inputId, outId]) => {
    const el = document.getElementById(inputId);
    const out = document.getElementById(outId);
    if (el && out) {
      el.addEventListener("input", () => {
        out.textContent = `${el.value}%`;
      });
    }
  });
  const prefsForm = document.getElementById("prefs-form");
  if (prefsForm) {
    prefsForm.addEventListener("submit", (e) => {
      e.preventDefault();
      loadRecommendations();
    });
  }
  document.getElementById("gtfs-form").addEventListener("submit", (e) =>
    uploadFeed(e, "/ingestion/gtfs", "gtfs-agency", "gtfs-file", "gtfs-result")
  );
  document.getElementById("rail-csv-form").addEventListener("submit", (e) =>
    uploadFeed(e, "/ingestion/rail-stops", "rail-agency", "rail-csv-file", "rail-csv-result")
  );

  await Promise.all([
    initLocationsAndPopular(),
    loadHealth(),
    loadZones(),
    loadFareRules(),
    loadLines(),
    loadProviders(),
    window.TopoMap ? window.TopoMap.init() : Promise.resolve(),
    window.TopoDashboard ? window.TopoDashboard.init() : Promise.resolve(),
  ]);
  await generateRoutes(false);
}

init().catch((err) => {
  console.error("TOPO init failed:", err);
  document.getElementById("compare-banners").innerHTML = `<div class="banner banner-err">Unable to load live API: ${esc(err.message)}</div>`;
});
