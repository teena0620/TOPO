/* TOPO — Personalized Commuter Dashboard, Auth, Privacy & Monthly Calculator */

window.TopoDashboard = (function () {
  const API = "/api/v1";
  const TOKEN_KEY = "topo_jwt_token";

  let token = localStorage.getItem(TOKEN_KEY) || "";
  let currentUser = null;
  let authMode = "login"; // login | register
  let weeklyRows = [
    { label: "Morning Commute", origin: "Thane", destination: "Ghatkopar", mode: "bus_non_ac", trips_per_week: 5, custom_fare_per_trip_inr: "" },
    { label: "Last-Mile Auto", origin: "Andheri", destination: "SEEPZ", mode: "auto_rickshaw", trips_per_week: 10, custom_fare_per_trip_inr: "" },
  ];

  const { esc, fetchJSON, applySharedUrlParams } = window.WFUtils;

  async function apiFetch(url, opts = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    if (token) headers.Authorization = `Bearer ${token}`;
    return fetchJSON(url, Object.assign({}, opts, { headers }));
  }

  function setToken(newToken, user) {
    token = newToken || "";
    currentUser = user || null;
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
    updateAuthHeader();
    renderPersonalArea();
  }

  function updateAuthHeader() {
    const btn = document.getElementById("btn-open-login");
    if (!btn) return;
    btn.textContent = currentUser ? `Hi, ${currentUser.display_name.split(" ")[0]}` : "Login";
  }

  function triggerSearch(origin, dest, time = "09:00") {
    const f = document.getElementById("from-location");
    const t = document.getElementById("to-location");
    const tm = document.getElementById("departure-time");
    if (f) f.value = origin;
    if (t) t.value = dest;
    if (tm && time) tm.value = time;
    document.getElementById("hero-search-form")?.dispatchEvent(new Event("submit", { cancelable: true }));
  }

  async function loadShortcuts() {
    const el = document.getElementById("commute-shortcuts");
    if (!el) return;
    const rows = await apiFetch(`${API}/commute/shortcuts`);
    el.innerHTML = rows
      .map(
        (s) => `
        <button type="button" class="shortcut-pill" data-o="${esc(s.origin)}" data-d="${esc(s.destination)}" data-t="${esc(s.time)}">
          <strong>${esc(s.title)}</strong>
          <span>${esc(s.tag)}</span>
        </button>`
      )
      .join("");
    el.querySelectorAll(".shortcut-pill").forEach((b) => {
      b.addEventListener("click", () => triggerSearch(b.dataset.o, b.dataset.d, b.dataset.t));
    });
  }

  function renderMonthlyRows() {
    const container = document.getElementById("monthly-rows");
    if (!container) return;
    container.innerHTML = weeklyRows
      .map(
        (row, idx) => `
        <div class="monthly-row" data-idx="${idx}">
          <input type="text" data-k="label" value="${esc(row.label)}" placeholder="Label" aria-label="Journey label" />
          <input type="text" data-k="origin" value="${esc(row.origin)}" placeholder="From" aria-label="Origin" />
          <input type="text" data-k="destination" value="${esc(row.destination)}" placeholder="To" aria-label="Destination" />
          <select data-k="mode" aria-label="Mode">
            <option value="local_train" ${row.mode === "local_train" ? "selected" : ""}>Local Train (enter ticket ₹)</option>
            <option value="metro" ${row.mode === "metro" ? "selected" : ""}>Metro (enter ticket ₹)</option>
            <option value="bus_non_ac" ${row.mode === "bus_non_ac" ? "selected" : ""}>BEST Non-AC (verified)</option>
            <option value="bus_ac" ${row.mode === "bus_ac" ? "selected" : ""}>BEST AC (verified)</option>
            <option value="auto_rickshaw" ${row.mode === "auto_rickshaw" ? "selected" : ""}>Auto-Rickshaw (verified)</option>
            <option value="kaali_peeli_non_ac" ${row.mode === "kaali_peeli_non_ac" ? "selected" : ""}>Kaali-Peeli Non-AC</option>
            <option value="kaali_peeli_ac" ${row.mode === "kaali_peeli_ac" ? "selected" : ""}>Kaali-Peeli AC</option>
            <option value="app_cab" ${row.mode === "app_cab" ? "selected" : ""}>App Cab (enter fare ₹)</option>
            <option value="walk" ${row.mode === "walk" ? "selected" : ""}>Walk (₹0)</option>
          </select>
          <input type="number" data-k="trips_per_week" min="1" max="40" value="${row.trips_per_week}" aria-label="Trips per week" title="Trips per week" />
          <input type="number" data-k="custom_fare_per_trip_inr" min="0" step="0.5" value="${esc(row.custom_fare_per_trip_inr)}" placeholder="₹/trip opt" aria-label="Optional custom fare per trip INR" />
          <button type="button" class="row-del" data-del="${idx}" aria-label="Remove row">×</button>
        </div>`
      )
      .join("");

    container.querySelectorAll("input, select").forEach((inp) => {
      inp.addEventListener("change", () => {
        const idx = parseInt(inp.closest(".monthly-row").dataset.idx, 10);
        const key = inp.dataset.k;
        weeklyRows[idx][key] = key === "trips_per_week" ? parseInt(inp.value, 10) || 1 : inp.value;
      });
    });
    container.querySelectorAll("[data-del]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (weeklyRows.length <= 1) return;
        weeklyRows.splice(parseInt(btn.dataset.del, 10), 1);
        renderMonthlyRows();
      });
    });
  }

  async function runMonthlyCalc(e) {
    if (e) e.preventDefault();
    const out = document.getElementById("monthly-output");
    if (!out) return;
    const days = parseInt(document.getElementById("monthly-work-days")?.value || "5", 10) || 5;
    const journeys = weeklyRows.map((r) => ({
      label: r.label || "Commute",
      origin: r.origin || "Andheri",
      destination: r.destination || "CSMT",
      mode: r.mode,
      trips_per_week: parseInt(r.trips_per_week, 10) || 1,
      custom_fare_per_trip_inr: r.custom_fare_per_trip_inr !== "" ? parseFloat(r.custom_fare_per_trip_inr) : null,
    }));

    try {
      const res = await apiFetch(`${API}/commute/monthly-calculate`, {
        method: "POST",
        body: JSON.stringify({ journeys, working_days_per_week: days }),
      });
      const modeBreakdown = Object.entries(res.by_mode_monthly_inr)
        .map(([m, amt]) => `<span class="badge badge-blue">${esc(m.replace(/_/g, " "))}: ₹${amt.toFixed(0)}/mo</span>`)
        .join(" ");
      out.innerHTML = `
        <div class="monthly-totals">
          <div class="m-stat"><span>Daily Avg</span><strong>₹${res.total_daily_avg_inr.toFixed(2)}</strong></div>
          <div class="m-stat"><span>Weekly</span><strong>₹${res.total_weekly_inr.toFixed(2)}</strong></div>
          <div class="m-stat m-highlight"><span>Monthly (×4.33w)</span><strong>₹${res.total_monthly_inr.toFixed(2)}</strong></div>
          <div class="m-stat"><span>Yearly Est.</span><strong>₹${res.total_annual_inr.toFixed(0)}</strong></div>
        </div>
        ${modeBreakdown ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;">${modeBreakdown}</div>` : ""}
        ${res.unpriced_entries.length ? `<div class="banner banner-warn" style="margin-top:10px;">Needs ticket/fare input for: ${esc(res.unpriced_entries.join(", "))}</div>` : ""}
        <p class="muted" style="margin-top:8px;font-size:0.78rem;">${esc(res.disclaimer)}</p>`;
    } catch (err) {
      out.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
    }
  }

  async function renderPersonalArea() {
    const el = document.getElementById("personal-workspace");
    if (!el) return;

    if (!currentUser) {
      el.innerHTML = `
        <div class="personal-guest">
          <h3>Save your daily Mumbai commute</h3>
          <p class="muted">Route search, maps, Smart Picks, and the Monthly Calculator all work <strong>without registering</strong>. Create an optional free account to save Home, Office, College, favourite stations, frequent journeys, and private search history.</p>
          <button type="button" class="btn btn-navy btn-sm" id="btn-guest-signin">Sign in / Register</button>
        </div>`;
      document.getElementById("btn-guest-signin")?.addEventListener("click", () => {
        document.getElementById("btn-open-login")?.click();
      });
      return;
    }

    const [places, journeys, searches] = await Promise.all([
      apiFetch(`${API}/dashboard/places`),
      apiFetch(`${API}/dashboard/journeys`),
      apiFetch(`${API}/dashboard/recent-searches`),
    ]);

    el.innerHTML = `
      <div class="dash-user-bar">
        <div>
          <strong>${esc(currentUser.display_name)}</strong>
          <span class="muted"> · ${esc(currentUser.email)}</span>
        </div>
        <div class="dash-actions">
          <label class="priv-toggle">
            <input type="checkbox" id="toggle-history" ${currentUser.save_search_history ? "checked" : ""} />
            Save search history
          </label>
          <button type="button" class="btn-chip" id="btn-export-data">Export JSON</button>
          <button type="button" class="btn-chip" id="btn-logout">Logout</button>
          <button type="button" class="btn-chip btn-danger-soft" id="btn-delete-acct">Delete Account</button>
        </div>
      </div>

      <div class="dash-grid">
        <div class="dash-box">
          <h4>Saved Places (Home / Office / College / Stations)</h4>
          <form id="place-form" class="mini-form">
            <select id="place-type">
              <option value="home">Home</option>
              <option value="office">Office</option>
              <option value="college">College</option>
              <option value="favourite_station">Favourite Station</option>
            </select>
            <input id="place-label" type="text" placeholder="Label (e.g. Home)" required />
            <input id="place-query" type="text" placeholder="Location (e.g. Thane)" required />
            <button type="submit" class="btn btn-green btn-sm">Save</button>
          </form>
          <ul class="dash-list">
            ${places.length ? places.map((p) => `<li><span><span class="badge badge-soft">${esc(p.place_type.replace("_", " "))}</span> <strong>${esc(p.label)}</strong> · ${esc(p.location_query)}</span><button type="button" class="row-del" data-del-place="${p.id}">×</button></li>`).join("") : `<li class="muted">No saved places yet.</li>`}
          </ul>
        </div>

        <div class="dash-box">
          <h4>Frequent Journeys</h4>
          <form id="journey-form" class="mini-form">
            <input id="j-title" type="text" placeholder="Title (e.g. Morning Office)" required />
            <input id="j-origin" type="text" placeholder="From" required />
            <input id="j-dest" type="text" placeholder="To" required />
            <button type="submit" class="btn btn-blue btn-sm">Save</button>
          </form>
          <ul class="dash-list">
            ${journeys.length ? journeys.map((j) => `<li><button type="button" class="link-btn" data-run-o="${esc(j.origin_query)}" data-run-d="${esc(j.destination_query)}"><strong>${esc(j.title)}</strong>: ${esc(j.origin_query)} → ${esc(j.destination_query)}</button><button type="button" class="row-del" data-del-journey="${j.id}">×</button></li>`).join("") : `<li class="muted">No saved journeys yet.</li>`}
          </ul>
        </div>

        <div class="dash-box">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <h4 style="margin:0;">Recent Searches</h4>
            ${searches.length ? `<button type="button" class="btn-chip" id="btn-clear-searches">Clear</button>` : ""}
          </div>
          <ul class="dash-list" style="margin-top:8px;">
            ${searches.length ? searches.map((s) => `<li><button type="button" class="link-btn" data-run-o="${esc(s.origin_query)}" data-run-d="${esc(s.destination_query)}">${esc(s.origin_query)} → ${esc(s.destination_query)} <small class="muted">(${esc(s.departure_time)})</small></button></li>`).join("") : `<li class="muted">No recent searches logged.</li>`}
          </ul>
        </div>
      </div>`;

    document.getElementById("toggle-history").addEventListener("change", async (e) => {
      const updated = await apiFetch(`${API}/auth/privacy`, {
        method: "PATCH",
        body: JSON.stringify({ save_search_history: e.target.checked }),
      });
      currentUser = updated;
    });
    document.getElementById("btn-export-data").addEventListener("click", async () => {
      const dump = await apiFetch(`${API}/dashboard/export`);
      const blob = new Blob([JSON.stringify(dump, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "topo-my-data.json";
      a.click();
    });
    document.getElementById("btn-logout").addEventListener("click", () => setToken("", null));
    document.getElementById("btn-delete-acct").addEventListener("click", async () => {
      if (!confirm("Permanently delete your TOPO account and all saved personal data?")) return;
      await apiFetch(`${API}/auth/me`, { method: "DELETE" });
      setToken("", null);
    });
    document.getElementById("btn-clear-searches")?.addEventListener("click", async () => {
      await apiFetch(`${API}/dashboard/recent-searches`, { method: "DELETE" });
      renderPersonalArea();
    });

    document.getElementById("place-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await apiFetch(`${API}/dashboard/places`, {
        method: "POST",
        body: JSON.stringify({
          place_type: document.getElementById("place-type").value,
          label: document.getElementById("place-label").value,
          location_query: document.getElementById("place-query").value,
        }),
      });
      renderPersonalArea();
    });
    document.getElementById("journey-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await apiFetch(`${API}/dashboard/journeys`, {
        method: "POST",
        body: JSON.stringify({
          title: document.getElementById("j-title").value,
          origin_query: document.getElementById("j-origin").value,
          destination_query: document.getElementById("j-dest").value,
        }),
      });
      renderPersonalArea();
    });

    el.querySelectorAll("[data-del-place]").forEach((b) =>
      b.addEventListener("click", async () => {
        await apiFetch(`${API}/dashboard/places/${b.dataset.delPlace}`, { method: "DELETE" });
        renderPersonalArea();
      })
    );
    el.querySelectorAll("[data-del-journey]").forEach((b) =>
      b.addEventListener("click", async () => {
        await apiFetch(`${API}/dashboard/journeys/${b.dataset.delJourney}`, { method: "DELETE" });
        renderPersonalArea();
      })
    );
    el.querySelectorAll("[data-run-o]").forEach((b) =>
      b.addEventListener("click", () => triggerSearch(b.dataset.runO, b.dataset.runD))
    );
  }

  function setupAuthModal() {
    const form = document.getElementById("login-form");
    const tabLogin = document.getElementById("auth-tab-login");
    const tabReg = document.getElementById("auth-tab-register");
    const nameGroup = document.getElementById("auth-name-group");
    const submitBtn = document.getElementById("auth-submit-btn");
    const fb = document.getElementById("login-feedback");

    const setMode = (mode) => {
      authMode = mode;
      tabLogin?.classList.toggle("active", mode === "login");
      tabReg?.classList.toggle("active", mode === "register");
      if (nameGroup) nameGroup.hidden = mode !== "register";
      if (submitBtn) submitBtn.textContent = mode === "register" ? "Create Account" : "Sign In";
      if (fb) fb.innerHTML = "";
    };
    tabLogin?.addEventListener("click", () => setMode("login"));
    tabReg?.addEventListener("click", () => setMode("register"));

    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        fb.innerHTML = "";
        const email = document.getElementById("login-email").value.trim();
        const password = document.getElementById("login-password").value;
        try {
          let data;
          if (authMode === "register") {
            const display_name = document.getElementById("register-name").value.trim();
            data = await apiFetch(`${API}/auth/register`, {
              method: "POST",
              body: JSON.stringify({ email, display_name, password }),
            });
          } else {
            data = await apiFetch(`${API}/auth/login`, {
              method: "POST",
              body: JSON.stringify({ email, password }),
            });
          }
          setToken(data.access_token, data.user);
          document.getElementById("login-modal").hidden = true;
        } catch (err) {
          fb.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
        }
      });
    }
  }

  function setupShareAndReport() {
    document.getElementById("btn-share-route")?.addEventListener("click", async () => {
      const f = document.getElementById("from-location")?.value || "Andheri";
      const t = document.getElementById("to-location")?.value || "CSMT";
      const tm = document.getElementById("departure-time")?.value || "09:00";
      const url = `${window.location.origin}/?from=${encodeURIComponent(f)}&to=${encodeURIComponent(t)}&time=${encodeURIComponent(tm)}`;
      const msg = document.getElementById("share-feedback");
      try {
        await navigator.clipboard.writeText(url);
        if (msg) msg.textContent = "Share link copied!";
      } catch (_) {
        if (msg) msg.textContent = url;
      }
      setTimeout(() => { if (msg) msg.textContent = ""; }, 4000);
    });

    document.getElementById("report-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fb = document.getElementById("report-feedback");
      try {
        const res = await apiFetch(`${API}/reports`, {
          method: "POST",
          body: JSON.stringify({
            report_type: document.getElementById("rep-type").value,
            target_ref: document.getElementById("rep-target").value,
            description: document.getElementById("rep-desc").value,
          }),
        });
        fb.innerHTML = `<div class="banner banner-ok">Thank you! Report #${res.id} submitted (${esc(res.status)}).</div>`;
        e.target.reset();
      } catch (err) {
        fb.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
      }
    });
  }

  function getAuthHeader() {
    return token ? { Authorization: `Bearer ${token}` } : {};
  }

  async function init() {
    applySharedUrlParams();
    setupAuthModal();
    setupShareAndReport();
    renderMonthlyRows();

    document.getElementById("btn-add-monthly-row")?.addEventListener("click", () => {
      weeklyRows.push({ label: "Extra Journey", origin: "Bandra", destination: "Dadar", mode: "auto_rickshaw", trips_per_week: 2, custom_fare_per_trip_inr: "" });
      renderMonthlyRows();
    });
    document.getElementById("monthly-form")?.addEventListener("submit", runMonthlyCalc);

    if (token) {
      try {
        currentUser = await apiFetch(`${API}/auth/me`);
      } catch (_) {
        token = "";
        localStorage.removeItem(TOKEN_KEY);
      }
    }
    updateAuthHeader();
    await Promise.all([loadShortcuts(), renderPersonalArea(), runMonthlyCalc()]);
  }

  return { init, getAuthHeader, refreshRecent: () => currentUser && renderPersonalArea() };
})();
