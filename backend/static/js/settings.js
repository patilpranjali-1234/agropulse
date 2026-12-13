/**
 * AGROPULSE Settings Page Controller
 * Connects frontend/agropulse_settings.html to:
 *   - GET /api/system/settings
 *   - PUT /api/system/settings
 *   - GET /api/zones
 *   - GET /api/blynk/status (explicit user trigger only)
 */
(function (global) {
  "use strict";

  const API = global.AgroPulseAPI;

  const state = {
    settings: null,
    blynk: null,
    zones: [],
    loading: false,
  };

  function $(id) {
    return document.getElementById(id);
  }

  function showBanner(msg, type) {
    const box = $("settings-toast");
    const txt = $("settings-toast-msg");
    const icon = $("settings-toast-icon");
    if (!box || !txt) return;

    txt.textContent = msg;
    box.hidden = false;

    if (type === "error") {
      box.className =
        "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-error-container border-error text-on-error-container";
      if (icon) icon.setAttribute("data-lucide", "alert-circle");
    } else if (type === "warning") {
      box.className =
        "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-warning-container border-warning text-on-warning-container";
      if (icon) icon.setAttribute("data-lucide", "alert-triangle");
    } else {
      box.className =
        "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-success-container border-fresh-green/40 text-on-success-container";
      if (icon) icon.setAttribute("data-lucide", "check-circle-2");
    }

    if (global.lucide) {
      global.lucide.createIcons();
    }
  }

  function formatTankCapacity(value) {
    if (value === null || value === undefined || value === "") {
      return "Not configured";
    }
    const num = Number(value);
    if (!Number.isFinite(num)) return "Not configured";
    return `${Number.isInteger(num) ? num : num.toFixed(1)} Litres`;
  }

  function setStatusPill(el, variant, labelText) {
    if (!el) return;
    const dot = el.querySelector("[data-status-dot]");
    const textEl = el.querySelector("[data-status-text]") || el;

    const classes = {
      success: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container shrink-0",
      warning: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-warning-container text-on-warning-container shrink-0",
      error: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-error-container text-on-error-container shrink-0",
      neutral: "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface-variant shrink-0",
    };

    const dotClasses = {
      success: "w-2 h-2 rounded-full bg-fresh-green",
      warning: "w-2 h-2 rounded-full bg-warning",
      error: "w-2 h-2 rounded-full bg-error",
      neutral: "w-2 h-2 rounded-full bg-light-outline",
    };

    el.className = classes[variant] || classes.neutral;
    if (dot) dot.className = dotClasses[variant] || dotClasses.neutral;
    textEl.textContent = labelText;
  }

  function updateDataModeUI(dataMode) {
    const isLive = dataMode === "live";
    const topbarPill = $("topbar-mode-pill");
    const topbarDot = $("topbar-mode-dot");
    const topbarText = $("topbar-mode-text");

    if (topbarPill && topbarText) {
      topbarPill.className = isLive
        ? "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container"
        : "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-info-container text-on-info-container";
      if (topbarDot) {
        topbarDot.className = isLive
          ? "w-2 h-2 rounded-full bg-fresh-green"
          : "w-2 h-2 rounded-full bg-info";
      }
      topbarText.textContent = isLive ? "Live Mode" : "Simulation Mode";
    }

    const simBtn = $("mode-btn-simulation");
    const liveBtn = $("mode-btn-live");
    if (simBtn && liveBtn) {
      if (!isLive) {
        simBtn.className =
          "px-gutter-sm py-gutter-xs rounded bg-light-primary text-light-on-primary font-label text-label-md transition-colors";
        liveBtn.className =
          "px-gutter-sm py-gutter-xs rounded border border-light-outline-variant bg-light-surface text-light-on-surface hover:bg-light-surface-container-low font-label text-label-md transition-colors";
        simBtn.setAttribute("aria-pressed", "true");
        liveBtn.setAttribute("aria-pressed", "false");
      } else {
        liveBtn.className =
          "px-gutter-sm py-gutter-xs rounded bg-light-primary text-light-on-primary font-label text-label-md transition-colors";
        simBtn.className =
          "px-gutter-sm py-gutter-xs rounded border border-light-outline-variant bg-light-surface text-light-on-surface hover:bg-light-surface-container-low font-label text-label-md transition-colors";
        liveBtn.setAttribute("aria-pressed", "true");
        simBtn.setAttribute("aria-pressed", "false");
      }
    }

    const modeSelect = $("pref-data-mode");
    if (modeSelect) {
      modeSelect.value = isLive ? "live" : "simulation";
    }

    const explanationEl = $("data-mode-explanation");
    if (explanationEl) {
      explanationEl.textContent = isLive
        ? "Active Source: Live Mode — telemetry reads from configured Blynk ESP32 Virtual Pins. Simulation data is never substituted."
        : "Active Source: Simulation Mode — dashboard telemetry reads exclusively from the local SQLite simulation state.";
    }
  }

  function renderZonesSummary(zones) {
    const summaryEl = $("farm-summary-crop");
    const detailEl = $("farm-zone-crops-readonly");
    if (!Array.isArray(zones) || zones.length === 0) {
      if (summaryEl) summaryEl.textContent = "Not loaded";
      return;
    }

    const parts = zones.map(function (z) {
      const cropName = z.crop && z.crop.name ? z.crop.name : "Unassigned";
      return `Z${z.zone_number}: ${cropName}`;
    });

    if (summaryEl) {
      summaryEl.textContent = parts.join(" • ");
    }

    if (detailEl) {
      const longParts = zones.map(function (z) {
        const cropName = z.crop && z.crop.name ? z.crop.name : "Crop not assigned";
        const range =
          z.min_moisture !== null && z.max_moisture !== null
            ? ` (${z.min_moisture}–${z.max_moisture}%)`
            : "";
        return `${z.zone_name}: ${cropName}${range}`;
      });
      detailEl.textContent = longParts.join(" | ");
    }
  }

  function ensureSoilOption(soilSelect, value) {
    if (!soilSelect || !value) return;
    const exists = Array.from(soilSelect.options).some(function (opt) {
      return opt.value === value || opt.text === value;
    });
    if (!exists) {
      const opt = document.createElement("option");
      opt.value = value;
      opt.textContent = value;
      soilSelect.appendChild(opt);
    }
    soilSelect.value = value;
  }

  function renderSettings(settings, blynk) {
    if (!settings) return;
    state.settings = settings;
    state.blynk = blynk || null;

    // Farm Summary Card
    if ($("farm-summary-name")) $("farm-summary-name").textContent = settings.farm_name || "Unnamed Farm";
    if ($("farm-summary-loc")) $("farm-summary-loc").textContent = settings.farm_location || "Location not set";
    if ($("farm-summary-cap")) $("farm-summary-cap").textContent = formatTankCapacity(settings.tank_capacity_litres);

    // Farm Inputs
    if ($("farm-name")) $("farm-name").value = settings.farm_name || "";
    if ($("farm-location")) $("farm-location").value = settings.farm_location || "";
    if ($("farm-size")) $("farm-size").value = settings.farm_size || "";
    ensureSoilOption($("farm-soil"), settings.soil_type || "Loamy");

    const capInput = $("farm-capacity");
    if (capInput) {
      if (settings.tank_capacity_litres === null || settings.tank_capacity_litres === undefined) {
        capInput.value = "";
        capInput.placeholder = "Not configured";
      } else {
        capInput.value = String(settings.tank_capacity_litres);
      }
    }

    // System Preferences
    if ($("pref-mode")) {
      $("pref-mode").value = settings.irrigation_mode === "manual" ? "manual" : "automatic";
    }
    if ($("pref-low-tank-threshold")) {
      $("pref-low-tank-threshold").value =
        settings.low_tank_threshold_pct !== null && settings.low_tank_threshold_pct !== undefined
          ? String(settings.low_tank_threshold_pct)
          : "15";
    }
    if ($("pref-rain-protection")) {
      $("pref-rain-protection").checked = Boolean(settings.rain_protection_enabled);
    }
    if ($("pref-low-tank-protection")) {
      $("pref-low-tank-protection").checked = Boolean(settings.low_tank_protection_enabled);
    }
    if ($("settings-last-updated")) {
      $("settings-last-updated").textContent = settings.updated_at || "—";
    }

    updateDataModeUI(settings.data_mode || "simulation");

    // Blynk Safe Metadata
    if (blynk) {
      if ($("blynk-template-id")) $("blynk-template-id").value = blynk.template_id || "Not configured";
      if ($("blynk-device-name")) $("blynk-device-name").value = blynk.device_name || "Not configured";
      if ($("esp32-device-id-label")) $("esp32-device-id-label").textContent = blynk.device_name || "AGROPULSE_ESP32_01";
      if ($("sidebar-device-name") && blynk.device_name) $("sidebar-device-name").textContent = blynk.device_name;

      const tokenStatusEl = $("blynk-token-status");
      if (tokenStatusEl) {
        tokenStatusEl.value = blynk.configured
          ? "Configured securely in backend (.env)"
          : "Not configured in backend (.env)";
      }

      const blynkPill = $("blynk-status-pill");
      const espPill = $("esp32-badge");
      if (!blynk.configured || blynk.connection_status === "not_configured") {
        setStatusPill(blynkPill, "warning", "Not Configured");
        setStatusPill(espPill, "warning", "Not Configured");
        if ($("blynk-conn-health")) $("blynk-conn-health").textContent = "Configuration required (.env)";
      } else {
        // Explicit rule: not_verified must NOT be labeled connected
        setStatusPill(blynkPill, "neutral", "Not Verified");
        setStatusPill(espPill, "neutral", "Not Verified");
        if ($("blynk-conn-health")) $("blynk-conn-health").textContent = "Click Test Connection to verify";
      }
      if ($("blynk-last-sync")) $("blynk-last-sync").textContent = "Not checked yet";
      if ($("esp32-last-sync")) $("esp32-last-sync").textContent = "Click Refresh Status to check";
    }
  }

  async function loadInitialData() {
    const loadingEl = $("settings-loading-indicator");
    if (loadingEl) loadingEl.hidden = false;

    try {
      const [settingsRes, zonesRes] = await Promise.all([
        API.getJSON("/api/system/settings"),
        API.getJSON("/api/zones").catch(function () {
          return { success: false, zones: [] };
        }),
      ]);

      renderSettings(settingsRes.settings, settingsRes.blynk);
      if (zonesRes && Array.isArray(zonesRes.zones)) {
        state.zones = zonesRes.zones;
        renderZonesSummary(zonesRes.zones);
      }
    } catch (err) {
      showBanner(`Unable to load system settings: ${err.message}`, "error");
    } finally {
      if (loadingEl) loadingEl.hidden = true;
    }
  }

  async function saveFarmDetails() {
    const btn = $("save-farm-btn");
    const farmName = ($("farm-name") ? $("farm-name").value : "").trim();
    const farmLocation = ($("farm-location") ? $("farm-location").value : "").trim();
    const farmSize = ($("farm-size") ? $("farm-size").value : "").trim();
    const soilType = ($("farm-soil") ? $("farm-soil").value : "").trim();
    const rawCap = ($("farm-capacity") ? $("farm-capacity").value : "").trim();

    if (!farmName) {
      showBanner("Farm name cannot be empty.", "error");
      if ($("farm-name")) $("farm-name").focus();
      return;
    }

    let tankCapacity = null;
    if (rawCap !== "") {
      const parsedCap = Number(rawCap);
      if (!Number.isFinite(parsedCap) || parsedCap <= 0) {
        showBanner("Water storage capacity must be a positive number, or left blank if not configured.", "error");
        if ($("farm-capacity")) $("farm-capacity").focus();
        return;
      }
      tankCapacity = parsedCap;
    }

    const payload = {
      farm_name: farmName,
      farm_location: farmLocation,
      farm_size: farmSize,
      soil_type: soilType,
      tank_capacity_litres: tankCapacity,
    };

    API.setButtonLoading(btn, true, "Saving...", "Save Changes");
    try {
      const res = await API.putJSON("/api/system/settings", payload);
      renderSettings(res.settings, res.blynk);
      showBanner("Farm details saved to SQLite database.", "success");
    } catch (err) {
      showBanner(`Failed to save farm details: ${err.message}`, "error");
    } finally {
      API.setButtonLoading(btn, false, "Saving...", "Save Changes");
    }
  }

  async function saveIrrigationPreferences(overrideDataMode) {
    const btn = $("save-preferences-btn");
    const selectedDataMode =
      overrideDataMode || ($("pref-data-mode") ? $("pref-data-mode").value : "simulation");
    const selectedIrrigationMode = $("pref-mode") ? $("pref-mode").value : "automatic";
    const rawThreshold = $("pref-low-tank-threshold") ? $("pref-low-tank-threshold").value.trim() : "15";
    const threshold = Number(rawThreshold);

    if (!Number.isInteger(threshold) || threshold < 0 || threshold > 100) {
      showBanner("Low tank threshold must be a whole percentage between 0 and 100.", "error");
      if ($("pref-low-tank-threshold")) $("pref-low-tank-threshold").focus();
      return;
    }

    const payload = {
      data_mode: selectedDataMode,
      irrigation_mode: selectedIrrigationMode,
      low_tank_threshold_pct: threshold,
      rain_protection_enabled: $("pref-rain-protection") ? $("pref-rain-protection").checked : true,
      low_tank_protection_enabled: $("pref-low-tank-protection") ? $("pref-low-tank-protection").checked : true,
    };

    API.setButtonLoading(btn, true, "Saving...", "Save System Preferences");
    try {
      const res = await API.putJSON("/api/system/settings", payload);
      renderSettings(res.settings, res.blynk);
      const modeLabel = res.settings.data_mode === "live" ? "Live Mode" : "Simulation Mode";
      showBanner(`System preferences saved. Active data source: ${modeLabel}.`, "success");
    } catch (err) {
      // Revert visual selector to persisted backend value on failure
      if (state.settings) {
        renderSettings(state.settings, state.blynk);
      }
      showBanner(`Failed to update system preferences: ${err.message}`, "error");
    } finally {
      API.setButtonLoading(btn, false, "Saving...", "Save System Preferences");
    }
  }

  async function setDataMode(mode) {
    if (mode !== "simulation" && mode !== "live") return;
    if (state.settings && state.settings.data_mode === mode) return;
    await saveIrrigationPreferences(mode);
  }

  async function checkBlynkConnection(sourceLabel) {
    const testBtn = $("test-blynk-btn");
    const refreshBtn = $("refresh-device-btn");
    API.setButtonLoading(testBtn, true, "Testing...", "Test Connection");
    API.setButtonLoading(refreshBtn, true, "Checking...", "Refresh Status");

    const nowLabel = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

    try {
      const res = await API.getJSON("/api/blynk/status");
      const isConnected = Boolean(res.connected);
      const blynkPill = $("blynk-status-pill");
      const espPill = $("esp32-badge");

      if (isConnected) {
        setStatusPill(blynkPill, "success", "Connected");
        setStatusPill(espPill, "success", "Connected");
        if ($("blynk-conn-health")) $("blynk-conn-health").textContent = "ESP32 Online on Blynk Cloud";
        if ($("device-mc-status")) $("device-mc-status").textContent = "Online";
        if ($("device-wifi-status")) $("device-wifi-status").textContent = "Connected";
        showBanner(`${sourceLabel}: ESP32 (${res.device_name || "AGROPULSE_ESP32_01"}) is connected to Blynk Cloud.`, "success");
      } else {
        setStatusPill(blynkPill, "warning", "Disconnected");
        setStatusPill(espPill, "warning", "Offline");
        if ($("blynk-conn-health")) $("blynk-conn-health").textContent = "ESP32 Offline";
        if ($("device-mc-status")) $("device-mc-status").textContent = "Offline";
        if ($("device-wifi-status")) $("device-wifi-status").textContent = "Offline";
        showBanner(`${sourceLabel}: Blynk reachable, but ESP32 (${res.device_name || "AGROPULSE_ESP32_01"}) is currently offline.`, "warning");
      }

      if ($("blynk-last-sync")) $("blynk-last-sync").textContent = nowLabel;
      if ($("esp32-last-sync")) $("esp32-last-sync").textContent = `Checked ${nowLabel}`;
    } catch (err) {
      const blynkPill = $("blynk-status-pill");
      const espPill = $("esp32-badge");
      const isConfigErr = err.code === "blynk_not_configured" || err.code === "invalid_auth_token" || err.status === 401 || err.status === 503;

      if (isConfigErr) {
        setStatusPill(blynkPill, "error", "Configuration Error");
        setStatusPill(espPill, "error", "Config Error");
        if ($("blynk-conn-health")) $("blynk-conn-health").textContent = err.message;
      } else {
        setStatusPill(blynkPill, "error", "Connection Unavailable");
        setStatusPill(espPill, "error", "Unavailable");
        if ($("blynk-conn-health")) $("blynk-conn-health").textContent = "Blynk server unreachable";
      }
      if ($("blynk-last-sync")) $("blynk-last-sync").textContent = nowLabel;
      if ($("esp32-last-sync")) $("esp32-last-sync").textContent = `Check failed (${nowLabel})`;
      showBanner(`${sourceLabel}: ${err.message}`, "error");
    } finally {
      API.setButtonLoading(testBtn, false, "Testing...", "Test Connection");
      API.setButtonLoading(refreshBtn, false, "Checking...", "Refresh Status");
    }
  }

  function toggleFarmEdit() {
    const el = $("farm-name");
    if (el) el.focus();
  }

  function showPendingFeatureNotice(featureName) {
    showBanner(`${featureName}: UI preview only. Backend persistence is not enabled for this section.`, "warning");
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

  // Expose safe functions for existing HTML onclick attributes
  global.saveFarmDetails = saveFarmDetails;
  global.toggleFarmEdit = toggleFarmEdit;
  global.saveIrrigationPreferences = function () {
    return saveIrrigationPreferences();
  };
  global.setDataMode = setDataMode;
  global.testBlynkConnection = function () {
    return checkBlynkConnection("Blynk Test Connection");
  };
  global.refreshDeviceStatus = function () {
    return checkBlynkConnection("Device Status Refresh");
  };
  global.showToast = showBanner;
  global.showPendingFeatureNotice = showPendingFeatureNotice;

  document.addEventListener("DOMContentLoaded", function () {
    initSidebar();
    if (global.lucide) {
      global.lucide.createIcons();
    }
    loadInitialData();
  });
})(window);
