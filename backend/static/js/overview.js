/**
 * AGROPULSE Overview Dashboard Controller (Read-Only Monitoring)
 * Connects frontend/agropulse_overview_dashboard.html to:
 *   - GET /api/system/state
 *   - GET /api/system/settings
 *   - GET /api/analytics/overview
 *   - GET /api/water/summary
 *   - GET /api/irrigation/history
 */
(function (global) {
  "use strict";

  const API = global.AgroPulseAPI;
  const REFRESH_INTERVAL_MS = 15000;

  const state = {
    systemState: null,
    settings: null,
    analytics: null,
    waterSummary: null,
    history: null,
    moistureRange: "7d",
    waterRange: "7d",
    lastSuccessfulRefresh: null,
    refreshTimerId: null,
    moistureChart: null,
    waterChart: null,
    hasLoadedOnce: false,
  };

  function $(id) {
    return document.getElementById(id);
  }

  function formatTimestampLocal(isoString) {
    if (!isoString) return "Unavailable";
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) return String(isoString);
    return parsed.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatDateHeader() {
    return new Date().toLocaleDateString([], {
      weekday: "long",
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  }

  function formatChartTimestamp(isoString, range) {
    if (!isoString) return "";
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return String(isoString);
    if (range === "today") {
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }
    return d.toLocaleDateString([], { month: "short", day: "numeric" }) +
      " " +
      d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function setErrorBanner(message, type) {
    const banner = $("overview-alert-banner");
    const titleEl = $("overview-alert-title");
    const msgEl = $("overview-alert-msg");
    const iconEl = $("overview-alert-icon");
    if (!banner || !msgEl) return;

    if (!message) {
      banner.hidden = true;
      return;
    }

    const isError = type === "error";
    banner.hidden = false;
    banner.className = isError
      ? "bg-error-container border border-error rounded-md px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-md text-on-error-container"
      : "bg-warning-container border border-warning rounded-md px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-md text-on-warning-container";

    if (titleEl) {
      titleEl.textContent = isError ? "Telemetry / API Notice" : "Connection Warning";
    }
    msgEl.textContent = message;
    if (iconEl) {
      iconEl.setAttribute("data-lucide", isError ? "alert-circle" : "alert-triangle");
    }
    if (global.lucide) global.lucide.createIcons();
  }

  function setStatusBadge(el, variant, text) {
    if (!el) return;
    const dot = el.querySelector("[data-badge-dot]");
    const label = el.querySelector("[data-badge-text]") || el;

    const containerClasses = {
      success: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container whitespace-nowrap shrink-0",
      warning: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-warning-container text-on-warning-container whitespace-nowrap shrink-0",
      error: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-error-container text-on-error-container whitespace-nowrap shrink-0",
      info: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-info-container text-on-info-container whitespace-nowrap shrink-0",
      neutral: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface-variant whitespace-nowrap shrink-0",
    };

    const dotClasses = {
      success: "w-2 h-2 rounded-full bg-fresh-green",
      warning: "w-2 h-2 rounded-full bg-warning",
      error: "w-2 h-2 rounded-full bg-error",
      info: "w-2 h-2 rounded-full bg-info",
      neutral: "w-2 h-2 rounded-full bg-light-outline",
    };

    el.className = containerClasses[variant] || containerClasses.neutral;
    if (dot) dot.className = dotClasses[variant] || dotClasses.neutral;
    label.textContent = text;
  }

  function renderHeaderAndGlobalStatus(stateErrorMsg) {
    if ($("current-date-label")) {
      $("current-date-label").textContent = formatDateHeader();
    }

    if ($("last-refresh-label")) {
      $("last-refresh-label").textContent = state.lastSuccessfulRefresh
        ? `Updated ${state.lastSuccessfulRefresh.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`
        : "Not refreshed yet";
    }

    const settings = state.settings;
    const sysState = state.systemState;
    const activeMode =
      (sysState && sysState.data_mode) ||
      (settings && settings.data_mode) ||
      null;

    const topBadge = $("topbar-iot-badge");
    const welcomePill = $("welcome-live-pill");
    const offlineBanner = $("offline-banner");
    const offlineTitle = $("offline-banner-title");
    const offlineMsg = $("offline-banner-msg");
    const sidebarDeviceStatus = $("sidebar-device-status");

    if (activeMode === "simulation") {
      setStatusBadge(topBadge, "info", "Simulation Mode");
      setStatusBadge(welcomePill, "info", "Simulated Data (ESP32 N/A)");
      if (sidebarDeviceStatus) sidebarDeviceStatus.textContent = "Simulated";
      if (offlineBanner) offlineBanner.hidden = true;
    } else if (activeMode === "live") {
      if (stateErrorMsg || !sysState) {
        setStatusBadge(topBadge, "error", "Live Unavailable");
        setStatusBadge(welcomePill, "error", "Live Telemetry Unavailable");
        if (sidebarDeviceStatus) sidebarDeviceStatus.textContent = "Unavailable";
        if (offlineBanner) {
          offlineBanner.hidden = false;
          if (offlineTitle) offlineTitle.textContent = "Live Telemetry Unavailable";
          if (offlineMsg) {
            offlineMsg.textContent =
              stateErrorMsg || "Unable to reach Blynk telemetry through the backend. Simulation values are not substituted.";
          }
        }
      } else {
        const connected = Boolean(sysState.device && sysState.device.connected);
        if (connected) {
          setStatusBadge(topBadge, "success", "Live Mode");
          setStatusBadge(welcomePill, "success", "ESP32 Connected (Blynk)");
          if (sidebarDeviceStatus) sidebarDeviceStatus.textContent = "Connected";
          if (offlineBanner) offlineBanner.hidden = true;
        } else {
          setStatusBadge(topBadge, "error", "ESP32 Disconnected");
          setStatusBadge(welcomePill, "error", "ESP32 Disconnected (Blynk)");
          if (sidebarDeviceStatus) sidebarDeviceStatus.textContent = "Offline";
          if (offlineBanner) {
            offlineBanner.hidden = false;
            if (offlineTitle) offlineTitle.textContent = "ESP32 Controller Disconnected";
            if (offlineMsg) {
              offlineMsg.textContent =
                (sysState.device && sysState.device.warning) ||
                "ESP32 is disconnected from Blynk Cloud. Missing readings remain unavailable.";
            }
          }
        }
      }
    } else {
      setStatusBadge(topBadge, "neutral", "Status Unknown");
      setStatusBadge(welcomePill, "neutral", "Awaiting Settings");
      if (offlineBanner) offlineBanner.hidden = true;
    }

    if (settings && $("farm-header-name")) {
      $("farm-header-name").textContent = settings.farm_name
        ? `${settings.farm_name}${settings.farm_location ? " — " + settings.farm_location : ""}`
        : "AGROPULSE Farm";
    }
  }

  function evaluateMoistureBadge(moisture, minM, maxM, cropName, isSimulation) {
    if (!cropName) {
      return { variant: "neutral", text: "Crop not assigned" };
    }
    if (moisture === null || moisture === undefined) {
      return { variant: "neutral", text: "Unavailable" };
    }
    if (minM !== null && minM !== undefined && moisture < minM) {
      return { variant: "warning", text: isSimulation ? "Below Target (Sim)" : "Below Target" };
    }
    if (maxM !== null && maxM !== undefined && moisture > maxM) {
      return { variant: "info", text: isSimulation ? "Above Target (Sim)" : "Above Target" };
    }
    return { variant: "success", text: isSimulation ? "Optimal (Sim)" : "Optimal" };
  }

  function renderZoneSensorCard(zoneNum, zoneData, isSimulation) {
    const valEl = $(`card-z${zoneNum}-moisture`);
    const barEl = $(`card-z${zoneNum}-progress`);
    const barTrackEl = $(`card-z${zoneNum}-track`);
    const cropEl = $(`card-z${zoneNum}-crop`);
    const rangeEl = $(`card-z${zoneNum}-range`);
    const badgeEl = $(`card-z${zoneNum}-badge`);

    if (!zoneData) {
      if (valEl) valEl.textContent = "Unavailable";
      if (barEl) barEl.style.width = "0%";
      if (cropEl) cropEl.textContent = "Zone data unavailable";
      if (rangeEl) rangeEl.textContent = "Target: Unavailable";
      setStatusBadge(badgeEl, "neutral", "Unavailable");
      return;
    }

    const moisture = zoneData.soil_moisture_pct;
    const hasMoisture = moisture !== null && moisture !== undefined && Number.isFinite(Number(moisture));
    const pct = hasMoisture ? Math.max(0, Math.min(100, Number(moisture))) : 0;

    if (valEl) {
      valEl.textContent = hasMoisture ? `${pct}%` : "Unavailable";
    }
    if (barEl) {
      barEl.style.width = hasMoisture ? `${pct}%` : "0%";
      barEl.className = hasMoisture ? "h-full bg-fresh-green rounded-full" : "h-full bg-light-outline rounded-full";
    }
    if (barTrackEl) {
      barTrackEl.setAttribute("aria-valuenow", hasMoisture ? String(pct) : "0");
    }

    const cropName = zoneData.crop;
    if (cropEl) {
      cropEl.textContent = cropName ? `Crop: ${cropName}` : "Crop not assigned";
    }
    if (rangeEl) {
      if (!cropName || zoneData.min_moisture === null || zoneData.max_moisture === null) {
        rangeEl.textContent = "Thresholds not set";
      } else {
        rangeEl.textContent = `Target: ${zoneData.min_moisture}–${zoneData.max_moisture}%`;
      }
    }

    const status = evaluateMoistureBadge(
      hasMoisture ? pct : null,
      zoneData.min_moisture,
      zoneData.max_moisture,
      cropName,
      isSimulation
    );
    setStatusBadge(badgeEl, status.variant, status.text);
  }

  function renderSensorCards() {
    const cardsLive = $("sensor-cards-live");
    const cardsLoading = $("sensor-cards-loading");
    if (cardsLoading) cardsLoading.hidden = true;
    if (cardsLive) cardsLive.hidden = false;

    const sysState = state.systemState;
    const settings = state.settings;
    const waterTank = state.waterSummary && state.waterSummary.tank ? state.waterSummary.tank : null;
    const isSimulation = (sysState && sysState.data_mode) === "simulation" ||
      (!sysState && settings && settings.data_mode === "simulation");

    const zones = sysState && Array.isArray(sysState.zones) ? sysState.zones : [];
    const z1 = zones.find(function (z) { return z.zone_number === 1; }) || null;
    const z2 = zones.find(function (z) { return z.zone_number === 2; }) || null;

    renderZoneSensorCard(1, z1, isSimulation);
    renderZoneSensorCard(2, z2, isSimulation);

    // Card 3: Shared Water Tank
    const tankLevelPct =
      sysState && sysState.global && sysState.global.tank_level_pct !== undefined
        ? sysState.global.tank_level_pct
        : waterTank
          ? waterTank.level_pct
          : null;
    const hasTankLevel = tankLevelPct !== null && tankLevelPct !== undefined && Number.isFinite(Number(tankLevelPct));
    const capacity =
      settings && settings.tank_capacity_litres !== undefined
        ? settings.tank_capacity_litres
        : waterTank
          ? waterTank.capacity_litres
          : null;
    const lowThreshold =
      settings && settings.low_tank_threshold_pct !== undefined && settings.low_tank_threshold_pct !== null
        ? Number(settings.low_tank_threshold_pct)
        : 15;

    if ($("card-tank-level")) {
      $("card-tank-level").textContent = hasTankLevel ? `${Number(tankLevelPct)}%` : "Unavailable";
    }
    if ($("card-tank-progress")) {
      $("card-tank-progress").style.width = hasTankLevel ? `${Math.max(0, Math.min(100, Number(tankLevelPct)))}%` : "0%";
    }
    if ($("card-tank-track")) {
      $("card-tank-track").setAttribute("aria-valuenow", hasTankLevel ? String(tankLevelPct) : "0");
    }

    const litresEl = $("card-tank-litres");
    if (litresEl) {
      if (capacity === null || capacity === undefined) {
        litresEl.textContent = "Capacity not configured";
      } else if (!hasTankLevel) {
        litresEl.textContent = `Capacity: ${capacity} L • Level unavailable`;
      } else {
        const estLitres = Math.round(((Number(tankLevelPct) / 100) * Number(capacity)) * 10) / 10;
        litresEl.textContent = `${estLitres.toLocaleString()} / ${Number(capacity).toLocaleString()} L (est.)`;
      }
    }

    const tankBadge = $("card-tank-badge");
    if (!hasTankLevel) {
      setStatusBadge(tankBadge, "neutral", "Unavailable");
    } else if (Number(tankLevelPct) === 0) {
      setStatusBadge(tankBadge, "error", "Empty");
    } else if (Number(tankLevelPct) <= lowThreshold) {
      setStatusBadge(tankBadge, "warning", isSimulation ? "Low (Sim)" : "Low");
    } else {
      setStatusBadge(tankBadge, "info", isSimulation ? "Sufficient (Sim)" : "Sufficient");
    }

    // Card 4: Rain Detection
    const rainDetected =
      sysState && sysState.global ? sysState.global.rain_detected : null;
    const rainValEl = $("card-rain-value");
    const rainSubEl = $("card-rain-sub");
    const rainBadgeEl = $("card-rain-badge");

    if (rainDetected === null || rainDetected === undefined) {
      if (rainValEl) rainValEl.textContent = "Unavailable";
      if (rainSubEl) rainSubEl.textContent = "Precipitation sensor unavailable";
      setStatusBadge(rainBadgeEl, "neutral", "Unavailable");
    } else if (Boolean(rainDetected)) {
      if (rainValEl) rainValEl.textContent = "Rain Detected";
      if (rainSubEl) rainSubEl.textContent = isSimulation ? "Simulated precipitation alert" : "Active precipitation sensor";
      setStatusBadge(rainBadgeEl, "warning", "Rain Warning");
    } else {
      if (rainValEl) rainValEl.textContent = "No Rain";
      if (rainSubEl) rainSubEl.textContent = isSimulation ? "Precipitation sensor (Simulated)" : "Precipitation sensor (Live)";
      setStatusBadge(rainBadgeEl, "success", "Dry Conditions");
    }
  }

  function findLastIrrigationTimeForZone(zoneNumber) {
    const events =
      state.history && Array.isArray(state.history.events)
        ? state.history.events
        : [];
    const match = events.find(function (ev) {
      return ev.zone_number === zoneNumber;
    });
    if (!match || !match.start_time) {
      return "No recorded cycles";
    }
    return formatTimestampLocal(match.start_time);
  }

  function renderIrrigationStatusSection() {
    const sysState = state.systemState;
    const settings = state.settings;
    const activeMode =
      (sysState && sysState.data_mode) || (settings && settings.data_mode) || null;
    const isSimulation = activeMode === "simulation";

    // Shared pump status — NEVER inferred from pump_command
    const pumpStatus =
      sysState && sysState.global && sysState.global.pump_status
        ? String(sysState.global.pump_status).toUpperCase()
        : null;
    const pumpPill = $("global-pump-status-pill");
    if (pumpStatus === "ON") {
      setStatusBadge(pumpPill, "success", `Shared Pump: ON${isSimulation ? " (Sim)" : ""}`);
    } else if (pumpStatus === "OFF") {
      setStatusBadge(pumpPill, "neutral", `Shared Pump: OFF${isSimulation ? " (Sim)" : ""}`);
    } else {
      setStatusBadge(pumpPill, "neutral", "Shared Pump: Unavailable");
    }

    // Shared irrigation mode indicator
    const irrModeRaw =
      sysState && sysState.global && sysState.global.irrigation_mode
        ? String(sysState.global.irrigation_mode).toLowerCase()
        : null;
    const autoPill = $("irr-mode-pill-auto");
    const manualPill = $("irr-mode-pill-manual");
    const modeUnknownEl = $("irr-mode-unavailable-note");

    if (autoPill && manualPill) {
      if (irrModeRaw === "automatic") {
        autoPill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm bg-light-primary-container text-light-on-primary-container shadow-sm whitespace-nowrap";
        manualPill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm text-light-on-surface-variant";
        if (modeUnknownEl) modeUnknownEl.hidden = true;
      } else if (irrModeRaw === "manual") {
        manualPill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm bg-light-primary-container text-light-on-primary-container shadow-sm whitespace-nowrap";
        autoPill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm text-light-on-surface-variant";
        if (modeUnknownEl) modeUnknownEl.hidden = true;
      } else {
        autoPill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm text-light-on-surface-variant";
        manualPill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm text-light-on-surface-variant";
        if (modeUnknownEl) modeUnknownEl.hidden = false;
      }
    }

    // Global summary strip inside Irrigation Status
    if ($("global-esp32-status-val")) {
      if (isSimulation) {
        $("global-esp32-status-val").textContent = "N/A (Simulated)";
      } else if (sysState && sysState.device && sysState.device.connected === true) {
        $("global-esp32-status-val").textContent = "Connected";
      } else if (sysState && sysState.device && sysState.device.connected === false) {
        $("global-esp32-status-val").textContent = "Disconnected";
      } else {
        $("global-esp32-status-val").textContent = "Unavailable";
      }
    }

    if ($("global-tank-status-val")) {
      const tankPct = sysState && sysState.global ? sysState.global.tank_level_pct : null;
      const cap = settings ? settings.tank_capacity_litres : null;
      if (tankPct === null || tankPct === undefined) {
        $("global-tank-status-val").textContent = "Unavailable";
      } else if (cap === null || cap === undefined) {
        $("global-tank-status-val").textContent = `${tankPct}% (Capacity not set)`;
      } else {
        $("global-tank-status-val").textContent = `${tankPct}%`;
      }
    }

    if ($("global-rain-status-val")) {
      const rain = sysState && sysState.global ? sysState.global.rain_detected : null;
      $("global-rain-status-val").textContent =
        rain === null || rain === undefined
          ? "Unavailable"
          : Boolean(rain)
            ? "Rain Detected"
            : "No Rain";
    }

    // Zone 1 and Zone 2 side-by-side status cards
    const zones = sysState && Array.isArray(sysState.zones) ? sysState.zones : [];
    [1, 2].forEach(function (num) {
      const z = zones.find(function (item) { return item.zone_number === num; }) || null;
      const cropEl = $(`z${num}-status-crop`);
      const moistEl = $(`z${num}-status-moisture`);
      const rangeEl = $(`z${num}-status-range`);
      const valveEl = $(`z${num}-status-valve`);
      const irrEl = $(`z${num}-status-irrigation`);
      const lastEl = $(`z${num}-status-last-run`);

      if (!z) {
        if (cropEl) cropEl.textContent = "Unavailable";
        if (moistEl) moistEl.textContent = "Unavailable";
        if (rangeEl) rangeEl.textContent = "Unavailable";
        if (valveEl) valveEl.textContent = "Unavailable";
        if (irrEl) irrEl.textContent = "Unavailable";
        if (lastEl) lastEl.textContent = findLastIrrigationTimeForZone(num);
        return;
      }

      if (cropEl) cropEl.textContent = z.crop ? z.crop : "Crop not assigned";
      if (moistEl) {
        moistEl.textContent =
          z.soil_moisture_pct !== null && z.soil_moisture_pct !== undefined
            ? `${z.soil_moisture_pct}%`
            : "Unavailable";
      }
      if (rangeEl) {
        rangeEl.textContent =
          z.crop && z.min_moisture !== null && z.max_moisture !== null
            ? `${z.min_moisture}–${z.max_moisture}%`
            : "Not configured";
      }
      // Do NOT infer valve status from commands; display Unavailable if missing
      if (valveEl) {
        valveEl.textContent = z.valve_status ? String(z.valve_status) : "Unavailable";
      }
      if (irrEl) {
        if (!z.crop) {
          irrEl.textContent = "Crop not assigned";
        } else if (z.irrigation_status) {
          const text = String(z.irrigation_status).replace(/_/g, " ");
          irrEl.textContent = text.charAt(0).toUpperCase() + text.slice(1);
        } else {
          irrEl.textContent = "Unavailable";
        }
      }
      if (lastEl) {
        lastEl.textContent = findLastIrrigationTimeForZone(num);
      }
    });
  }

  function renderSoilMoistureChart() {
    const emptyEl = $("moisture-chart-empty");
    const canvas = $("soilMoistureChart");
    const thresholdNoteEl = $("moisture-threshold-note");
    const analytics = state.analytics;

    if (thresholdNoteEl && analytics && analytics.moisture_thresholds) {
      const t1 = analytics.moisture_thresholds.zone1;
      const t2 = analytics.moisture_thresholds.zone2;
      const parts = [];
      if (t1 && t1.crop && t1.min_moisture !== null && t1.max_moisture !== null) {
        parts.push(`Z1 (${t1.crop}): ${t1.min_moisture}–${t1.max_moisture}%`);
      } else {
        parts.push("Z1: Not configured");
      }
      if (t2 && t2.crop && t2.min_moisture !== null && t2.max_moisture !== null) {
        parts.push(`Z2 (${t2.crop}): ${t2.min_moisture}–${t2.max_moisture}%`);
      } else {
        parts.push("Z2: Unassigned");
      }
      thresholdNoteEl.textContent = `Reference thresholds — ${parts.join(" • ")}`;
    }

    const points =
      analytics && Array.isArray(analytics.soil_moisture_trends)
        ? analytics.soil_moisture_trends
        : [];

    if (points.length === 0) {
      if (emptyEl) emptyEl.hidden = false;
      if (canvas) canvas.hidden = true;
      if (state.moistureChart) {
        state.moistureChart.destroy();
        state.moistureChart = null;
      }
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (canvas) canvas.hidden = false;
    if (!global.Chart || !canvas) return;

    const labels = points.map(function (pt) {
      return formatChartTimestamp(pt.timestamp, state.moistureRange);
    });
    const z1Values = points.map(function (pt) {
      return pt.zone1_moisture_pct !== undefined ? pt.zone1_moisture_pct : null;
    });
    const z2Values = points.map(function (pt) {
      return pt.zone2_moisture_pct !== undefined ? pt.zone2_moisture_pct : null;
    });

    const chartConfig = {
      type: "line",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Zone 1 Soil Moisture (%)",
            data: z1Values,
            borderColor: "#14532D",
            backgroundColor: "rgba(34, 197, 94, 0.14)",
            borderWidth: 2.5,
            pointBackgroundColor: "#14532D",
            pointBorderColor: "#FFFFFF",
            pointBorderWidth: 2,
            pointRadius: 3.5,
            spanGaps: false,
            fill: true,
            tension: 0.3,
          },
          {
            label: "Zone 2 Soil Moisture (%)",
            data: z2Values,
            borderColor: "#22C55E",
            backgroundColor: "rgba(34, 197, 94, 0.05)",
            borderDash: [5, 4],
            borderWidth: 2.5,
            pointBackgroundColor: "#22C55E",
            pointBorderColor: "#FFFFFF",
            pointBorderWidth: 2,
            pointRadius: 3.5,
            spanGaps: false,
            fill: false,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: true,
            position: "bottom",
            labels: { color: "#5C5F5B", font: { family: "Inter", size: 11 } },
          },
          tooltip: {
            backgroundColor: "#191C19",
            callbacks: {
              label: function (ctx) {
                const v = ctx.parsed.y;
                return v === null || v === undefined
                  ? `${ctx.dataset.label}: Unavailable`
                  : `${ctx.dataset.label}: ${v}%`;
              },
            },
          },
        },
        scales: {
          y: {
            min: 0,
            max: 100,
            ticks: {
              stepSize: 20,
              color: "#5C5F5B",
              font: { family: "Inter", size: 11 },
              callback: function (val) { return `${val}%`; },
            },
            grid: { color: "#EFF2EB" },
            border: { display: false },
          },
          x: {
            ticks: { color: "#5C5F5B", font: { family: "Inter", size: 11 } },
            grid: { display: false },
            border: { display: false },
          },
        },
      },
    };

    if (state.moistureChart) {
      state.moistureChart.data = chartConfig.data;
      state.moistureChart.update();
    } else {
      state.moistureChart = new global.Chart(canvas.getContext("2d"), chartConfig);
    }
  }

  function renderWaterConsumptionChart() {
    const emptyEl = $("water-chart-empty");
    const canvas = $("waterConsumptionChart");
    const totalEl = $("water-total-estimated");
    const breakdownEl = $("water-zone-breakdown");
    const summary = state.waterSummary;

    if (summary && summary.consumption) {
      const c = summary.consumption;
      if (totalEl) {
        totalEl.textContent = `${Number(c.combined_estimated_litres || 0).toLocaleString()} Litres (est.)`;
      }
      if (breakdownEl) {
        breakdownEl.textContent = `Z1: ${Number(c.zone1_estimated_litres || 0).toLocaleString()} L • Z2: ${Number(c.zone2_estimated_litres || 0).toLocaleString()} L`;
      }
    } else {
      if (totalEl) totalEl.textContent = "Unavailable";
      if (breakdownEl) breakdownEl.textContent = "Estimated (no flow sensor)";
    }

    const daily =
      summary && Array.isArray(summary.daily_usage) ? summary.daily_usage : [];

    if (daily.length === 0) {
      if (emptyEl) emptyEl.hidden = false;
      if (canvas) canvas.hidden = true;
      if (state.waterChart) {
        state.waterChart.destroy();
        state.waterChart = null;
      }
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (canvas) canvas.hidden = false;
    if (!global.Chart || !canvas) return;

    const labels = daily.map(function (row) { return row.date; });
    const z1Data = daily.map(function (row) { return row.zone1_estimated_litres || 0; });
    const z2Data = daily.map(function (row) { return row.zone2_estimated_litres || 0; });

    const chartConfig = {
      type: "bar",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Zone 1 Estimated (L)",
            data: z1Data,
            backgroundColor: "#14532D",
            borderRadius: 4,
          },
          {
            label: "Zone 2 Estimated (L)",
            data: z2Data,
            backgroundColor: "#22C55E",
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: true,
            position: "bottom",
            labels: { color: "#5C5F5B", font: { family: "Inter", size: 11 } },
          },
          tooltip: {
            backgroundColor: "#191C19",
            callbacks: {
              label: function (ctx) { return `${ctx.dataset.label}: ${ctx.parsed.y} L (est.)`; },
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              color: "#5C5F5B",
              font: { family: "Inter", size: 11 },
              callback: function (val) { return `${val} L`; },
            },
            grid: { color: "#EFF2EB" },
            border: { display: false },
          },
          x: {
            ticks: { color: "#5C5F5B", font: { family: "Inter", size: 11 } },
            grid: { display: false },
            border: { display: false },
          },
        },
      },
    };

    if (state.waterChart) {
      state.waterChart.data = chartConfig.data;
      state.waterChart.update();
    } else {
      state.waterChart = new global.Chart(canvas.getContext("2d"), chartConfig);
    }
  }

  function renderRecentActivityTable(historyErrorMsg) {
    const wrapper = $("activity-table-wrapper");
    const tbody = $("activity-table-body");
    const emptyEl = $("activity-empty-state");
    const errorEl = $("activity-error-state");
    const errorTextEl = $("activity-error-text");

    if (historyErrorMsg) {
      if (wrapper) wrapper.hidden = true;
      if (emptyEl) emptyEl.hidden = true;
      if (errorEl) errorEl.hidden = false;
      if (errorTextEl) errorTextEl.textContent = historyErrorMsg;
      return;
    }

    if (errorEl) errorEl.hidden = true;

    const events =
      state.history && Array.isArray(state.history.events)
        ? state.history.events
        : [];

    if (events.length === 0) {
      if (wrapper) wrapper.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (wrapper) wrapper.hidden = false;
    if (!tbody) return;

    tbody.innerHTML = events
      .map(function (ev) {
        const dtLabel = ev.start_time ? formatTimestampLocal(ev.start_time) : "—";
        const zoneLabel = ev.zone_name || (ev.zone_number ? `Zone ${ev.zone_number}` : "—");
        const cropLabel = ev.crop_name || "Unassigned";
        const durLabel =
          ev.duration_minutes !== null && ev.duration_minutes !== undefined
            ? `${ev.duration_minutes} min`
            : "—";
        const waterLabel =
          ev.estimated_water_litres !== null && ev.estimated_water_litres !== undefined
            ? `${ev.estimated_water_litres} L (est.)`
            : "Not recorded";
        const modeText = String(ev.irrigation_mode || "—").toUpperCase();
        const isAuto = modeText === "AUTOMATIC";
        const modeClass = isAuto
          ? "bg-success-container text-on-success-container"
          : "bg-warning-container text-on-warning-container";
        const statusText = String(ev.status || "RECORDED").toUpperCase();
        const dataSourceTag = ev.data_mode === "live" ? "Live" : "Sim";

        return `
          <tr class="hover:bg-light-surface-container-low transition-colors duration-state-change">
            <td class="py-gutter-sm px-gutter-lg">
              <span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(dtLabel)}</span>
            </td>
            <td class="py-gutter-sm px-gutter-lg">
              <span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface">${API.escapeHTML(zoneLabel)}</span>
            </td>
            <td class="py-gutter-sm px-gutter-lg">
              <span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface">${API.escapeHTML(cropLabel)}</span>
            </td>
            <td class="py-gutter-sm px-gutter-lg">
              <span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(durLabel)}</span>
            </td>
            <td class="py-gutter-sm px-gutter-lg">
              <span class="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface">
                <span data-design-text-token="label-sm" class="font-label text-label-sm">${API.escapeHTML(statusText)} (${API.escapeHTML(dataSourceTag)})</span>
              </span>
            </td>
            <td class="py-gutter-sm px-gutter-lg">
              <span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(waterLabel)}</span>
            </td>
            <td class="py-gutter-sm px-gutter-lg">
              <span class="inline-flex items-center px-gutter-sm py-gutter-xs rounded-full ${modeClass}">
                <span data-design-text-token="label-sm" class="font-label text-label-sm">${API.escapeHTML(modeText)}</span>
              </span>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  function updateRangeButtonStyles(attrName, activeValue) {
    document.querySelectorAll(`[${attrName}]`).forEach(function (btn) {
      const active = btn.getAttribute(attrName) === activeValue;
      if (active) {
        btn.classList.add("bg-light-primary", "text-light-on-primary", "shadow-sm");
        btn.classList.remove("text-light-on-surface-variant");
      } else {
        btn.classList.remove("bg-light-primary", "text-light-on-primary", "shadow-sm");
        btn.classList.add("text-light-on-surface-variant");
      }
    });
  }

  async function updateMoistureChart(range) {
    if (range !== "today" && range !== "7d" && range !== "30d") return;
    state.moistureRange = range;
    updateRangeButtonStyles("data-moisture-range", range);

    try {
      const res = await API.getJSON(
        `/api/analytics/overview?range=${encodeURIComponent(range)}&zone=all&data_mode=active`
      );
      state.analytics = res;
      renderSoilMoistureChart();
    } catch (err) {
      setErrorBanner(`Unable to load soil moisture history (${range}): ${err.message}`, "error");
    }
  }

  async function updateWaterChart(range) {
    if (range !== "today" && range !== "7d" && range !== "30d") return;
    state.waterRange = range;
    updateRangeButtonStyles("data-water-range", range);

    try {
      const res = await API.getJSON(
        `/api/water/summary?range=${encodeURIComponent(range)}&zone=all&data_mode=active`
      );
      state.waterSummary = res;
      renderWaterConsumptionChart();
    } catch (err) {
      setErrorBanner(`Unable to load water summary (${range}): ${err.message}`, "error");
    }
  }

  async function refreshCurrentStateOnly() {
    try {
      const stateRes = await API.getJSON("/api/system/state");
      state.systemState = stateRes;
      state.lastSuccessfulRefresh = new Date();
      setErrorBanner(null);
      renderHeaderAndGlobalStatus(null);
      renderSensorCards();
      renderIrrigationStatusSection();
    } catch (err) {
      const staleNote = state.hasLoadedOnce
        ? `Live refresh failed (${err.message}). Retaining previous telemetry values.`
        : `Telemetry refresh failed: ${err.message}`;
      setErrorBanner(staleNote, "warning");
      renderHeaderAndGlobalStatus(err.message);
    }
  }

  async function refreshDashboard() {
    const btn = $("overview-refresh-btn");
    API.setButtonLoading(btn, true, "Refreshing...", "Refresh");

    if (!state.hasLoadedOnce) {
      if ($("sensor-cards-loading")) $("sensor-cards-loading").hidden = false;
      if ($("sensor-cards-live")) $("sensor-cards-live").hidden = true;
    }

    const errors = [];
    const results = await Promise.allSettled([
      API.getJSON("/api/system/settings"),
      API.getJSON("/api/system/state"),
      API.getJSON(
        `/api/analytics/overview?range=${encodeURIComponent(state.moistureRange)}&zone=all&data_mode=active`
      ),
      API.getJSON(
        `/api/water/summary?range=${encodeURIComponent(state.waterRange)}&zone=all&data_mode=active`
      ),
      API.getJSON("/api/irrigation/history?range=7d&zone=all&data_mode=active&page=1&per_page=5"),
    ]);

    const [settingsRes, stateRes, analyticsRes, waterRes, historyRes] = results;

    if (settingsRes.status === "fulfilled") {
      state.settings = settingsRes.value.settings || null;
    } else {
      errors.push(`Settings: ${settingsRes.reason.message}`);
    }

    let stateErrMsg = null;
    if (stateRes.status === "fulfilled") {
      state.systemState = stateRes.value;
      state.lastSuccessfulRefresh = new Date();
    } else {
      stateErrMsg = stateRes.reason.message;
      errors.push(`System state: ${stateErrMsg}`);
    }

    if (analyticsRes.status === "fulfilled") {
      state.analytics = analyticsRes.value;
    } else {
      errors.push(`Analytics: ${analyticsRes.reason.message}`);
    }

    if (waterRes.status === "fulfilled") {
      state.waterSummary = waterRes.value;
    } else {
      errors.push(`Water summary: ${waterRes.reason.message}`);
    }

    let historyErrMsg = null;
    if (historyRes.status === "fulfilled") {
      state.history = historyRes.value;
    } else {
      historyErrMsg = historyRes.reason.message;
      errors.push(`History: ${historyErrMsg}`);
    }

    state.hasLoadedOnce = true;

    renderHeaderAndGlobalStatus(stateErrMsg);
    renderSensorCards();
    renderIrrigationStatusSection();
    renderSoilMoistureChart();
    renderWaterConsumptionChart();
    renderRecentActivityTable(historyErrMsg);

    if (errors.length > 0 && state.settings && state.settings.data_mode !== "live") {
      setErrorBanner(errors.join(" | "), "warning");
    } else if (errors.length > 0 && !stateErrMsg) {
      setErrorBanner(errors.join(" | "), "warning");
    } else if (errors.length === 0) {
      setErrorBanner(null);
    }

    API.setButtonLoading(btn, false, "Refreshing...", "Refresh");
  }

  function initSidebar() {
    const sidebar = $("app-sidebar");
    const backdrop = $("sidebar-backdrop");
    const openBtn = $("open-sidebar-btn");
    const closeBtn = $("close-sidebar-btn");

    if (openBtn && sidebar && backdrop) {
      openBtn.addEventListener("click", function () {
        sidebar.classList.remove("-translate-x-full");
        backdrop.classList.remove("hidden");
      });
    }
    if (closeBtn && sidebar && backdrop) {
      closeBtn.addEventListener("click", function () {
        sidebar.classList.add("-translate-x-full");
        backdrop.classList.add("hidden");
      });
    }
    if (backdrop && sidebar) {
      backdrop.addEventListener("click", function () {
        sidebar.classList.add("-translate-x-full");
        backdrop.classList.add("hidden");
      });
    }
  }

  function stopPolling() {
    if (state.refreshTimerId !== null) {
      clearInterval(state.refreshTimerId);
      state.refreshTimerId = null;
    }
  }

  // Expose handlers for HTML buttons
  global.refreshDashboard = refreshDashboard;
  global.updateMoistureChart = updateMoistureChart;
  global.updateWaterChart = updateWaterChart;

  document.addEventListener("DOMContentLoaded", function () {
    initSidebar();
    updateRangeButtonStyles("data-moisture-range", state.moistureRange);
    updateRangeButtonStyles("data-water-range", state.waterRange);
    if (global.lucide) global.lucide.createIcons();

    refreshDashboard();
    state.refreshTimerId = setInterval(refreshCurrentStateOnly, REFRESH_INTERVAL_MS);
  });

  global.addEventListener("beforeunload", stopPolling);
  global.addEventListener("pagehide", stopPolling);
})(window);
