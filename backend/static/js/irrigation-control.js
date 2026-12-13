/**
 * AGROPULSE Two-Zone Irrigation Control & Monitoring Controller
 * Connects frontend/agropulse_irrigation_control.html to:
 *   - GET /api/system/state
 *   - GET /api/system/settings
 *   - GET /api/zones
 *   - GET /api/water/summary
 *   - GET /api/irrigation/history
 *   - PUT /api/simulation/state (STRICTLY when data_mode === 'simulation' only)
 *
 * No Blynk write commands or automatic irrigation execution are performed here.
 */
(function (global) {
  "use strict";

  const API = global.AgroPulseAPI;
  const REFRESH_INTERVAL_MS = 15000;

  const state = {
    systemState: null,
    settings: null,
    zones: [],
    waterSummary: null,
    history: null,
    lastSuccessfulRefresh: null,
    refreshTimerId: null,
    hasLoadedOnce: false,
    pendingAction: null,
    isSubmittingSimulation: false,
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

  function setStatusPill(el, variant, text) {
    if (!el) return;
    const dot = el.querySelector("[data-badge-dot]");
    const label = el.querySelector("[data-badge-text]") || el;

    const containerClasses = {
      success:
        "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container whitespace-nowrap shrink-0",
      warning:
        "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-warning-container text-on-warning-container whitespace-nowrap shrink-0",
      error:
        "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-error-container text-on-error-container whitespace-nowrap shrink-0",
      info:
        "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-info-container text-on-info-container whitespace-nowrap shrink-0",
      neutral:
        "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface-variant whitespace-nowrap shrink-0",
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

  function setSimpleBadge(el, variant, text) {
    if (!el) return;
    const map = {
      success: "px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container font-label text-label-sm whitespace-nowrap",
      warning: "px-gutter-sm py-gutter-xs rounded-full bg-warning-container text-on-warning-container font-label text-label-sm whitespace-nowrap",
      error: "px-gutter-sm py-gutter-xs rounded-full bg-error-container text-on-error-container font-label text-label-sm whitespace-nowrap",
      info: "px-gutter-sm py-gutter-xs rounded-full bg-info-container text-on-info-container font-label text-label-sm whitespace-nowrap",
      neutral: "px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface-variant font-label text-label-sm whitespace-nowrap",
    };
    el.className = map[variant] || map.neutral;
    el.textContent = text;
  }

  function showAlertBanner(title, desc, variant) {
    const banner = $("control-alert-banner");
    const icon = $("control-alert-icon");
    const titleEl = $("control-alert-title");
    const descEl = $("control-alert-desc");
    if (!banner || !titleEl || !descEl) return;

    if (!title) {
      banner.hidden = true;
      return;
    }

    const styles = {
      error: "rounded-md px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-md border bg-error-container border-error text-on-error-container",
      warning: "rounded-md px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-md border bg-warning-container border-warning text-on-warning-container",
      info: "rounded-md px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-md border bg-info-container border-info text-on-info-container",
    };

    banner.hidden = false;
    banner.className = styles[variant] || styles.warning;
    titleEl.textContent = title;
    descEl.textContent = desc;
    if (icon) {
      icon.setAttribute("data-lucide", variant === "error" ? "alert-circle" : "alert-triangle");
    }
    if (global.lucide) global.lucide.createIcons();
  }

  function showCommandFeedback(msg, variant) {
    const pill = $("cmd-feedback-pill");
    const txt = $("cmd-feedback-text");
    if (!pill || !txt) return;

    pill.hidden = false;
    txt.textContent = msg;
    if (variant === "error") {
      pill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-error-container text-on-error-container";
    } else if (variant === "warning") {
      pill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-warning-container text-on-warning-container";
    } else {
      pill.className = "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container";
    }
  }

  function getActiveDataMode() {
    if (state.systemState && state.systemState.data_mode) {
      return state.systemState.data_mode;
    }
    if (state.settings && state.settings.data_mode) {
      return state.settings.data_mode;
    }
    return null;
  }

  function findZoneState(zoneNumber) {
    if (state.systemState && Array.isArray(state.systemState.zones)) {
      const fromState = state.systemState.zones.find(function (z) {
        return z.zone_number === zoneNumber;
      });
      if (fromState) return fromState;
    }
    const fromDb = state.zones.find(function (z) {
      return z.zone_number === zoneNumber;
    });
    if (!fromDb) return null;
    return {
      zone_number: fromDb.zone_number,
      zone_name: fromDb.zone_name,
      crop: fromDb.crop ? fromDb.crop.name : null,
      min_moisture: fromDb.min_moisture,
      max_moisture: fromDb.max_moisture,
      soil_moisture_pct: null,
      valve_status: null,
      irrigation_status: null,
      enabled: fromDb.enabled,
    };
  }

  function renderHeaderAndAlerts(stateErrMsg) {
    const mode = getActiveDataMode();
    const isLive = mode === "live";
    const isSim = mode === "simulation";
    const sysState = state.systemState;
    const settings = state.settings;

    if ($("header-updated-label")) {
      $("header-updated-label").textContent = state.lastSuccessfulRefresh
        ? `Updated: ${state.lastSuccessfulRefresh.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`
        : "Not updated yet";
    }

    if (settings && $("farm-header-name")) {
      $("farm-header-name").textContent = settings.farm_name
        ? `${settings.farm_name}${settings.farm_location ? " — " + settings.farm_location : ""}`
        : "AGROPULSE Farm";
    }

    const topBadge = $("topbar-iot-badge");
    const espPill = $("header-esp32-pill");
    const sysPill = $("header-system-pill");
    const sidebarStatus = $("sidebar-device-status");

    if (isSim) {
      setStatusPill(topBadge, "info", "Simulation Mode");
      setStatusPill(espPill, "info", "ESP32: N/A (Simulation)");
      if (sidebarStatus) sidebarStatus.textContent = "Simulated";
    } else if (isLive) {
      if (stateErrMsg || !sysState) {
        setStatusPill(topBadge, "error", "Live Unavailable");
        setStatusPill(espPill, "error", "ESP32: Unavailable");
        if (sidebarStatus) sidebarStatus.textContent = "Unavailable";
      } else if (sysState.device && sysState.device.connected === true) {
        setStatusPill(topBadge, "success", "Live Mode");
        setStatusPill(espPill, "success", "ESP32: Connected");
        if (sidebarStatus) sidebarStatus.textContent = "Connected";
      } else {
        setStatusPill(topBadge, "error", "ESP32 Disconnected");
        setStatusPill(espPill, "error", "ESP32: Disconnected");
        if (sidebarStatus) sidebarStatus.textContent = "Offline";
      }
    } else {
      setStatusPill(topBadge, "neutral", "Loading Mode");
      setStatusPill(espPill, "neutral", "ESP32: Checking...");
    }

    // Determine primary safety / alert banner
    const g = sysState && sysState.global ? sysState.global : {};
    const lowThresh = settings && settings.low_tank_threshold_pct !== undefined
      ? Number(settings.low_tank_threshold_pct)
      : 15;
    const tankPct = g.tank_level_pct;
    const rainDetected = g.rain_detected;

    if (isLive && stateErrMsg) {
      setStatusPill(sysPill, "error", "Telemetry Unavailable");
      showAlertBanner(
        "Live Telemetry Unavailable",
        `${stateErrMsg} Hardware control remains disabled and simulation values are not substituted.`,
        "error"
      );
    } else if (isLive && sysState && sysState.device && sysState.device.connected === false) {
      setStatusPill(sysPill, "error", "ESP32 Offline");
      showAlertBanner(
        "ESP32 Controller Disconnected",
        (sysState.device && sysState.device.warning) ||
          "ESP32 is disconnected from Blynk Cloud. Missing readings remain unavailable.",
        "error"
      );
    } else if (tankPct !== null && tankPct !== undefined && Number(tankPct) <= lowThresh) {
      setStatusPill(sysPill, "warning", "Low Tank Warning");
      showAlertBanner(
        `Low Water Tank Warning (${tankPct}%)`,
        `Tank level is at or below the configured ${lowThresh}% safety threshold.`,
        "warning"
      );
    } else if (rainDetected === true) {
      setStatusPill(sysPill, "info", "Rain Detected");
      showAlertBanner(
        "Rain Detected",
        isSim
          ? "Simulated rain sensor is active."
          : "Live rain detection sensor reports rain active.",
        "info"
      );
    } else if (isSim) {
      setStatusPill(sysPill, "info", "Simulation Active");
      showAlertBanner(null);
    } else if (isLive) {
      setStatusPill(sysPill, "success", "Live Read-Only");
      showAlertBanner(null);
    } else {
      setStatusPill(sysPill, "neutral", "Awaiting Data");
    }
  }

  function renderSharedPumpPanel() {
    const mode = getActiveDataMode();
    const isSim = mode === "simulation";
    const isLive = mode === "live";
    const sysState = state.systemState;
    const settings = state.settings;
    const g = sysState && sysState.global ? sysState.global : {};

    // Strictly read pump_status; NEVER infer from pump_command
    const pumpStatus = g.pump_status ? String(g.pump_status).toUpperCase() : null;
    const ring = $("pump-icon-ring");
    const badge = $("pump-status-badge");
    const btn = $("main-pump-btn");
    const btnIcon = $("main-pump-btn-icon");
    const btnLabel = $("main-pump-btn-label");

    if (pumpStatus === "ON") {
      if (ring) {
        ring.className = "w-16 h-16 rounded-lg bg-success-container border border-fresh-green text-on-success-container flex items-center justify-center shrink-0 transition-colors duration-state-change";
      }
      setStatusPill(badge, "success", `Shared Pump: ON${isSim ? " (Sim)" : ""}`);
    } else if (pumpStatus === "OFF") {
      if (ring) {
        ring.className = "w-16 h-16 rounded-lg bg-light-surface-container border border-light-outline-variant text-light-on-surface-variant flex items-center justify-center shrink-0 transition-colors duration-state-change";
      }
      setStatusPill(badge, "neutral", `Shared Pump: OFF${isSim ? " (Sim)" : ""}`);
    } else {
      if (ring) {
        ring.className = "w-16 h-16 rounded-lg bg-light-surface-container border border-light-outline-variant text-light-on-surface-variant flex items-center justify-center shrink-0";
      }
      setStatusPill(badge, "neutral", "Shared Pump: Unavailable");
    }

    if ($("pump-subtitle-text")) {
      if (isSim) {
        $("pump-subtitle-text").textContent =
          "Shared DC Water Pump • Simulation Mode (software demo updates SQLite simulation_state only — does not operate hardware)";
      } else if (isLive) {
        $("pump-subtitle-text").textContent =
          "Shared DC Water Pump • Live Mode read-only monitoring (hardware control pending verified ESP32 firmware, relay wiring & Blynk write config)";
      } else {
        $("pump-subtitle-text").textContent = "Shared DC Water Pump • Loading system mode...";
      }
    }

    // Live restriction notice banner inside pump card
    const liveNoticeEl = $("live-hardware-notice");
    if (liveNoticeEl) {
      liveNoticeEl.hidden = !isLive;
    }

    // Action button: enabled ONLY in Simulation Mode
    if (btn && btnLabel) {
      if (isSim) {
        btn.disabled = false;
        const nextOn = pumpStatus !== "ON";
        btnLabel.textContent = nextOn ? "Simulate Pump ON" : "Simulate Pump OFF";
        btn.className = nextOn
          ? "inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded bg-light-primary text-light-on-primary hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary shadow-sm whitespace-nowrap"
          : "inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded bg-error text-on-error hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-error shadow-sm whitespace-nowrap";
        if (btnIcon) btnIcon.setAttribute("data-lucide", nextOn ? "play" : "square");
      } else {
        btn.disabled = true;
        btnLabel.textContent = "Hardware Control Disabled (Live)";
        btn.className = "inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded bg-light-surface-container text-light-on-surface-variant border border-light-outline-variant cursor-not-allowed opacity-75 whitespace-nowrap";
        if (btnIcon) btnIcon.setAttribute("data-lucide", "lock");
      }
    }

    // Telemetry Summary Strip inside Pump Card
    if ($("panel-data-mode-val")) {
      $("panel-data-mode-val").textContent = isSim ? "Simulation Mode" : isLive ? "Live Mode" : "Unavailable";
    }
    if ($("panel-mode-val")) {
      const globalIrrMode =
        (settings && settings.irrigation_mode) || g.irrigation_mode || null;
      $("panel-mode-val").textContent = globalIrrMode ? String(globalIrrMode).toUpperCase() : "Unavailable";
    }
    if ($("panel-esp32-val")) {
      if (isSim) {
        $("panel-esp32-val").textContent = "N/A (Simulated)";
      } else if (sysState && sysState.device && sysState.device.connected === true) {
        $("panel-esp32-val").textContent = "Connected";
      } else if (sysState && sysState.device && sysState.device.connected === false) {
        $("panel-esp32-val").textContent = "Disconnected";
      } else {
        $("panel-esp32-val").textContent = "Unavailable";
      }
    }
    if ($("panel-tank-prot-val")) {
      const lowProt = settings ? Boolean(settings.low_tank_protection_enabled) : null;
      const lvl = g.tank_level_pct;
      if (lowProt === null) {
        $("panel-tank-prot-val").textContent = "Unavailable";
      } else {
        $("panel-tank-prot-val").textContent = lowProt
          ? `Enabled (${lvl !== null && lvl !== undefined ? lvl + "%" : "Level N/A"})`
          : "Disabled";
      }
    }
    if ($("panel-rain-prot-val")) {
      const rainProt = settings ? Boolean(settings.rain_protection_enabled) : null;
      const rain = g.rain_detected;
      if (rainProt === null) {
        $("panel-rain-prot-val").textContent = "Unavailable";
      } else {
        const rainText = rain === null || rain === undefined ? "Sensor N/A" : rain ? "Rain" : "No Rain";
        $("panel-rain-prot-val").textContent = `${rainProt ? "Enabled" : "Disabled"} (${rainText})`;
      }
    }

    if (global.lucide) global.lucide.createIcons();
  }

  function renderTwoZoneValveCards() {
    const mode = getActiveDataMode();
    const isSim = mode === "simulation";
    const isLive = mode === "live";

    [1, 2].forEach(function (num) {
      const z = findZoneState(num);
      const cropEl = $(`z${num}-crop-val`);
      const moistEl = $(`z${num}-moisture-val`);
      const threshEl = $(`z${num}-threshold-val`);
      const valveBadgeEl = $(`z${num}-valve-badge`);
      const valveNoteEl = $(`z${num}-valve-note`);
      const irrStatusEl = $(`z${num}-irrigation-badge`);
      const btn = $(`z${num}-valve-btn`);
      const btnLabel = $(`z${num}-valve-btn-label`);

      if (!z) {
        if (cropEl) cropEl.textContent = "Unavailable";
        if (moistEl) moistEl.textContent = "Unavailable";
        if (threshEl) threshEl.textContent = "Unavailable";
        setSimpleBadge(valveBadgeEl, "neutral", "Unavailable");
        setSimpleBadge(irrStatusEl, "neutral", "Unavailable");
        if (btn) btn.disabled = true;
        return;
      }

      if (cropEl) cropEl.textContent = z.crop ? z.crop : "Crop not assigned";
      if (moistEl) {
        moistEl.textContent =
          z.soil_moisture_pct !== null && z.soil_moisture_pct !== undefined
            ? `${z.soil_moisture_pct}%`
            : "Unavailable";
      }
      if (threshEl) {
        threshEl.textContent =
          z.crop && z.min_moisture !== null && z.max_moisture !== null
            ? `${z.min_moisture}–${z.max_moisture}%`
            : "Not configured";
      }

      // Valve status strictly from telemetry (never inferred from commands)
      const vStatus = z.valve_status ? String(z.valve_status).toUpperCase() : null;
      if (vStatus === "OPEN") {
        setSimpleBadge(valveBadgeEl, "success", `OPEN${isSim ? " (Sim)" : ""}`);
        if (valveNoteEl) valveNoteEl.hidden = true;
      } else if (vStatus === "CLOSED") {
        setSimpleBadge(valveBadgeEl, "neutral", `CLOSED${isSim ? " (Sim)" : ""}`);
        if (valveNoteEl) valveNoteEl.hidden = true;
      } else {
        setSimpleBadge(valveBadgeEl, "neutral", "Unavailable");
        if (valveNoteEl) {
          valveNoteEl.hidden = false;
          valveNoteEl.textContent = isLive
            ? "Valve status unavailable – hardware feedback not configured."
            : "Valve status unavailable.";
        }
      }

      // Irrigation status
      if (!z.crop) {
        setSimpleBadge(irrStatusEl, "neutral", "Crop not assigned");
      } else if (z.irrigation_status) {
        const clean = String(z.irrigation_status).replace(/_/g, " ");
        const titleCase = clean.charAt(0).toUpperCase() + clean.slice(1);
        const variant =
          z.irrigation_status === "irrigating"
            ? "success"
            : z.irrigation_status === "disabled"
              ? "warning"
              : "neutral";
        setSimpleBadge(irrStatusEl, variant, titleCase);
      } else {
        setSimpleBadge(irrStatusEl, "neutral", "Unavailable");
      }

      // Simulation-only valve toggle button
      if (btn && btnLabel) {
        if (isSim) {
          btn.disabled = false;
          const nextOpen = vStatus !== "OPEN";
          btnLabel.textContent = nextOpen
            ? `Simulate Open Valve ${num}`
            : `Simulate Close Valve ${num}`;
          btn.className = nextOpen
            ? "w-full inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded bg-light-primary text-light-on-primary hover:opacity-95 shadow-sm transition-opacity"
            : "w-full inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded border border-light-outline-variant bg-light-surface text-light-on-surface hover:bg-light-surface-container-low transition-colors";
        } else {
          btn.disabled = true;
          btnLabel.textContent = "Hardware Control Disabled (Live)";
          btn.className = "w-full inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded bg-light-surface-container text-light-on-surface-variant border border-light-outline-variant cursor-not-allowed opacity-75";
        }
      }
    });
  }

  function renderGlobalModeCards() {
    const settings = state.settings;
    const rawMode =
      settings && settings.irrigation_mode
        ? String(settings.irrigation_mode).toUpperCase()
        : null;

    const autoCard = $("card-mode-auto");
    const manualCard = $("card-mode-manual");
    const autoBadge = $("badge-mode-auto");
    const manualBadge = $("badge-mode-manual");

    const z1 = findZoneState(1);
    const z2 = findZoneState(2);

    if ($("mode-auto-zones-summary")) {
      const z1Txt = z1 && z1.crop ? `Z1 ${z1.crop} (${z1.min_moisture}–${z1.max_moisture}%)` : "Z1 Unassigned";
      const z2Txt = z2 && z2.crop ? `Z2 ${z2.crop} (${z2.min_moisture}–${z2.max_moisture}%)` : "Z2 Unassigned";
      $("mode-auto-zones-summary").textContent = `${z1Txt} • ${z2Txt}`;
    }

    if (rawMode === "AUTOMATIC") {
      if (autoCard) autoCard.className = "h-full bg-light-primary-container/25 border-2 border-light-primary rounded-md p-gutter-lg shadow-sm flex flex-col justify-between gap-gutter-md transition-colors duration-state-change";
      if (manualCard) manualCard.className = "h-full bg-light-surface border border-light-outline-variant rounded-md p-gutter-lg shadow-sm flex flex-col justify-between gap-gutter-md transition-colors duration-state-change";
      if (autoBadge) autoBadge.hidden = false;
      if (manualBadge) manualBadge.hidden = true;
    } else if (rawMode === "MANUAL") {
      if (manualCard) manualCard.className = "h-full bg-light-primary-container/25 border-2 border-light-primary rounded-md p-gutter-lg shadow-sm flex flex-col justify-between gap-gutter-md transition-colors duration-state-change";
      if (autoCard) autoCard.className = "h-full bg-light-surface border border-light-outline-variant rounded-md p-gutter-lg shadow-sm flex flex-col justify-between gap-gutter-md transition-colors duration-state-change";
      if (manualBadge) manualBadge.hidden = false;
      if (autoBadge) autoBadge.hidden = true;
    } else {
      if (autoBadge) autoBadge.hidden = true;
      if (manualBadge) manualBadge.hidden = true;
    }
  }

  function renderSensorCardsAndSafety() {
    const mode = getActiveDataMode();
    const isSim = mode === "simulation";
    const sysState = state.systemState;
    const settings = state.settings;
    const g = sysState && sysState.global ? sysState.global : {};
    const waterTank = state.waterSummary && state.waterSummary.tank ? state.waterSummary.tank : null;
    const avail = state.waterSummary && state.waterSummary.sensor_availability ? state.waterSummary.sensor_availability : null;

    if ($("live-sensors-mode-note")) {
      $("live-sensors-mode-note").textContent = isSim
        ? "Simulated readings from SQLite simulation_state"
        : mode === "live"
          ? "Live Blynk telemetry (unmapped or offline pins show Unavailable)"
          : "Loading sensor telemetry...";
    }

    // Compact Zone 1 & Zone 2 Moisture Cards
    [1, 2].forEach(function (num) {
      const z = findZoneState(num);
      const valEl = $(`sensor-z${num}-val`);
      const barEl = $(`sensor-z${num}-bar`);
      const targetEl = $(`sensor-z${num}-target`);
      const statusEl = $(`sensor-z${num}-status`);

      if (!z || z.soil_moisture_pct === null || z.soil_moisture_pct === undefined) {
        if (valEl) valEl.textContent = "Unavailable";
        if (barEl) barEl.style.width = "0%";
      } else {
        if (valEl) valEl.textContent = `${z.soil_moisture_pct}%`;
        if (barEl) barEl.style.width = `${Math.max(0, Math.min(100, Number(z.soil_moisture_pct)))}%`;
      }

      if (!z || !z.crop) {
        if (targetEl) targetEl.textContent = "Crop not assigned";
        if (statusEl) {
          statusEl.textContent = "Crop not assigned";
          statusEl.className = "font-label text-label-sm text-light-on-surface-variant";
        }
      } else {
        if (targetEl) targetEl.textContent = `${z.crop}: ${z.min_moisture}–${z.max_moisture}%`;
        if (statusEl) {
          if (z.soil_moisture_pct === null || z.soil_moisture_pct === undefined) {
            statusEl.textContent = "Unavailable";
            statusEl.className = "font-label text-label-sm text-light-on-surface-variant";
          } else if (z.soil_moisture_pct < z.min_moisture) {
            statusEl.textContent = "Below Target";
            statusEl.className = "font-label text-label-sm text-warning";
          } else if (z.soil_moisture_pct > z.max_moisture) {
            statusEl.textContent = "Above Target";
            statusEl.className = "font-label text-label-sm text-info";
          } else {
            statusEl.textContent = "Optimal";
            statusEl.className = "font-label text-label-sm text-success";
          }
        }
      }
    });

    // Shared Water Tank Card
    const tankPct = g.tank_level_pct !== undefined ? g.tank_level_pct : waterTank ? waterTank.level_pct : null;
    const capacity = settings && settings.tank_capacity_litres !== undefined ? settings.tank_capacity_litres : null;
    const lowThresh = settings && settings.low_tank_threshold_pct !== undefined ? Number(settings.low_tank_threshold_pct) : 15;

    if ($("sensor-tank-val")) {
      $("sensor-tank-val").textContent = tankPct !== null && tankPct !== undefined ? `${tankPct}%` : "Unavailable";
    }
    if ($("sensor-tank-bar")) {
      $("sensor-tank-bar").style.width =
        tankPct !== null && tankPct !== undefined ? `${Math.max(0, Math.min(100, Number(tankPct)))}%` : "0%";
    }
    if ($("sensor-tank-meta")) {
      if (capacity === null || capacity === undefined) {
        $("sensor-tank-meta").textContent = `Capacity not configured • Min: ${lowThresh}%`;
      } else if (tankPct === null || tankPct === undefined) {
        $("sensor-tank-meta").textContent = `Capacity: ${capacity} L • Min: ${lowThresh}%`;
      } else {
        const estL = Math.round(((Number(tankPct) / 100) * Number(capacity)) * 10) / 10;
        $("sensor-tank-meta").textContent = `${estL} / ${capacity} L (est.)`;
      }
    }
    if ($("sensor-tank-status")) {
      if (tankPct === null || tankPct === undefined) {
        $("sensor-tank-status").textContent = "Unavailable";
        $("sensor-tank-status").className = "font-label text-label-sm text-light-on-surface-variant";
      } else if (Number(tankPct) <= lowThresh) {
        $("sensor-tank-status").textContent = Number(tankPct) === 0 ? "Empty" : "Low";
        $("sensor-tank-status").className = "font-label text-label-sm text-warning";
      } else {
        $("sensor-tank-status").textContent = "Sufficient";
        $("sensor-tank-status").className = "font-label text-label-sm text-info";
      }
    }

    // Rain Detection Card
    const rainVal = g.rain_detected;
    if ($("sensor-rain-val")) {
      $("sensor-rain-val").textContent =
        rainVal === null || rainVal === undefined ? "Unavailable" : rainVal ? "Rain Detected" : "No Rain";
    }
    if ($("sensor-rain-status")) {
      $("sensor-rain-status").textContent =
        rainVal === null || rainVal === undefined ? "Unavailable" : rainVal ? "Rain Active" : "Dry Conditions";
    }

    // Safety Monitoring Badges
    if ($("prot-water-badge")) {
      if (!settings) {
        setSimpleBadge($("prot-water-badge"), "neutral", "Unavailable");
      } else if (settings.low_tank_protection_enabled) {
        setSimpleBadge($("prot-water-badge"), "success", `Enabled (<=${lowThresh}%)`);
      } else {
        setSimpleBadge($("prot-water-badge"), "warning", "Disabled");
      }
    }
    if ($("prot-rain-badge")) {
      if (!settings) {
        setSimpleBadge($("prot-rain-badge"), "neutral", "Unavailable");
      } else if (settings.rain_protection_enabled) {
        setSimpleBadge($("prot-rain-badge"), "success", "Enabled");
      } else {
        setSimpleBadge($("prot-rain-badge"), "warning", "Disabled");
      }
    }
    if ($("prot-sensor-badge")) {
      if (!avail) {
        setSimpleBadge($("prot-sensor-badge"), "neutral", "Unavailable");
      } else {
        const s1 = avail.zone1_soil_moisture;
        const s2 = avail.zone2_soil_moisture;
        if (s1 === "available" && s2 === "available") {
          setSimpleBadge($("prot-sensor-badge"), "success", "Both Available");
        } else if (s1 === "available" || s2 === "available") {
          setSimpleBadge($("prot-sensor-badge"), "warning", "Partial (Z1/Z2)");
        } else {
          setSimpleBadge($("prot-sensor-badge"), "neutral", "Unavailable");
        }
      }
    }
    if ($("prot-pump-badge")) {
      if (isSim) {
        setSimpleBadge($("prot-pump-badge"), "info", "Simulated");
      } else if (mode === "live" && sysState && sysState.device && sysState.device.connected === true) {
        setSimpleBadge($("prot-pump-badge"), "success", "ESP32 Online");
      } else if (mode === "live" && sysState && sysState.device && sysState.device.connected === false) {
        setSimpleBadge($("prot-pump-badge"), "error", "ESP32 Offline");
      } else {
        setSimpleBadge($("prot-pump-badge"), "neutral", "Unavailable");
      }
    }
    if ($("interlock-tank-note")) {
      $("interlock-tank-note").textContent = `Low tank protection threshold: ${lowThresh}%`;
    }
  }

  function renderRecentActivityTable(historyErrorMsg) {
    const wrapper = $("activity-table-wrapper");
    const tbody = $("activity-table-body");
    const emptyEl = $("activity-empty-state");
    const errorEl = $("activity-error-state");
    const errorTxt = $("activity-error-text");

    if (historyErrorMsg) {
      if (wrapper) wrapper.hidden = true;
      if (emptyEl) emptyEl.hidden = true;
      if (errorEl) errorEl.hidden = false;
      if (errorTxt) errorTxt.textContent = historyErrorMsg;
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
        const modeClass =
          modeText === "AUTOMATIC"
            ? "bg-success-container text-on-success-container"
            : "bg-warning-container text-on-warning-container";
        const statusText = String(ev.status || "RECORDED").toUpperCase();
        const sourceTag = ev.data_mode === "live" ? "Live" : "Sim";

        return `
          <tr class="hover:bg-light-surface-container-low transition-colors duration-state-change">
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(dtLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface">${API.escapeHTML(zoneLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface">${API.escapeHTML(cropLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(durLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span class="px-gutter-sm py-gutter-xs rounded-full ${modeClass} font-label text-label-sm">${API.escapeHTML(modeText)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span class="px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface font-label text-label-sm">${API.escapeHTML(statusText)} (${API.escapeHTML(sourceTag)})</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(waterLabel)}</span></td>
          </tr>
        `;
      })
      .join("");
  }

  // Simulation-only confirmation actions (NEVER in Live Mode)
  function openSimulationConfirm(actionSpec) {
    if (getActiveDataMode() !== "simulation") {
      showCommandFeedback("Blocked: Simulation controls are disabled in Live Mode.", "error");
      return;
    }
    state.pendingAction = actionSpec;
    if ($("confirm-modal-title")) $("confirm-modal-title").textContent = actionSpec.title;
    if ($("confirm-modal-body")) $("confirm-modal-body").textContent = actionSpec.body;
    if ($("confirm-modal-submit-label")) $("confirm-modal-submit-label").textContent = actionSpec.submitLabel;
    if ($("confirm-modal")) $("confirm-modal").hidden = false;
  }

  function requestPumpAction() {
    if (getActiveDataMode() !== "simulation") {
      showCommandFeedback("Live Mode is monitoring-only; pump control is disabled.", "warning");
      return;
    }
    const currentStatus =
      state.systemState &&
      state.systemState.global &&
      state.systemState.global.pump_status;
    const nextPumpOn = String(currentStatus || "").toUpperCase() !== "ON";
    openSimulationConfirm({
      payload: { pump_on: nextPumpOn },
      title: nextPumpOn ? "Simulate Shared Pump ON" : "Simulate Shared Pump OFF",
      body: nextPumpOn
        ? "Confirm software simulation update: set shared simulated pump state to ON in SQLite simulation_state? Does not control physical hardware."
        : "Confirm software simulation update: set shared simulated pump state to OFF in SQLite simulation_state?",
      submitLabel: nextPumpOn ? "Simulate Pump ON" : "Simulate Pump OFF",
      successMsg: `Simulation updated: Shared Pump is now ${nextPumpOn ? "ON" : "OFF"}.`,
    });
  }

  function requestZoneValveAction(zoneNumber) {
    if (zoneNumber !== 1 && zoneNumber !== 2) return;
    if (getActiveDataMode() !== "simulation") {
      showCommandFeedback("Live Mode is monitoring-only; valve control is disabled.", "warning");
      return;
    }
    const z = findZoneState(zoneNumber);
    const currentlyOpen = z && String(z.valve_status || "").toUpperCase() === "OPEN";
    const nextOpen = !currentlyOpen;
    const fieldName = zoneNumber === 1 ? "zone1_valve_open" : "zone2_valve_open";
    const payload = {};
    payload[fieldName] = nextOpen;

    openSimulationConfirm({
      payload,
      title: `Simulate Zone ${zoneNumber} Valve ${nextOpen ? "OPEN" : "CLOSED"}`,
      body: `Confirm software simulation update: set Zone ${zoneNumber} simulated valve to ${
        nextOpen ? "OPEN" : "CLOSED"
      }? This does not automatically start the pump or switch physical hardware.`,
      submitLabel: nextOpen ? `Open Valve ${zoneNumber}` : `Close Valve ${zoneNumber}`,
      successMsg: `Simulation updated: Zone ${zoneNumber} Valve is now ${nextOpen ? "OPEN" : "CLOSED"}.`,
    });
  }

  function closeConfirmModal() {
    if ($("confirm-modal")) $("confirm-modal").hidden = true;
    state.pendingAction = null;
  }

  async function executeConfirmedAction() {
    const action = state.pendingAction;
    closeConfirmModal();
    if (!action || state.isSubmittingSimulation) return;

    if (getActiveDataMode() !== "simulation") {
      showCommandFeedback("Simulation update rejected: active data_mode is not simulation.", "error");
      return;
    }

    const submitBtn = $("confirm-modal-submit");
    state.isSubmittingSimulation = true;
    API.setButtonLoading(submitBtn, true, "Updating...", "Confirm");

    try {
      await API.putJSON("/api/simulation/state", action.payload);
      // Re-fetch authoritative system state after simulation update
      const refreshed = await API.getJSON("/api/system/state");
      state.systemState = refreshed;
      state.lastSuccessfulRefresh = new Date();
      renderAllSections(null, null);
      showCommandFeedback(action.successMsg, "success");
    } catch (err) {
      // Do NOT update displayed status optimistically on failure
      showCommandFeedback(`Simulation update failed: ${err.message}`, "error");
    } finally {
      state.isSubmittingSimulation = false;
      API.setButtonLoading(submitBtn, false, "Updating...", "Confirm");
    }
  }

  function renderAllSections(stateErrMsg, historyErrMsg) {
    renderHeaderAndAlerts(stateErrMsg);
    renderSharedPumpPanel();
    renderTwoZoneValveCards();
    renderGlobalModeCards();
    renderSensorCardsAndSafety();
    renderRecentActivityTable(historyErrMsg);
  }

  async function refreshCurrentStateOnly() {
    try {
      const stateRes = await API.getJSON("/api/system/state");
      state.systemState = stateRes;
      state.lastSuccessfulRefresh = new Date();
      renderAllSections(null, null);
    } catch (err) {
      const staleMsg = state.hasLoadedOnce
        ? `Live refresh failed (${err.message}). Retaining last known telemetry values.`
        : `Telemetry refresh failed: ${err.message}`;
      showAlertBanner("Stale Telemetry Notice", staleMsg, "warning");
      renderHeaderAndAlerts(err.message);
    }
  }

  async function refreshDashboard() {
    const refreshBtn = $("irrigation-refresh-btn");
    const loadingEl = $("control-loading-banner");
    API.setButtonLoading(refreshBtn, true, "Refreshing...", "Refresh");
    if (!state.hasLoadedOnce && loadingEl) {
      loadingEl.hidden = false;
    }

    const results = await Promise.allSettled([
      API.getJSON("/api/system/settings"),
      API.getJSON("/api/system/state"),
      API.getJSON("/api/zones"),
      API.getJSON("/api/water/summary?range=7d&zone=all&data_mode=active"),
      API.getJSON("/api/irrigation/history?range=7d&zone=all&data_mode=active&page=1&per_page=10"),
    ]);

    const [settingsRes, stateRes, zonesRes, waterRes, historyRes] = results;
    const errors = [];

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

    if (zonesRes.status === "fulfilled") {
      state.zones = Array.isArray(zonesRes.value.zones) ? zonesRes.value.zones : [];
    } else {
      errors.push(`Zones: ${zonesRes.reason.message}`);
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
    if (loadingEl) loadingEl.hidden = true;

    renderAllSections(stateErrMsg, historyErrMsg);

    if (errors.length === 0) {
      showCommandFeedback("System telemetry refreshed.", "success");
    } else if (!stateErrMsg) {
      showAlertBanner("Partial Data Refresh Error", errors.join(" | "), "warning");
    }

    API.setButtonLoading(refreshBtn, false, "Refreshing...", "Refresh");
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

  // Expose handlers cleanly for HTML attributes
  global.refreshDashboard = refreshDashboard;
  global.requestPumpAction = requestPumpAction;
  global.requestZoneValveAction = requestZoneValveAction;
  global.closeConfirmModal = closeConfirmModal;
  global.executeConfirmedAction = executeConfirmedAction;

  document.addEventListener("DOMContentLoaded", function () {
    initSidebar();
    if (global.lucide) global.lucide.createIcons();
    refreshDashboard();
    state.refreshTimerId = setInterval(refreshCurrentStateOnly, REFRESH_INTERVAL_MS);
  });

  global.addEventListener("beforeunload", stopPolling);
  global.addEventListener("pagehide", stopPolling);
})(window);
