/**
 * AGROPULSE Analytics & Reports Controller
 * Connects frontend/agropulse_analytics_reports.html to:
 *   - GET /api/analytics/overview
 *   - GET /api/irrigation/history
 *   - GET /api/system/settings
 *   - GET /api/system/state
 *   - GET /api/crops
 *   - GET /api/reports/export (all 5 CSV report types)
 */
(function (global) {
  "use strict";

  const API = global.AgroPulseAPI;

  const state = {
    analytics: null,
    history: null,
    settings: null,
    systemState: null,
    crops: [],
    filters: {
      range: "7d",
      zone: "all",
      data_mode: "active",
      irrigation_mode: "all",
      crop: "",
    },
    historyPage: 1,
    historyPerPage: 10,
    searchQuery: "",
    lastSuccessfulRefresh: null,
    charts: {
      soil: null,
      water: null,
      modeDonut: null,
      freqBar: null,
      cropBar: null,
    },
  };

  function $(id) {
    return document.getElementById(id);
  }

  function formatTimestampLocal(isoString) {
    if (!isoString) return "Unavailable";
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return String(isoString);
    return d.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatChartTime(isoString, range) {
    if (!isoString) return "";
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return String(isoString);
    if (range === "today") {
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }
    return `${d.toLocaleDateString([], { month: "short", day: "numeric" })} ${d.toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    })}`;
  }

  function setStatusPill(el, variant, text) {
    if (!el) return;
    const dot = el.querySelector("[data-badge-dot]");
    const label = el.querySelector("[data-badge-text]") || el;

    const classes = {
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

    el.className = classes[variant] || classes.neutral;
    if (dot) dot.className = dotClasses[variant] || dotClasses.neutral;
    label.textContent = text;
  }

  function showAnalyticsBanner(msg, type) {
    const box = $("analytics-alert-banner");
    const txt = $("analytics-alert-msg");
    if (!box || !txt) return;
    if (!msg) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    txt.textContent = msg;
    box.className =
      type === "error"
        ? "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-error-container border-error text-on-error-container"
        : "rounded-md px-gutter-md py-gutter-sm border flex items-center justify-between gap-gutter-md bg-warning-container border-warning text-on-warning-container";
  }

  function buildAnalyticsUrl() {
    const params = new URLSearchParams({
      range: state.filters.range,
      zone: state.filters.zone,
      data_mode: state.filters.data_mode,
      irrigation_mode: state.filters.irrigation_mode,
    });
    if (state.filters.crop) {
      params.set("crop", state.filters.crop);
    }
    return `/api/analytics/overview?${params.toString()}`;
  }

  function buildHistoryUrl() {
    const params = new URLSearchParams({
      range: state.filters.range,
      zone: state.filters.zone,
      data_mode: state.filters.data_mode,
      mode: state.filters.irrigation_mode,
      page: String(state.historyPage),
      per_page: String(state.historyPerPage),
    });
    if (state.filters.crop) {
      params.set("crop", state.filters.crop);
    }
    return `/api/irrigation/history?${params.toString()}`;
  }

  function buildReportExportUrl(reportType, reportRange) {
    const params = new URLSearchParams({
      format: "csv",
      type: reportType,
      zone: state.filters.zone,
      range: reportRange || state.filters.range,
      data_mode: state.filters.data_mode,
      irrigation_mode: state.filters.irrigation_mode,
    });
    if (state.filters.crop) {
      params.set("crop", state.filters.crop);
    }
    return `/api/reports/export?${params.toString()}`;
  }

  function renderHeader() {
    const settings = state.settings;
    const sysState = state.systemState;
    const mode = (settings && settings.data_mode) || null;

    if ($("farm-header-name") && settings) {
      $("farm-header-name").textContent = settings.farm_name
        ? `${settings.farm_name}${settings.farm_location ? " — " + settings.farm_location : ""}`
        : "AGROPULSE Farm";
    }

    if ($("analytics-updated-label")) {
      $("analytics-updated-label").textContent = state.lastSuccessfulRefresh
        ? `Updated: ${state.lastSuccessfulRefresh.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`
        : "Not updated yet";
    }

    const topPill = $("topbar-mode-pill");
    const sidebarStatus = $("sidebar-device-status");

    if (mode === "simulation") {
      setStatusPill(topPill, "info", "Simulation Mode");
      if (sidebarStatus) sidebarStatus.textContent = "Simulated";
    } else if (mode === "live") {
      if (sysState && sysState.device && sysState.device.connected === true) {
        setStatusPill(topPill, "success", "Live Mode");
        if (sidebarStatus) sidebarStatus.textContent = "Connected";
      } else if (sysState && sysState.device && sysState.device.connected === false) {
        setStatusPill(topPill, "error", "ESP32 Disconnected");
        if (sidebarStatus) sidebarStatus.textContent = "Offline";
      } else {
        setStatusPill(topPill, "warning", "Live Unavailable");
        if (sidebarStatus) sidebarStatus.textContent = "Unavailable";
      }
    }
  }

  function formatNullableMetric(val, suffix) {
    if (val === null || val === undefined || !Number.isFinite(Number(val))) {
      return "Unavailable";
    }
    return `${val}${suffix || ""}`;
  }

  function renderKpis() {
    const an = state.analytics;
    if (!an || !an.kpis) return;
    const k = an.kpis;

    if (k.separated && k.by_data_mode) {
      const sim = k.by_data_mode.simulation;
      const live = k.by_data_mode.live;

      if ($("kpi-moisture-val")) {
        $("kpi-moisture-val").textContent = `Sim: ${formatNullableMetric(sim.average_soil_moisture_pct, "%")} | Live: ${formatNullableMetric(live.average_soil_moisture_pct, "%")}`;
      }
      if ($("kpi-moisture-note")) {
        $("kpi-moisture-note").textContent = `${sim.valid_soil_readings_count} sim / ${live.valid_soil_readings_count} live valid readings`;
      }
      if ($("kpi-water-val")) {
        $("kpi-water-val").textContent = `Sim: ${sim.estimated_water_litres} L | Live: ${live.estimated_water_litres} L`;
      }
      if ($("kpi-water-note")) {
        $("kpi-water-note").textContent = "Separated estimated consumption (no flow sensor)";
      }
      if ($("kpi-sessions-val")) {
        $("kpi-sessions-val").textContent = `Sim: ${sim.total_sessions} | Live: ${live.total_sessions}`;
      }
      if ($("kpi-sessions-note")) {
        $("kpi-sessions-note").textContent = `Sim (${sim.automatic_sessions}A/${sim.manual_sessions}M) • Live (${live.automatic_sessions}A/${live.manual_sessions}M)`;
      }
      if ($("kpi-duration-val")) {
        $("kpi-duration-val").textContent = `Sim: ${formatNullableMetric(sim.average_duration_minutes, "m")} | Live: ${formatNullableMetric(live.average_duration_minutes, "m")}`;
      }
      if ($("kpi-duration-note")) {
        $("kpi-duration-note").textContent = "Modes kept separate (no mixed averages)";
      }
      return;
    }

    const modeTag = k.data_mode === "live" ? "Live" : "Simulation";
    if ($("kpi-moisture-val")) {
      $("kpi-moisture-val").textContent = formatNullableMetric(k.average_soil_moisture_pct, "%");
    }
    if ($("kpi-moisture-note")) {
      $("kpi-moisture-note").textContent = k.valid_soil_readings_count > 0
        ? `Z1: ${formatNullableMetric(k.zone1_avg_soil_moisture_pct, "%")} • Z2: ${formatNullableMetric(k.zone2_avg_soil_moisture_pct, "%")} (${k.valid_soil_readings_count} readings)`
        : `No historical moisture readings (${modeTag})`;
    }

    if ($("kpi-water-val")) {
      $("kpi-water-val").textContent = `${Number(k.estimated_water_litres || 0).toLocaleString()} L (Est.)`;
    }
    if ($("kpi-water-note")) {
      $("kpi-water-note").textContent = `Z1: ${Number(k.zone1_estimated_water_litres || 0)} L • Z2: ${Number(k.zone2_estimated_water_litres || 0)} L (Estimated)`;
    }

    if ($("kpi-sessions-val")) {
      $("kpi-sessions-val").textContent = `${k.total_sessions} Sessions`;
    }
    if ($("kpi-sessions-note")) {
      $("kpi-sessions-note").textContent = `${k.automatic_sessions} Auto • ${k.manual_sessions} Manual (Z1: ${k.zone1_sessions}, Z2: ${k.zone2_sessions})`;
    }

    if ($("kpi-duration-val")) {
      $("kpi-duration-val").textContent =
        k.average_duration_minutes !== null && k.average_duration_minutes !== undefined
          ? `${k.average_duration_minutes} Min`
          : "Unavailable";
    }
    if ($("kpi-duration-note")) {
      $("kpi-duration-note").textContent =
        k.average_duration_minutes !== null
          ? `Z1 avg: ${formatNullableMetric(k.zone1_avg_duration_minutes, "m")} • Z2 avg: ${formatNullableMetric(k.zone2_avg_duration_minutes, "m")}`
          : "No completed cycle durations recorded";
    }
  }

  function renderSoilTrendsChart() {
    const an = state.analytics;
    const container = $("soil-chart-container");
    const loadingEl = $("soil-chart-loading");
    const emptyEl = $("soil-chart-empty");
    const canvas = $("soilTrendsChart");
    if (loadingEl) loadingEl.hidden = true;

    const points = an && Array.isArray(an.soil_moisture_trends) ? an.soil_moisture_trends : [];
    const thresholds = an && an.moisture_thresholds ? an.moisture_thresholds : {};
    const z1Ref = thresholds.zone1;
    const z2Ref = thresholds.zone2;

    if ($("soil-threshold-stat")) {
      const t1 = z1Ref && z1Ref.crop ? `Z1 ${z1Ref.crop}: ${z1Ref.min_moisture}–${z1Ref.max_moisture}%` : "Z1: Unassigned";
      const t2 = z2Ref && z2Ref.crop ? `Z2 ${z2Ref.crop}: ${z2Ref.min_moisture}–${z2Ref.max_moisture}%` : "Z2: Unassigned";
      $("soil-threshold-stat").textContent = `${t1} • ${t2}`;
    }
    if ($("soil-trends-subtitle")) {
      const t1 = z1Ref && z1Ref.crop ? `Zone 1 (${z1Ref.crop}: ${z1Ref.min_moisture}–${z1Ref.max_moisture}%)` : "Zone 1";
      const t2 = z2Ref && z2Ref.crop ? `Zone 2 (${z2Ref.crop}: ${z2Ref.min_moisture}–${z2Ref.max_moisture}%)` : "Zone 2 (Unassigned)";
      $("soil-trends-subtitle").textContent = `Recorded historical readings compared with ${t1} and ${t2} target references`;
    }

    const validNums = [];
    points.forEach(function (pt) {
      if (pt.zone1_moisture_pct !== null && pt.zone1_moisture_pct !== undefined) validNums.push(Number(pt.zone1_moisture_pct));
      if (pt.zone2_moisture_pct !== null && pt.zone2_moisture_pct !== undefined) validNums.push(Number(pt.zone2_moisture_pct));
    });

    if ($("soil-min-stat")) {
      $("soil-min-stat").textContent = validNums.length ? `${Math.min.apply(null, validNums)}%` : "Unavailable";
    }
    if ($("soil-max-stat")) {
      $("soil-max-stat").textContent = validNums.length ? `${Math.max.apply(null, validNums)}%` : "Unavailable";
    }
    if ($("soil-avg-stat")) {
      if (validNums.length) {
        const avg = (validNums.reduce(function (a, b) { return a + b; }, 0) / validNums.length).toFixed(1);
        $("soil-avg-stat").textContent = `${avg}%`;
      } else {
        $("soil-avg-stat").textContent = "Unavailable";
      }
    }

    if (points.length === 0) {
      if (container) container.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      if (state.charts.soil) {
        state.charts.soil.destroy();
        state.charts.soil = null;
      }
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (container) container.hidden = false;
    if (!global.Chart || !canvas) return;

    const labels = points.map(function (pt) {
      const prefix = state.filters.data_mode === "all" && pt.data_mode ? `[${pt.data_mode}] ` : "";
      return prefix + formatChartTime(pt.timestamp, state.filters.range);
    });
    const z1Vals = points.map(function (pt) { return pt.zone1_moisture_pct !== undefined ? pt.zone1_moisture_pct : null; });
    const z2Vals = points.map(function (pt) { return pt.zone2_moisture_pct !== undefined ? pt.zone2_moisture_pct : null; });

    const cfg = {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Zone 1 Moisture (%)",
            data: z1Vals,
            borderColor: "#14532D",
            backgroundColor: "rgba(34, 197, 94, 0.14)",
            borderWidth: 2.5,
            pointBackgroundColor: "#14532D",
            pointRadius: 3.5,
            spanGaps: false,
            fill: true,
            tension: 0.25,
          },
          {
            label: "Zone 2 Moisture (%)",
            data: z2Vals,
            borderColor: "#22C55E",
            borderDash: [5, 4],
            borderWidth: 2.5,
            pointBackgroundColor: "#22C55E",
            pointRadius: 3.5,
            spanGaps: false,
            fill: false,
            tension: 0.25,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 12, font: { family: "Inter", size: 11 } } },
        },
        scales: {
          y: {
            min: 0,
            max: 100,
            grid: { color: "#EFF2EB" },
            border: { display: false },
            ticks: { color: "#5C5F5B", callback: function (v) { return `${v}%`; } },
          },
          x: {
            grid: { display: false },
            border: { display: false },
            ticks: { color: "#5C5F5B" },
          },
        },
      },
    };

    if (state.charts.soil) {
      state.charts.soil.data = cfg.data;
      state.charts.soil.update();
    } else {
      state.charts.soil = new global.Chart(canvas.getContext("2d"), cfg);
    }
  }

  function renderWaterConsumptionChart() {
    const an = state.analytics;
    const trends = an && Array.isArray(an.water_consumption_trends) ? an.water_consumption_trends : [];
    const canvas = $("waterAnalyticsChart");
    const emptyEl = $("water-analytics-empty");

    const totalSum = trends.reduce(function (sum, d) { return sum + (d.combined_estimated_litres || 0); }, 0);
    if ($("wc-total")) $("wc-total").textContent = `${Math.round(totalSum * 100) / 100} L (Est.)`;
    if ($("wc-avg")) {
      $("wc-avg").textContent = trends.length ? `${(totalSum / trends.length).toFixed(1)} L (Est.)` : "Unavailable";
    }
    if (trends.length) {
      const high = trends.reduce(function (a, b) {
        return (b.combined_estimated_litres || 0) > (a.combined_estimated_litres || 0) ? b : a;
      }, trends[0]);
      const low = trends.reduce(function (a, b) {
        return (b.combined_estimated_litres || 0) < (a.combined_estimated_litres || 0) ? b : a;
      }, trends[0]);
      if ($("wc-high")) $("wc-high").textContent = `${high.date} (${high.combined_estimated_litres} L)`;
      if ($("wc-low")) $("wc-low").textContent = `${low.date} (${low.combined_estimated_litres} L)`;
    } else {
      if ($("wc-high")) $("wc-high").textContent = "No records";
      if ($("wc-low")) $("wc-low").textContent = "No records";
    }

    if (trends.length === 0) {
      if (canvas) canvas.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      if (state.charts.water) {
        state.charts.water.destroy();
        state.charts.water = null;
      }
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (canvas) canvas.hidden = false;
    if (!global.Chart || !canvas) return;

    const labels = trends.map(function (t) {
      return state.filters.data_mode === "all" ? `${t.date} (${t.data_mode})` : t.date;
    });
    const z1 = trends.map(function (t) { return t.zone1_estimated_litres || 0; });
    const z2 = trends.map(function (t) { return t.zone2_estimated_litres || 0; });

    const cfg = {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: "Zone 1 (Est. L)", data: z1, backgroundColor: "#14532D", borderRadius: 4 },
          { label: "Zone 2 (Est. L)", data: z2, backgroundColor: "#22C55E", borderRadius: 4 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { boxWidth: 12, font: { family: "Inter", size: 11 } } } },
        scales: {
          y: { beginAtZero: true, grid: { color: "#EFF2EB" }, border: { display: false }, ticks: { color: "#5C5F5B", callback: function (v) { return `${v} L`; } } },
          x: { grid: { display: false }, border: { display: false }, ticks: { color: "#5C5F5B" } },
        },
      },
    };

    if (state.charts.water) {
      state.charts.water.data = cfg.data;
      state.charts.water.update();
    } else {
      state.charts.water = new global.Chart(canvas.getContext("2d"), cfg);
    }
  }

  function renderIrrigationActivityCharts() {
    const an = state.analytics;
    if (!an) return;
    const k = an.kpis || {};
    const dist = an.irrigation_mode_distribution || {};
    const freq = Array.isArray(an.irrigation_frequency) ? an.irrigation_frequency : [];

    let autoCount = 0;
    let manualCount = 0;
    let totalCount = 0;
    let avgDurText = "Unavailable";

    if (dist.separated && dist.by_data_mode) {
      const s = dist.by_data_mode.simulation;
      const l = dist.by_data_mode.live;
      autoCount = (s.automatic_sessions || 0) + (l.automatic_sessions || 0);
      manualCount = (s.manual_sessions || 0) + (l.manual_sessions || 0);
      totalCount = autoCount + manualCount;
      const sk = k.by_data_mode ? k.by_data_mode.simulation : null;
      const lk = k.by_data_mode ? k.by_data_mode.live : null;
      avgDurText = `S: ${formatNullableMetric(sk && sk.average_duration_minutes, "m")} | L: ${formatNullableMetric(lk && lk.average_duration_minutes, "m")}`;
    } else {
      autoCount = dist.automatic_sessions || 0;
      manualCount = dist.manual_sessions || 0;
      totalCount = k.total_sessions || autoCount + manualCount;
      avgDurText = formatNullableMetric(k.average_duration_minutes, " min");
    }

    if ($("act-total-sessions")) $("act-total-sessions").textContent = String(totalCount);
    if ($("act-auto-manual")) $("act-auto-manual").textContent = `${autoCount} / ${manualCount}`;
    if ($("act-avg-duration")) $("act-avg-duration").textContent = avgDurText;

    // Donut Chart
    const donutCanvas = $("modeDonutChart");
    const donutEmpty = $("mode-donut-empty");
    if (autoCount === 0 && manualCount === 0) {
      if (donutCanvas) donutCanvas.hidden = true;
      if (donutEmpty) donutEmpty.hidden = false;
      if (state.charts.modeDonut) {
        state.charts.modeDonut.destroy();
        state.charts.modeDonut = null;
      }
    } else if (global.Chart && donutCanvas) {
      if (donutEmpty) donutEmpty.hidden = true;
      donutCanvas.hidden = false;
      const dCfg = {
        type: "doughnut",
        data: {
          labels: [`Automatic (${autoCount})`, `Manual (${manualCount})`],
          datasets: [{ data: [autoCount, manualCount], backgroundColor: ["#14532D", "#22C55E"], borderWidth: 0 }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "65%",
          plugins: { legend: { position: "bottom", labels: { boxWidth: 10, font: { family: "Inter", size: 11 } } } },
        },
      };
      if (state.charts.modeDonut) {
        state.charts.modeDonut.data = dCfg.data;
        state.charts.modeDonut.update();
      } else {
        state.charts.modeDonut = new global.Chart(donutCanvas.getContext("2d"), dCfg);
      }
    }

    // Frequency Bar Chart
    const freqCanvas = $("frequencyBarChart");
    const freqEmpty = $("freq-bar-empty");
    if (freq.length === 0) {
      if (freqCanvas) freqCanvas.hidden = true;
      if (freqEmpty) freqEmpty.hidden = false;
      if (state.charts.freqBar) {
        state.charts.freqBar.destroy();
        state.charts.freqBar = null;
      }
    } else if (global.Chart && freqCanvas) {
      if (freqEmpty) freqEmpty.hidden = true;
      freqCanvas.hidden = false;
      const fCfg = {
        type: "bar",
        data: {
          labels: freq.map(function (f) {
            return state.filters.data_mode === "all" ? `${f.date} (${f.data_mode})` : f.date;
          }),
          datasets: [
            { label: "Zone 1", data: freq.map(function (f) { return f.zone1_sessions || 0; }), backgroundColor: "#14532D", borderRadius: 4 },
            { label: "Zone 2", data: freq.map(function (f) { return f.zone2_sessions || 0; }), backgroundColor: "#22C55E", borderRadius: 4 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom", labels: { boxWidth: 10, font: { family: "Inter", size: 11 } } } },
          scales: {
            y: { beginAtZero: true, ticks: { stepSize: 1, color: "#5C5F5B" }, grid: { color: "#EFF2EB" }, border: { display: false } },
            x: { grid: { display: false }, border: { display: false }, ticks: { color: "#5C5F5B" } },
          },
        },
      };
      if (state.charts.freqBar) {
        state.charts.freqBar.data = fCfg.data;
        state.charts.freqBar.update();
      } else {
        state.charts.freqBar = new global.Chart(freqCanvas.getContext("2d"), fCfg);
      }
    }
  }

  function renderCropPerformanceAndZoneComparison() {
    const an = state.analytics;
    if (!an) return;

    // Zone Comparison Cards (Zone 1 vs Zone 2)
    const comp = an.zone_comparison || {};
    const compSource = comp.separated && comp.by_data_mode ? comp.by_data_mode.simulation : comp;
    [1, 2].forEach(function (num) {
      const zc = compSource ? compSource[`zone${num}`] : null;
      const cropEl = $(`z${num}-comp-crop`);
      const moistEl = $(`z${num}-comp-moisture`);
      const waterEl = $(`z${num}-comp-water`);
      const sessEl = $(`z${num}-comp-sessions`);

      if (!zc) {
        if (cropEl) cropEl.textContent = "Filtered out";
        if (moistEl) moistEl.textContent = "—";
        if (waterEl) waterEl.textContent = "—";
        if (sessEl) sessEl.textContent = "—";
        return;
      }

      const rng = zc.configured_moisture_range || {};
      const rangeStr =
        zc.currently_assigned_crop && rng.min !== null && rng.max !== null
          ? ` (${rng.min}–${rng.max}%)`
          : "";
      if (cropEl) cropEl.textContent = zc.currently_assigned_crop ? `${zc.currently_assigned_crop}${rangeStr}` : "Crop not assigned";
      if (moistEl) moistEl.textContent = formatNullableMetric(zc.average_soil_moisture_pct, "%");
      if (waterEl) waterEl.textContent = `${Number(zc.estimated_water_litres || 0)} L (Est.)`;
      if (sessEl) {
        sessEl.textContent = `${zc.irrigation_sessions} sessions • Avg: ${formatNullableMetric(zc.average_duration_minutes, " min")}`;
      }
    });

    // Crop Performance Table & Bar Chart
    const rows = Array.isArray(an.crop_performance) ? an.crop_performance : [];
    const tbody = $("crop-performance-tbody");
    const emptyEl = $("crop-comp-empty");
    const canvas = $("cropComparisonChart");

    if (tbody) {
      if (rows.length === 0) {
        tbody.innerHTML =
          '<tr><td colspan="6" class="py-gutter-md px-gutter-md text-light-on-surface-variant font-body text-body-sm">No crop assignments or historical crop sessions match current filters.</td></tr>';
      } else {
        tbody.innerHTML = rows
          .map(function (r) {
            const assignTxt = r.is_currently_assigned ? `Assigned (Zone ${r.zone_number})` : `Historical (Zone ${r.zone_number})`;
            const waterTxt =
              r.estimated_water_litres !== null && r.estimated_water_litres !== undefined
                ? `${r.estimated_water_litres} L (Est.)`
                : "No history";
            const durTxt =
              r.average_duration_minutes !== null && r.average_duration_minutes !== undefined
                ? `${r.average_duration_minutes} min`
                : "—";
            return `
              <tr class="${r.is_currently_assigned ? "bg-light-primary-container/20" : ""}">
                <td class="py-gutter-sm px-gutter-md"><span class="font-title text-title-sm text-light-on-surface">${API.escapeHTML(r.crop_name)}</span></td>
                <td class="py-gutter-sm px-gutter-md"><span class="font-body text-body-sm text-light-on-surface-variant">${API.escapeHTML(assignTxt)}</span></td>
                <td class="py-gutter-sm px-gutter-md"><span class="font-body text-body-sm text-light-on-surface-variant">${API.escapeHTML(r.data_mode)}</span></td>
                <td class="py-gutter-sm px-gutter-md"><span class="font-body text-body-md tabular-nums">${r.total_sessions}</span></td>
                <td class="py-gutter-sm px-gutter-md"><span class="font-body text-body-md tabular-nums">${API.escapeHTML(waterTxt)}</span></td>
                <td class="py-gutter-sm px-gutter-md"><span class="font-body text-body-md tabular-nums">${API.escapeHTML(durTxt)}</span></td>
              </tr>
            `;
          })
          .join("");
      }
    }

    const withWater = rows.filter(function (r) {
      return r.estimated_water_litres !== null && r.estimated_water_litres !== undefined;
    });

    if (withWater.length === 0) {
      if (canvas) canvas.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      if (state.charts.cropBar) {
        state.charts.cropBar.destroy();
        state.charts.cropBar = null;
      }
    } else if (global.Chart && canvas) {
      if (emptyEl) emptyEl.hidden = true;
      canvas.hidden = false;
      const cCfg = {
        type: "bar",
        data: {
          labels: withWater.map(function (r) { return `${r.crop_name} (Z${r.zone_number})`; }),
          datasets: [{
            label: "Estimated Water (L)",
            data: withWater.map(function (r) { return r.estimated_water_litres; }),
            backgroundColor: withWater.map(function (r) { return r.zone_number === 1 ? "#14532D" : "#22C55E"; }),
            borderRadius: 6,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            y: { beginAtZero: true, grid: { color: "#EFF2EB" }, border: { display: false }, ticks: { color: "#5C5F5B", callback: function (v) { return `${v} L`; } } },
            x: { grid: { display: false }, border: { display: false }, ticks: { color: "#191C19" } },
          },
        },
      };
      if (state.charts.cropBar) {
        state.charts.cropBar.data = cCfg.data;
        state.charts.cropBar.update();
      } else {
        state.charts.cropBar = new global.Chart(canvas.getContext("2d"), cCfg);
      }
    }
  }

  function renderRecordsTable(historyErr) {
    const tbody = $("records-tbody");
    const wrapper = $("records-table-wrapper");
    const emptyEl = $("records-empty-state");
    const errEl = $("records-error-state");
    const errTxt = $("records-error-text");
    const pgInfo = $("records-pagination-info");
    const prevBtn = $("records-prev-btn");
    const nextBtn = $("records-next-btn");

    if (historyErr) {
      if (wrapper) wrapper.hidden = true;
      if (emptyEl) emptyEl.hidden = true;
      if (errEl) errEl.hidden = false;
      if (errTxt) errTxt.textContent = historyErr;
      return;
    }
    if (errEl) errEl.hidden = true;

    const events = state.history && Array.isArray(state.history.events) ? state.history.events : [];
    const pg = state.history && state.history.pagination ? state.history.pagination : null;

    const q = state.searchQuery.trim().toLowerCase();
    const visible = q
      ? events.filter(function (ev) {
          return [ev.zone_name, ev.crop_name, ev.irrigation_mode, ev.data_mode, ev.status]
            .filter(Boolean)
            .join(" ")
            .toLowerCase()
            .includes(q);
        })
      : events;

    if (pgInfo) {
      pgInfo.textContent = pg
        ? `Page ${pg.current_page} of ${Math.max(1, pg.total_pages)} (${pg.total_records} recorded sessions)`
        : "Page 1";
    }
    if (prevBtn) prevBtn.disabled = !(pg && pg.has_previous);
    if (nextBtn) nextBtn.disabled = !(pg && pg.has_next);

    if (visible.length === 0) {
      if (wrapper) wrapper.hidden = true;
      if (emptyEl) emptyEl.hidden = false;
      return;
    }

    if (emptyEl) emptyEl.hidden = true;
    if (wrapper) wrapper.hidden = false;
    if (!tbody) return;

    tbody.innerHTML = visible
      .map(function (ev) {
        const dt = ev.start_time ? formatTimestampLocal(ev.start_time) : "—";
        const zLabel = ev.zone_name || (ev.zone_number ? `Zone ${ev.zone_number}` : "—");
        const crop = ev.crop_name || "Unassigned";
        const before = ev.moisture_before_pct !== null && ev.moisture_before_pct !== undefined ? `${ev.moisture_before_pct}%` : "Unavailable";
        const after = ev.moisture_after_pct !== null && ev.moisture_after_pct !== undefined ? `${ev.moisture_after_pct}%` : "Unavailable";
        const dur = ev.duration_minutes !== null && ev.duration_minutes !== undefined ? `${ev.duration_minutes} min` : "—";
        const water = ev.estimated_water_litres !== null && ev.estimated_water_litres !== undefined ? `${ev.estimated_water_litres} L (Est.)` : "Unavailable";
        const modeText = String(ev.irrigation_mode || "—").toUpperCase();
        const dmText = ev.data_mode === "live" ? "Live" : "Simulation";
        const statusText = String(ev.status || "RECORDED").toUpperCase();

        return `
          <tr class="hover:bg-light-surface-container-low">
            <td class="py-gutter-sm px-gutter-md font-body text-body-md tabular-nums">${API.escapeHTML(dt)}</td>
            <td class="py-gutter-sm px-gutter-md font-body text-body-md">${API.escapeHTML(zLabel)}</td>
            <td class="py-gutter-sm px-gutter-md font-body text-body-md">${API.escapeHTML(crop)}</td>
            <td class="py-gutter-sm px-gutter-md font-body text-body-md tabular-nums">${API.escapeHTML(before)}</td>
            <td class="py-gutter-sm px-gutter-md font-body text-body-md tabular-nums">${API.escapeHTML(after)}</td>
            <td class="py-gutter-sm px-gutter-md font-body text-body-md tabular-nums">${API.escapeHTML(dur)}</td>
            <td class="py-gutter-sm px-gutter-md font-body text-body-md tabular-nums">${API.escapeHTML(water)}</td>
            <td class="py-gutter-sm px-gutter-md font-label text-label-sm">${API.escapeHTML(modeText)}</td>
            <td class="py-gutter-sm px-gutter-md font-label text-label-sm">${API.escapeHTML(dmText)}</td>
            <td class="py-gutter-sm px-gutter-md font-label text-label-sm">${API.escapeHTML(statusText)}</td>
          </tr>
        `;
      })
      .join("");
  }

  function renderSystemPerformanceAndInsights() {
    const an = state.analytics;
    const sysState = state.systemState;
    const perf = an && an.system_performance ? an.system_performance : {};
    const pSource = perf.separated && perf.by_data_mode ? perf.by_data_mode.simulation : perf;

    if ($("perf-esp32-status")) {
      if (sysState && sysState.data_mode === "simulation") {
        $("perf-esp32-status").textContent = "N/A (Simulation)";
      } else if (sysState && sysState.device && sysState.device.connected === true) {
        $("perf-esp32-status").textContent = "Connected";
      } else if (sysState && sysState.device && sysState.device.connected === false) {
        $("perf-esp32-status").textContent = "Disconnected";
      } else {
        $("perf-esp32-status").textContent = "Unavailable";
      }
    }

    if ($("perf-z1-readings")) {
      $("perf-z1-readings").textContent = `${pSource.zone1_available_soil_readings || 0} valid / ${pSource.zone1_missing_soil_readings || 0} missing`;
    }
    if ($("perf-z2-readings")) {
      $("perf-z2-readings").textContent = `${pSource.zone2_available_soil_readings || 0} valid / ${pSource.zone2_missing_soil_readings || 0} missing`;
    }
    if ($("perf-pump-status")) {
      $("perf-pump-status").textContent =
        sysState && sysState.global && sysState.global.pump_status
          ? sysState.global.pump_status
          : "Unavailable";
    }
    if ($("perf-total-entries")) {
      $("perf-total-entries").textContent = `${pSource.total_telemetry_entries || 0} entries`;
    }

    // Honest insights derived ONLY from real API metadata
    const insightsGrid = $("analytics-insights-grid");
    if (!insightsGrid || !an) return;

    const meta = an.metadata || {};
    const k = an.kpis || {};
    const items = [];

    if (!meta.has_historical_records) {
      items.push("No historical soil readings or irrigation events were recorded for the selected filters and data mode.");
      items.push("Insights will update automatically once actual telemetry or irrigation cycle records exist.");
    } else if (k.separated) {
      items.push("Simulation and Live metrics are separated because data_mode=all is active.");
    } else {
      items.push(`Total completed sessions in selected range: ${k.total_sessions || 0} (${k.automatic_sessions || 0} Automatic, ${k.manual_sessions || 0} Manual).`);
      items.push(`Combined estimated water output: ${Number(k.estimated_water_litres || 0)} Litres (no flow sensor installed).`);
      if (k.average_soil_moisture_pct !== null && k.average_soil_moisture_pct !== undefined) {
        items.push(`Recorded average soil moisture across valid readings: ${k.average_soil_moisture_pct}%.`);
      }
    }

    insightsGrid.innerHTML = items
      .map(function (line) {
        return `
          <div class="p-gutter-md rounded bg-light-surface-container-low border border-light-outline-variant flex items-start gap-gutter-sm">
            <i data-lucide="info" class="w-4 h-4 text-light-primary shrink-0 mt-0.5" aria-hidden="true"></i>
            <p data-design-text-token="body-md" class="font-body text-body-md text-light-on-surface">${API.escapeHTML(line)}</p>
          </div>
        `;
      })
      .join("");
    if (global.lucide) global.lucide.createIcons();
  }

  function syncRangeButtons(range) {
    document.querySelectorAll("[data-global-range]").forEach(function (b) {
      const active = b.getAttribute("data-global-range") === range;
      b.className = active
        ? "px-gutter-sm py-gutter-xs rounded-sm bg-light-surface text-light-on-surface shadow-sm"
        : "px-gutter-sm py-gutter-xs rounded-sm text-light-on-surface-variant hover:text-light-on-surface";
    });
  }

  async function refreshAnalytics(showSpinner) {
    const refreshBtn = $("analytics-refresh-btn");
    const soilLoad = $("soil-chart-loading");
    const soilBox = $("soil-chart-container");

    if (showSpinner) API.setButtonLoading(refreshBtn, true, "Refreshing...", "Refresh");
    if (soilLoad && !state.analytics) {
      soilLoad.hidden = false;
      if (soilBox) soilBox.hidden = true;
    }

    const results = await Promise.allSettled([
      API.getJSON("/api/system/settings"),
      API.getJSON("/api/system/state"),
      API.getJSON(buildAnalyticsUrl()),
      API.getJSON(buildHistoryUrl()),
    ]);

    const [settingsRes, sysStateRes, analyticsRes, historyRes] = results;
    const errs = [];

    if (settingsRes.status === "fulfilled") state.settings = settingsRes.value.settings || null;
    else errs.push(`Settings: ${settingsRes.reason.message}`);

    if (sysStateRes.status === "fulfilled") state.systemState = sysStateRes.value;
    else state.systemState = null;

    if (analyticsRes.status === "fulfilled") {
      state.analytics = analyticsRes.value;
      state.lastSuccessfulRefresh = new Date();
    } else {
      errs.push(`Analytics: ${analyticsRes.reason.message}`);
    }

    let historyErr = null;
    if (historyRes.status === "fulfilled") {
      state.history = historyRes.value;
    } else {
      historyErr = historyRes.reason.message;
      errs.push(`History: ${historyErr}`);
    }

    showAnalyticsBanner(errs.length ? errs.join(" | ") : null, "warning");
    renderHeader();
    renderKpis();
    renderSoilTrendsChart();
    renderWaterConsumptionChart();
    renderIrrigationActivityCharts();
    renderCropPerformanceAndZoneComparison();
    renderRecordsTable(historyErr);
    renderSystemPerformanceAndInsights();

    if (showSpinner) API.setButtonLoading(refreshBtn, false, "Refreshing...", "Refresh");
  }

  async function exportReportCsv(explicitType) {
    const typeSelect = $("report-type-select");
    const rangeSelect = $("report-range-select");
    const reportType = explicitType || (typeSelect ? typeSelect.value : "complete");
    const reportRange = rangeSelect && !explicitType ? rangeSelect.value : state.filters.range;
    const url = buildReportExportUrl(reportType, reportRange);

    const feedbackBox = $("report-feedback-box");
    const feedbackTxt = $("report-feedback-text");
    const btn = $("download-csv-btn");

    API.setButtonLoading(btn, true, "Exporting CSV...", "Download CSV");
    try {
      const response = await fetch(url, { credentials: "same-origin" });
      if (!response.ok) {
        const errInfo = await API.handleAPIError(response);
        throw new Error(errInfo.message);
      }
      const blob = await response.blob();
      const disp = response.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="?([^"]+)"?/i);
      const filename = match ? match[1] : `agropulse_${reportType}.csv`;

      const objectUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () { URL.revokeObjectURL(objectUrl); }, 1000);

      if (feedbackBox && feedbackTxt) {
        feedbackBox.hidden = false;
        feedbackBox.className = "p-gutter-sm rounded bg-success-container text-on-success-container border border-fresh-green/30 flex items-center justify-between gap-gutter-sm";
        feedbackTxt.textContent = `Downloaded ${filename}.`;
      }
    } catch (err) {
      if (feedbackBox && feedbackTxt) {
        feedbackBox.hidden = false;
        feedbackBox.className = "p-gutter-sm rounded bg-error-container text-on-error-container border border-error/30 flex items-center justify-between gap-gutter-sm";
        feedbackTxt.textContent = `CSV export failed: ${err.message}`;
      }
    } finally {
      API.setButtonLoading(btn, false, "Export CSV", "Download CSV");
    }
  }

  function populateCropDropdown() {
    const sel = $("rec-crop");
    if (!sel) return;
    const opts = ['<option value="">All Crops</option>'];
    state.crops.forEach(function (c) {
      if (c && c.name) {
        opts.push(`<option value="${API.escapeHTML(c.name)}">${API.escapeHTML(c.name)}</option>`);
      }
    });
    sel.innerHTML = opts.join("");
  }

  function setGlobalRange(range) {
    if (range !== "today" && range !== "7d" && range !== "30d" && range !== "all") return;
    state.filters.range = range;
    state.historyPage = 1;
    syncRangeButtons(range);
    if ($("report-range-select")) $("report-range-select").value = range;
    refreshAnalytics(false);
  }

  function applyAnalyticsFilters() {
    state.filters.zone = $("filter-zone-select") ? $("filter-zone-select").value : "all";
    state.filters.data_mode = $("filter-datamode-select") ? $("filter-datamode-select").value : "active";
    state.filters.crop = $("rec-crop") ? $("rec-crop").value : "";
    state.filters.irrigation_mode = $("rec-mode") ? $("rec-mode").value : "all";
    state.historyPage = 1;
    refreshAnalytics(false);
  }

  function filterRecordsSearch() {
    state.searchQuery = $("rec-search") ? $("rec-search").value : "";
    renderRecordsTable(null);
  }

  function changeRecordsPage(delta) {
    const next = state.historyPage + delta;
    if (next < 1) return;
    state.historyPage = next;
    refreshAnalytics(false);
  }

  function scrollToReports() {
    const el = $("generate-reports-section");
    if (el) el.scrollIntoView({ behavior: "smooth" });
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

  async function initPage() {
    initSidebar();
    syncRangeButtons(state.filters.range);
    if (global.lucide) global.lucide.createIcons();

    try {
      const cropsRes = await API.getJSON("/api/crops");
      state.crops = Array.isArray(cropsRes.crops) ? cropsRes.crops : [];
      populateCropDropdown();
    } catch (_ignore) {
      // Fallback cleanly to All Crops
    }

    await refreshAnalytics(false);
  }

  // Expose handlers cleanly for HTML attributes
  global.refreshAnalytics = function () { return refreshAnalytics(true); };
  global.setGlobalRange = setGlobalRange;
  global.applyAnalyticsFilters = applyAnalyticsFilters;
  global.filterRecords = filterRecordsSearch;
  global.changeRecordsPage = changeRecordsPage;
  global.exportReportCsv = exportReportCsv;
  global.scrollToReports = scrollToReports;

  document.addEventListener("DOMContentLoaded", initPage);
})(window);
