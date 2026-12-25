/* TOPO — Interactive MMR Transportation Map & Journey Timeline */

window.TopoMap = (function () {
  const ALT_COLORS = ["#17213B", "#9565E8", "#F45CA5", "#0D9488"];

  let map = null;
  let layersData = null;
  let currentResponse = null;
  let selectedRouteIdx = 0;

  let railGroup = null;
  let metroGroup = null;
  let busGroup = null;
  let interchangeGroup = null;
  let altRoutesGroup = null;
  let activeRouteGroup = null;
  let endpointsGroup = null;

  const layerState = {
    rail: true,
    metro: true,
    interchanges: true,
    bus: true,
    alternatives: true,
  };

  const { esc } = window.WFUtils;

  function makePinIcon(label, bg) {
    return L.divIcon({
      className: "wf-pin-wrap",
      html: `<div class="wf-pin" style="background:${bg}">${esc(label)}</div>`,
      iconSize: [30, 30],
      iconAnchor: [15, 15],
      popupAnchor: [0, -14],
    });
  }

  function ensureMap() {
    if (map) return true;
    const container = document.getElementById("mmr-map");
    if (!container) return false;
    if (typeof window.L === "undefined") {
      container.innerHTML = `<div class="map-offline-note">Map tiles library (Leaflet) could not load in this offline session. The step-by-step Journey Timeline alongside shows full route connectivity and instructions.</div>`;
      return false;
    }

    map = L.map(container, {
      center: [19.076, 72.92],
      zoom: 11,
      minZoom: 9,
      maxZoom: 17,
      zoomControl: true,
      scrollWheelZoom: false,
    });

    // Clean warm-friendly basemap (Carto Positron light)
    L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
      attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
      maxZoom: 19,
    }).addTo(map);

    railGroup = L.layerGroup().addTo(map);
    metroGroup = L.layerGroup().addTo(map);
    busGroup = L.layerGroup().addTo(map);
    interchangeGroup = L.layerGroup().addTo(map);
    altRoutesGroup = L.layerGroup().addTo(map);
    activeRouteGroup = L.layerGroup().addTo(map);
    endpointsGroup = L.layerGroup().addTo(map);

    return true;
  }

  function renderBaseLayers() {
    if (!map || !layersData) return;

    railGroup.clearLayers();
    metroGroup.clearLayers();
    busGroup.clearLayers();
    interchangeGroup.clearLayers();

    // Corridors
    layersData.corridors.forEach((c) => {
      const target = c.mode === "metro" ? metroGroup : railGroup;
      const line = L.polyline(c.coordinates, {
        color: c.color,
        weight: c.mode === "metro" ? 4.5 : 4,
        opacity: 0.58,
        dashArray: c.operational_status === "partially_operational" ? "8 6" : null,
      });
      line.bindPopup(
        `<strong>${esc(c.name)}</strong><br/>Operator: ${esc(c.operator_code)}<br/>Status: ${esc(c.operational_status.replace("_", " "))}<br/><small>${esc(c.stations.join(" → "))}</small>`
      );
      line.addTo(target);
    });

    // Non-interchange stations
    layersData.stations.forEach((st) => {
      if (st.is_interchange) return;
      const isMetroOnly = st.corridors.every((k) => k.startsWith("METRO_"));
      const target = isMetroOnly ? metroGroup : railGroup;
      L.circleMarker([st.lat, st.lon], {
        radius: 5,
        color: "#17213B",
        weight: 1.6,
        fillColor: "#FFFFFF",
        fillOpacity: 1,
      })
        .bindPopup(`<strong>${esc(st.name)}</strong><br/><small>${esc(st.corridors.join(" · "))}</small>`)
        .addTo(target);
    });

    // Interchanges (bold double-ring markers)
    layersData.interchanges.forEach((st) => {
      L.circleMarker([st.lat, st.lon], {
        radius: 8,
        color: "#17213B",
        weight: 2.5,
        fillColor: "#F45CA5",
        fillOpacity: 1,
      })
        .bindPopup(
          `<strong>${esc(st.name)} (Interchange)</strong><br/><small>Connects: ${esc(st.corridors.join(" ↔ "))}</small>`
        )
        .addTo(interchangeGroup);
    });

    // Real ingested bus routes & stops
    layersData.bus_routes.forEach((br) => {
      L.polyline(br.coordinates, {
        color: br.color || "#F45CA5",
        weight: 3,
        opacity: 0.6,
        dashArray: "5 5",
      })
        .bindPopup(`<strong>${esc(br.name)}</strong> (${esc(br.agency_code)})`)
        .addTo(busGroup);
    });
    layersData.bus_stops.forEach((bs) => {
      L.circleMarker([bs.lat, bs.lon], {
        radius: 4,
        color: "#17213B",
        weight: 1,
        fillColor: "#83C98A",
        fillOpacity: 0.9,
      })
        .bindPopup(`<strong>${esc(bs.name)}</strong><br/><small>${esc(bs.agency_code)} Bus Stop</small>`)
        .addTo(busGroup);
    });

    const busNote = document.getElementById("map-bus-status");
    if (busNote) {
      busNote.textContent = layersData.data_integrity.bus_data_loaded
        ? `${layersData.bus_stops.length} real bus stops & ${layersData.bus_routes.length} routes loaded`
        : "Bus stops & routes appear after GTFS import (0 loaded)";
    }

    syncLayerVisibility();
  }

  function syncLayerVisibility() {
    if (!map) return;
    const toggle = (grp, visible) => {
      if (visible && !map.hasLayer(grp)) grp.addTo(map);
      if (!visible && map.hasLayer(grp)) map.removeLayer(grp);
    };
    toggle(railGroup, layerState.rail);
    toggle(metroGroup, layerState.metro);
    toggle(interchangeGroup, layerState.interchanges);
    toggle(busGroup, layerState.bus);
    toggle(altRoutesGroup, layerState.alternatives);
  }

  function legInstruction(leg, nextLeg, idx) {
    const num = idx + 1;
    if (leg.mode === "walk") {
      return `Walk to ${leg.to_name}`;
    }
    if (leg.mode === "local_train") {
      return `Board ${leg.corridor_name || leg.operator_code} train from ${leg.from_name} to ${leg.to_name}`;
    }
    if (leg.mode === "metro") {
      return `Take ${leg.corridor_name || "Mumbai Metro"} from ${leg.from_name} to ${leg.to_name}`;
    }
    if (leg.mode === "bus") {
      return `Take ${leg.corridor_name || "BEST Bus"} to ${leg.to_name}`;
    }
    if (leg.mode === "auto_rickshaw") {
      return `Take an auto-rickshaw to ${leg.to_name}`;
    }
    if (leg.mode === "kaali_peeli") {
      return `Take a Kaali-Peeli taxi to ${leg.to_name}`;
    }
    return `Take an app cab (Ola / Uber) to ${leg.to_name}`;
  }

  function legStyle(leg, isSelected, altColor) {
    if (!isSelected) {
      return {
        color: altColor,
        weight: 4,
        opacity: 0.55,
        dashArray: leg.mode === "walk" ? "5 7" : "8 6",
      };
    }
    const modeColor = {
      local_train: "#2563EB",
      metro: "#9565E8",
      bus: "#F45CA5",
      auto_rickshaw: "#2E8B57",
      kaali_peeli: "#D99B00",
      app_cab: "#17213B",
      walk: "#17213B",
    }[leg.mode] || "#17213B";
    return {
      color: modeColor,
      weight: leg.mode === "walk" ? 4.5 : 6.5,
      opacity: 0.96,
      dashArray: leg.mode === "walk" ? "6 8" : leg.mode === "auto_rickshaw" || leg.mode === "kaali_peeli" || leg.mode === "app_cab" ? "10 6" : null,
    };
  }

  function renderSelectedRouteAndTimeline() {
    if (!currentResponse || !currentResponse.routes.length) return;
    const routes = currentResponse.routes.filter((r) => r.availability_status !== "restricted");
    const displayRoutes = routes.length ? routes.slice(0, 4) : currentResponse.routes.slice(0, 4);
    if (selectedRouteIdx >= displayRoutes.length) selectedRouteIdx = 0;

    // 1. Render route selector pills
    const pillsEl = document.getElementById("map-route-pills");
    if (pillsEl) {
      pillsEl.innerHTML = displayRoutes
        .map((r, i) => {
          const swatch = ALT_COLORS[i % ALT_COLORS.length];
          const active = i === selectedRouteIdx ? "active" : "";
          return `<button type="button" class="map-route-pill ${active}" data-idx="${i}">
            <span class="pill-swatch" style="background:${swatch}"></span>
            ${esc(r.title)}
          </button>`;
        })
        .join("");

      pillsEl.querySelectorAll(".map-route-pill").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedRouteIdx = parseInt(btn.dataset.idx, 10);
          renderSelectedRouteAndTimeline();
        });
      });
    }

    const selected = displayRoutes[selectedRouteIdx];

    // 2. Render map overlays
    if (map) {
      altRoutesGroup.clearLayers();
      activeRouteGroup.clearLayers();
      endpointsGroup.clearLayers();

      const boundsPoints = [];

      // Draw alternative routes first in distinct colors
      displayRoutes.forEach((rt, i) => {
        if (i === selectedRouteIdx) return;
        const color = ALT_COLORS[i % ALT_COLORS.length];
        rt.legs.forEach((leg) => {
          if (!leg.polyline || leg.polyline.length < 2) return;
          L.polyline(leg.polyline, legStyle(leg, false, color))
            .bindPopup(`<strong>Alternative:</strong> ${esc(rt.title)}<br/><small>${esc(leg.from_name)} → ${esc(leg.to_name)}</small>`)
            .addTo(altRoutesGroup);
        });
      });

      // Draw selected route bold
      selected.legs.forEach((leg, i) => {
        if (!leg.polyline || leg.polyline.length < 2) return;
        const style = legStyle(leg, true, ALT_COLORS[0]);
        const line = L.polyline(leg.polyline, style);
        line.bindPopup(
          `<strong>Step ${i + 1}: ${esc(leg.corridor_name || leg.mode)}</strong><br/>${esc(leg.from_name)} → ${esc(leg.to_name)}<br/>${leg.distance_km.value ?? "—"} km`
        );
        line.addTo(activeRouteGroup);
        leg.polyline.forEach((pt) => boundsPoints.push(pt));

        // Transfer / interchange node marker between consecutive legs
        if (i < selected.legs.length - 1 && leg.to_lat != null && leg.to_lon != null) {
          L.circleMarker([leg.to_lat, leg.to_lon], {
            radius: 9,
            color: "#17213B",
            weight: 3,
            fillColor: "#F45CA5",
            fillOpacity: 1,
          })
            .bindPopup(`<strong>Interchange: ${esc(leg.to_name)}</strong><br/><small>Switch to ${esc(selected.legs[i + 1].corridor_name || selected.legs[i + 1].mode)}</small>`)
            .addTo(endpointsGroup);
        }
      });

      // Origin & Destination Pins
      const o = currentResponse.origin;
      const d = currentResponse.destination;
      L.marker([o.lat, o.lon], { icon: makePinIcon("O", "#83C98A") })
        .bindPopup(`<strong>Origin:</strong> ${esc(o.name)}`)
        .addTo(endpointsGroup);
      L.marker([d.lat, d.lon], { icon: makePinIcon("D", "#F45CA5") })
        .bindPopup(`<strong>Destination:</strong> ${esc(d.name)}`)
        .addTo(endpointsGroup);
      boundsPoints.push([o.lat, o.lon], [d.lat, d.lon]);

      if (boundsPoints.length >= 2) {
        map.fitBounds(L.latLngBounds(boundsPoints), { padding: [46, 46], maxZoom: 14 });
      }
    }

    // 3. Render synchronized Journey Timeline alongside map
    const timelineEl = document.getElementById("journey-timeline");
    if (timelineEl) {
      const stepsHtml = selected.legs
        .map((leg, i) => {
          const next = selected.legs[i + 1];
          const text = legInstruction(leg, next, i);
          const fare =
            typeof leg.fare_inr.value === "number"
              ? `₹${leg.fare_inr.value.toFixed(2)}`
              : leg.fare_inr.status === "restricted_zone"
              ? "Restricted"
              : leg.fare_inr.status === "api_required"
              ? "API required"
              : "Feed required";
          const dur =
            typeof leg.duration_min.value === "number"
              ? `${leg.duration_min.value} min`
              : leg.duration_min.status === "api_required"
              ? "Live ETA API req."
              : "Schedule feed req.";
          const inter = leg.intermediate_stops?.length
            ? `<div class="tl-stops">Via: ${esc(leg.intermediate_stops.join(" · "))}</div>`
            : "";
          const transferTag =
            i < selected.legs.length - 1
              ? `<div class="tl-transfer">⇄ Change at <strong>${esc(leg.to_name)}</strong></div>`
              : "";
          return `
            <li class="tl-step" data-leg-idx="${i}">
              <div class="tl-dot leg-${esc(leg.mode)}">${i + 1}</div>
              <div class="tl-body">
                <div class="tl-title">${esc(text)}</div>
                <div class="tl-meta">${leg.distance_km.value ?? "—"} km · ${esc(dur)} · <strong>${esc(fare)}</strong></div>
                ${inter}
                ${transferTag}
              </div>
            </li>`;
        })
        .join("");

      const summaryFare =
        selected.fare_completeness === "complete_verified" && selected.estimated_fare_inr.value !== null
          ? `₹${selected.estimated_fare_inr.value.toFixed(2)}`
          : selected.verified_fare_subtotal_inr !== null
          ? `₹${selected.verified_fare_subtotal_inr.toFixed(2)} + rail/metro*`
          : selected.estimated_fare_inr.status === "api_required"
          ? "API required"
          : "Feed required";

      timelineEl.innerHTML = `
        <div class="tl-header">
          <div>
            <h4>${esc(selected.title)}</h4>
            <div class="tl-sub">${selected.distance_km.value ?? "—"} km · ${selected.transfers} transfer(s) · <strong>${esc(summaryFare)}</strong></div>
          </div>
          <span class="badge badge-navy">Selected</span>
        </div>
        <ol class="tl-list">${stepsHtml}</ol>
        ${selected.warnings?.length ? `<div class="tl-warn">${selected.warnings.map((w) => esc(w)).join(" ")}</div>` : ""}
      `;

      // Clicking a timeline step zooms/pans to that leg on the map
      timelineEl.querySelectorAll(".tl-step").forEach((li) => {
        li.addEventListener("click", () => {
          if (!map) return;
          const leg = selected.legs[parseInt(li.dataset.legIdx, 10)];
          if (leg?.polyline?.length >= 2) {
            map.fitBounds(L.latLngBounds(leg.polyline), { padding: [55, 55], maxZoom: 15 });
          }
        });
      });
    }
  }

  function setupControls() {
    document.querySelectorAll("[data-map-layer]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.mapLayer;
        layerState[key] = !layerState[key];
        btn.classList.toggle("active", layerState[key]);
        btn.setAttribute("aria-pressed", String(layerState[key]));
        syncLayerVisibility();
      });
    });

    document.querySelectorAll("[data-map-region]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!map || !layersData) return;
        const b = layersData.bounds[btn.dataset.mapRegion];
        if (b) map.fitBounds(L.latLngBounds(b), { padding: [20, 20] });
      });
    });
  }

  async function init() {
    setupControls();
    try {
      const res = await fetch("/api/v1/map/layers");
      if (res.ok) layersData = await res.json();
    } catch (_) {}
    if (ensureMap()) {
      renderBaseLayers();
      if (layersData?.bounds?.mmr) {
        map.fitBounds(L.latLngBounds(layersData.bounds.mmr), { padding: [18, 18] });
      }
      if (currentResponse) renderSelectedRouteAndTimeline();
    }
  }

  function updateRoutes(routeResponse, routeIdToSelect = null) {
    currentResponse = routeResponse;
    if (routeIdToSelect && routeResponse?.routes) {
      const activeList = routeResponse.routes.filter((r) => r.availability_status !== "restricted");
      const list = activeList.length ? activeList : routeResponse.routes;
      const found = list.findIndex((r) => r.route_id === routeIdToSelect);
      selectedRouteIdx = found >= 0 ? found : 0;
    } else {
      selectedRouteIdx = 0;
    }
    renderSelectedRouteAndTimeline();
    if (map) setTimeout(() => map.invalidateSize(), 150);
  }

  async function reloadLayers() {
    try {
      const res = await fetch("/api/v1/map/layers");
      if (res.ok) {
        layersData = await res.json();
        if (map) renderBaseLayers();
      }
    } catch (_) {}
  }

  return { init, updateRoutes, reloadLayers };
})();
