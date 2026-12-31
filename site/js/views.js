// View renderers for all eight views with full feature parity against scripts/app.py.

import {
  buildAnnualMetricTrendChart,
  buildAnnualRainfallTrendChart,
  buildAnnualTempAnomalyChart,
  buildCalendarHeatmap,
  buildCumulativeRainChart,
  buildDayWindowChart,
  buildMonthByYearHeatmap,
  buildMonthRainChart,
  buildMonthTempChart,
  buildOtdRainChart,
  buildOtdTempChart,
  buildRecordIndexChart,
  buildYearTempRibbon,
  purgePlotContainers,
  renderPlot,
} from "./charts.js";
import {
  MONTH_LONG,
  MONTH_SHORT,
  addDaysIso,
  computeDayRanks,
  dateParts,
  daysInMonth,
  displayDecimals,
  displayUnit,
  formatCount,
  formatDayMonth,
  formatRain,
  formatRankPercent,
  formatTemp,
  formatUkDate,
  formatUkDateShort,
  getAwaySpanForDate,
  getAwaySpansInRange,
  getDayQuirkNotices,
  getDayRecord,
  homogChartNote,
  isLeapYear,
  isoToIdx,
  ordinal,
  overlapsHomogWindow,
  pickCloserExtreme,
  rainUnit,
  resolveOtdTarget,
  stepOtdDay,
  tempUnit,
} from "./data.js";

function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function el(tag, className = "", html = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (html) node.innerHTML = html;
  return node;
}

function openMeteoAttributionHtml(meta) {
  return `<a href="${esc(meta.open_meteo_url)}" target="_blank" rel="noopener noreferrer">Weather data by Open-Meteo.com</a> (<a href="${esc(meta.cc_by_4_url)}" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>)`;
}

function metricGridEl(tiles, columns = 3) {
  const wrap = el("div", "kpi-grid");
  wrap.style.setProperty("--kpi-cols", String(Math.max(1, columns)));
  for (const t of tiles) {
    const sub = t.subtext ? `<div class="kpi-sub">${esc(t.subtext)}</div>` : "";
    wrap.insertAdjacentHTML(
      "beforeend",
      `<div class="kpi-tile"><div class="kpi-label">${esc(t.label)}</div><div class="kpi-value">${esc(t.value)}</div>${sub}</div>`
    );
  }
  return wrap;
}

function calloutEl(kind, body, title = "") {
  const cls = kind === "info" ? "info-callout" : kind === "warning" ? "warning-callout" : "note-callout";
  if (title) {
    return el("div", cls, `<strong>${esc(title)}:</strong> ${esc(body)}`);
  }
  return el("div", cls, esc(body));
}

function topRecordBannerEl(notes, heading = "Top 10 record") {
  if (!notes || !notes.length) return null;
  return el("div", "top-record-banner", `<strong>${esc(heading)}:</strong> ${esc(notes.join(" · "))}`);
}

function rankBadgeHtml(label, allTime = false) {
  return `<span class="rank-badge${allTime ? " rank-badge-alltime" : ""}">${esc(label)}</span>`;
}

function rankLinesEl(linesHtml, note = "") {
  const frag = document.createDocumentFragment();
  if (linesHtml.length) {
    frag.appendChild(el("div", "rank-lines", linesHtml.join("")));
  }
  if (note) {
    frag.appendChild(el("div", "caption", esc(note)));
  }
  return frag;
}

function formatYearRankSummary(yearRanks) {
  const specs = [
    ["precip_mm", "Rainfall", "wettest", "driest"],
    ["temp_midrange_c", "Temperature", "warmest", "coolest"],
  ];
  const lines = [];
  const top3 = [];
  let anyIneligible = false;
  for (const [col, label, hiAdj, loAdj] of specs) {
    const arr = yearRanks ? yearRanks[col] : null;
    if (!arr || !arr[0] || arr[1] == null || arr[2] == null || !arr[3]) {
      anyIneligible = true;
      continue;
    }
    const [adj, r] = pickCloserExtreme(arr[1], arr[2], hiAdj, loAdj);
    const badge = r <= 10 ? rankBadgeHtml(`Top 10 ${adj}`, true) : "";
    if (r <= 3) top3.push(`${ordinal(r)} ${adj} year ever`);
    lines.push(
      `<div class="rank-line"><strong>${esc(label)}:</strong> ${esc(ordinal(r))} ${esc(adj)} year ever (of ${esc(formatCount(arr[3]))} complete years)${badge}</div>`
    );
  }
  return { lines, top3, note: anyIneligible ? "Rank shown for complete years only." : "" };
}

function formatMonthRankSummary(monthRanks, monthName) {
  const specs = [
    ["precip_sum_mm", "Rainfall", "wettest", "driest"],
    ["temp_midrange_mean_c", "Temperature", "warmest", "coolest"],
  ];
  const lines = [];
  const allTime = [];
  let anyIneligible = false;
  for (const [col, label, hiAdj, loAdj] of specs) {
    const arr = monthRanks ? monthRanks[col] : null;
    if (
      !arr ||
      !arr[0] ||
      arr[1] == null ||
      arr[2] == null ||
      arr[4] == null ||
      arr[5] == null ||
      !arr[3] ||
      !arr[6]
    ) {
      anyIneligible = true;
      continue;
    }
    const [sAdj, sR] = pickCloserExtreme(arr[1], arr[2], hiAdj, loAdj);
    const [aAdj, aR] = pickCloserExtreme(arr[4], arr[5], hiAdj, loAdj);
    const badges = [];
    if (sR <= 10) badges.push(rankBadgeHtml(`Top 10 ${monthName}`));
    if (aR <= 10) {
      badges.push(rankBadgeHtml("Top 10 all-time", true));
      allTime.push(`${ordinal(aR)} ${aAdj} month overall`);
    }
    lines.push(
      `<div class="rank-line"><strong>${esc(label)}:</strong> ${esc(ordinal(sR))} ${esc(sAdj)} ${esc(monthName)} ever, and ${esc(ordinal(aR))} ${esc(aAdj)} month overall${badges.join("")}</div>`
    );
  }
  return { lines, allTime, note: anyIneligible ? "Rank shown for complete months only." : "" };
}

function formatDayRankSummary(iso, rec, ranks) {
  const { m, d } = dateParts(iso);
  const monthName = MONTH_LONG[m - 1];
  const dateLabel = formatDayMonth(m, d);
  const isDryDay = !rec.isNotRec && !rec.isTrace && rec.p !== null && rec.p === 0;
  const specs = [
    ["temp_max_c", "Max temp", "warmest", "coolest", true],
    ["temp_min_c", "Min temp", "mildest", "coldest", true],
    ["precip_mm", "Rainfall", "wettest", "driest", false],
  ];
  const lines = [];
  const allTime = [];
  for (const [col, label, hiAdj, loAdj, allowLow] of specs) {
    const rm = ranks[col];
    if (!rm) continue;
    const parts = [];
    const badges = [];
    if (col === "precip_mm" && isDryDay) {
      for (const [pk, desc] of [
        ["date", `${dateLabel} dates`],
        ["month", `${monthName} days`],
        ["all_time", "days overall"],
      ]) {
        const pool = rm[pk];
        if (!pool || pool.rank_high === null || !pool.n) continue;
        const dryCount = Math.max(0, pool.n - pool.rank_high + 1);
        if (dryCount <= 0) continue;
        parts.push(`${formatRankPercent(dryCount, pool.n)} of ${desc}`);
      }
      if (parts.length) {
        lines.push(`<div class="rank-line"><strong>${esc(label)}:</strong> dry (${esc(parts.join(" · "))})</div>`);
      }
      continue;
    }
    for (const [pk, desc, prefix] of [
      ["date", `${dateLabel} dates`, `Top 10 ${dateLabel}`],
      ["month", `${monthName} days`, `Top 10 ${monthName}`],
      ["all_time", "days overall", "Top 10 all-time"],
    ]) {
      const pool = rm[pk];
      if (!pool || pool.rank_high === null || pool.rank_low === null || !pool.n) continue;
      const [adj, r] = allowLow
        ? pickCloserExtreme(pool.rank_high, pool.rank_low, hiAdj, loAdj)
        : [hiAdj, pool.rank_high];
      const pctTxt = formatRankPercent(r, pool.n);
      if (r <= 10) {
        parts.push(`${ordinal(r)} ${adj} of ${formatCount(pool.n)} ${desc} (top ${pctTxt})`);
        badges.push(rankBadgeHtml(prefix, pk === "all_time"));
        if (pk === "all_time") allTime.push(`${ordinal(r)} ${adj} day overall (${label.toLowerCase()})`);
      } else {
        parts.push(`in ${adj} ${pctTxt} of ${desc}`);
      }
    }
    if (parts.length) {
      lines.push(`<div class="rank-line"><strong>${esc(label)}:</strong> ${esc(parts.join(" · "))}${badges.join("")}</div>`);
    }
  }
  return { lines, allTime };
}

function buildSegmentedEl(options, activeVal, ariaLabel, onPick) {
  const grp = el("div", "segmented");
  grp.setAttribute("role", "radiogroup");
  grp.setAttribute("aria-label", ariaLabel);
  const items = options.map((opt) => ({
    val: typeof opt === "string" ? opt : opt.value,
    lbl: typeof opt === "string" ? opt : opt.label,
  }));
  const btns = items.map(({ val, lbl }) => {
    const isAct = val === activeVal;
    const btn = el("button", `seg-btn${isAct ? " active" : ""}`, esc(lbl));
    btn.type = "button";
    btn.setAttribute("role", "radio");
    btn.setAttribute("aria-checked", isAct ? "true" : "false");
    btn.tabIndex = isAct ? 0 : -1;
    btn.addEventListener("click", () => {
      if (val !== activeVal) onPick(val);
    });
    grp.appendChild(btn);
    return btn;
  });
  grp.addEventListener("keydown", (ev) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(ev.key)) return;
    ev.preventDefault();
    const curIdx = btns.indexOf(document.activeElement);
    const delta = ev.key === "ArrowLeft" || ev.key === "ArrowUp" ? -1 : 1;
    const startIdx = curIdx >= 0 ? curIdx : Math.max(0, items.findIndex((i) => i.val === activeVal));
    const nextIdx = (startIdx + delta + items.length) % items.length;
    btns[nextIdx].focus();
    if (items[nextIdx].val !== activeVal) onPick(items[nextIdx].val);
  });
  return grp;
}

function buildHomogToggleEl(prefKey, defaultVal, ctx, showToggle) {
  if (!ctx.meta.has_homog_data || !showToggle) {
    return { active: false, rowEl: null };
  }
  const active = ctx.getHomogPref(prefKey, defaultVal);
  const row = el("div", "homog-row");
  const id = `toggle-${prefKey}`;
  const label = document.createElement("label");
  label.className = "switch-control";
  label.htmlFor = id;
  const input = document.createElement("input");
  input.type = "checkbox";
  input.id = id;
  input.setAttribute("role", "switch");
  input.checked = active;
  input.addEventListener("change", () => {
    ctx.setHomogPref(prefKey, input.checked);
    ctx.rerender();
  });
  label.appendChild(input);
  label.appendChild(el("span", "switch-track"));
  label.appendChild(el("span", "switch-label", "Adjust pre-2005 lows"));
  row.appendChild(label);
  if (active) {
    row.appendChild(el("span", "homog-pill homog-pill-adjusted", "Adjusted lows"));
  }
  return { active, rowEl: row };
}

// Reuse existing plot container DOM node so Plotly.react updates smoothly in place.
function getPlotNode(root, plotKey) {
  const existing = root.querySelector(`.plot-container[data-plot-key="${plotKey}"]`);
  if (existing) return existing;
  const node = el("div", "plot-container");
  node.dataset.plotKey = plotKey;
  return node;
}

function mountChartBlock(root, plotKey, fig, { homogRow = null, note = "", showToggleSuffix = false } = {}) {
  const block = el("div", "chart-block");
  const heading = fig.title + (showToggleSuffix ? " — adjusted" : "");
  block.appendChild(el("div", "chart-heading", esc(heading)));
  if (homogRow) block.appendChild(homogRow);
  const plotNode = getPlotNode(root, plotKey);
  block.appendChild(plotNode);
  if (note) block.appendChild(el("div", "caption", esc(note)));
  return { block, plotNode, fig };
}

function flushCharts(pending) {
  for (const item of pending) {
    renderPlot(item.plotNode, item.fig);
  }
}

function commitView(root, frag, pending = []) {
  const keepSet = new Set(pending.map((p) => p.plotNode));
  purgePlotContainers(root, keepSet);
  root.replaceChildren(frag);
  if (pending.length) flushCharts(pending);
}

function rankCardEl(title, value, subtext, onView) {
  const item = el("div", "rank-item");
  const sub = subtext ? `<div class="rank-sub">${esc(subtext)}</div>` : "";
  item.appendChild(
    el(
      "div",
      "rank-row",
      `<div class="rank-main"><div class="rank-title">${esc(title)}</div>${sub}</div><div class="rank-value">${esc(value)}</div>`
    )
  );
  if (onView) {
    const btn = el("button", "btn", "View");
    btn.type = "button";
    btn.addEventListener("click", onView);
    item.appendChild(btn);
  }
  return item;
}

// ---------------------------------------------------------------------------
// 1. Overview
// ---------------------------------------------------------------------------

export function renderOverview(root, ctx, data) {
  const { meta, overview, annual } = data;
  const { imperial, useMod } = ctx.state;
  const modeKey = useMod ? "mod" : "obs";
  const k = overview.kpis[modeKey];
  const pending = [];

  const frag = document.createDocumentFragment();
  const wetSub = k.wet_is_mod ? `${k.wet_sub} · Modelled away span` : k.wet_sub;
  frag.appendChild(
    metricGridEl(
      [
        {
          label: "Records logged",
          value: `${formatCount(k.logged_days)} logged`,
          subtext: `Jul 1981 to ${formatUkDateShort(k.max_date)} (${formatCount(k.total_days)} days)`,
        },
        { label: "Warmest day ever", value: formatTemp(k.warm_c, imperial), subtext: k.warm_sub },
        { label: "Coldest night ever", value: formatTemp(k.cold_c, imperial), subtext: k.cold_sub },
        { label: "Wettest day ever", value: formatRain(k.wet_mm, imperial), subtext: wetSub },
      ],
      4
    )
  );

  const otdBtn = el("button", "btn btn-primary-otd", "On this day");
  otdBtn.type = "button";
  otdBtn.addEventListener("click", () => {
    const cand = resolveOtdTarget(new Date(), meta.min_date, meta.max_date);
    ctx.goToDay(cand, "otd");
  });
  frag.appendChild(otdBtn);

  frag.appendChild(el("h2", "", "Complete-year records"));
  const cyTiles = annual.complete_year_records[modeKey].map((r) => {
    let valTxt = "—";
    if (r.value !== null) {
      if (r.kind === "temp") valTxt = formatTemp(r.value, imperial, { decimals: 2 });
      else if (r.kind === "rain") valTxt = formatRain(r.value, imperial, { decimals: imperial ? 2 : 0 });
      else valTxt = `${Math.round(r.value)} days`;
    }
    return { label: r.label, value: valTxt, subtext: r.year !== null ? String(r.year) : "No complete years" };
  });
  frag.appendChild(metricGridEl(cyTiles, 3));
  frag.appendChild(
    el(
      "div",
      "caption",
      "Note: Night-time minimum temperatures shifted by about −2.0 °C between 2004 and 2005 (likely linked to a screen change), which is why pre-2005 years such as 1984 can rank warmer than recent years."
    )
  );

  frag.appendChild(el("h2", "", "Long-term trends"));
  const annBase = useMod ? annual.local_mod : annual.local_obs;
  const annHomog = useMod ? annual.local_mod_homog : annual.local_obs_homog;

  const hAnom = buildHomogToggleEl("homog_ov_anom", true, ctx, meta.has_homog_data);
  const anomBlock = mountChartBlock(
    root,
    "ov_tr_anom",
    buildAnnualTempAnomalyChart(hAnom.active ? annHomog : annBase, {
      source: "garden",
      imperial,
      showPrimary: true,
      showShiftMarker: !hAnom.active,
      shiftYear: meta.shift_marker_year,
    }),
    {
      homogRow: hAnom.rowEl,
      showToggleSuffix: hAnom.active,
      note: hAnom.active
        ? homogChartNote(imperial, { kind: "temps" })
        : "Note on 2004–2005: night-time minimum temperatures shifted by around −2.0 °C and trace-day counts rose between 2004 and 2005 (likely linked to a screen or gauge change).",
    }
  );
  frag.appendChild(anomBlock.block);
  pending.push(anomBlock);

  const incompleteRain = annBase.year.filter((_, i) => !annBase.passes_rain[i]);
  const rainBlock = mountChartBlock(
    root,
    "ov_tr_rain",
    buildAnnualRainfallTrendChart(annBase, { source: "garden", imperial }),
    {
      note: incompleteRain.length
        ? `Annual totals omit incomplete years: ${incompleteRain.join(", ")}.`
        : "",
    }
  );
  frag.appendChild(rainBlock.block);
  pending.push(rainBlock);

  const warmBlock = mountChartBlock(
    root,
    "ov_tr_warm",
    buildAnnualMetricTrendChart(annBase, "temp_max_c", { imperial })
  );
  frag.appendChild(warmBlock.block);
  pending.push(warmBlock);

  const hCold = buildHomogToggleEl("homog_ov_coldest", true, ctx, meta.has_homog_data);
  const coldBlock = mountChartBlock(
    root,
    "ov_tr_cold",
    buildAnnualMetricTrendChart(hCold.active ? annHomog : annBase, "temp_min_c", {
      imperial,
      showShiftMarker: !hCold.active,
      shiftYear: meta.shift_marker_year,
    }),
    {
      homogRow: hCold.rowEl,
      showToggleSuffix: hCold.active,
      note: hCold.active ? homogChartNote(imperial, { kind: "temps" }) : "",
    }
  );
  frag.appendChild(coldBlock.block);
  pending.push(coldBlock);

  frag.appendChild(
    el(
      "div",
      "caption",
      "More annual trends (frost days, wettest day, and wet days), record-breaking indices, and Open-Meteo comparisons are on the <strong>Trends</strong> tab."
    )
  );
  frag.lastChild.innerHTML =
    "More annual trends (frost days, wettest day, and wet days), record-breaking indices, and Open-Meteo comparisons are on the <strong>Trends</strong> tab.";

  // Top tens
  frag.appendChild(el("h3", "", "Top tens"));
  const cg = el("div", "control-group");
  const level = ctx.state.rbLevel || "days";
  const cat = ctx.state.rbCat || "warmest";
  cg.appendChild(
    buildSegmentedEl(
      [
        { value: "days", label: "Days" },
        { value: "months", label: "Months" },
        { value: "years", label: "Years" },
      ],
      level,
      "Level",
      (v) => ctx.setState({ rbLevel: v })
    )
  );
  cg.appendChild(
    buildSegmentedEl(
      [
        { value: "warmest", label: "Warmest" },
        { value: "coldest", label: "Coldest" },
        { value: "wettest", label: "Wettest" },
      ],
      cat,
      "Record type",
      (v) => ctx.setState({ rbCat: v })
    )
  );
  frag.appendChild(cg);

  const ttCap =
    level === "years"
      ? "Complete qualifying years only (partial years such as 1981 and 2026 excluded). Warmest and coldest rank annual mean daily midrange temperature."
      : level === "months"
        ? "Respects completeness gates; holiday spans excluded from single-day temperature lists. Warmest and coldest rank monthly mean daily max and min (not overall monthly midrange)."
        : "Single-day extremes. When 'Model gaps' is on, placed away-span temperatures and redistributed rainfall totals are included and marked 'Modelled away span'.";
  frag.appendChild(el("div", "caption", esc(ttCap)));

  const recs = overview.top_tens[modeKey][level][cat] || [];
  const listEl = el("div", "rank-list");
  for (const r of recs) {
    const valTxt =
      cat === "wettest"
        ? formatRain(r.value, imperial, { decimals: imperial ? 2 : level === "years" ? 0 : 1 })
        : formatTemp(r.value, imperial);
    listEl.appendChild(
      rankCardEl(`${r.rank}. ${r.label}`, valTxt, r.is_modelled ? "Modelled away span" : "", () => {
        if (level === "days") ctx.goToDay(r.date);
        else if (level === "months") ctx.goToMonth(r.year, r.month);
        else ctx.goToYear(r.year);
      })
    );
  }
  frag.appendChild(listEl);

  commitView(root, frag, pending);
}

// ---------------------------------------------------------------------------
// 2. Year
// ---------------------------------------------------------------------------

function collectYearRecords(year, meta, core, dailyMod, { useMod, useHomog }) {
  const startIso = `${year}-01-01` < meta.min_date ? meta.min_date : `${year}-01-01`;
  const endIso = `${year}-12-31` > meta.max_date ? meta.max_date : `${year}-12-31`;
  const sIdx = isoToIdx(startIso, core.d0);
  const eIdx = isoToIdx(endIso, core.d0);
  const recs = [];
  for (let i = sIdx; i <= eIdx; i += 1) {
    const r = getDayRecord(i, core, dailyMod, { useMod, useHomog });
    if (r) recs.push(r);
  }
  return { recs, startIso, endIso };
}

export function renderYear(root, ctx, data) {
  const { meta, annual, monthly, daily_core, daily_modelled, om_context, heatmaps } = data;
  const { imperial, useMod } = ctx.state;
  const modeKey = useMod ? "mod" : "obs";
  const years = annual.local_obs.year;
  let selYear = Number(ctx.state.year || meta.max_year);
  if (!years.includes(selYear)) selYear = years[years.length - 1];
  const yIdx = years.indexOf(selYear);
  const pending = [];

  const frag = document.createDocumentFragment();
  const nav = el("div", "ctrl-row");
  const prevBtn = el("button", "btn", "◀ Prev");
  prevBtn.type = "button";
  prevBtn.disabled = yIdx === 0;
  prevBtn.addEventListener("click", () => ctx.goToYear(years[yIdx - 1]));
  const yrSel = el("select", "select-input");
  yrSel.setAttribute("aria-label", "Year");
  for (const y of years) {
    const opt = new Option(String(y), String(y), y === selYear, y === selYear);
    yrSel.add(opt);
  }
  yrSel.addEventListener("change", () => ctx.goToYear(Number(yrSel.value)));
  const nextBtn = el("button", "btn", "Next ▶");
  nextBtn.type = "button";
  nextBtn.disabled = yIdx === years.length - 1;
  nextBtn.addEventListener("click", () => ctx.goToYear(years[yIdx + 1]));
  nav.append(prevBtn, yrSel, nextBtn);
  frag.appendChild(nav);

  const pb = annual.partial_baselines[String(selYear)];
  if (pb) {
    frag.appendChild(
      calloutEl(
        "info",
        `${selYear} is a partial year (${pb.logged_days} recorded days across ${pb.s_txt} to ${pb.e_txt}). KPI deltas compare against the matching calendar window across 1991–2020.`
      )
    );
  }

  const yRankSummary = formatYearRankSummary(annual.year_ranks[modeKey][String(selYear)]);
  const banner = topRecordBannerEl(yRankSummary.top3, "Top 3 year");
  if (banner) frag.appendChild(banner);

  const k = annual.year_kpis[modeKey][String(selYear)];
  const midSub =
    k.mid_avg !== null && k.mid_base !== null
      ? `${formatTemp(k.mid_avg - k.mid_base, imperial, { signed: true })} vs baseline`
      : "Midrange of max and min";
  const rainDec = imperial ? 2 : 0;
  const rainSub =
    k.rain_sum !== null && k.rain_base !== null
      ? `${formatRain(k.rain_sum - k.rain_base, imperial, { signed: true, decimals: rainDec })} vs baseline`
      : selYear === 1981
        ? "Rain gauge started Oct 1981"
        : "";

  frag.appendChild(
    metricGridEl(
      [
        { label: "Daily average (midrange)", value: formatTemp(k.mid_avg, imperial, { decimals: 2 }), subtext: midSub },
        { label: "Warmest day", value: formatTemp(k.t_max, imperial), subtext: k.t_max_sub },
        { label: "Coldest night", value: formatTemp(k.t_min, imperial), subtext: k.t_min_sub },
        { label: "Highest minimum", value: formatTemp(k.hi_min, imperial), subtext: k.hi_min_sub },
        { label: "Lowest maximum", value: formatTemp(k.lo_max, imperial), subtext: k.lo_max_sub },
        {
          label: "Frost days (min ≤ 0 °C)",
          value: k.frost_days !== null ? `${k.frost_days} days` : "—",
          subtext: "Single-day readings",
        },
        { label: "Total rainfall", value: formatRain(k.rain_sum, imperial, { decimals: rainDec }), subtext: rainSub },
        { label: "Wettest day", value: formatRain(k.wet_max, imperial), subtext: k.wet_max_sub },
        {
          label: "Wet days (≥ 1.0 mm)",
          value: k.wet_days !== null ? `${k.wet_days} days` : "—",
          subtext: "Excluding trace",
        },
      ],
      3
    )
  );
  frag.appendChild(rankLinesEl(yRankSummary.lines, yRankSummary.note));

  const { recs: recsBase, startIso, endIso } = collectYearRecords(selYear, meta, daily_core, daily_modelled, {
    useMod,
    useHomog: false,
  });
  const yrOverlaps = overlapsHomogWindow(startIso, endIso, meta);
  const awaySpans = getAwaySpansInRange(startIso, endIso, meta);

  const hYrTemp = buildHomogToggleEl("homog_yr_temp", false, ctx, yrOverlaps);
  let recsHomogCache = null;
  const getHomogRecs = () => {
    if (!recsHomogCache) {
      recsHomogCache = collectYearRecords(selYear, meta, daily_core, daily_modelled, {
        useMod,
        useHomog: true,
      }).recs;
    }
    return recsHomogCache;
  };
  const recsYrTemp = hYrTemp.active ? getHomogRecs() : recsBase;
  const normDoy = hYrTemp.active ? annual.doy_normals.temp_homog : annual.doy_normals.temp_obs;
  const tBlock = mountChartBlock(
    root,
    `yr_temp_${selYear}`,
    buildYearTempRibbon(recsYrTemp, selYear, normDoy, awaySpans, { imperial }),
    {
      homogRow: hYrTemp.rowEl,
      showToggleSuffix: hYrTemp.active,
      note: hYrTemp.active ? homogChartNote(imperial, { kind: "temps" }) : "",
    }
  );
  frag.appendChild(tBlock.block);
  pending.push(tBlock);

  const omRainYear = recsBase.map((r) => {
    const omIdx = isoToIdx(r.date, om_context.p_d0);
    return omIdx >= 0 && omIdx < om_context.p.length ? om_context.p[omIdx] : null;
  });
  const rBlock = mountChartBlock(
    root,
    `yr_rain_${selYear}`,
    buildCumulativeRainChart(recsBase, omRainYear, annual.doy_normals.rain_cum_mm, selYear, { imperial })
  );
  frag.appendChild(rBlock.block);
  pending.push(rBlock);
  if (omRainYear.some((v) => v !== null)) {
    const omRainCap = el("div", "caption");
    omRainCap.innerHTML = `Dashed line: ${openMeteoAttributionHtml(meta)}.`;
    frag.appendChild(omRainCap);
  }

  // Daily calendar heatmaps
  frag.appendChild(el("h3", "", `Daily calendar — ${selYear}`));
  const fixedLbl = el("label", "checkbox-control");
  const fixedCb = document.createElement("input");
  fixedCb.type = "checkbox";
  fixedCb.checked = Boolean(ctx.state.yrHmFixed);
  fixedCb.addEventListener("change", () => ctx.setState({ yrHmFixed: fixedCb.checked }));
  fixedLbl.append(fixedCb, document.createTextNode("Fixed archive scale"));
  frag.appendChild(fixedLbl);

  const scaleKey = `${modeKey}`;
  for (const hmMetric of ["precip_mm", "temp_max_c", "temp_min_c", "temp_midrange_c"]) {
    const showHmToggle = (hmMetric === "temp_min_c" || hmMetric === "temp_midrange_c") && yrOverlaps;
    const hCal = buildHomogToggleEl(`homog_yr_cal_${hmMetric}`, false, ctx, showHmToggle);
    const calRecs = hCal.active ? getHomogRecs() : recsBase;
    const scaleBounds = heatmaps.cal_scales[hCal.active ? `${scaleKey}_homog` : scaleKey][hmMetric];
    const calBlock = mountChartBlock(
      root,
      `yr_cal_${hmMetric}_${selYear}`,
      buildCalendarHeatmap(calRecs, selYear, hmMetric, meta, {
        imperial,
        fixedScale: Boolean(ctx.state.yrHmFixed),
        scaleBounds,
        selectedDate: ctx.state.date,
      }),
      {
        homogRow: hCal.rowEl,
        showToggleSuffix: hCal.active,
        note: hCal.active ? homogChartNote(imperial, { kind: "temps" }) : "",
      }
    );
    frag.appendChild(calBlock.block);
    pending.push(calBlock);
  }
  frag.appendChild(
    el("div", "caption", "Grey cells indicate missing or unrecorded days. Local records daily average is the midrange of max and min temperatures.")
  );

  // Monthly breakdown buttons
  frag.appendChild(el("h3", "", `Monthly breakdown — ${selYear}`));
  const mGrid = el("div", "month-btn-grid");
  const mMap = new Map(monthly.rows.filter((r) => r[0] === selYear).map((r) => [r[1], r]));
  for (let m = 1; m <= 12; m += 1) {
    const mr = mMap.get(m);
    let label = `${MONTH_SHORT[m - 1]} — Missing`;
    if (mr) {
      const tVal = mr[2] ? mr[4] : null;
      const pVal = mr[3] ? mr[5] : null;
      const tTxt = tVal !== null ? formatTemp(tVal, imperial) : "n/a";
      const pTxt = pVal !== null ? formatRain(pVal, imperial, { decimals: imperial ? 2 : 0 }) : "n/a";
      label = `${MONTH_SHORT[m - 1]} · ${tTxt} · ${pTxt}`;
    }
    const mb = el("button", "btn month-btn", esc(label));
    mb.type = "button";
    mb.addEventListener("click", () => ctx.goToMonth(selYear, m));
    mGrid.appendChild(mb);
  }
  frag.appendChild(mGrid);

  commitView(root, frag, pending);
}

// ---------------------------------------------------------------------------
// 3. Month
// ---------------------------------------------------------------------------

export function renderMonth(root, ctx, data) {
  const { meta, annual, monthly, daily_core, daily_modelled, om_context } = data;
  const { imperial, useMod } = ctx.state;
  const modeKey = useMod ? "mod" : "obs";
  const years = annual.local_obs.year;
  let selYear = Number(ctx.state.year || meta.max_year);
  if (!years.includes(selYear)) selYear = years[years.length - 1];
  let selMonth = Number(ctx.state.month || dateParts(meta.max_date).m);
  if (selMonth < 1 || selMonth > 12) selMonth = 1;
  const maxP = dateParts(meta.max_date);
  const ymStr = `${selYear}-${String(selMonth).padStart(2, "0")}`;
  const pending = [];

  const prevY = selMonth === 1 ? selYear - 1 : selYear;
  const prevM = selMonth === 1 ? 12 : selMonth - 1;
  const nextY = selMonth === 12 ? selYear + 1 : selYear;
  const nextM = selMonth === 12 ? 1 : selMonth + 1;
  const canPrev = prevY > 1981 || (prevY === 1981 && prevM >= 7);
  const canNext = nextY < maxP.y || (nextY === maxP.y && nextM <= maxP.m);

  const frag = document.createDocumentFragment();
  const nav = el("div", "ctrl-row ctrl-row-wrap");
  const prevBtn = el("button", "btn", "◀");
  prevBtn.type = "button";
  prevBtn.disabled = !canPrev;
  prevBtn.setAttribute("aria-label", "Previous month");
  prevBtn.addEventListener("click", () => ctx.goToMonth(prevY, prevM));

  const mSel = el("select", "select-input");
  mSel.setAttribute("aria-label", "Month");
  for (let m = 1; m <= 12; m += 1) mSel.add(new Option(MONTH_SHORT[m - 1], String(m), m === selMonth, m === selMonth));
  mSel.addEventListener("change", () => ctx.goToMonth(selYear, Number(mSel.value)));

  const ySel = el("select", "select-input");
  ySel.setAttribute("aria-label", "Year");
  for (const y of years) ySel.add(new Option(String(y), String(y), y === selYear, y === selYear));
  ySel.addEventListener("change", () => ctx.goToMonth(Number(ySel.value), selMonth));

  const nextBtn = el("button", "btn", "▶");
  nextBtn.type = "button";
  nextBtn.disabled = !canNext;
  nextBtn.setAttribute("aria-label", "Next month");
  nextBtn.addEventListener("click", () => ctx.goToMonth(nextY, nextM));

  const upBtn = el("button", "btn", `↑ ${selYear}`);
  upBtn.type = "button";
  upBtn.addEventListener("click", () => ctx.goToYear(selYear));
  nav.append(prevBtn, mSel, ySel, nextBtn, upBtn);
  frag.appendChild(nav);

  frag.appendChild(el("h3", "", `${MONTH_LONG[selMonth - 1]} ${selYear}`));

  const k = monthly.kpis[modeKey][ymStr];
  if (meta.precip_not_recorded_months.includes(ymStr)) {
    frag.appendChild(
      calloutEl(
        "note",
        "The copper rain gauge began recording in October 1981; rainfall totals are withheld for this month.",
        "Rain gauge not yet recording"
      )
    );
  } else if (k && !k.temp_ok) {
    frag.appendChild(
      calloutEl(
        "note",
        "Too many missing or away-span days for a reliable monthly temperature average. Placed away-span peaks remain visible in the daily chart below when 'Model gaps' is on.",
        "Incomplete temperature month"
      )
    );
  }

  const mRankSummary = formatMonthRankSummary(monthly.ranks[ymStr], MONTH_LONG[selMonth - 1]);
  const banner = topRecordBannerEl(mRankSummary.allTime, "All-time top 10");
  if (banner) frag.appendChild(banner);

  if (k) {
    const bm = monthly.baselines[String(selMonth)];
    const rainNaSub = k.not_rec ? "Not recorded" : "Incomplete month";
    let deltaTSub = k.temp_ok ? bm[3] : "Incomplete month";
    if (k.avg_mid !== null && bm[0] !== null) {
      const dTxt = `${formatTemp(k.avg_mid - bm[0], imperial, { signed: true })} vs 1991–2020`;
      deltaTSub = bm[3] ? `${dTxt} (${bm[2]} yrs)` : dTxt;
    }
    let deltaPSub = k.rain_ok ? "" : rainNaSub;
    if (k.rain_sum !== null && bm[1] !== null) {
      deltaPSub = `${formatRain(k.rain_sum - bm[1], imperial, { signed: true })} vs 1991–2020`;
    }
    const bucketSub =
      k.rain_ok && imperial ? "days (wet ≥ 0.04 in; light < 0.04 in)" : k.rain_ok ? "days (wet ≥ 1.0 mm; light 0.1–0.9 mm)" : rainNaSub;

    frag.appendChild(
      metricGridEl(
        [
          { label: "Daily average (midrange)", value: k.temp_ok ? formatTemp(k.avg_mid, imperial) : "—", subtext: deltaTSub },
          { label: "Warmest day", value: formatTemp(k.t_hi, imperial), subtext: k.t_hi_sub },
          { label: "Coldest night", value: formatTemp(k.t_lo, imperial), subtext: k.t_lo_sub },
          { label: "Highest minimum", value: formatTemp(k.hi_min, imperial), subtext: k.hi_min_sub },
          { label: "Lowest maximum", value: formatTemp(k.lo_max, imperial), subtext: k.lo_max_sub },
          {
            label: "Frost days (min ≤ 0 °C)",
            value: k.frost_d !== null ? `${k.frost_d} days` : "—",
            subtext: k.temp_ok ? "" : "Incomplete month",
          },
          { label: "Total rainfall", value: k.rain_ok ? formatRain(k.rain_sum, imperial) : "—", subtext: deltaPSub },
          { label: "Wettest day", value: formatRain(k.wet_max, imperial), subtext: k.wet_max_sub },
          {
            label: "Wet / light / trace / dry",
            value: k.buckets ? k.buckets.join(" / ") : "—",
            subtext: bucketSub,
          },
        ],
        3
      )
    );
  }
  frag.appendChild(rankLinesEl(mRankSummary.lines, mRankSummary.note));

  const omCtx = om_context.monthly[ymStr];
  if (omCtx) {
    const parts = [];
    if (omCtx[0] !== null) parts.push(`sunshine ${omCtx[0].toFixed(0)} h`);
    if (omCtx[1] !== null) parts.push(`peak gust ${omCtx[1].toFixed(1)} km/h`);
    if (omCtx[2] !== null) parts.push(`mean cloud ${omCtx[2].toFixed(0)}%`);
    if (omCtx[3] !== null && omCtx[3] > 0) parts.push(`snowfall ${omCtx[3].toFixed(1)} cm`);
    if (parts.length) {
      const cap = el("div", "caption");
      cap.innerHTML = `Open-Meteo context: ${esc(parts.join(" · "))} · ${openMeteoAttributionHtml(meta)}`;
      frag.appendChild(cap);
    }
  }

  const mStart = `${ymStr}-01`;
  const mEnd = `${ymStr}-${String(daysInMonth(selYear, selMonth)).padStart(2, "0")}`;
  const sIdx = Math.max(0, isoToIdx(mStart, daily_core.d0));
  const eIdx = Math.min(daily_core.n - 1, isoToIdx(mEnd, daily_core.d0));
  const mRecs = [];
  for (let i = sIdx; i <= eIdx; i += 1) {
    const r = getDayRecord(i, daily_core, daily_modelled, { useMod, useHomog: false });
    if (r) mRecs.push(r);
  }
  if (mRecs.length) {
    const overlaps = overlapsHomogWindow(mRecs[0].date, mRecs[mRecs.length - 1].date, meta);
    const hMo = buildHomogToggleEl("homog_mo_temp", false, ctx, overlaps);
    const mRecsChart = hMo.active
      ? mRecs.map((r) => getDayRecord(r.idx, daily_core, daily_modelled, { useMod, useHomog: true }))
      : mRecs;
    const awaySpans = getAwaySpansInRange(mRecs[0].date, mRecs[mRecs.length - 1].date, meta);
    const tBlock = mountChartBlock(root, `mo_t_${ymStr}`, buildMonthTempChart(mRecsChart, awaySpans, { imperial }), {
      homogRow: hMo.rowEl,
      showToggleSuffix: hMo.active,
      note: hMo.active ? homogChartNote(imperial, { kind: "temps" }) : "",
    });
    frag.appendChild(tBlock.block);
    pending.push(tBlock);

    const rBlock = mountChartBlock(root, `mo_r_${ymStr}`, buildMonthRainChart(mRecs, { imperial }));
    frag.appendChild(rBlock.block);
    pending.push(rBlock);

    frag.appendChild(el("h4", "", "Day-by-day observations"));
    const wrap = el("div", "table-wrap");
    const rowsHtml = mRecs
      .map((r) => {
        const dp = dateParts(r.date);
        const dLbl = formatDayMonth(dp.m, dp.d, true);
        const hi = r.tx !== null ? formatTemp(r.tx, imperial) : "—";
        const lo = r.tn !== null ? formatTemp(r.tn, imperial) : "—";
        const rain = r.isNotRec ? "Not recorded" : r.isTrace ? "Trace" : r.p !== null ? formatRain(r.p, imperial) : "—";
        const notes = [];
        if (r.isOmitted) notes.push("Missing workbook");
        else if (r.isModelled) notes.push("Modelled away span");
        else if (r.isRepeat) notes.push("Away / holiday span");
        else if (hi === "—" && lo === "—" && rain === "—") notes.push("Away / missing");
        if (r.isSwapped) notes.push("Swapped temps");
        if (r.isNotRec) notes.push("Gauge not yet active");
        return `<tr><td class="num-col">${esc(dLbl)}</td><td class="num-col">${esc(hi)}</td><td class="num-col">${esc(lo)}</td><td class="num-col">${esc(rain)}</td><td>${esc(notes.join("; "))}</td></tr>`;
      })
      .join("");
    wrap.innerHTML = `<table class="data-table"><thead><tr><th>Date</th><th>Max</th><th>Min</th><th>Rain</th><th>Status / Notes</th></tr></thead><tbody>${rowsHtml}</tbody></table>`;
    frag.appendChild(wrap);
  }

  commitView(root, frag, pending);
}

// ---------------------------------------------------------------------------
// 4. Day (Specific day & On this day)
// ---------------------------------------------------------------------------

export function renderDay(root, ctx, data) {
  const { meta, daily_core, daily_modelled, daily_orig_imperial, om_context, day_stats } = data;
  const { imperial, useMod, dayMode } = ctx.state;
  const modeKey = useMod ? "mod" : "obs";
  const pending = [];

  const frag = document.createDocumentFragment();
  frag.appendChild(
    buildSegmentedEl(
      [
        { value: "day", label: "Specific day" },
        { value: "otd", label: "On this day" },
      ],
      dayMode || "day",
      "Day view mode",
      (v) => ctx.setDayMode(v)
    )
  );

  if (dayMode === "otd") {
    const dp = dateParts(ctx.state.date || meta.max_date);
    let otdM = Number(ctx.state.otdMonth || dp.m);
    if (otdM < 1 || otdM > 12) otdM = dp.m;
    const maxD = otdM === 2 ? 29 : [4, 6, 9, 11].includes(otdM) ? 30 : 31;
    const otdD = Math.min(Math.max(1, Number(ctx.state.otdDay || dp.d)), maxD);

    const nav = el("div", "ctrl-row");
    const prevBtn = el("button", "btn", "◀");
    prevBtn.type = "button";
    prevBtn.setAttribute("aria-label", "Previous day");
    prevBtn.addEventListener("click", () => {
      const p = stepOtdDay(otdM, otdD, -1);
      ctx.setState({ otdMonth: p.month, otdDay: p.day });
    });
    const dSel = el("select", "select-input");
    dSel.setAttribute("aria-label", "Day");
    for (let d = 1; d <= maxD; d += 1) dSel.add(new Option(String(d), String(d), d === otdD, d === otdD));
    dSel.addEventListener("change", () => ctx.setState({ otdDay: Number(dSel.value) }));
    const mSel = el("select", "select-input");
    mSel.setAttribute("aria-label", "Month");
    for (let m = 1; m <= 12; m += 1) mSel.add(new Option(MONTH_SHORT[m - 1], String(m), m === otdM, m === otdM));
    mSel.addEventListener("change", () => {
      const nm = Number(mSel.value);
      const nMax = nm === 2 ? 29 : [4, 6, 9, 11].includes(nm) ? 30 : 31;
      ctx.setState({ otdMonth: nm, otdDay: Math.min(otdD, nMax) });
    });
    const nextBtn = el("button", "btn", "▶");
    nextBtn.type = "button";
    nextBtn.setAttribute("aria-label", "Next day");
    nextBtn.addEventListener("click", () => {
      const n = stepOtdDay(otdM, otdD, 1);
      ctx.setState({ otdMonth: n.month, otdDay: n.day });
    });
    nav.append(prevBtn, dSel, mSel, nextBtn);
    frag.appendChild(nav);

    frag.appendChild(el("h3", "", `On this day — ${formatDayMonth(otdM, otdD)} (1981–${meta.max_year})`));

    const key = `${String(otdM).padStart(2, "0")}-${String(otdD).padStart(2, "0")}`;
    const ok = day_stats.otd_kpis[modeKey][key];
    frag.appendChild(
      metricGridEl(
        [
          { label: "Typical max", value: formatTemp(ok[0], imperial), subtext: `${ok[1]} years` },
          { label: "Typical min", value: formatTemp(ok[2], imperial), subtext: `${ok[3]} years` },
          { label: "Warmest recorded", value: formatTemp(ok[4], imperial), subtext: ok[5] !== null ? String(ok[5]) : "" },
          { label: "Coldest recorded day", value: formatTemp(ok[6], imperial), subtext: ok[7] !== null ? String(ok[7]) : "" },
          { label: "Wettest recorded", value: formatRain(ok[8], imperial), subtext: ok[9] !== null ? String(ok[9]) : "" },
        ],
        3
      )
    );

    const cohort = [];
    const years = [];
    for (let y = meta.min_year; y <= meta.max_year; y += 1) {
      if (otdM === 2 && otdD === 29 && !isLeapYear(y)) continue;
      const iso = `${y}-${key}`;
      if (iso < meta.min_date || iso > meta.max_date) continue;
      years.push(y);
      const idx = isoToIdx(iso, daily_core.d0);
      const rec = getDayRecord(idx, daily_core, daily_modelled, { useMod, useHomog: false });
      if (rec) cohort.push({ year: y, rec });
    }
    const overlaps = cohort.some((c) => overlapsHomogWindow(c.rec.date, c.rec.date, meta));
    const hOtd = buildHomogToggleEl("homog_otd_temp", false, ctx, overlaps);
    const cohortChart = hOtd.active
      ? cohort.map((c) => ({ year: c.year, rec: getDayRecord(c.rec.idx, daily_core, daily_modelled, { useMod, useHomog: true }) }))
      : cohort;

    const tBlock = mountChartBlock(root, `otd_t_${key}`, buildOtdTempChart(cohortChart, otdM, otdD, { imperial }), {
      homogRow: hOtd.rowEl,
      showToggleSuffix: hOtd.active,
      note: hOtd.active ? homogChartNote(imperial, { kind: "temps" }) : "",
    });
    frag.appendChild(tBlock.block);
    pending.push(tBlock);

    const rBlock = mountChartBlock(root, `otd_r_${key}`, buildOtdRainChart(cohort, otdM, otdD, years, { imperial }));
    frag.appendChild(rBlock.block);
    pending.push(rBlock);

    root.replaceChildren(frag);
    flushCharts(pending);
    return;
  }

  // Specific day mode
  let selDate = ctx.state.date || meta.max_date;
  if (selDate < meta.min_date) selDate = meta.min_date;
  if (selDate > meta.max_date) selDate = meta.max_date;
  const dp = dateParts(selDate);

  const nav = el("div", "ctrl-row ctrl-row-wrap");
  const prevBtn = el("button", "btn", "◀");
  prevBtn.type = "button";
  prevBtn.disabled = selDate <= meta.min_date;
  prevBtn.setAttribute("aria-label", "Previous day");
  prevBtn.addEventListener("click", () => ctx.goToDay(addDaysIso(selDate, -1)));

  const dInput = el("input", "date-input");
  dInput.type = "date";
  dInput.min = meta.min_date;
  dInput.max = meta.max_date;
  dInput.value = selDate;
  dInput.setAttribute("aria-label", "Date");
  dInput.addEventListener("change", () => {
    if (dInput.value && dInput.value >= meta.min_date && dInput.value <= meta.max_date) {
      ctx.goToDay(dInput.value);
    }
  });

  const nextBtn = el("button", "btn", "▶");
  nextBtn.type = "button";
  nextBtn.disabled = selDate >= meta.max_date;
  nextBtn.setAttribute("aria-label", "Next day");
  nextBtn.addEventListener("click", () => ctx.goToDay(addDaysIso(selDate, 1)));

  const upBtn = el("button", "btn", `↑ ${MONTH_SHORT[dp.m - 1]}`);
  upBtn.type = "button";
  upBtn.addEventListener("click", () => ctx.goToMonth(dp.y, dp.m));
  nav.append(prevBtn, dInput, nextBtn, upBtn);
  frag.appendChild(nav);

  const idx = isoToIdx(selDate, daily_core.d0);
  const rec = getDayRecord(idx, daily_core, daily_modelled, { useMod, useHomog: false });
  if (!rec) {
    frag.appendChild(calloutEl("note", `No row found for ${formatUkDate(selDate)}.`, "No record"));
    commitView(root, frag);
    return;
  }

  frag.appendChild(el("h3", "", formatUkDate(selDate)));
  const awaySpan = getAwaySpanForDate(selDate, meta);
  for (const notice of getDayQuirkNotices(rec, awaySpan, useMod)) {
    frag.appendChild(calloutEl("note", notice.body, notice.title));
  }

  const origArr = daily_orig_imperial && daily_orig_imperial[selDate] ? daily_orig_imperial[selDate] : ["", "", ""];
  const rainDisplay = rec.isNotRec
    ? "Not recorded"
    : rec.isTrace
      ? "Trace"
      : imperial && origArr[2] && rec.p !== null && !rec.isPrecipMod
        ? `${origArr[2]} in`
        : formatRain(rec.p, imperial);
  const maxDisplay =
    imperial && origArr[0] && rec.tx !== null && !rec.isTmaxMod
      ? `${origArr[0]} °F`
      : formatTemp(rec.tx, imperial);
  const minDisplay =
    imperial && origArr[1] && rec.tn !== null && !rec.isTminMod
      ? `${origArr[1]} °F`
      : formatTemp(rec.tn, imperial);
  const midDisplay = formatTemp(rec.tm, imperial);

  const dayBase = day_stats.baselines[`${String(dp.m).padStart(2, "0")}-${String(dp.d).padStart(2, "0")}`];
  const ranks = computeDayRanks(rec, day_stats, useMod);
  const rankSummary = formatDayRankSummary(selDate, rec, ranks);

  const tSub = (val, base, fallback) =>
    val !== null && base !== null ? `${formatTemp(val - base, imperial, { signed: true })} vs 1991–2020` : fallback;
  const rainSub =
    !rec.isNotRec && rec.p !== null && dayBase[3] !== null
      ? `${formatRain(rec.p - dayBase[3], imperial, { signed: true })} vs 1991–2020`
      : "Copper rain gauge";

  const banner = topRecordBannerEl(rankSummary.allTime, "All-time top 10");
  if (banner) frag.appendChild(banner);

  frag.appendChild(
    metricGridEl(
      [
        { label: "Max temperature", value: maxDisplay, subtext: tSub(rec.tx, dayBase[0], "Local records") },
        { label: "Min temperature", value: minDisplay, subtext: tSub(rec.tn, dayBase[1], "Local records") },
        { label: "Daily average (midrange)", value: midDisplay, subtext: tSub(rec.tm, dayBase[2], "(max + min) / 2") },
        { label: "Rainfall", value: rainDisplay, subtext: rainSub },
      ],
      4
    )
  );
  frag.appendChild(rankLinesEl(rankSummary.lines));

  // Away span Open-Meteo day-by-day context table
  if (awaySpan) {
    const sI = isoToIdx(awaySpan.start_date, daily_core.d0);
    const eI = isoToIdx(awaySpan.end_date, daily_core.d0);
    const rowsHtml = [];
    for (let i = sI; i <= eI; i += 1) {
      const omRow = om_context.away_days[String(i)];
      if (!omRow) continue;
      const dIso = addDaysIso(awaySpan.start_date, i - sI);
      const sky = omRow[3] >= 0 ? meta.sky_vocab[omRow[3]] : "—";
      rowsHtml.push(
        `<tr><td class="num-col">${esc(formatUkDateShort(dIso))}</td><td class="num-col">${esc(formatTemp(omRow[0], imperial))}</td><td class="num-col">${esc(formatTemp(omRow[1], imperial))}</td><td class="num-col">${esc(formatRain(omRow[2], imperial))}</td><td>${esc(sky || "—")}</td></tr>`
      );
    }
    if (rowsHtml.length) {
      frag.appendChild(el("h4", "", "Away span Open-Meteo day-by-day context"));
      const wrap = el("div", "table-wrap");
      wrap.innerHTML = `<table class="data-table"><thead><tr><th>Date</th><th>OM max</th><th>OM min</th><th>OM rain</th><th>Sky</th></tr></thead><tbody>${rowsHtml.join("")}</tbody></table>`;
      frag.appendChild(wrap);
      const cap = el("div", "caption");
      cap.innerHTML = `Source: ${openMeteoAttributionHtml(meta)}`;
      frag.appendChild(cap);
    }
  }

  // Optional milestone notes
  const ym = selDate.slice(0, 7);
  const yr = selDate.slice(0, 4);
  for (const n of meta.notes || []) {
    const key = String(n.date_or_year || "").trim();
    if (key === selDate || key === ym || key === yr) {
      frag.appendChild(calloutEl("info", `${n.title || "Milestone"}: ${n.note || ""}`));
    }
  }

  // ±14 day window chart
  const wStart = addDaysIso(selDate, -14) < meta.min_date ? meta.min_date : addDaysIso(selDate, -14);
  const wEnd = addDaysIso(selDate, 14) > meta.max_date ? meta.max_date : addDaysIso(selDate, 14);
  const wOverlaps = overlapsHomogWindow(wStart, wEnd, meta);
  const hWin = buildHomogToggleEl("homog_d_win_temp", false, ctx, wOverlaps);
  const wsIdx = isoToIdx(wStart, daily_core.d0);
  const weIdx = isoToIdx(wEnd, daily_core.d0);
  const winRecs = [];
  for (let i = wsIdx; i <= weIdx; i += 1) {
    const r = getDayRecord(i, daily_core, daily_modelled, { useMod, useHomog: hWin.active });
    if (r) winRecs.push(r);
  }
  const wBlock = mountChartBlock(root, `d_win_${selDate}`, buildDayWindowChart(winRecs, selDate, { imperial }), {
    homogRow: hWin.rowEl,
    showToggleSuffix: hWin.active,
    note: hWin.active ? homogChartNote(imperial, { kind: "temps" }) : "",
  });
  frag.appendChild(wBlock.block);
  pending.push(wBlock);

  commitView(root, frag, pending);
}

// ---------------------------------------------------------------------------
// 5. Heatmaps
// ---------------------------------------------------------------------------

export function renderHeatmaps(root, ctx, data) {
  const { meta, heatmaps } = data;
  const { imperial, useMod } = ctx.state;
  const hmSrc = ctx.state.hmSrc || "local";
  const isLocal = hmSrc === "local";
  const pending = [];

  const frag = document.createDocumentFragment();
  frag.appendChild(el("h3", "", "Heatmaps"));
  frag.appendChild(el("label", "field-label", "Source"));
  frag.appendChild(
    buildSegmentedEl(
      [
        { value: "local", label: "Local records" },
        { value: "om", label: "Open-Meteo Yatton" },
      ],
      hmSrc,
      "Source",
      (v) => ctx.setState({ hmSrc: v })
    )
  );

  const localOpts = [
    ["temp_max_c", "Max temperature"],
    ["temp_min_c", "Min temperature"],
    ["temp_midrange_c", "Daily average (midrange)"],
    ["precip_mm", "Rainfall"],
    ["wet_days_ge_1mm", "Wet days (≥ 1.0 mm)"],
    ["frost_days_le_0c", "Frost days (min ≤ 0 °C)"],
    ["trace_days", "Trace days"],
  ];

  let metricKey;
  let title;
  let unit;
  let dec;
  let cs;
  let kind;
  let matObj;
  let homogRow = null;
  let showSuffix = false;
  let note = "";

  const selLabel = el("label", "field-label", "Metric");
  frag.appendChild(selLabel);
  const select = el("select", "select-input select-full");
  select.setAttribute("aria-label", "Metric");

  if (isLocal) {
    metricKey = ctx.state.hmLocalMetric || "temp_max_c";
    if (!localOpts.some(([k]) => k === metricKey)) metricKey = "temp_max_c";
    for (const [k, l] of localOpts) select.add(new Option(l, k, k === metricKey, k === metricKey));
    select.addEventListener("change", () => ctx.setState({ hmLocalMetric: select.value }));
    frag.appendChild(select);

    const lbl = localOpts.find(([k]) => k === metricKey)[1];
    const usesTmin = ["temp_min_c", "temp_midrange_c", "frost_days_le_0c"].includes(metricKey);
    const hHm = buildHomogToggleEl(`homog_hm_${metricKey}`, true, ctx, usesTmin && meta.has_homog_data);
    homogRow = hHm.rowEl;
    showSuffix = hHm.active;

    if (metricKey === "temp_max_c") {
      matObj = heatmaps.local[useMod ? "temp_max_c_mod" : "temp_max_c_obs"];
      unit = tempUnit(imperial);
      dec = 1;
      cs = "RdYlBu_r";
      kind = "temp";
    } else if (metricKey === "temp_min_c") {
      const kName = `temp_min_c_${useMod ? "mod" : "obs"}${hHm.active ? "_homog" : ""}`;
      matObj = heatmaps.local[kName];
      unit = tempUnit(imperial);
      dec = 1;
      cs = "RdYlBu_r";
      kind = "temp";
      if (hHm.active) note = homogChartNote(imperial, { kind: "heatmap", useMod });
    } else if (metricKey === "temp_midrange_c") {
      matObj = heatmaps.local[hHm.active ? "temp_midrange_c_homog" : "temp_midrange_c"];
      unit = tempUnit(imperial);
      dec = 1;
      cs = "RdYlBu_r";
      kind = "temp";
      if (hHm.active) note = homogChartNote(imperial, { kind: "midrange_heatmap" });
    } else if (metricKey === "precip_mm") {
      matObj = heatmaps.local.precip_mm;
      unit = rainUnit(imperial);
      dec = imperial ? 2 : 0;
      cs = meta.ui_rain_colorscale;
      kind = "rain";
    } else if (metricKey === "frost_days_le_0c") {
      matObj = heatmaps.local[hHm.active ? "frost_days_le_0c_homog" : "frost_days_le_0c"];
      unit = "days";
      dec = 0;
      cs = "YlGnBu";
      kind = "days";
      if (hHm.active) note = homogChartNote(imperial, { kind: "frost_heatmap" });
    } else {
      matObj = heatmaps.local[metricKey];
      unit = "days";
      dec = 0;
      cs = "YlGnBu";
      kind = "days";
    }
    title = `${lbl} (${unit}) — Local records`;
    if (!note && (metricKey === "temp_max_c" || metricKey === "temp_min_c")) {
      note = useMod
        ? "Single-day monthly extremes (including placed away-span peaks; non-peak away days remain blank)."
        : "Single-day monthly extremes from valid observed readings (holiday repeat spans and swapped entries excluded).";
    }
  } else {
    const omKeys = Object.keys(meta.om_metrics);
    metricKey = ctx.state.hmOmMetric || omKeys[0];
    if (!meta.om_metrics[metricKey]) metricKey = omKeys[0];
    for (const k of omKeys) select.add(new Option(meta.om_metrics[k].label, k, k === metricKey, k === metricKey));
    select.addEventListener("change", () => ctx.setState({ hmOmMetric: select.value }));
    frag.appendChild(select);

    const spec = meta.om_metrics[metricKey];
    unit = displayUnit(spec, imperial);
    dec = displayDecimals(spec, imperial);
    cs = metricKey === "precip_mm" ? meta.ui_rain_colorscale : spec.colorscale;
    kind = spec.kind;
    matObj = heatmaps.om[metricKey];
    title = `${spec.label} (${unit}) — Open-Meteo Yatton`;
  }

  const fig = buildMonthByYearHeatmap(matObj.years, matObj.z, title, unit, cs, dec, kind, imperial);
  const hmBlock = mountChartBlock(root, `hm_grid_${hmSrc}_${metricKey}`, fig, {
    homogRow,
    showToggleSuffix: showSuffix,
    note,
  });
  frag.appendChild(hmBlock.block);
  pending.push(hmBlock);

  const footCap = el("div", "caption");
  if (isLocal) {
    footCap.textContent = "Grey cells indicate missing or incomplete months.";
  } else {
    footCap.innerHTML = `Grey cells indicate missing or incomplete months. Source: ${openMeteoAttributionHtml(meta)}.`;
  }
  frag.appendChild(footCap);

  commitView(root, frag, pending);
}

// ---------------------------------------------------------------------------
// 6. Trends
// ---------------------------------------------------------------------------

export function renderTrends(root, ctx, data) {
  const { meta, annual, trends_records } = data;
  const { imperial, useMod } = ctx.state;
  const src = ctx.state.trSrc || "Local records";
  const pending = [];

  const frag = document.createDocumentFragment();
  frag.appendChild(el("h3", "", "Long-term trends"));
  frag.appendChild(el("label", "field-label", "Series"));
  frag.appendChild(
    buildSegmentedEl(["Local records", "Open-Meteo", "Overlay"], src, "Series", (v) => ctx.setState({ trSrc: v }))
  );

  const annBase = useMod ? annual.local_mod : annual.local_obs;
  const annHomog = useMod ? annual.local_mod_homog : annual.local_obs_homog;
  const omAnn = annual.om;
  const minY = Math.max(1981, Math.min(...annBase.year));
  const maxY = Math.max(...annBase.year);
  const xRange = maxY > minY ? [minY, maxY] : null;

  const isLocalOrOverlay = src === "Local records" || src === "Overlay";
  const hAnom = buildHomogToggleEl("homog_tr_anom", true, ctx, isLocalOrOverlay && meta.has_homog_data);
  const anomBlock = mountChartBlock(
    root,
    "tr_anom",
    buildAnnualTempAnomalyChart(hAnom.active ? annHomog : annBase, {
      source: src === "Open-Meteo" ? "open_meteo" : "garden",
      imperial,
      showPrimary: isLocalOrOverlay,
      overlaySeries: src === "Open-Meteo" || src === "Overlay" ? omAnn : null,
      overlayLabel: "Open-Meteo anomaly",
      xRange,
      showShiftMarker: isLocalOrOverlay && !hAnom.active,
      shiftYear: meta.shift_marker_year,
    }),
    {
      homogRow: hAnom.rowEl,
      showToggleSuffix: hAnom.active,
      note: isLocalOrOverlay
        ? hAnom.active
          ? homogChartNote(imperial, { kind: "temps", overlay: src === "Overlay" })
          : "Note on 2004–2005: night-time minimum temperatures shifted by around −2.0 °C and trace-day counts rose between 2004 and 2005 (likely linked to a screen or gauge change)."
        : "",
    }
  );
  frag.appendChild(anomBlock.block);
  pending.push(anomBlock);
  if (src === "Open-Meteo" || src === "Overlay") {
    const omAnomCap = el("div", "caption");
    omAnomCap.innerHTML = `Open-Meteo comparison: ${openMeteoAttributionHtml(meta)}.`;
    frag.appendChild(omAnomCap);
  }

  const rainAnn = src === "Open-Meteo" ? omAnn : annBase;
  const rainSource = src === "Open-Meteo" ? "open_meteo" : "garden";
  const secLbl = src === "Open-Meteo" ? "Open-Meteo" : "Local records";

  const wBlock = mountChartBlock(
    root,
    "tr_warmest",
    buildAnnualMetricTrendChart(rainAnn, "temp_max_c", { imperial, sourceLabel: secLbl, xRange })
  );
  frag.appendChild(wBlock.block);
  pending.push(wBlock);

  const coldLocal = rainSource === "garden";
  const hCold = buildHomogToggleEl("homog_tr_coldest", true, ctx, coldLocal && meta.has_homog_data);
  const cBlock = mountChartBlock(
    root,
    "tr_coldest",
    buildAnnualMetricTrendChart(coldLocal && hCold.active ? annHomog : rainAnn, "temp_min_c", {
      imperial,
      sourceLabel: secLbl,
      xRange,
      showShiftMarker: coldLocal && !hCold.active,
      shiftYear: meta.shift_marker_year,
    }),
    {
      homogRow: hCold.rowEl,
      showToggleSuffix: hCold.active,
      note: coldLocal && hCold.active ? homogChartNote(imperial, { kind: "temps" }) : "",
    }
  );
  frag.appendChild(cBlock.block);
  pending.push(cBlock);

  const hFrost = buildHomogToggleEl("homog_tr_frost", true, ctx, coldLocal && meta.has_homog_data);
  const fBlock = mountChartBlock(
    root,
    "tr_frost",
    buildAnnualMetricTrendChart(coldLocal && hFrost.active ? annHomog : rainAnn, "frost_days", {
      imperial,
      sourceLabel: secLbl,
      xRange,
      showShiftMarker: coldLocal && !hFrost.active,
      shiftYear: meta.shift_marker_year,
    }),
    {
      homogRow: hFrost.rowEl,
      showToggleSuffix: hFrost.active,
      note: coldLocal && hFrost.active ? homogChartNote(imperial, { kind: "frost" }) : "",
    }
  );
  frag.appendChild(fBlock.block);
  pending.push(fBlock);

  const rBlock = mountChartBlock(
    root,
    "tr_rain",
    buildAnnualRainfallTrendChart(rainAnn, { source: rainSource, imperial, xRange })
  );
  frag.appendChild(rBlock.block);
  pending.push(rBlock);

  const wettestBlock = mountChartBlock(
    root,
    "tr_wettest",
    buildAnnualMetricTrendChart(rainAnn, "precip_max_mm", { imperial, sourceLabel: secLbl, xRange })
  );
  frag.appendChild(wettestBlock.block);
  pending.push(wettestBlock);

  const wetDaysBlock = mountChartBlock(
    root,
    "tr_wet_days",
    buildAnnualMetricTrendChart(rainAnn, "wet_days", { imperial, sourceLabel: secLbl, xRange })
  );
  frag.appendChild(wetDaysBlock.block);
  pending.push(wetDaysBlock);

  // Record-breaking weather section (always observed-only local readings)
  frag.appendChild(el("h4", "", "Record-breaking weather"));
  frag.appendChild(
    el(
      "p",
      "",
      "These charts show whether <strong>warm, cold, wet, and dry</strong> weather records are being broken more often or less often than you would expect by chance in an unchanging climate. Because beating old records naturally gets harder as the archive grows, each new record is weighted so early and late decades can be compared fairly: <strong>1.0×</strong> is the expected rate in a steady climate, values <strong>above 1.0×</strong> mean records are falling faster than expected, and values <strong>below 1.0×</strong> mean slower. The two charts track <strong>10-year rolling</strong> trends for temperature and rainfall, and the table below summarises each decade."
    )
  );
  if (useMod) {
    frag.appendChild(
      el("div", "caption", "Record counts always use observed local readings (modelled away-span days excluded).")
    );
  }

  const hRec = buildHomogToggleEl("homog_tr_rec_temp", true, ctx, isLocalOrOverlay && meta.has_homog_data);
  const recActive = isLocalOrOverlay && hRec.active;
  const primaryRt =
    src === "Open-Meteo"
      ? trends_records.open_meteo
      : recActive
        ? trends_records.local_homog
        : trends_records.local_obs;
  const overlayRt = src === "Overlay" ? trends_records.open_meteo : null;

  const rtTempBlock = mountChartBlock(
    root,
    "tr_rec_temp",
    buildRecordIndexChart(
      "Temperature records — 10-year rolling index",
      primaryRt.rolling,
      [
        ["warm", "Warm records", "#C0392B"],
        ["cold", "Cold records", "#2980B9"],
      ],
      {
        mode: src,
        overlayRolling: overlayRt ? overlayRt.rolling : null,
        showShiftMarker: isLocalOrOverlay && !recActive,
        shiftYear: meta.shift_marker_year,
      }
    ),
    {
      homogRow: hRec.rowEl,
      showToggleSuffix: recActive,
      note: recActive ? homogChartNote(imperial, { kind: "records", overlay: src === "Overlay" }) : "",
    }
  );
  frag.appendChild(rtTempBlock.block);
  pending.push(rtTempBlock);

  const rtRainBlock = mountChartBlock(
    root,
    "tr_rec_rain",
    buildRecordIndexChart(
      "Rainfall records — 10-year rolling index",
      primaryRt.rolling,
      [
        ["wet", "Wet records", "#1F618D"],
        ["dry", "Dry records", "#D68910"],
      ],
      {
        mode: src,
        overlayRolling: overlayRt ? overlayRt.rolling : null,
        showShiftMarker: false,
      }
    )
  );
  frag.appendChild(rtRainBlock.block);
  pending.push(rtRainBlock);

  frag.appendChild(
    el(
      "div",
      "caption",
      recActive
        ? "Values above 1.0× mean more records were broken than expected in an unchanging climate. Later decades naturally swing wider because each new record carries a larger × n weight."
        : "Values above 1.0× mean more records were broken than expected in an unchanging climate. The 2004–2005 screen change (~−2.0 °C on night-time minimums) inflates local Cold records during 2005–2016, and later decades naturally swing wider because each new record carries a larger × n weight."
    )
  );

  if (isLocalOrOverlay) {
    if (recActive) {
      const prefix = src === "Overlay" ? "Decade summary shows Local records — " : "Decade summary — ";
      frag.appendChild(el("div", "caption", `${prefix}Warm and Cold: adjusted lows; Wet and Dry: unadjusted.`));
    } else if (src === "Overlay") {
      frag.appendChild(el("div", "caption", "Decade summary shows Local records."));
    }
  }

  const decRowsHtml = (primaryRt.decades || [])
    .map((row) => `<tr>${row.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`)
    .join("");
  frag.appendChild(
    el(
      "div",
      "",
      `<table class="record-table"><thead><tr><th>Decade</th><th>Warm</th><th>Cold</th><th>Wet</th><th>Dry</th></tr></thead><tbody>${decRowsHtml}</tbody></table>`
    )
  );

  if (src === "Open-Meteo" || src === "Overlay") {
    const omCap = el("div", "caption");
    omCap.innerHTML = `Open-Meteo series: ${openMeteoAttributionHtml(meta)} (clipped to 1981–2026 and aggregated).`;
    frag.appendChild(omCap);
  }

  const exp = el("details", "expander");
  exp.innerHTML = `<summary>How the record-breaking index is calculated</summary><div class="expander-body">
    <p>Each calendar year provides up to <strong>13 qualifying blocks</strong> (January to December plus the complete calendar year), tracking <strong>11 record slots per block</strong>:</p>
    <ul>
      <li><strong>Warm (4 slots):</strong> highest single-day max temperature, highest single-day min temperature, warmest block mean daily max, and warmest block mean midrange (<code>(max + min) / 2</code>).</li>
      <li><strong>Cold (4 slots):</strong> lowest single-day min temperature, lowest single-day max temperature, coldest block mean daily min, and coldest block mean midrange (<code>(max + min) / 2</code>).</li>
      <li><strong>Wet (2 slots):</strong> highest block rainfall total and wettest single day (single-day QC-passed observations only, excluding multi-day or holiday accumulations).</li>
      <li><strong>Dry (1 slot):</strong> lowest block rainfall total.</li>
    </ul>
    <p>Local blocks use the app's existing monthly and annual completeness gates, holiday and QC exclusions, and exclude July to September 1981 from rainfall. Open-Meteo comparisons are clipped to 1981–2026, apply the same July to September 1981 rainfall exclusion, and use the same <code>(max + min) / 2</code> midrange formula.</p>
    <p>For each slot stepping chronologically, <em>n</em> counts qualifying observations up to and including that year. The first qualifying year (<em>n</em> = 1) sets the starting benchmark and is excluded. For <em>n</em> ≥ 2, only a <strong>strict</strong> new record counts (ties are ignored because whole-degree °F rounding creates artificial ties) and scores <em>n</em> points (0 otherwise). Under an unchanging climate the chance of a new record is <code>1/n</code>, so the expected score per active slot is <strong>1.0×</strong>. The 10-year rolling line and decade table both pool scores across active slots (<code>sum(score) / sum(active slots)</code>).</p>
  </div>`;
  frag.appendChild(exp);

  commitView(root, frag, pending);
}

// ---------------------------------------------------------------------------
// 7. Events
// ---------------------------------------------------------------------------

export function renderEvents(root, ctx, data) {
  const { meta, events } = data;
  const { imperial, useMod } = ctx.state;
  const modeKey = useMod ? "mod" : "obs";
  const cat = ctx.state.evCat || "dry";
  const traceDry = ctx.state.evTraceDry !== false;

  const frag = document.createDocumentFragment();
  frag.appendChild(el("h3", "", "Notable events"));
  frag.appendChild(
    el("div", "caption", "July to September 1981 are excluded from rainfall spells. Spells bordering missing data or holiday spans are clearly marked.")
  );
  frag.appendChild(
    buildSegmentedEl(
      [
        { value: "dry", label: "Dry spells" },
        { value: "wet", label: "Wet spells" },
        { value: "heatwave", label: "Heatwaves" },
        { value: "cold_snap", label: "Cold snaps" },
        { value: "frost_run", label: "Frost runs" },
        { value: "storms", label: "Biggest storms" },
      ],
      cat,
      "Category",
      (v) => ctx.setState({ evCat: v })
    )
  );

  if (cat === "dry" || cat === "wet") {
    const lbl = el("label", "checkbox-control");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = traceDry;
    cb.addEventListener("change", () => ctx.setState({ evTraceDry: cb.checked }));
    lbl.append(cb, document.createTextNode("Count trace days as dry"));
    frag.appendChild(lbl);
  }

  const listEl = el("div", "rank-list");
  if (cat === "storms") {
    for (const s of events[modeKey].storms || []) {
      const gustTxt = s.gust_kmh !== null ? `${s.gust_kmh.toFixed(1)} km/h` : "—";
      const pTxt = s.pressure_min_hpa !== null ? `${Math.round(s.pressure_min_hpa)} hPa` : "—";
      const sub = `Gust ${gustTxt} · Min press ${pTxt}${s.is_modelled ? " · Modelled away span" : ""}`;
      listEl.appendChild(
        rankCardEl(`${s.rank}. ${s.label}`, `total ${formatRain(s.precip_mm, imperial)}`, sub, () => ctx.goToDay(s.date))
      );
    }
  } else {
    const key = cat === "dry" ? (traceDry ? "dry_trace_on" : "dry_trace_off") : cat;
    const spells = events[modeKey][key] || [];
    spells.forEach((sp, i) => {
      const sLbl = formatUkDateShort(sp.start_date);
      const eLbl = formatUkDateShort(sp.end_date);
      const metaParts = [];
      if (sp.kind === "dry" && sp.trace_days > 0) metaParts.push(`${sp.trace_days} trace`);
      if (sp.borders_gap) metaParts.push("borders gap");
      let metricLbl = "";
      if (sp.summary_value !== null) {
        if (sp.kind === "wet") metricLbl = `total ${formatRain(sp.summary_value, imperial)}`;
        else if (sp.kind === "heatwave") metricLbl = `peak ${formatTemp(sp.summary_value, imperial)}`;
        else if (sp.kind === "cold_snap" || sp.kind === "frost_run") metricLbl = `lowest ${formatTemp(sp.summary_value, imperial)}`;
        else metricLbl = formatTemp(sp.summary_value, imperial);
      }
      const valueTxt = metricLbl || `${sp.days} days`;
      const titleTxt = metricLbl ? `${i + 1}. ${sp.days} days` : `${i + 1}. ${sLbl} to ${eLbl}`;
      const subTxt = metricLbl ? [`${sLbl} to ${eLbl}`, ...metaParts].join(" · ") : metaParts.join(" · ");
      listEl.appendChild(rankCardEl(titleTxt, valueTxt, subTxt, () => ctx.goToDay(sp.start_date)));
    });
  }
  frag.appendChild(listEl);
  if (cat === "storms") {
    const stormCap = el("div", "caption");
    stormCap.innerHTML = `Peak gust and minimum pressure: ${openMeteoAttributionHtml(meta)}.`;
    frag.appendChild(stormCap);
  }

  commitView(root, frag);
}

// ---------------------------------------------------------------------------
// 8. About
// ---------------------------------------------------------------------------

export function renderAbout(root, ctx, data) {
  const { meta } = data;
  const frag = document.createDocumentFragment();
  frag.appendChild(el("h3", "", "About this data"));

  const intro = el("p");
  intro.innerHTML = `This explorer brings together daily garden weather observations from Yatton, North Somerset, alongside independent historical weather data from <strong>${openMeteoAttributionHtml(meta)}</strong>.`;
  frag.appendChild(intro);

  if (meta.archive_counts) {
    const [loggedDays, recordedReadings] = meta.archive_counts;
    frag.appendChild(
      el(
        "p",
        "",
        `The local observations cover ${esc(formatCount(loggedDays))} standalone logged days, comprising ${esc(formatCount(recordedReadings))} recorded readings (maximum and minimum temperature, plus rainfall or trace from October 1981).`
      )
    );
  }

  frag.appendChild(
    el(
      "p",
      "",
      "Open-Meteo provides historical reanalysis data — it blends real-world weather observations with computer weather models to reconstruct consistent past conditions on a regional grid covering Yatton. Its grid resolution improved from roughly 25 km (ERA5) to roughly 9 km (IFS) around 2017."
    )
  );

  const mgDiv = el("div");
  mgDiv.innerHTML = `<p>You can switch between two ways of handling multi-day away spans using the <strong>Model gaps</strong> toggle at the top:</p>
  <ul>
    <li><strong>Model gaps off (default, strictly observed):</strong> Shows only unmodified single-day readings from the local garden record. Multi-day away-span extremes and rainfall totals are not placed on individual days, leaving those days blank in daily views and changing extremes, heatmaps, wet/dry counts, and spells.</li>
    <li><strong>Model gaps on:</strong> Uses Open-Meteo solely as a timing guide to place the observer's recorded readings onto the most likely days within multi-day away spans. No Open-Meteo temperatures or rainfall values are copied into missing periods.
      <ul>
        <li><strong>Temperatures:</strong> The combined span maximum is placed on the warmest Open-Meteo day and the minimum on the coldest Open-Meteo day (ties go to the earliest day), while non-peak days stay blank. Placed peaks appear in daily views, heatmaps, and extremes/rankings (marked <strong>Modelled away span</strong> on affected cards), but are excluded from monthly and annual averages and completeness checks.</li>
        <li><strong>Rainfall:</strong> Each away span's recorded local rainfall total is split across the span days in proportion to Open-Meteo daily rainfall (or evenly if Open-Meteo recorded 0.0 mm), preserving the exact span total. Modelled daily rainfall is used in daily views, heatmaps, wet/dry counts, spells, wettest-day rankings, and biggest storms (marked <strong>Modelled away span</strong> on affected cards and tiles).</li>
        <li><strong>Record-breaking weather:</strong> Charts and tables on the <strong>Trends</strong> tab always use strictly observed local readings, even when <strong>Model gaps</strong> is on.</li>
      </ul>
    </li>
  </ul>`;
  frag.appendChild(mgDiv);

  frag.appendChild(
    el(
      "p",
      "",
      "<strong>Adjusting pre-2005 overnight lows:</strong> Between 31 December 2004 and 2 January 2005, overnight minimum temperatures dropped sharply compared with regional Open-Meteo records (trace-rainfall notes roughly doubled too). The drop was larger on clear, calm nights (about −2.1 °C) than on cloudy, windy nights (about −0.9 °C), suggesting the thermometer moved to a cooler, more open spot in the garden. Daytime highs barely moved (about +0.2 °C), so they are left unchanged."
    )
  );
  frag.appendChild(
    el(
      "p",
      "",
      "The full archive also shows an earlier upward jump on 10 December 1983. This splits the record into three periods: an early cool period (1981–1983), a warmer middle period (10 December 1983 to 31 December 2004), and the cooler post-2005 spot."
    )
  );
  frag.appendChild(
    el(
      "p",
      "",
      "To compare like with like across the 2005 move, the adjustment uses Open-Meteo weather conditions (up to 2016) to estimate how much cooler each middle-period night would have been in the post-2005 spot. No Open-Meteo temperatures are copied into the local record."
    )
  );
  frag.appendChild(
    el(
      "p",
      "",
      "This lowers overnight lows from 10 December 1983 to 31 December 2004 by about −1.7 °C on average, bringing frost days from roughly 27 to 41 per year to match post-2005 levels. Readings from 1981–1983 stay unadjusted."
    )
  );
  const toggleDiv = el("div");
  toggleDiv.innerHTML = `<p>Each affected chart has its own <strong>Adjust pre-2005 lows</strong> toggle (there is no global switch):</p>
  <ul>
    <li><strong>Starts on:</strong> Long-term charts (coldest night, frost days, annual anomaly, minimum, midrange, and frost-day heatmaps, and the temperature record-breaking index). In the decade summary table, Warm and Cold follow the temperature records toggle; Wet and Dry stay unadjusted.</li>
    <li><strong>Starts off:</strong> Individual Year, Month, Day, and On this day charts. The toggle only appears when the shown dates overlap 10 December 1983 to 31 December 2004.</li>
  </ul>`;
  frag.appendChild(toggleDiv);
  frag.appendChild(
    el(
      "p",
      "",
      "Adjusted charts show an <strong>Adjusted lows</strong> label and <strong>— adjusted</strong> in their title. Summary cards, rankings, event cards, and daily tables always show unadjusted readings."
    )
  );
  frag.appendChild(
    el(
      "p",
      "",
      "<strong>Read-only explorer:</strong> This web app displays prepared archive data and cannot be edited here; new observations are added separately by the maintainer."
    )
  );

  frag.appendChild(
    metricGridEl(
      [
        { label: "Local records latest", value: formatUkDate(meta.max_date), subtext: "Garden weather station" },
        {
          label: "Open-Meteo latest",
          value: meta.open_meteo_max_date ? formatUkDate(meta.open_meteo_max_date) : "—",
          subtext: "Historical reanalysis (Yatton grid)",
        },
      ],
      2
    )
  );

  frag.appendChild(el("h4", "", "Known quirks and milestones"));
  const quirksWrap = el("div", "table-wrap");
  const qRows = (meta.quirks || [])
    .map((q) => `<tr><td><strong>${esc(q.period)}</strong></td><td>${esc(q.note)}</td></tr>`)
    .join("");
  quirksWrap.innerHTML = `<table class="data-table"><thead><tr><th>Period / date</th><th>Note</th></tr></thead><tbody>${qRows}</tbody></table>`;
  frag.appendChild(quirksWrap);

  const attr = el("p");
  attr.innerHTML = `<strong>Data attribution:</strong> ${openMeteoAttributionHtml(meta)} (free non-commercial Historical Weather API). Open-Meteo's archive blend incorporates ERA5 reanalysis (through 2016) and ECMWF IFS data (from 2017 onwards). Contains modified Copernicus Climate Change Service information 1940–2026; neither the European Commission nor ECMWF is responsible for any use made of the data. © 2017–2026 European Centre for Medium-Range Weather Forecasts (ECMWF), source: <a href="https://www.ecmwf.int/" target="_blank" rel="noopener noreferrer">www.ecmwf.int</a> (<a href="${esc(meta.cc_by_4_url)}" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>; ECMWF accepts no liability for any use made of the data). In this explorer, API responses are normalised to GMT/UTC sunrise/sunset and hour durations, clipped to 1981–2026, aggregated into monthly and annual summaries and anomalies, converted to imperial units when selected, averaged as midrange for record-breaking trend comparisons, and used as a timing guide for modelled away spans and pre-2005 night-time low adjustments. Open-Meteo does not endorse this explorer.`;
  frag.appendChild(attr);

  frag.appendChild(el("h4", "", "General user guide"));
  const guideExp = el("details", "expander");
  const bodyHtml = meta.user_guide_html || "<p>The general user guide is currently unavailable.</p>";
  guideExp.innerHTML = `<summary>Read the general user guide</summary><div class="expander-body">${bodyHtml}</div>`;
  frag.appendChild(guideExp);

  const annexes = Array.isArray(meta.guide_annexes) ? meta.guide_annexes : [];
  if (annexes.length > 0) {
    frag.appendChild(el("h4", "", "Methodological annexes"));
    for (const annex of annexes) {
      const exp = el("details", "expander");
      if (annex.id) exp.id = annex.id;
      exp.innerHTML = `<summary>${esc(annex.summary_label || annex.title || "Read annex")}</summary><div class="expander-body">${annex.html || ""}</div>`;
      frag.appendChild(exp);
    }
  }

  commitView(root, frag);
}
