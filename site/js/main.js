// App state, URL History API routing (relative path safe), lazy loading, and view dispatch.

import { dateToIso, ensureDatasets, formatUkDate, parseIsoDate } from "./data.js";
import {
  renderAbout,
  renderDay,
  renderEvents,
  renderHeatmaps,
  renderMonth,
  renderOverview,
  renderTrends,
  renderYear,
} from "./views.js";

const VALID_VIEWS = new Set(["overview", "year", "month", "day", "heatmaps", "trends", "events", "about"]);
const HOMOG_STORAGE_KEY = "yatton_homog_prefs_v1";

const VIEW_DATASETS = {
  overview: ["meta", "overview", "annual"],
  year: ["meta", "annual", "monthly", "daily_core", "daily_modelled", "om_context", "heatmaps"],
  month: ["meta", "annual", "monthly", "daily_core", "daily_modelled", "om_context"],
  day: ["meta", "daily_core", "daily_modelled", "daily_orig_imperial", "om_context", "day_stats"],
  heatmaps: ["meta", "heatmaps"],
  trends: ["meta", "annual", "trends_records"],
  events: ["meta", "events"],
  about: ["meta"],
};

const state = {
  view: "overview",
  useMod: false,
  imperial: false,
  year: null,
  month: null,
  date: null,
  dayMode: "day",
  otdMonth: null,
  otdDay: null,
  rbLevel: "days",
  rbCat: "warmest",
  yrHmFixed: false,
  hmSrc: "local",
  hmLocalMetric: "temp_max_c",
  hmOmMetric: "precip_mm",
  trSrc: "Local records",
  evCat: "dry",
  evTraceDry: true,
};

const homogPrefs = loadHomogPrefs();
let metaRef = null;
let renderSeq = 0;

function loadHomogPrefs() {
  try {
    const raw = window.sessionStorage.getItem(HOMOG_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) return parsed;
    }
  } catch {
    // sessionStorage unavailable
  }
  return {};
}

function saveHomogPrefs() {
  try {
    window.sessionStorage.setItem(HOMOG_STORAGE_KEY, JSON.stringify(homogPrefs));
  } catch {
    // ignore storage errors
  }
}

function parseQueryIntoState(meta) {
  const qp = new URLSearchParams(window.location.search);
  const v = (qp.get("view") || "").trim().toLowerCase();
  state.view = VALID_VIEWS.has(v) ? v : "overview";
  state.useMod = qp.get("model") === "1";
  state.imperial = qp.get("units") === "imp";

  const maxY = meta.max_year;
  const maxM = Number(meta.max_date.slice(5, 7));
  state.year = maxY;
  state.month = maxM;
  state.date = meta.max_date;
  state.dayMode = qp.get("mode") === "otd" ? "otd" : "day";
  state.otdMonth = maxM;
  state.otdDay = Number(meta.max_date.slice(8, 10));

  const dParam = qp.get("date");
  const isValidCalDate =
    dParam &&
    /^\d{4}-\d{2}-\d{2}$/.test(dParam) &&
    dParam >= meta.min_date &&
    dParam <= meta.max_date &&
    dateToIso(parseIsoDate(dParam)) === dParam;
  if (isValidCalDate) {
    state.date = dParam;
    state.year = Number(dParam.slice(0, 4));
    state.month = Number(dParam.slice(5, 7));
    state.otdMonth = Number(dParam.slice(5, 7));
    state.otdDay = Number(dParam.slice(8, 10));
  } else {
    const ymParam = qp.get("ym");
    if (ymParam && /^\d{4}-\d{2}$/.test(ymParam)) {
      const y = Number(ymParam.slice(0, 4));
      const m = Number(ymParam.slice(5, 7));
      const minYm = meta.min_date.slice(0, 7);
      const maxYm = meta.max_date.slice(0, 7);
      if (ymParam >= minYm && ymParam <= maxYm && m >= 1 && m <= 12) {
        state.year = y;
        state.month = m;
      }
    } else {
      const yParam = qp.get("year");
      if (yParam && /^\d{4}$/.test(yParam)) {
        const y = Number(yParam);
        if (y >= meta.min_year && y <= meta.max_year) state.year = y;
      }
    }
  }

  const hm = qp.get("hm");
  state.hmSrc = hm === "om" ? "om" : "local";
  const tr = qp.get("tr");
  state.trSrc = tr === "om" ? "Open-Meteo" : tr === "overlay" ? "Overlay" : "Local records";
  const ev = qp.get("ev");
  state.evCat = ["dry", "wet", "heatwave", "cold_snap", "frost_run", "storms"].includes(ev)
    ? ev
    : "dry";
}

function buildQueryString() {
  const qp = new URLSearchParams();
  qp.set("view", state.view);
  if (state.view === "day") {
    if (state.dayMode === "otd") {
      qp.set("mode", "otd");
      if (state.date) qp.set("date", state.date);
    } else if (state.date) {
      qp.set("date", state.date);
    }
  } else if (state.view === "month" && state.year && state.month) {
    qp.set("ym", `${state.year}-${String(state.month).padStart(2, "0")}`);
  } else if (state.view === "year" && state.year) {
    qp.set("year", String(state.year));
  } else if (state.view === "heatmaps" && state.hmSrc === "om") {
    qp.set("hm", "om");
  } else if (state.view === "trends") {
    if (state.trSrc === "Open-Meteo") qp.set("tr", "om");
    else if (state.trSrc === "Overlay") qp.set("tr", "overlay");
  } else if (state.view === "events" && state.evCat !== "dry") {
    qp.set("ev", state.evCat);
  }
  if (state.useMod) qp.set("model", "1");
  if (state.imperial) qp.set("units", "imp");
  const qs = qp.toString();
  return qs ? `?${qs}` : "";
}

function syncUrl(push = false) {
  const nextUrl = `${window.location.pathname}${buildQueryString()}${window.location.hash}`;
  const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (nextUrl === currentUrl) return;
  if (push) window.history.pushState(null, "", nextUrl);
  else window.history.replaceState(null, "", nextUrl);
}

function syncHeaderControls() {
  const modelEl = document.getElementById("global-model-gaps");
  if (modelEl) modelEl.checked = state.useMod;

  const unitBtns = document.querySelectorAll("#global-units .seg-btn");
  unitBtns.forEach((btn) => {
    const isImp = btn.dataset.units === "imperial";
    const active = isImp === state.imperial;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-checked", active ? "true" : "false");
  });

  const navBtns = document.querySelectorAll("#nav-pills .nav-pill");
  navBtns.forEach((btn) => {
    const active = btn.dataset.view === state.view;
    btn.classList.toggle("active", active);
    if (active) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  });

  const warnSlot = document.getElementById("global-warning-slot");
  if (warnSlot && metaRef) {
    if (state.useMod) {
      const box = document.createElement("div");
      box.className = "warning-callout";
      box.textContent = String(metaRef.model_gaps_notice ?? "");
      warnSlot.replaceChildren(box);
    } else {
      warnSlot.replaceChildren();
    }
  }
}

const ctx = {
  state,
  get meta() {
    return metaRef;
  },
  getHomogPref(key, defaultVal) {
    if (Object.prototype.hasOwnProperty.call(homogPrefs, key)) return Boolean(homogPrefs[key]);
    return Boolean(defaultVal);
  },
  setHomogPref(key, val) {
    homogPrefs[key] = Boolean(val);
    saveHomogPrefs();
  },
  setState(patch, { push = false } = {}) {
    Object.assign(state, patch);
    syncUrl(push);
    renderCurrentView();
  },
  rerender() {
    renderCurrentView();
  },
  goToView(view) {
    if (!VALID_VIEWS.has(view)) return;
    state.view = view;
    syncUrl(true);
    renderCurrentView();
    window.scrollTo({ top: 0, behavior: "auto" });
  },
  goToYear(year) {
    state.year = year;
    state.view = "year";
    syncUrl(true);
    renderCurrentView();
  },
  goToMonth(year, month) {
    state.year = year;
    state.month = month;
    state.view = "month";
    syncUrl(true);
    renderCurrentView();
  },
  goToDay(iso, mode = "day") {
    state.date = iso;
    state.year = Number(iso.slice(0, 4));
    state.month = Number(iso.slice(5, 7));
    state.otdMonth = Number(iso.slice(5, 7));
    state.otdDay = Number(iso.slice(8, 10));
    state.dayMode = mode;
    state.view = "day";
    syncUrl(true);
    renderCurrentView();
  },
  setDayMode(mode) {
    state.dayMode = mode;
    syncUrl(true);
    renderCurrentView();
  },
};

async function renderCurrentView() {
  const root = document.getElementById("view-root");
  if (!root || !metaRef) return;
  syncHeaderControls();

  const mySeq = ++renderSeq;
  const needed = VIEW_DATASETS[state.view] || ["meta"];
  try {
    const data = await ensureDatasets(needed);
    if (mySeq !== renderSeq) return;
    switch (state.view) {
      case "overview":
        renderOverview(root, ctx, data);
        break;
      case "year":
        renderYear(root, ctx, data);
        break;
      case "month":
        renderMonth(root, ctx, data);
        break;
      case "day":
        renderDay(root, ctx, data);
        break;
      case "heatmaps":
        renderHeatmaps(root, ctx, data);
        break;
      case "trends":
        renderTrends(root, ctx, data);
        break;
      case "events":
        renderEvents(root, ctx, data);
        break;
      default:
        renderAbout(root, ctx, data);
        break;
    }
  } catch (err) {
    if (mySeq !== renderSeq) return;
    const box = document.createElement("div");
    box.className = "error-callout";
    box.textContent = `Could not render this view: ${String(err?.message ?? err)}`;
    root.replaceChildren(box);
  }
}

function wireHeader() {
  const modelEl = document.getElementById("global-model-gaps");
  if (modelEl) {
    modelEl.addEventListener("change", () => {
      state.useMod = modelEl.checked;
      syncUrl(true);
      renderCurrentView();
    });
  }
  document.querySelectorAll("#global-units .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const nextImp = btn.dataset.units === "imperial";
      if (nextImp === state.imperial) return;
      state.imperial = nextImp;
      syncUrl(true);
      renderCurrentView();
    });
  });
  document.querySelectorAll("#nav-pills .nav-pill").forEach((btn) => {
    btn.addEventListener("click", () => ctx.goToView(btn.dataset.view));
  });
  window.addEventListener("popstate", () => {
    if (!metaRef) return;
    parseQueryIntoState(metaRef);
    renderCurrentView();
  });
}

async function init() {
  wireHeader();
  const root = document.getElementById("view-root");
  try {
    const { meta } = await ensureDatasets(["meta"]);
    metaRef = meta;
    const sub = document.getElementById("header-subtitle");
    if (sub) sub.textContent = `Local records · Jul 1981 to ${formatUkDate(meta.max_date)}`;
    parseQueryIntoState(meta);
    syncUrl(false);
    await renderCurrentView();
  } catch (err) {
    if (root) {
      const box = document.createElement("div");
      box.className = "error-callout";
      box.append(`Failed to load weather archive data: ${String(err?.message ?? err)}. Make sure you ran `);
      const c1 = document.createElement("code");
      c1.textContent = "scripts/export_static.py";
      box.append(c1, " and are serving ");
      const c2 = document.createElement("code");
      c2.textContent = "site/";
      box.append(c2, " over HTTP.");
      root.replaceChildren(box);
    }
  }
}

init();
