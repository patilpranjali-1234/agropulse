/**
 * AGROPULSE Crop Management & Two-Zone Controller
 * Connects frontend/agropulse_crop_management.html to:
 *   - GET /api/crops, POST /api/crops, DELETE /api/crops/<id>
 *   - GET /api/zones, PUT /api/zones/<1|2>
 *   - GET /api/system/settings
 *   - GET /api/system/state (live or simulation moisture reading per zone)
 */
(function (global) {
  "use strict";

  const API = global.AgroPulseAPI;

  const CROP_IMAGES_BY_KEY = {
    "crop_tomato.jpg":
      "https://lh3.googleusercontent.com/aida/ALJJyrA9cLhN37C4dmW2w9r-5aMVFL5LK6XgGorcpWB-TLFrtSlml3mcehG-C5BLLKdrPuJkzbRShG3v6FP-UgTD-bYpd5PDc9haL6qt0G37JshsyoWJTpPlirzCL_wHk6LqJ4kMDO0Zy10yJg8YLnpwkonUnY4XXEcyJpNQk_HNFOztiTD64nZ8NysqMMJDzpEYccGGCTCRRhqFHJSQILIDvrx5HCWpd76tPVxKGyxZZre1iVMTl5g",
    "crop_rice.jpg":
      "https://lh3.googleusercontent.com/aida/ALJJyrDA6gZrCW1mC1p_7XBaan5jOE2MRhnDYjUuBz-0PNl2DKti5QpIyDJZKa8kwbTxe_-FmAw9pGHuNf4WY6IKc4-k9hhdwEoAiX3lvmr3wtPZt6pMdmKl4LChe_y2X6WVMEsdzpPKNsGUwxvHqEShKOdhuFpJkBV1znuddd-7gsGf9WusXjcyORctahbSKkbHWxxA_R7fEm4CwNyKj5uGnOoSRiu6vqr03AafQxpIPEUoBvLV",
    "crop_wheat.jpg":
      "https://lh3.googleusercontent.com/aida/ALJJyrCP4_xesS1IaxCSn-n_BV5KCzUV8PkOp6c1XAQNxpp6cEBbuIPizepsz-l1vdqwn9VjrYxk12vdCzab_gj5waPEXKrJ6wiRqJ_K7rHZf3LzdY0KLRPDFRjvamLsSvK4moa8nwwwswSUBLKjnChioumhRq8S5-P12wLf5Bj2AKmVI0UyTkyYH69M2kPE94u7bRumgOMxbhqeeSjgKmrXylV6nXSqeaCvnQsmDcS2-B3JtYNFcA",
    "crop_maize.jpg":
      "https://lh3.googleusercontent.com/aida/ALJJyrBeseXt39uYi9NF0cgwPOvY38KrLITl7t8TwsgYLIEO8oJ9aiq-yDis0P8IepohB-FQfzfN55xbSR6S-oO05roEKE29WzSk1XV5qC24ye0MZv8DK4KFdfQdVS6g7jA5RxbZL-9bf6CnhSCB9dPft1zhRnAKR8kfOl_b-MZBBeuALmybr0mZrzhimgs7Kvp7wIpJDEY5rEasdAS3AFXHZ4kjhZGNGiheqF1UzQCfMFTB6Ltixw",
    "crop_potato.jpg":
      "https://lh3.googleusercontent.com/aida/ALJJyrANAeBL20RfF9fODuxMPDORVStUX2C86qOir2_LswxrvYPlJJ_kqbcyAvZ6DgQMqd1HwKQoj2WMAUETb3gmx3RgNanktk7kQEk5uJ_KVzT25EX-MFQvKUBa1X-Do68mbSUiTy1Aakzm49zE_0DR8byl7jFgYoBcI3VlQfqkRc9PPNSR-48RCRNqmcFl9QDCVFlyAVpyc28hGf1D5ONR2F6OM-bu-4E8Gwwkb9IR0rsFsY2dUt0",
    "crop_cotton.jpg":
      "https://lh3.googleusercontent.com/aida/ALJJyrBCaMQ2waQWdjkTnmabeT5t8-0D_7VUcXB5_XP0QQRZ1o42yl2u8AGFW_qFuG-f-xlt4LwxwkRt-1C7P5NhOE-dRIHwrf9IArnzTmO25d_5tFxMwS55iFFDpmbd0UVqWK5vaEtu_Sefp0y0ZFmFK1OMXZt0dX-AZDZn6NhaWhyfY8LoY_IA_ZRa1KVZ-vQG-UYLxE2WpsAdHHDxiyXcNS5s9dVGRd5OQHAWg0jc1XjjnAMigUs",
  };

  const DEFAULT_CUSTOM_IMAGE = CROP_IMAGES_BY_KEY["crop_tomato.jpg"];

  const state = {
    crops: [],
    zones: [],
    settings: null,
    systemState: null,
    systemStateError: null,
    activeZoneNumber: 1,
    inspectedCropId: null,
  };

  function $(id) {
    return document.getElementById(id);
  }

  function showBanner(msg, type) {
    const box = $("crop-feedback-banner");
    const txt = $("crop-feedback-msg");
    const icon = $("crop-feedback-icon");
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

    if (global.lucide) global.lucide.createIcons();
  }

  function getCropImage(crop) {
    if (!crop) return DEFAULT_CUSTOM_IMAGE;
    return CROP_IMAGES_BY_KEY[crop.image_key] || DEFAULT_CUSTOM_IMAGE;
  }

  function getActiveZone() {
    return (
      state.zones.find(function (z) {
        return z.zone_number === state.activeZoneNumber;
      }) || null
    );
  }

  function getCropById(cropId) {
    return (
      state.crops.find(function (c) {
        return c.id === cropId;
      }) || null
    );
  }

  function getZonesUsingCrop(cropId) {
    return state.zones
      .filter(function (z) {
        return z.crop && z.crop.id === cropId;
      })
      .map(function (z) {
        return z.zone_number;
      });
  }

  function getActiveZoneLiveMoisture() {
    if (!state.systemState || !Array.isArray(state.systemState.zones)) {
      return null;
    }
    const zState = state.systemState.zones.find(function (z) {
      return z.zone_number === state.activeZoneNumber;
    });
    if (!zState || zState.soil_moisture_pct === null || zState.soil_moisture_pct === undefined) {
      return null;
    }
    const num = Number(zState.soil_moisture_pct);
    return Number.isFinite(num) ? num : null;
  }

  function renderTopbarAndGlobalSafeguards() {
    const settings = state.settings;
    const dataMode = settings && settings.data_mode ? settings.data_mode : "simulation";
    const isLive = dataMode === "live";

    const pill = $("topbar-mode-pill");
    const dot = $("topbar-mode-dot");
    const text = $("topbar-mode-text");
    if (pill && text) {
      pill.className = isLive
        ? "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container"
        : "inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-info-container text-on-info-container";
      if (dot) dot.className = isLive ? "w-2 h-2 rounded-full bg-fresh-green" : "w-2 h-2 rounded-full bg-info";
      text.textContent = isLive ? "Live Mode" : "Simulation Mode";
    }

    const irrigationMode =
      settings && settings.irrigation_mode === "manual" ? "Manual" : "Automatic";
    if ($("selected-crop-mode")) $("selected-crop-mode").textContent = `${irrigationMode} (Global)`;
    if ($("global-irrigation-mode-value")) {
      $("global-irrigation-mode-value").textContent = irrigationMode;
    }

    const rainStatusEl = $("rain-toggle-status");
    const rainBadgeEl = $("rain-global-badge");
    const rainEnabled = settings ? Boolean(settings.rain_protection_enabled) : true;
    if (rainStatusEl) {
      rainStatusEl.textContent = rainEnabled ? "Enabled — Skip if raining" : "Disabled in Settings";
      rainStatusEl.className = rainEnabled
        ? "font-body text-body-sm text-success"
        : "font-body text-body-sm text-light-on-surface-variant";
    }
    if (rainBadgeEl) {
      rainBadgeEl.textContent = rainEnabled ? "ON" : "OFF";
      rainBadgeEl.className = rainEnabled
        ? "px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container font-label text-label-sm"
        : "px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface-variant font-label text-label-sm";
    }

    const tankStatusEl = $("tank-toggle-status");
    const tankBadgeEl = $("tank-global-badge");
    const tankEnabled = settings ? Boolean(settings.low_tank_protection_enabled) : true;
    const threshold =
      settings && settings.low_tank_threshold_pct !== null && settings.low_tank_threshold_pct !== undefined
        ? settings.low_tank_threshold_pct
        : 15;
    if (tankStatusEl) {
      tankStatusEl.textContent = tankEnabled
        ? `Enabled — Pause below ${threshold}%`
        : "Disabled in Settings";
      tankStatusEl.className = tankEnabled
        ? "font-body text-body-sm text-success"
        : "font-body text-body-sm text-light-on-surface-variant";
    }
    if (tankBadgeEl) {
      tankBadgeEl.textContent = tankEnabled ? "ON" : "OFF";
      tankBadgeEl.className = tankEnabled
        ? "px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container font-label text-label-sm"
        : "px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface-variant font-label text-label-sm";
    }
  }

  function renderZoneTabs() {
    [1, 2].forEach(function (num) {
      const z = state.zones.find(function (item) {
        return item.zone_number === num;
      });
      const tab = $(`zone-tab-${num}`);
      const sub = $(`zone-tab-${num}-crop`);
      if (sub) {
        if (!z) {
          sub.textContent = "Loading...";
        } else if (z.crop && z.crop.name) {
          const rangeText =
            z.min_moisture !== null && z.max_moisture !== null
              ? ` (${z.min_moisture}–${z.max_moisture}%)`
              : "";
          sub.textContent = `${z.crop.name}${rangeText}`;
        } else {
          sub.textContent = "Crop not assigned";
        }
      }
      if (tab) {
        const active = num === state.activeZoneNumber;
        tab.setAttribute("aria-pressed", String(active));
        tab.className = active
          ? "flex-1 sm:flex-initial text-left px-gutter-md py-gutter-sm rounded-md border-2 border-light-primary bg-light-primary-container/30 text-light-on-surface transition-colors"
          : "flex-1 sm:flex-initial text-left px-gutter-md py-gutter-sm rounded-md border border-light-outline-variant bg-light-surface text-light-on-surface-variant hover:border-light-primary/50 transition-colors";
      }
    });
  }

  function renderSelectedZoneOverview() {
    const zone = getActiveZone();
    const assignedCrop = zone && zone.crop ? getCropById(zone.crop.id) || zone.crop : null;
    const infoCrop = assignedCrop || getCropById(state.inspectedCropId) || state.crops[0] || null;

    if ($("active-zone-badge")) {
      $("active-zone-badge").textContent = zone ? zone.zone_name : `Zone ${state.activeZoneNumber}`;
    }

    const imgEl = $("selected-crop-img");
    if (imgEl) {
      imgEl.src = getCropImage(assignedCrop || infoCrop);
      imgEl.alt = assignedCrop ? `${assignedCrop.name} agricultural photograph` : "Unassigned irrigation zone";
    }

    if (assignedCrop) {
      if ($("selected-crop-status-text")) $("selected-crop-status-text").textContent = `Zone ${state.activeZoneNumber} Assigned`;
      if ($("selected-crop-heading")) $("selected-crop-heading").textContent = assignedCrop.name;
      if ($("selected-crop-category-pill")) $("selected-crop-category-pill").textContent = `Category: ${assignedCrop.category || "—"}`;
      if ($("selected-crop-stage")) $("selected-crop-stage").textContent = assignedCrop.growth_stage || "—";
      if ($("selected-crop-status-card")) $("selected-crop-status-card").textContent = zone.enabled ? "Zone Enabled" : "Zone Disabled";
      if ($("selected-crop-range")) {
        $("selected-crop-range").textContent =
          zone.min_moisture !== null && zone.max_moisture !== null
            ? `${zone.min_moisture}–${zone.max_moisture}%`
            : "Not configured";
      }
      if ($("selected-crop-footer-note")) {
        $("selected-crop-footer-note").textContent = `Independent configuration for ${zone.zone_name} (${zone.sensor_label || "Soil Sensor"}). Updating thresholds here does not alter the other zone.`;
      }
      if ($("config-crop-name")) $("config-crop-name").textContent = `${zone.zone_name}: ${assignedCrop.name}`;
    } else {
      if ($("selected-crop-status-text")) $("selected-crop-status-text").textContent = `Zone ${state.activeZoneNumber} Unassigned`;
      if ($("selected-crop-heading")) $("selected-crop-heading").textContent = "Crop not assigned";
      if ($("selected-crop-category-pill")) $("selected-crop-category-pill").textContent = "Category: —";
      if ($("selected-crop-stage")) $("selected-crop-stage").textContent = "Not assigned";
      if ($("selected-crop-status-card")) $("selected-crop-status-card").textContent = "Awaiting Crop Selection";
      if ($("selected-crop-range")) $("selected-crop-range").textContent = "Not configured";
      if ($("selected-crop-footer-note")) {
        $("selected-crop-footer-note").textContent = `Zone ${state.activeZoneNumber} does not have an assigned crop yet. Choose any crop profile below to assign it independently.`;
      }
      if ($("config-crop-name")) $("config-crop-name").textContent = `Zone ${state.activeZoneNumber} (Crop not assigned)`;
    }

    // Threshold inputs & sliders
    const minInput = $("min-moisture-input");
    const minSlider = $("min-moisture-slider");
    const maxInput = $("max-moisture-input");
    const maxSlider = $("max-moisture-slider");
    const saveBtn = $("save-zone-config-btn");

    const hasCrop = Boolean(assignedCrop);
    const minVal = hasCrop && zone.min_moisture !== null ? zone.min_moisture : 40;
    const maxVal = hasCrop && zone.max_moisture !== null ? zone.max_moisture : 60;

    if (minInput) {
      minInput.value = hasCrop ? String(minVal) : "";
      minInput.placeholder = hasCrop ? "" : "—";
      minInput.disabled = !hasCrop;
    }
    if (minSlider) {
      minSlider.value = String(minVal);
      minSlider.disabled = !hasCrop;
    }
    if (maxInput) {
      maxInput.value = hasCrop ? String(maxVal) : "";
      maxInput.placeholder = hasCrop ? "" : "—";
      maxInput.disabled = !hasCrop;
    }
    if (maxSlider) {
      maxSlider.value = String(maxVal);
      maxSlider.disabled = !hasCrop;
    }
    if (saveBtn) {
      saveBtn.disabled = !hasCrop;
      saveBtn.classList.toggle("opacity-50", !hasCrop);
      saveBtn.classList.toggle("cursor-not-allowed", !hasCrop);
    }

    updateRecommendation(
      hasCrop ? zone.min_moisture : null,
      hasCrop ? zone.max_moisture : null
    );
    renderCropInfoPanel(infoCrop);
  }

  function renderCropInfoPanel(crop) {
    if (!crop) return;
    const info = crop.agronomic_info || {};
    if ($("info-crop-name")) $("info-crop-name").textContent = crop.name || "Crop";
    if ($("info-crop-type-badge")) {
      $("info-crop-type-badge").innerHTML = `<span data-design-text-token="label-md" class="font-label text-label-md">${API.escapeHTML(
        info.badge || `${crop.category || "Crop"} Profile`
      )}</span>`;
    }
    if ($("info-type")) $("info-type").textContent = info.type || crop.category || "—";
    if ($("info-conditions")) $("info-conditions").textContent = info.conditions || crop.description || "—";
    if ($("info-water")) {
      $("info-water").textContent =
        info.water || `Default target range: ${crop.default_min_moisture}–${crop.default_max_moisture}%`;
    }
    if ($("info-soil")) $("info-soil").textContent = info.soil || "Well-drained agricultural soil.";
    if ($("info-guidance")) {
      $("info-guidance").textContent = info.guidance || crop.irrigation_guidance || "—";
    }
    if ($("info-stages")) $("info-stages").textContent = info.stages || crop.growth_stage || "—";
  }

  function updateRecommendation(minVal, maxVal) {
    const recMinEl = $("rec-min-val");
    const recMaxEl = $("rec-max-val");
    const recMoistureEl = $("rec-current-moisture");
    const recNoteEl = $("rec-telemetry-note");
    const box = $("rec-status-box");
    const msg = $("rec-message");
    const action = $("rec-action");
    const icon = $("rec-status-icon");

    const moisture = getActiveZoneLiveMoisture();
    const isLive = state.settings && state.settings.data_mode === "live";
    const sourceLabel = isLive ? "Live Blynk Telemetry" : "Simulation State";

    if (recMinEl) recMinEl.textContent = minVal !== null && minVal !== undefined ? `${minVal}%` : "Not set";
    if (recMaxEl) recMaxEl.textContent = maxVal !== null && maxVal !== undefined ? `${maxVal}%` : "Not set";
    if (recMoistureEl) {
      recMoistureEl.textContent = moisture !== null ? `${moisture}%` : "Unavailable";
    }
    if (recNoteEl) {
      if (state.systemStateError) {
        recNoteEl.textContent = `${sourceLabel}: ${state.systemStateError}`;
      } else if (moisture === null) {
        recNoteEl.textContent = isLive
          ? `Zone ${state.activeZoneNumber} live soil moisture sensor reading is currently unavailable.`
          : `Zone ${state.activeZoneNumber} simulated soil moisture is not recorded.`;
      } else {
        recNoteEl.textContent = `Comparing Zone ${state.activeZoneNumber} ${sourceLabel.toLowerCase()} (${moisture}%) against the configured min/max thresholds.`;
      }
    }

    if (!box || !msg || !action) return;

    if (minVal === null || maxVal === null) {
      box.className = "p-gutter-md rounded-md bg-light-surface-container-low border border-light-outline-variant flex flex-col gap-gutter-sm";
      msg.className = "font-title text-title-sm text-light-on-surface";
      action.className = "font-title text-title-sm text-light-on-surface-variant";
      if (icon) icon.setAttribute("data-lucide", "info");
      msg.textContent = `No crop assigned to Zone ${state.activeZoneNumber}.`;
      action.textContent = "Select a crop profile above to configure thresholds.";
    } else if (moisture === null) {
      box.className = "p-gutter-md rounded-md bg-warning-container border border-warning/40 flex flex-col gap-gutter-sm";
      msg.className = "font-title text-title-sm text-on-warning-container";
      action.className = "font-title text-title-sm text-on-warning-container";
      if (icon) icon.setAttribute("data-lucide", "alert-triangle");
      msg.textContent = `Zone ${state.activeZoneNumber} soil moisture telemetry is unavailable.`;
      action.textContent = state.systemStateError || "Check ESP32 connection or pin mapping.";
    } else if (moisture < minVal) {
      box.className = "p-gutter-md rounded-md bg-warning-container border border-warning/40 flex flex-col gap-gutter-sm";
      msg.className = "font-title text-title-sm text-on-warning-container";
      action.className = "font-title text-title-sm text-on-warning-container";
      if (icon) icon.setAttribute("data-lucide", "alert-triangle");
      msg.textContent = `Zone ${state.activeZoneNumber} moisture (${moisture}%) is below ${minVal}% minimum.`;
      action.textContent = "Irrigation recommended to restore target range.";
    } else if (moisture > maxVal) {
      box.className = "p-gutter-md rounded-md bg-info-container border border-info/40 flex flex-col gap-gutter-sm";
      msg.className = "font-title text-title-sm text-on-info-container";
      action.className = "font-title text-title-sm text-on-info-container";
      if (icon) icon.setAttribute("data-lucide", "info");
      msg.textContent = `Zone ${state.activeZoneNumber} moisture (${moisture}%) is above ${maxVal}% maximum.`;
      action.textContent = "Keep valve/pump OFF until soil dries naturally.";
    } else {
      box.className = "p-gutter-md rounded-md bg-success-container border border-fresh-green/40 flex flex-col gap-gutter-sm";
      msg.className = "font-title text-title-sm text-on-success-container";
      action.className = "font-title text-title-sm text-on-success-container";
      if (icon) icon.setAttribute("data-lucide", "check-circle-2");
      msg.textContent = "Moisture is currently within the configured range.";
      action.textContent = "No irrigation required at the moment.";
    }

    if (global.lucide) global.lucide.createIcons();
  }

  function renderCropCards() {
    const grid = $("crop-cards-grid");
    const countLabel = $("crop-count-label");
    if (!grid) return;

    const zone = getActiveZone();
    const activeCropId = zone && zone.crop ? zone.crop.id : null;
    if (countLabel) {
      countLabel.textContent = `${state.crops.length} Crop Profiles`;
    }

    if (state.crops.length === 0) {
      grid.innerHTML =
        '<div class="md:col-span-2 xl:col-span-3 p-gutter-lg rounded-md border border-light-outline-variant bg-light-surface text-light-on-surface-variant font-body text-body-md">No crop profiles found in database.</div>';
      return;
    }

    grid.innerHTML = state.crops
      .map(function (crop) {
        const isAssignedToActiveZone = crop.id === activeCropId;
        const assignedZones = getZonesUsingCrop(crop.id);
        const cardBorder = isAssignedToActiveZone
          ? "border-2 border-light-primary bg-light-primary-container/20"
          : "border border-light-outline-variant bg-light-surface hover:border-light-primary/50";
        const btnClass = isAssignedToActiveZone
          ? "bg-light-primary-container text-light-on-primary-container border border-light-primary/30"
          : "bg-light-primary text-light-on-primary hover:opacity-95";
        const btnText = isAssignedToActiveZone
          ? `Assigned to Zone ${state.activeZoneNumber}`
          : `Assign to Zone ${state.activeZoneNumber}`;

        const zoneBadge =
          assignedZones.length > 0
            ? `<span class="absolute top-3 right-3 inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-primary text-light-on-primary shadow-sm">
                <i data-lucide="check" class="w-3.5 h-3.5" aria-hidden="true"></i>
                <span data-design-text-token="label-sm" class="font-label text-label-sm">${API.escapeHTML(
                  assignedZones.map(function (zNum) { return "Zone " + zNum; }).join(" & ")
                )}</span>
              </span>`
            : "";

        const customBadge = crop.is_custom
          ? `<span class="inline-flex items-center px-gutter-xs py-0.5 rounded bg-info-container text-on-info-container font-label text-label-sm">Custom</span>`
          : "";

        const deleteBtn = crop.is_custom
          ? `<button type="button" onclick="deleteCustomCrop(${crop.id})" title="${
              assignedZones.length > 0
                ? "Unassign crop from zones before deleting"
                : "Delete custom crop"
            }" class="px-gutter-sm py-gutter-sm rounded border border-error/40 bg-error-container text-on-error-container hover:opacity-90 font-label text-label-md shrink-0">
              Delete
            </button>`
          : "";

        return `
          <article
            data-crop-id="${crop.id}"
            data-component-id="card-elevated"
            data-component-type="card"
            data-component-variant="elevated"
            class="h-full ${cardBorder} rounded-md shadow-sm overflow-hidden flex flex-col justify-between transition-colors duration-state-change"
          >
            <div class="flex flex-col">
              <div class="relative h-44 w-full bg-light-surface-container overflow-hidden">
                <img src="${API.escapeHTML(getCropImage(crop))}" alt="${API.escapeHTML(crop.name)} crop field" class="w-full h-full object-cover">
                ${zoneBadge}
              </div>
              <div class="p-gutter-lg flex flex-col gap-gutter-sm">
                <div class="flex items-center justify-between gap-gutter-sm">
                  <div class="flex items-center gap-gutter-xs flex-wrap">
                    <h4 data-design-text-token="title-lg" class="font-title text-title-lg text-light-on-surface">${API.escapeHTML(crop.name)}</h4>
                    ${customBadge}
                  </div>
                  <span class="inline-flex items-center px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface-variant shrink-0">
                    <span data-design-text-token="label-sm" class="font-label text-label-sm">${API.escapeHTML(crop.category)}</span>
                  </span>
                </div>
                <div class="flex items-center gap-gutter-xs text-light-primary">
                  <i data-lucide="droplets" class="w-4 h-4 shrink-0" aria-hidden="true"></i>
                  <span data-design-text-token="label-md" class="font-label text-label-md tabular-nums">Default Target: ${crop.default_min_moisture}–${crop.default_max_moisture}%</span>
                </div>
                <p data-design-text-token="body-sm" class="font-body text-body-sm text-light-on-surface-variant text-pretty">
                  ${API.escapeHTML(crop.description || "No description provided.")}
                </p>
              </div>
            </div>
            <div class="px-gutter-lg pb-gutter-lg flex items-center gap-gutter-sm">
              <button
                type="button"
                onclick="assignCropToActiveZone(${crop.id})"
                class="flex-1 inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded ${btnClass} transition-opacity duration-state-change"
              >
                <span data-design-text-token="label-lg" class="font-label text-label-lg">${API.escapeHTML(btnText)}</span>
              </button>
              ${deleteBtn}
            </div>
          </article>
        `;
      })
      .join("");

    if (global.lucide) global.lucide.createIcons();
  }

  function renderAll() {
    renderTopbarAndGlobalSafeguards();
    renderZoneTabs();
    renderSelectedZoneOverview();
    renderCropCards();
  }

  async function loadInitialData() {
    const loadingEl = $("crop-loading-indicator");
    if (loadingEl) loadingEl.hidden = false;

    try {
      const [cropsRes, zonesRes, settingsRes] = await Promise.all([
        API.getJSON("/api/crops"),
        API.getJSON("/api/zones"),
        API.getJSON("/api/system/settings"),
      ]);

      state.crops = Array.isArray(cropsRes.crops) ? cropsRes.crops : [];
      state.zones = Array.isArray(zonesRes.zones) ? zonesRes.zones : [];
      state.settings = settingsRes.settings || null;

      try {
        state.systemState = await API.getJSON("/api/system/state");
        state.systemStateError = null;
      } catch (stateErr) {
        state.systemState = null;
        state.systemStateError = stateErr.message;
      }

      renderAll();
    } catch (err) {
      showBanner(`Unable to load crop management data: ${err.message}`, "error");
    } finally {
      if (loadingEl) loadingEl.hidden = true;
    }
  }

  function selectZone(zoneNumber) {
    if (zoneNumber !== 1 && zoneNumber !== 2) return;
    state.activeZoneNumber = zoneNumber;
    if ($("save-confirmation")) $("save-confirmation").hidden = true;
    if ($("save-hint")) $("save-hint").hidden = false;
    renderAll();
  }

  async function assignCropToActiveZone(cropId) {
    const targetZone = state.activeZoneNumber;
    state.inspectedCropId = cropId;

    try {
      // Send only crop_id so backend populates default moisture thresholds cleanly
      const res = await API.putJSON(`/api/zones/${targetZone}`, { crop_id: cropId });
      const updatedZone = res.zone;
      state.zones = state.zones.map(function (z) {
        return z.zone_number === targetZone ? updatedZone : z;
      });
      if ($("save-confirmation")) $("save-confirmation").hidden = true;
      if ($("save-hint")) $("save-hint").hidden = false;
      renderAll();
      const cropName = updatedZone.crop ? updatedZone.crop.name : "Crop";
      showBanner(
        `Assigned ${cropName} to ${updatedZone.zone_name} (${updatedZone.min_moisture}–${updatedZone.max_moisture}% default thresholds loaded).`,
        "success"
      );
    } catch (err) {
      showBanner(`Failed to assign crop to Zone ${targetZone}: ${err.message}`, "error");
    }
  }

  async function saveConfiguration() {
    const zone = getActiveZone();
    if (!zone || !zone.crop) {
      showBanner(`Assign a crop to Zone ${state.activeZoneNumber} before saving moisture thresholds.`, "warning");
      return;
    }

    const minVal = Number($("min-moisture-input").value);
    const maxVal = Number($("max-moisture-input").value);
    if (!Number.isInteger(minVal) || minVal < 0 || minVal > 100) {
      showBanner("Minimum moisture must be a whole percentage between 0 and 100.", "error");
      return;
    }
    if (!Number.isInteger(maxVal) || maxVal < 0 || maxVal > 100) {
      showBanner("Maximum moisture must be a whole percentage between 0 and 100.", "error");
      return;
    }
    if (maxVal < minVal) {
      showBanner("Maximum moisture threshold cannot be lower than minimum moisture threshold.", "error");
      return;
    }

    const btn = $("save-zone-config-btn");
    API.setButtonLoading(btn, true, "Saving...", "Save Thresholds");

    try {
      const res = await API.putJSON(`/api/zones/${state.activeZoneNumber}`, {
        min_moisture: minVal,
        max_moisture: maxVal,
      });
      const updatedZone = res.zone;
      state.zones = state.zones.map(function (z) {
        return z.zone_number === state.activeZoneNumber ? updatedZone : z;
      });
      renderAll();
      if ($("save-hint")) $("save-hint").hidden = true;
      if ($("save-confirmation")) $("save-confirmation").hidden = false;
      showBanner(
        `Saved ${updatedZone.zone_name} moisture thresholds (${updatedZone.min_moisture}–${updatedZone.max_moisture}%).`,
        "success"
      );
    } catch (err) {
      showBanner(`Failed to save Zone ${state.activeZoneNumber} thresholds: ${err.message}`, "error");
    } finally {
      API.setButtonLoading(btn, false, "Saving...", "Save Thresholds");
    }
  }

  function handleThresholdInput(source) {
    const minInput = $("min-moisture-input");
    const minSlider = $("min-moisture-slider");
    const maxInput = $("max-moisture-input");
    const maxSlider = $("max-moisture-slider");
    if (!minInput || !minSlider || !maxInput || !maxSlider) return;

    let minVal = Number(source === "minSlider" ? minSlider.value : minInput.value);
    let maxVal = Number(source === "maxSlider" ? maxSlider.value : maxInput.value);

    if (!Number.isFinite(minVal)) minVal = 0;
    if (!Number.isFinite(maxVal)) maxVal = 100;

    minVal = Math.max(0, Math.min(100, Math.round(minVal)));
    maxVal = Math.max(0, Math.min(100, Math.round(maxVal)));
    if (maxVal < minVal) {
      if (source === "minInput" || source === "minSlider") {
        maxVal = minVal;
      } else {
        minVal = maxVal;
      }
    }

    minInput.value = String(minVal);
    minSlider.value = String(minVal);
    maxInput.value = String(maxVal);
    maxSlider.value = String(maxVal);

    if ($("selected-crop-range")) $("selected-crop-range").textContent = `${minVal}–${maxVal}%`;
    updateRecommendation(minVal, maxVal);
  }

  function openAddCropModal() {
    const errEl = $("add-crop-error");
    if (errEl) {
      errEl.hidden = true;
      errEl.textContent = "";
    }
    if ($("add-crop-modal")) $("add-crop-modal").hidden = false;
  }

  function closeAddCropModal() {
    if ($("add-crop-modal")) $("add-crop-modal").hidden = true;
  }

  async function handleAddCrop(event) {
    event.preventDefault();
    const errEl = $("add-crop-error");
    const submitBtn = $("submit-add-crop-btn");
    if (errEl) {
      errEl.hidden = true;
      errEl.textContent = "";
    }

    const name = ($("new-crop-name") ? $("new-crop-name").value : "").trim();
    const category = $("new-crop-category") ? $("new-crop-category").value.trim() : "";
    const growthStage = ($("new-crop-stage") ? $("new-crop-stage").value : "").trim() || "Seedling";
    const minM = Number($("new-crop-min") ? $("new-crop-min").value : "");
    const maxM = Number($("new-crop-max") ? $("new-crop-max").value : "");
    const desc = ($("new-crop-desc") ? $("new-crop-desc").value : "").trim();
    const guidance = ($("new-crop-guidance") ? $("new-crop-guidance").value : "").trim();

    if (!name || !category) {
      if (errEl) {
        errEl.textContent = "Crop name and category are required.";
        errEl.hidden = false;
      }
      return;
    }
    if (!Number.isInteger(minM) || !Number.isInteger(maxM) || minM < 0 || maxM > 100 || maxM < minM) {
      if (errEl) {
        errEl.textContent = "Moisture thresholds must be whole integers between 0 and 100 with Max >= Min.";
        errEl.hidden = false;
      }
      return;
    }

    const payload = {
      name,
      category,
      growth_stage: growthStage,
      default_min_moisture: minM,
      default_max_moisture: maxM,
      description: desc,
      irrigation_guidance: guidance || "Monitor root-zone soil moisture against configured limits.",
      agronomic_info: {
        badge: `${category} Profile`,
        type: `${category} (Custom Profile)`,
        conditions: desc || "User-defined custom crop profile.",
        water: `Configured default target: ${minM}–${maxM}% soil moisture.`,
        soil: "Based on configured farm soil profile.",
        guidance: guidance || "Adjust zone thresholds according to crop stage.",
        stages: growthStage,
      },
    };

    API.setButtonLoading(submitBtn, true, "Adding...", "Add Crop Profile");
    try {
      const res = await API.postJSON("/api/crops", payload);
      const created = res.crop;
      state.crops.push(created);
      state.inspectedCropId = created.id;
      closeAddCropModal();
      if ($("add-crop-form")) $("add-crop-form").reset();
      renderAll();
      showBanner(`Custom crop "${created.name}" created. Click "Assign to Zone ${state.activeZoneNumber}" on its card to use it.`, "success");
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.hidden = false;
      } else {
        showBanner(`Failed to create custom crop: ${err.message}`, "error");
      }
    } finally {
      API.setButtonLoading(submitBtn, false, "Adding...", "Add Crop Profile");
    }
  }

  async function deleteCustomCrop(cropId) {
    const crop = getCropById(cropId);
    const label = crop ? crop.name : `Crop #${cropId}`;
    try {
      await API.deleteJSON(`/api/crops/${cropId}`);
      state.crops = state.crops.filter(function (c) {
        return c.id !== cropId;
      });
      if (state.inspectedCropId === cropId) {
        state.inspectedCropId = null;
      }
      renderAll();
      showBanner(`Deleted custom crop "${label}".`, "success");
    } catch (err) {
      showBanner(`Could not delete "${label}": ${err.message}`, "error");
    }
  }

  function scrollToConfig() {
    const el = $("irrigation-config-section");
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

  // Expose safe global handlers for HTML attributes
  global.selectZone = selectZone;
  global.assignCropToActiveZone = assignCropToActiveZone;
  global.deleteCustomCrop = deleteCustomCrop;
  global.saveConfiguration = saveConfiguration;
  global.scrollToConfig = scrollToConfig;
  global.openAddCropModal = openAddCropModal;
  global.closeAddCropModal = closeAddCropModal;
  global.handleAddCrop = handleAddCrop;

  document.addEventListener("DOMContentLoaded", function () {
    initSidebar();

    if ($("min-moisture-input")) {
      $("min-moisture-input").addEventListener("input", function () {
        handleThresholdInput("minInput");
      });
    }
    if ($("min-moisture-slider")) {
      $("min-moisture-slider").addEventListener("input", function () {
        handleThresholdInput("minSlider");
      });
    }
    if ($("max-moisture-input")) {
      $("max-moisture-input").addEventListener("input", function () {
        handleThresholdInput("maxInput");
      });
    }
    if ($("max-moisture-slider")) {
      $("max-moisture-slider").addEventListener("input", function () {
        handleThresholdInput("maxSlider");
      });
    }

    if (global.lucide) global.lucide.createIcons();
    loadInitialData();
  });
})(window);
