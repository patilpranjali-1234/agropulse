/**
 * AGROPULSE Water Management Controller
 * Connects frontend/agropulse_water_management.html to:
 *   - GET /api/water/summary
 *   - GET /api/system/state (live polling + rain/ESP32 alerts)
 *   - GET /api/system/settings
 *   - GET /api/crops (for filter dropdown)
 *   - GET /api/reports/export (genuine CSV download)
 */
(function (global) {
  "use strict";

  const API = global.AgroPulseAPI;
  const LIVE_POLL_INTERVAL_MS = 15000;

  const state = {
    summary: null,
    systemState: null,
    settings: null,
    crops: [],
    range: "7d",
    zone: "all",
    dataModeFilter: "active",
    cropFilter: "",
    searchQuery: "",
    page: 1,
    perPage: 10,
    lastSuccessfulRefresh: null,
    pollTimerId: null,
    hasLoadedOnce: false,
    trendsChart: null,
    cropChart: null,
  };

  function $(id) {
    return document.getElementById(id);
  }

  function formatTimestampLocal(isoString) {
    if (!isoString) return "Not recorded";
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

  function showWaterBanner(msg, type) {
    const banner = $("water-alert-banner");
    const txt = $("water-alert-banner-msg");
    const icon = $("water-alert-banner-icon");
    if (!banner || !txt) return;

    if (!msg) {
      banner.hidden = true;
      return;
    }

    banner.hidden = false;
    txt.textContent = msg;
    if (type === "error") {
      banner.className =
        "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-error-container border-error text-on-error-container";
      if (icon) icon.setAttribute("data-lucide", "alert-circle");
    } else if (type === "warning") {
      banner.className =
        "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-warning-container border-warning text-on-warning-container";
      if (icon) icon.setAttribute("data-lucide", "alert-triangle");
    } else {
      banner.className =
        "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-success-container border-fresh-green/40 text-on-success-container";
      if (icon) icon.setAttribute("data-lucide", "check-circle-2");
    }
    if (global.lucide) global.lucide.createIcons();
  }

  function buildSummaryUrl() {
    const params = new URLSearchParams({
      range: state.range,
      zone: state.zone,
      data_mode: state.dataModeFilter,
      page: String(state.page),
      per_page: String(state.perPage),
    });
    if (state.cropFilter) {
      params.set("crop", state.cropFilter);
    }
    return `/api/water/summary?${params.toString()}`;
  }

  function formatTankStatusMeta(statusRaw) {
    const s = String(statusRaw || "unavailable").toLowerCase();
    if (s === "sufficient") {
      return {
        label: "Sufficient",
        variant: "success",
        fillClass: "w-full bg-fresh-green/85 border-t-2 border-light-primary transition-all duration-surface-enter flex items-center justify-center",
        barClass: "h-full bg-fresh-green rounded-full transition-all duration-surface-enter",
      };
    }
    if (s === "low") {
      return {
        label: "Low",
        variant: "warning",
        fillClass: "w-full bg-warning/80 border-t-2 border-warning transition-all duration-surface-enter flex items-center justify-center",
        barClass: "h-full bg-warning rounded-full transition-all duration-surface-enter",
      };
    }
    if (s === "empty") {
      return {
        label: "Empty",
        variant: "error",
        fillClass: "w-full bg-error border-t-2 border-error transition-all duration-surface-enter flex items-center justify-center",
        barClass: "h-full bg-error rounded-full transition-all duration-surface-enter",
      };
    }
    return {
      label: "Unavailable",
      variant: "neutral",
      fillClass: "w-full bg-light-surface-container border-t-2 border-light-outline transition-all duration-surface-enter flex items-center justify-center",
      barClass: "h-full bg-light-outline rounded-full transition-all duration-surface-enter",
    };
  }

  function formatSensorStatusLabel(status) {
    switch (status) {
      case "available":
        return { text: "Available", cls: "text-success" };
      case "disconnected":
        return { text: "Disconnected", cls: "text-error" };
      case "not_configured":
        return { text: "Not Configured", cls: "text-warning" };
      case "not_installed":
        return { text: "Not Installed – Consumption is Estimated.", cls: "text-light-on-surface-variant" };
      default:
        return { text: "Unavailable", cls: "text-light-on-surface-variant" };
    }
  }

  function renderHeader() {
    const summary = state.summary;
    const settings = state.settings;
    const sysState = state.systemState;

    const activeDataMode =
      (summary && summary.data_mode) ||
      (settings && settings.data_mode) ||
      null;
    const isLive = activeDataMode === "live";

    if ($("farm-header-name") && settings) {
      $("farm-header-name").textContent = settings.farm_name
        ? `${settings.farm_name}${settings.farm_location ? " — " + settings.farm_location : ""}`
        : "AGROPULSE Farm";
    }

    if ($("header-updated-label")) {
      $("header-updated-label").textContent = state.lastSuccessfulRefresh
        ? `Updated: ${state.lastSuccessfulRefresh.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`
        : "Not updated yet";
    }

    const topPill = $("topbar-mode-pill");
    const sidebarStatus = $("sidebar-device-status");
    if (activeDataMode === "simulation") {
      setStatusPill(topPill, "info", "Simulation Mode");
      if (sidebarStatus) sidebarStatus.textContent = "Simulated";
    } else if (isLive) {
      const telOk = summary && summary.telemetry_status ? summary.telemetry_status.ok : true;
      const connected =
        (summary && summary.tank && summary.tank.device_connected) ||
        (sysState && sysState.device && sysState.device.connected);

      if (!telOk) {
        setStatusPill(topPill, "error", "Live Unavailable");
        if (sidebarStatus) sidebarStatus.textContent = "Unavailable";
      } else if (connected === true) {
        setStatusPill(topPill, "success", "Live Mode");
        if (sidebarStatus) sidebarStatus.textContent = "Connected";
      } else if (connected === false) {
        setStatusPill(topPill, "error", "ESP32 Disconnected");
        if (sidebarStatus) sidebarStatus.textContent = "Offline";
      } else {
        setStatusPill(topPill, "warning", "Live Mode");
      }
    }

    const tank = summary && summary.tank ? summary.tank : null;
    const statusMeta = formatTankStatusMeta(tank ? tank.status : "unavailable");
    setStatusPill($("header-water-status"), statusMeta.variant, `Water Status: ${statusMeta.label}`);
  }

  function renderTankOverview() {
    const summary = state.summary;
    const tank = summary && summary.tank ? summary.tank : null;
    if (!tank) return;

    const statusMeta = formatTankStatusMeta(tank.status);
    const hasLevel = tank.level_pct !== null && tank.level_pct !== undefined && Number.isFinite(Number(tank.level_pct));
    const levelPct = hasLevel ? Math.max(0, Math.min(100, Number(tank.level_pct))) : null;
    const hasCapacity = tank.capacity_litres !== null && tank.capacity_litres !== undefined && Number.isFinite(Number(tank.capacity_litres));
    const hasAvail = tank.available_water_litres !== null && tank.available_water_litres !== undefined && Number.isFinite(Number(tank.available_water_litres));

    // Subtitle with active data mode & sensor availability
    if ($("tank-overview-subtitle")) {
      const modeLabel = tank.data_mode === "live" ? "Live Mode (Blynk)" : "Simulation Mode (SQLite)";
      const sensorLabel = formatSensorStatusLabel(tank.sensor_status).text;
      const updatedTxt = tank.last_updated ? ` • Updated: ${formatTimestampLocal(tank.last_updated)}` : "";
      $("tank-overview-subtitle").textContent =
        `Shared reservoir monitoring • ${modeLabel} • Water Level Sensor: ${sensorLabel}${updatedTxt}`;
    }

    // Tank graphic cylinder: NEVER set fill height to 0% when level_pct is null!
    const fillEl = $("tank-water-fill");
    const fillLabelEl = $("tank-fill-label");
    const unavailableGraphicEl = $("tank-graphic-unavailable");

    if (!hasLevel) {
      if (fillEl) fillEl.hidden = true;
      if (unavailableGraphicEl) unavailableGraphicEl.hidden = false;
    } else {
      if (unavailableGraphicEl) unavailableGraphicEl.hidden = true;
      if (fillEl) {
        fillEl.hidden = false;
        fillEl.style.height = `${levelPct}%`;
        fillEl.className = statusMeta.fillClass;
      }
      if (fillLabelEl) {
        fillLabelEl.textContent = levelPct > 14 ? `${levelPct}%` : "";
      }
    }

    // Numeric metrics
    if ($("tank-pct-val")) {
      $("tank-pct-val").textContent = hasLevel ? `${levelPct}%` : "Unavailable";
    }
    if ($("tank-avail-val")) {
      if (!hasCapacity) {
        $("tank-avail-val").textContent = "Available water: Not available";
      } else if (!hasLevel || !hasAvail) {
        $("tank-avail-val").textContent = "Unavailable";
      } else {
        $("tank-avail-val").textContent = `${Number(tank.available_water_litres).toLocaleString()} L (est.)`;
      }
    }
    if ($("tank-cap-val")) {
      $("tank-cap-val").textContent = hasCapacity
        ? `${Number(tank.capacity_litres).toLocaleString()} Litres`
        : "Capacity not configured";
    }

    setStatusPill($("tank-status-badge"), statusMeta.variant, statusMeta.label);

    if ($("tank-linear-bar")) {
      $("tank-linear-bar").style.width = hasLevel ? `${levelPct}%` : "0%";
      $("tank-linear-bar").className = statusMeta.barClass;
    }

    if ($("tank-remaining-est")) {
      if (!hasCapacity) {
        $("tank-remaining-est").textContent =
          "Configure shared tank capacity in Settings to calculate available water in Litres.";
      } else if (!hasLevel) {
        $("tank-remaining-est").textContent =
          "Water level sensor reading unavailable; available water cannot be calculated.";
      } else {
        $("tank-remaining-est").textContent =
          `Estimated available: ${Number(tank.available_water_litres).toLocaleString()} / ${Number(tank.capacity_litres).toLocaleString()} Litres (low threshold: ${tank.low_tank_threshold_pct}%)`;
      }
    }
  }

  function renderConsumptionStatsAndZones() {
    const summary = state.summary;
    const c = summary && summary.consumption ? summary.consumption : null;
    const zones = summary && Array.isArray(summary.zones) ? summary.zones : [];
    const hasDailyRecords = Boolean(summary && summary.series_metadata && summary.series_metadata.has_records);

    if (!c) return;

    const historyModeLabel =
      summary.history_data_mode_filter === "all"
        ? "Simulation + Live separated"
        : summary.history_data_mode_filter === "live"
          ? "Live history"
          : "Simulation history";

    if ($("stat-today-val")) {
      $("stat-today-val").textContent = `${Number(c.today_estimated_litres || 0).toLocaleString()} L (est.)`;
    }
    if ($("stat-today-note")) {
      $("stat-today-note").textContent = c.today_estimated_litres > 0
        ? `Estimated from completed sessions (${historyModeLabel})`
        : "No completed irrigation records today";
    }

    if ($("stat-weekly-val")) {
      $("stat-weekly-val").textContent = `${Number(c.weekly_estimated_litres || 0).toLocaleString()} L (est.)`;
    }
    if ($("stat-weekly-note")) {
      $("stat-weekly-note").textContent = `Last 7 days • 30d total: ${Number(c.monthly_estimated_litres || 0).toLocaleString()} L (est.)`;
    }

    if ($("stat-avg-daily-val")) {
      $("stat-avg-daily-val").textContent =
        c.average_daily_estimated_litres !== null && c.average_daily_estimated_litres !== undefined
          ? `${Number(c.average_daily_estimated_litres).toLocaleString()} L/day (est.)`
          : "Unavailable";
    }
    if ($("stat-avg-daily-note")) {
      $("stat-avg-daily-note").textContent =
        c.average_daily_estimated_litres !== null && c.average_daily_estimated_litres !== undefined
          ? `Combined range total: ${Number(c.combined_estimated_litres || 0).toLocaleString()} L (est.)`
          : hasDailyRecords
            ? "Estimated averages pending numerical estimates"
            : "No historical irrigation records in selected range";
    }

    // Zone-Wise Cards (Zone 1 and Zone 2)
    [1, 2].forEach(function (num) {
      const z = zones.find(function (item) { return item.zone_number === num; });
      const cropEl = $(`zone${num}-assigned-crop`);
      const litEl = $(`zone${num}-est-litres`);
      const sessEl = $(`zone${num}-session-count`);

      if (!z) {
        if (cropEl) cropEl.textContent = "Zone not in current filter";
        if (litEl) litEl.textContent = "Filtered out";
        if (sessEl) sessEl.textContent = "—";
        return;
      }

      if (cropEl) {
        cropEl.textContent = z.crop ? `Assigned Crop: ${z.crop}` : "Assigned Crop: Crop not assigned";
      }
      if (litEl) {
        litEl.textContent = `${Number(z.estimated_litres || 0).toLocaleString()} Litres (Est.)`;
      }
      if (sessEl) {
        sessEl.textContent =
          z.session_count > 0
            ? `${z.session_count} completed session${z.session_count === 1 ? "" : "s"} in range`
            : "No completed irrigation sessions in selected range";
      }
    });
  }

  function renderWaterTrendsChart() {
    const summary = state.summary;
    const daily = summary && Array.isArray(summary.daily_usage) ? summary.daily_usage : [];
    const canvas = $("waterTrendsChart");
    const emptyEl = $("water-trends-empty");

    if ($("stat-total-period")) {
      const total = summary && summary.consumption ? summary.consumption.combined_estimated_litres : 0;
      $("stat-total-period").textContent = `${Number(total || 0).toLocaleString()} Litres (Est.)`;
    }

    if (daily.length === 0) {
      if ($("stat-highest-day")) $("stat-highest-day").textContent = "No records";
      if ($("stat-lowest-day")) $("stat-lowest-day").textContent = "No records";
      if (canvas) canvas.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      if (state.trendsChart) {
        state.trendsChart.destroy();
        state.trendsChart = null;
      }
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (canvas) canvas.hidden = false;

    const highest = daily.reduce(function (a, b) {
      return (b.combined_estimated_litres || 0) > (a.combined_estimated_litres || 0) ? b : a;
    }, daily[0]);
    const lowest = daily.reduce(function (a, b) {
      return (b.combined_estimated_litres || 0) < (a.combined_estimated_litres || 0) ? b : a;
    }, daily[0]);

    if ($("stat-highest-day")) {
      $("stat-highest-day").textContent = `${highest.date} (${highest.combined_estimated_litres} L est.)`;
    }
    if ($("stat-lowest-day")) {
      $("stat-lowest-day").textContent = `${lowest.date} (${lowest.combined_estimated_litres} L est.)`;
    }

    if (!global.Chart || !canvas) return;

    const labels = daily.map(function (d) { return d.date; });
    const z1 = daily.map(function (d) { return d.zone1_estimated_litres || 0; });
    const z2 = daily.map(function (d) { return d.zone2_estimated_litres || 0; });

    const cfg = {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "Zone 1 Estimated (L)",
            data: z1,
            backgroundColor: "#14532D",
            borderRadius: 4,
          },
          {
            label: "Zone 2 Estimated (L)",
            data: z2,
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
            grid: { color: "#EFF2EB" },
            border: { display: false },
            ticks: { color: "#5C5F5B", callback: function (v) { return `${v} L`; } },
          },
          x: {
            grid: { display: false },
            border: { display: false },
            ticks: { color: "#5C5F5B" },
          },
        },
      },
    };

    if (state.trendsChart) {
      state.trendsChart.data = cfg.data;
      state.trendsChart.update();
    } else {
      state.trendsChart = new global.Chart(canvas.getContext("2d"), cfg);
    }
  }

  function renderCropWaterChart() {
    const summary = state.summary;
    const rows = summary && Array.isArray(summary.crop_consumption) ? summary.crop_consumption : [];
    const canvas = $("cropWaterChart");
    const emptyEl = $("crop-water-empty");

    if (rows.length === 0) {
      if (canvas) canvas.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      if (state.cropChart) {
        state.cropChart.destroy();
        state.cropChart = null;
      }
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (canvas) canvas.hidden = false;
    if (!global.Chart || !canvas) return;

    const labels = rows.map(function (r) {
      return `${r.crop_name} (Zone ${r.zone_number})`;
    });
    const values = rows.map(function (r) {
      return r.estimated_water_litres !== null && r.estimated_water_litres !== undefined
        ? r.estimated_water_litres
        : 0;
    });
    const colors = rows.map(function (r) {
      return r.zone_number === 1 ? "#14532D" : "#22C55E";
    });

    const cfg = {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "Estimated Water (L)",
            data: values,
            backgroundColor: colors,
            borderRadius: 6,
            barThickness: 20,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: "#191C19",
            callbacks: {
              label: function (ctx) {
                const row = rows[ctx.dataIndex];
                const estTxt =
                  row && row.estimated_water_litres !== null
                    ? `${row.estimated_water_litres} L (est.)`
                    : "Not recorded";
                return `${estTxt} • ${row ? row.session_count : 0} sessions`;
              },
            },
          },
        },
        scales: {
          x: {
            beginAtZero: true,
            grid: { color: "#EFF2EB" },
            border: { display: false },
            ticks: { color: "#5C5F5B", callback: function (v) { return `${v} L`; } },
          },
          y: {
            grid: { display: false },
            border: { display: false },
            ticks: { color: "#191C19" },
          },
        },
      },
    };

    if (state.cropChart) {
      state.cropChart.data = cfg.data;
      state.cropChart.update();
    } else {
      state.cropChart = new global.Chart(canvas.getContext("2d"), cfg);
    }
  }

  function renderSensorsAndAlerts() {
    const summary = state.summary;
    const avail = summary && summary.sensor_availability ? summary.sensor_availability : {};
    const tank = summary && summary.tank ? summary.tank : {};
    const sysState = state.systemState;
    const g = sysState && sysState.global ? sysState.global : {};

    const sensorMap = [
      ["sensor-avail-tank", avail.shared_water_level],
      ["sensor-avail-z1", avail.zone1_soil_moisture],
      ["sensor-avail-z2", avail.zone2_soil_moisture],
      ["sensor-avail-rain", avail.rain_detection],
      ["sensor-avail-flow", avail.flow_sensor || "not_installed"],
    ];

    sensorMap.forEach(function (pair) {
      const el = $(pair[0]);
      if (!el) return;
      const meta = formatSensorStatusLabel(pair[1]);
      el.textContent = meta.text;
      el.className = `font-title text-title-sm ${meta.cls}`;
    });

    // Dynamic alerts strictly from real backend data/settings
    const alerts = [];
    const telOk = summary && summary.telemetry_status ? summary.telemetry_status.ok : true;

    if (!telOk) {
      alerts.push({
        variant: "error",
        title: "Live Telemetry Unavailable",
        desc:
          (summary && summary.telemetry_status && summary.telemetry_status.error) ||
          "Unable to reach Blynk telemetry; simulation values are not substituted.",
      });
    } else if (tank.data_mode === "live" && tank.device_connected === false) {
      alerts.push({
        variant: "error",
        title: "ESP32 Disconnected in Live Mode",
        desc: "Live water-level and rain telemetry cannot refresh while hardware is offline.",
      });
    }

    if (tank.status === "empty") {
      alerts.push({
        variant: "error",
        title: "Empty Reservoir (0%)",
        desc: "Shared water tank level is 0%.",
      });
    } else if (tank.status === "low") {
      alerts.push({
        variant: "warning",
        title: `Low Tank Level (${tank.level_pct}%)`,
        desc: `Tank level is at or below the ${tank.low_tank_threshold_pct}% configured threshold.`,
      });
    } else if (tank.status === "unavailable") {
      alerts.push({
        variant: "warning",
        title: "Water Level Sensor Unavailable",
        desc: "Current tank percentage could not be read.",
      });
    }

    if (tank.capacity_litres === null || tank.capacity_litres === undefined) {
      alerts.push({
        variant: "info",
        title: "Tank Capacity Not Configured",
        desc: "Set total tank capacity (Litres) in Settings to calculate estimated available water.",
      });
    }

    if (g.rain_detected === true) {
      alerts.push({
        variant: "info",
        title: "Rain Detected",
        desc: tank.data_mode === "live" ? "Live rain sensor reports precipitation." : "Simulated rain sensor is active.",
      });
    }

    if (avail.zone2_soil_moisture === "not_configured") {
      alerts.push({
        variant: "info",
        title: "Zone 2 Sensor Pin Not Configured",
        desc: "Zone 2 soil sensor Virtual Pin mapping is pending hardware confirmation.",
      });
    }

    if (summary && summary.series_metadata && !summary.series_metadata.has_records) {
      alerts.push({
        variant: "neutral",
        title: "No Historical Consumption Records",
        desc: "No completed irrigation events exist in the selected range and data mode.",
      });
    }

    const alertsGrid = $("water-alerts-grid");
    if (alertsGrid) {
      const styleMap = {
        error: { box: "bg-error-container/60 border-error/30", dot: "bg-error", text: "text-on-error-container" },
        warning: { box: "bg-warning-container/60 border-warning/30", dot: "bg-warning", text: "text-on-warning-container" },
        info: { box: "bg-info-container/60 border-info/30", dot: "bg-info", text: "text-on-info-container" },
        neutral: { box: "bg-light-surface-container-low border-light-outline-variant", dot: "bg-light-outline", text: "text-light-on-surface" },
      };

      alertsGrid.innerHTML = alerts
        .map(function (a) {
          const st = styleMap[a.variant] || styleMap.neutral;
          return `
            <div class="p-gutter-sm rounded ${st.box} border flex items-start gap-gutter-sm">
              <span class="w-2.5 h-2.5 rounded-full ${st.dot} mt-1.5 shrink-0" aria-hidden="true"></span>
              <div class="flex flex-col gap-gutter-xs">
                <span data-design-text-token="title-sm" class="font-title text-title-sm ${st.text}">${API.escapeHTML(a.title)}</span>
                <span data-design-text-token="body-sm" class="font-body text-body-sm ${st.text}">${API.escapeHTML(a.desc)}</span>
              </div>
            </div>
          `;
        })
        .join("");
    }
  }

  function renderHistoryTable(historyErrMsg) {
    const wrapper = $("history-table-wrapper");
    const tbody = $("history-tbody");
    const emptyEl = $("history-empty-state");
    const errEl = $("history-error-state");
    const errTxt = $("history-error-text");
    const pageInfoEl = $("history-page-info");
    const prevBtn = $("history-prev-btn");
    const nextBtn = $("history-next-btn");

    if (historyErrMsg) {
      if (wrapper) wrapper.hidden = true;
      if (emptyEl) emptyEl.hidden = true;
      if (errEl) errEl.hidden = false;
      if (errTxt) errTxt.textContent = historyErrMsg;
      return;
    }

    if (errEl) errEl.hidden = true;

    const summary = state.summary;
    const records = summary && Array.isArray(summary.recent_records) ? summary.recent_records : [];
    const pg = summary && summary.recent_records_pagination ? summary.recent_records_pagination : null;

    const q = state.searchQuery.trim().toLowerCase();
    const filtered = q
      ? records.filter(function (r) {
          const hay = [
            r.crop_name,
            r.zone_name,
            r.irrigation_mode,
            r.data_mode,
            r.status,
          ]
            .filter(Boolean)
            .join(" ")
            .toLowerCase();
          return hay.includes(q);
        })
      : records;

    if (pageInfoEl) {
      pageInfoEl.textContent = pg
        ? `Page ${pg.current_page} of ${Math.max(1, pg.total_pages)} (${pg.total_records} total)`
        : "Page 1";
    }
    if (prevBtn) prevBtn.disabled = !(pg && pg.has_previous);
    if (nextBtn) nextBtn.disabled = !(pg && pg.has_next);

    if (filtered.length === 0) {
      if (wrapper) wrapper.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (wrapper) wrapper.hidden = false;
    if (!tbody) return;

    tbody.innerHTML = filtered
      .map(function (rec) {
        const dtLabel = rec.timestamp ? formatTimestampLocal(rec.timestamp) : "—";
        const zoneLabel = rec.zone_name || (rec.zone_number ? `Zone ${rec.zone_number}` : "—");
        const cropLabel = rec.crop_name || "Unassigned";
        const durLabel =
          rec.duration_minutes !== null && rec.duration_minutes !== undefined
            ? `${rec.duration_minutes} min`
            : "—";
        const waterLabel =
          rec.estimated_water_litres !== null && rec.estimated_water_litres !== undefined
            ? `${rec.estimated_water_litres} Litres (Est.)`
            : "Unavailable";
        const irrMode = String(rec.irrigation_mode || "—").toUpperCase();
        const modeCls =
          irrMode === "AUTOMATIC"
            ? "bg-success-container text-on-success-container"
            : "bg-warning-container text-on-warning-container";
        const dataSource = rec.data_mode === "live" ? "Live" : "Simulation";
        const sourceCls =
          rec.data_mode === "live"
            ? "bg-success-container text-on-success-container"
            : "bg-info-container text-on-info-container";
        const statusText = String(rec.status || "RECORDED").toUpperCase();

        return `
          <tr class="hover:bg-light-surface-container-low">
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(dtLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface">${API.escapeHTML(zoneLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface">${API.escapeHTML(cropLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(durLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface tabular-nums">${API.escapeHTML(waterLabel)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span class="px-gutter-sm py-gutter-xs rounded-full ${modeCls} font-label text-label-sm">${API.escapeHTML(irrMode)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span class="px-gutter-sm py-gutter-xs rounded-full ${sourceCls} font-label text-label-sm">${API.escapeHTML(dataSource)}</span></td>
            <td class="py-gutter-sm px-gutter-lg"><span class="px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface font-label text-label-sm">${API.escapeHTML(statusText)}</span></td>
          </tr>
        `;
      })
      .join("");
  }

  function populateCropFilterOptions() {
    const select = $("history-crop-filter");
    if (!select || !Array.isArray(state.crops)) return;
    const prev = select.value || "";
    const options = ['<option value="">All Crops</option>'];
    state.crops.forEach(function (c) {
      if (c && c.name) {
        options.push(`<option value="${API.escapeHTML(c.name)}">${API.escapeHTML(c.name)}</option>`);
      }
    });
    select.innerHTML = options.join("");
    if (prev) select.value = prev;
  }

  function syncRangeSelectors(range) {
    const headerSelect = $("header-range-select");
    if (headerSelect && headerSelect.value !== range) {
      headerSelect.value = range;
    }
    document.querySelectorAll("[data-usage-range]").forEach(function (btn) {
      const active = btn.getAttribute("data-usage-range") === range;
      btn.className = active
        ? "px-gutter-sm py-gutter-xs rounded-sm bg-light-primary text-light-on-primary shadow-sm"
        : "px-gutter-sm py-gutter-xs rounded-sm text-light-on-surface-variant hover:text-light-on-surface";
    });
  }

  async function refreshWaterSummaryOnly(showLoadingBtn) {
    const refreshBtn = $("water-refresh-btn");
    if (showLoadingBtn) API.setButtonLoading(refreshBtn, true, "Refreshing...", "Refresh");

    const results = await Promise.allSettled([
      API.getJSON(buildSummaryUrl()),
      API.getJSON("/api/system/settings"),
      API.getJSON("/api/system/state"),
    ]);

    const [summaryRes, settingsRes, sysStateRes] = results;
    let summaryErr = null;

    if (settingsRes.status === "fulfilled") {
      state.settings = settingsRes.value.settings || null;
    }
    if (sysStateRes.status === "fulfilled") {
      state.systemState = sysStateRes.value;
    }
    if (summaryRes.status === "fulfilled") {
      state.summary = summaryRes.value;
      state.lastSuccessfulRefresh = new Date();
      showWaterBanner(null);
    } else {
      summaryErr = summaryRes.reason.message;
      const staleMsg = state.hasLoadedOnce
        ? `Refresh failed (${summaryErr}). Retaining last valid water telemetry.`
        : `Unable to load water summary: ${summaryErr}`;
      showWaterBanner(staleMsg, "warning");
    }

    state.hasLoadedOnce = true;
    renderHeader();
    renderTankOverview();
    renderConsumptionStatsAndZones();
    renderWaterTrendsChart();
    renderCropWaterChart();
    renderSensorsAndAlerts();
    renderHistoryTable(summaryErr && !state.summary ? summaryErr : null);
    syncLivePolling();

    if (showLoadingBtn) API.setButtonLoading(refreshBtn, false, "Refreshing...", "Refresh");
  }

  async function pollLiveTelemetryOnly() {
    if (!state.summary || state.summary.data_mode !== "live") return;
    try {
      const sysState = await API.getJSON("/api/system/state");
      state.systemState = sysState;
      state.lastSuccessfulRefresh = new Date();

      // Update live tank percentage and availability cleanly from system/state without touching historical series
      if (state.summary && state.summary.tank && sysState.global) {
        const lvl = sysState.global.tank_level_pct;
        const cap = state.summary.tank.capacity_litres;
        const lowThresh = state.summary.tank.low_tank_threshold_pct;
        state.summary.tank.level_pct = lvl;
        state.summary.tank.available_water_litres =
          lvl !== null && lvl !== undefined && cap !== null && cap !== undefined
            ? Math.round(((Number(lvl) / 100) * Number(cap)) * 100) / 100
            : null;
        state.summary.tank.device_connected =
          sysState.device ? sysState.device.connected : null;
        if (state.summary.sensor_availability && state.summary.sensor_availability.shared_water_level !== "not_configured") {
          state.summary.sensor_availability.shared_water_level =
            sysState.device && sysState.device.connected === false
              ? "disconnected"
              : lvl !== null && lvl !== undefined
                ? "available"
                : "unavailable";
        }
        state.summary.tank.status =
          lvl === null || lvl === undefined
            ? "unavailable"
            : Number(lvl) === 0
              ? "empty"
              : Number(lvl) <= Number(lowThresh)
                ? "low"
                : "sufficient";
        state.summary.telemetry_status = { ok: true };
      }

      showWaterBanner(null);
      renderHeader();
      renderTankOverview();
      renderSensorsAndAlerts();
    } catch (err) {
      showWaterBanner(`Live polling failed (${err.message}). Preserving last retrieved values.`, "warning");
    }
  }

  function syncLivePolling() {
    const isLive = Boolean(state.summary && state.summary.data_mode === "live");
    if (isLive && state.pollTimerId === null) {
      state.pollTimerId = setInterval(pollLiveTelemetryOnly, LIVE_POLL_INTERVAL_MS);
    } else if (!isLive && state.pollTimerId !== null) {
      clearInterval(state.pollTimerId);
      state.pollTimerId = null;
    }
  }

  function updateUsageChart(range) {
    if (range !== "today" && range !== "7d" && range !== "30d" && range !== "all") return;
    state.range = range;
    state.page = 1;
    syncRangeSelectors(range);
    refreshWaterSummaryOnly(false);
  }

  function applyHistoryFilters() {
    state.zone = $("history-zone-filter") ? $("history-zone-filter").value : "all";
    state.cropFilter = $("history-crop-filter") ? $("history-crop-filter").value : "";
    state.dataModeFilter = $("history-data-mode-filter") ? $("history-data-mode-filter").value : "active";
    state.page = 1;
    refreshWaterSummaryOnly(false);
  }

  function filterHistoryTable() {
    state.searchQuery = $("history-search") ? $("history-search").value : "";
    renderHistoryTable(null);
  }

  function changeHistoryPage(delta) {
    const next = state.page + delta;
    if (next < 1) return;
    state.page = next;
    refreshWaterSummaryOnly(false);
  }

  async function exportWaterCsvReport() {
    const btn = $("export-csv-btn");
    const toast = $("export-toast");
    const toastMsg = $("export-toast-msg");

    const params = new URLSearchParams({
      format: "csv",
      type: "water_consumption",
      zone: state.zone,
      range: state.range,
      data_mode: state.dataModeFilter,
    });
    if (state.cropFilter) {
      params.set("crop", state.cropFilter);
    }
    const exportUrl = `/api/reports/export?${params.toString()}`;

    API.setButtonLoading(btn, true, "Exporting...", "Export CSV Report");
    try {
      const response = await fetch(exportUrl, { credentials: "same-origin" });
      if (!response.ok) {
        const errInfo = await API.handleAPIError(response);
        throw new Error(errInfo.message);
      }
      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") || "";
      const match = disposition.match(/filename="?([^"]+)"?/i);
      const filename = match ? match[1] : `agropulse_water_consumption_${state.range}.csv`;

      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
      setTimeout(function () { URL.revokeObjectURL(objectUrl); }, 1000);

      if (toast && toastMsg) {
        toast.hidden = false;
        toast.className = "px-gutter-lg py-gutter-sm bg-success-container text-on-success-container border-b border-fresh-green/30 flex items-center justify-between";
        toastMsg.textContent = `Downloaded ${filename} (${params.get("data_mode")} data mode).`;
      }
    } catch (err) {
      if (toast && toastMsg) {
        toast.hidden = false;
        toast.className = "px-gutter-lg py-gutter-sm bg-error-container text-on-error-container border-b border-error/30 flex items-center justify-between";
        toastMsg.textContent = `CSV export failed: ${err.message}`;
      }
    } finally {
      API.setButtonLoading(btn, false, "Exporting...", "Export CSV Report");
    }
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
    if (state.pollTimerId !== null) {
      clearInterval(state.pollTimerId);
      state.pollTimerId = null;
    }
  }

  async function initPage() {
    initSidebar();
    syncRangeSelectors(state.range);
    if (global.lucide) global.lucide.createIcons();

    try {
      const cropsRes = await API.getJSON("/api/crops");
      state.crops = Array.isArray(cropsRes.crops) ? cropsRes.crops : [];
      populateCropFilterOptions();
    } catch (_ignore) {
      // Crop dropdown falls back cleanly to All Crops
    }

    await refreshWaterSummaryOnly(false);
  }

  // Expose handlers
  global.refreshWaterDashboard = function () { return refreshWaterSummaryOnly(true); };
  global.updateUsageChart = updateUsageChart;
  global.applyHistoryFilters = applyHistoryFilters;
  global.filterHistoryTable = filterHistoryTable;
  global.changeHistoryPage = changeHistoryPage;
  global.exportWaterCsvReport = exportWaterCsvReport;

  document.addEventListener("DOMContentLoaded", initPage);
  global.addEventListener("beforeunload", stopPolling);
  global.addEventListener("pagehide", stopPolling);
})(window);
