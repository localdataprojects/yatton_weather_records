// Plotly figure builders and Plotly.react renderer (static line/bar charts, tooltip-only heatmaps).

import {
  MONTH_LONG,
  MONTH_SHORT,
  WEEKDAY_NAMES,
  addDaysIso,
  convertVal,
  dayOfYear,
  deltaCToF,
  displayDecimals,
  displayUnit,
  formatDayMonth,
  formatUkDateShort,
  rainUnit,
  tempUnit,
} from "./data.js";

const TRAILING_MEAN_COLOR = "#2F3640";
const OPEN_METEO_OVERLAY_COLOR = "#0f766e";
const MISSING_CELL_BG = "#cbd5e1";

export const STATIC_PLOT_CONFIG = {
  responsive: true,
  staticPlot: true,
  displayModeBar: false,
  displaylogo: false,
  scrollZoom: false,
  doubleClick: false,
};

export const HEATMAP_PLOT_CONFIG = {
  responsive: true,
  staticPlot: false,
  displayModeBar: false,
  displaylogo: false,
  scrollZoom: false,
  doubleClick: false,
};

export function renderPlot(container, fig) {
  if (!window.Plotly) {
    container.innerHTML =
      '<div class="error-callout">Plotly.js failed to load from the CDN. Please check your internet connection and reload the page.</div>';
    return;
  }
  const traces = fig.data || [];
  const isHeatmap = traces.some((t) => t && t.type === "heatmap");
  const baseLayout = fig.layout || {};
  const layout = {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Arial, sans-serif", color: "#0f172a" },
    ...baseLayout,
    dragmode: false,
    hovermode: isHeatmap ? "closest" : false,
    xaxis: { ...(baseLayout.xaxis || {}), fixedrange: true },
    yaxis: { ...(baseLayout.yaxis || {}), fixedrange: true },
  };
  const config = isHeatmap ? HEATMAP_PLOT_CONFIG : STATIC_PLOT_CONFIG;
  window.Plotly.react(container, traces, layout, config);
}

export function purgePlotContainers(root, keepSet = null) {
  if (!root || !window.Plotly || typeof window.Plotly.purge !== "function") return;
  root.querySelectorAll(".plot-container").forEach((node) => {
    if (keepSet && keepSet.has(node)) return;
    try {
      window.Plotly.purge(node);
    } catch {
      // Ignore purge errors on detached or uninitialised nodes.
    }
  });
}

function finiteArr(vals) {
  return vals.filter((v) => v !== null && v !== undefined && Number.isFinite(Number(v))).map(Number);
}

function dailyRainYRange(vals, imperial) {
  const fin = finiteArr(vals);
  const ymax = fin.length ? Math.max(...fin) : 0;
  const minPad = convertVal(0.35, "rain", imperial);
  const low = -Math.max(0.05 * ymax, minPad);
  const high = Math.max(ymax * 1.12, convertVal(1.0, "rain", imperial));
  return [low, high];
}

function tempExtremeYRange(vals, imperial) {
  const fin = finiteArr(vals);
  if (!fin.length) return null;
  const pad = imperial ? 3.6 : 2.0;
  return [Math.floor(Math.min(...fin) - pad), Math.ceil(Math.max(...fin) + pad)];
}

function missingHeatmapTrace(zMissing, x, y, xgap = 0, ygap = 0, hoverText = null) {
  return {
    type: "heatmap",
    z: zMissing,
    x,
    y,
    colorscale: [[0, MISSING_CELL_BG], [1, MISSING_CELL_BG]],
    zmin: 0,
    zmax: 1,
    showscale: false,
    ...(hoverText ? { text: hoverText, hoverinfo: "text", hoverongaps: false } : { hoverinfo: "skip" }),
    xgap,
    ygap,
  };
}

function hasAnyFinite(matrix) {
  return matrix.some((row) => row.some((v) => v !== null && Number.isFinite(v)));
}

function escapeText(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function shiftShapesAndAnn(xPos, label = "2004–2005 shift", xanchor = "center") {
  return {
    shape: {
      type: "line",
      x0: xPos,
      x1: xPos,
      y0: 0,
      y1: 1,
      xref: "x",
      yref: "paper",
      line: { width: 1.6, dash: "dash", color: "#d97706" },
    },
    ann: {
      x: xPos,
      y: 1.02,
      xref: "x",
      yref: "paper",
      text: label,
      showarrow: false,
      xanchor,
      yanchor: "bottom",
      font: { size: 10, color: "#b45309" },
    },
  };
}

// ---------------------------------------------------------------------------
// Annual trend charts (Overview & Trends)
// ---------------------------------------------------------------------------

export function buildAnnualTempAnomalyChart(
  series,
  {
    source = "garden",
    imperial = false,
    showPrimary = true,
    overlaySeries = null,
    overlayLabel = "Open-Meteo anomaly",
    xRange = null,
    showShiftMarker = true,
    shiftYear = 2004.5,
  } = {}
) {
  const unit = tempUnit(imperial);
  const traces = [];
  const shapes = [];
  const annotations = [];

  if (showPrimary && series && series.year.length) {
    const anom = series.anom_c.map((v) => (v === null ? null : imperial ? deltaCToF(v) : v));
    const warmY = anom.map((v) => (v !== null && v >= 0 ? v : null));
    const coolY = anom.map((v) => (v !== null && v < 0 ? v : null));
    traces.push({
      type: "bar",
      x: series.year,
      y: warmY,
      marker: { color: "#dc2626" },
      name: "Warmer than baseline",
      hovertemplate: `%{x}<br>%{y:+.2f} ${unit}<extra></extra>`,
    });
    traces.push({
      type: "bar",
      x: series.year,
      y: coolY,
      marker: { color: "#2563eb" },
      name: "Cooler than baseline",
      hovertemplate: `%{x}<br>%{y:+.2f} ${unit}<extra></extra>`,
    });
    const trail = series.anom_trail_c.map((v) => (v === null ? null : imperial ? deltaCToF(v) : v));
    if (finiteArr(trail).length) {
      traces.push({
        type: "scatter",
        x: series.year,
        y: trail,
        mode: "lines",
        line: { color: TRAILING_MEAN_COLOR, width: 2.2 },
        name: "5-year trailing mean",
        hovertemplate: `%{x}<br>5-yr mean: %{y:+.2f} ${unit}<extra></extra>`,
      });
    }
  }

  if (overlaySeries && overlaySeries.year.length) {
    const omAnom = overlaySeries.anom_c.map((v) => (v === null ? null : imperial ? deltaCToF(v) : v));
    traces.push({
      type: "scatter",
      x: overlaySeries.year,
      y: omAnom,
      mode: "lines",
      line: { color: OPEN_METEO_OVERLAY_COLOR, width: 2.0, dash: "dash" },
      name: overlayLabel,
      hovertemplate: `%{x}<br>${overlayLabel}: %{y:+.2f} ${unit}<extra></extra>`,
    });
    if (!showPrimary) {
      const omTrail = overlaySeries.anom_trail_c.map((v) => (v === null ? null : imperial ? deltaCToF(v) : v));
      if (finiteArr(omTrail).length) {
        traces.push({
          type: "scatter",
          x: overlaySeries.year,
          y: omTrail,
          mode: "lines",
          line: { color: TRAILING_MEAN_COLOR, width: 2.2 },
          name: "5-year trailing mean",
          hovertemplate: `%{x}<br>5-yr mean: %{y:+.2f} ${unit}<extra></extra>`,
        });
      }
    }
  }

  shapes.push({
    type: "line",
    x0: 0,
    x1: 1,
    y0: 0,
    y1: 0,
    xref: "paper",
    yref: "y",
    line: { width: 1, color: "rgba(100,116,139,0.55)" },
  });

  if (source === "open_meteo") {
    const s = shiftShapesAndAnn(2017, "2017: IFS model shift", "right");
    shapes.push(s.shape);
    annotations.push(s.ann);
  } else if (showShiftMarker) {
    const s = shiftShapesAndAnn(shiftYear, "2004–2005 shift", "center");
    shapes.push(s.shape);
    annotations.push(s.ann);
  }

  const xaxis = { gridcolor: "rgba(148,163,184,0.12)", automargin: true };
  if (xRange) xaxis.range = [xRange[0] - 0.6, xRange[1] + 0.6];

  const refSource = showPrimary ? series : overlaySeries;
  const kindLbl = source === "open_meteo" ? "mean" : "midrange";
  let title = `Annual ${kindLbl} temperature anomaly (${unit}) vs 1991–2020 baseline`;
  if (refSource && refSource.ref_mid_c !== null && refSource.ref_mid_c !== undefined) {
    const refDisp = convertVal(refSource.ref_mid_c, "temp", imperial);
    if (refDisp !== null) {
      title = `Annual ${kindLbl} temperature anomaly (${unit}) vs 1991–2020 baseline (${refDisp.toFixed(2)} ${unit})`;
    }
  }

  return {
    title,
    data: traces,
    layout: {
      barmode: "overlay",
      height: 320,
      margin: { l: 8, r: 8, t: 28, b: 46 },
      legend: { orientation: "h", y: -0.22, x: 0 },
      yaxis: { title: null, gridcolor: "rgba(148,163,184,0.22)", automargin: true },
      xaxis,
      shapes,
      annotations,
      hovermode: "closest",
    },
  };
}

export function buildAnnualRainfallTrendChart(series, { source = "garden", imperial = false, xRange = null } = {}) {
  const unit = rainUnit(imperial);
  const dec = imperial ? 2 : 0;
  const vals = series.precip.map((v, i) => (series.passes_rain[i] ? convertVal(v, "rain", imperial) : null));
  const ref = series.ref_rain_mm !== null ? convertVal(series.ref_rain_mm, "rain", imperial) : null;
  const traces = [];
  const shapes = [];
  const annotations = [];

  if (ref !== null) {
    traces.push({
      type: "bar",
      x: series.year,
      y: vals.map((v) => (v !== null && v >= ref ? v : null)),
      marker: { color: "#2563eb" },
      name: "Above baseline",
      hovertemplate: `%{x}<br>%{y:.${dec}f} ${unit}<extra></extra>`,
    });
    traces.push({
      type: "bar",
      x: series.year,
      y: vals.map((v) => (v !== null && v < ref ? v : null)),
      marker: { color: "#f59e0b" },
      name: "Below baseline",
      hovertemplate: `%{x}<br>%{y:.${dec}f} ${unit}<extra></extra>`,
    });
    shapes.push({
      type: "line",
      x0: 0,
      x1: 1,
      y0: ref,
      y1: ref,
      xref: "paper",
      yref: "y",
      line: { width: 1.4, dash: "dot", color: "#475569" },
    });
    annotations.push({
      x: 0,
      y: 1.02,
      xref: "paper",
      yref: "paper",
      text: `1991–2020 baseline: ${ref.toFixed(dec)} ${unit}`,
      showarrow: false,
      xanchor: "left",
      yanchor: "bottom",
      bgcolor: "#334155",
      borderpad: 3,
      font: { size: 10, color: "#ffffff" },
    });
  } else {
    traces.push({
      type: "bar",
      x: series.year,
      y: vals,
      marker: { color: "#2563eb" },
      name: "Total rainfall",
      hovertemplate: `%{x}<br>%{y:.${dec}f} ${unit}<extra></extra>`,
    });
  }

  const trail = series.precip_trail.map((v) => convertVal(v, "rain", imperial));
  if (finiteArr(trail).length) {
    traces.push({
      type: "scatter",
      x: series.year,
      y: trail,
      mode: "lines",
      line: { color: TRAILING_MEAN_COLOR, width: 2.2 },
      name: "5-year trailing mean",
      hovertemplate: `%{x}<br>5-yr mean: %{y:.${dec}f} ${unit}<extra></extra>`,
    });
  }

  if (source === "open_meteo") {
    const s = shiftShapesAndAnn(2017, "2017: IFS shift", "right");
    shapes.push(s.shape);
    annotations.push(s.ann);
  }

  const xaxis = { gridcolor: "rgba(148,163,184,0.12)", automargin: true };
  if (xRange) xaxis.range = [xRange[0] - 0.6, xRange[1] + 0.6];

  return {
    title: `Annual trend — Total rainfall (${unit})`,
    data: traces,
    layout: {
      barmode: "overlay",
      height: 325,
      margin: { l: 8, r: 8, t: 30, b: 46 },
      legend: { orientation: "h", y: -0.22, x: 0 },
      yaxis: { title: null, gridcolor: "rgba(148,163,184,0.22)", automargin: true },
      xaxis,
      shapes,
      annotations,
      hovermode: "closest",
    },
  };
}

export function buildAnnualMetricTrendChart(
  series,
  metric,
  { imperial = false, sourceLabel = "", xRange = null, showShiftMarker = false, shiftYear = 2004.5 } = {}
) {
  const metaMap = {
    temp_max_c: { label: "Warmest day", kind: "temp", color: "#dc2626", dec: 1, key: "temp_max", trail: "temp_max_trail", gate: null },
    temp_min_c: { label: "Coldest night", kind: "temp", color: "#2563eb", dec: 1, key: "temp_min", trail: "temp_min_trail", gate: null },
    frost_days: { label: "Frost days (min ≤ 0 °C)", kind: "days", color: "#0ea5e9", dec: 0, key: "frost", trail: "frost_trail", gate: "passes_temp" },
    wet_days: { label: "Wet days (≥ 1.0 mm)", kind: "days", color: "#2563eb", dec: 0, key: "wet_days", trail: "wet_days_trail", gate: "passes_rain" },
    precip_max_mm: { label: "Wettest day", kind: "rain", color: "#2563eb", dec: imperial ? 2 : 1, key: "precip_max", trail: "precip_max_trail", gate: null },
  };
  const spec = metaMap[metric];
  const unit = spec.kind === "temp" ? tempUnit(imperial) : spec.kind === "rain" ? rainUnit(imperial) : "days";
  const rawVals = series[spec.key].map((v, i) => (spec.gate && !series[spec.gate][i] ? null : v));
  const vals = rawVals.map((v) => convertVal(v, spec.kind, imperial));
  const trail = series[spec.trail].map((v) => convertVal(v, spec.kind, imperial));

  const traces = [
    {
      type: "bar",
      x: series.year,
      y: vals,
      marker: { color: spec.color },
      name: spec.label,
      hovertemplate: `%{x}<br>%{y:.${spec.dec}f} ${unit}<extra></extra>`,
    },
  ];
  if (finiteArr(trail).length) {
    traces.push({
      type: "scatter",
      x: series.year,
      y: trail,
      mode: "lines",
      line: { color: TRAILING_MEAN_COLOR, width: 2.1 },
      name: "5-year trailing mean",
      hovertemplate: `%{x}<br>5-yr mean: %{y:.${spec.dec}f} ${unit}<extra></extra>`,
    });
  }

  const yaxis = { title: null, gridcolor: "rgba(148,163,184,0.22)", automargin: true };
  if (spec.kind === "temp") {
    const rng = tempExtremeYRange(vals, imperial);
    if (rng) yaxis.range = rng;
  }

  const shapes = [];
  const annotations = [];
  if (showShiftMarker && series.year.length) {
    const yMin = Math.min(...series.year);
    const yMax = Math.max(...series.year);
    if (yMin <= shiftYear && shiftYear <= yMax) {
      const s = shiftShapesAndAnn(shiftYear, "2004–2005 shift", "center");
      shapes.push(s.shape);
      annotations.push(s.ann);
    }
  }

  const xaxis = { gridcolor: "rgba(148,163,184,0.12)", automargin: true };
  if (xRange) xaxis.range = [xRange[0] - 0.6, xRange[1] + 0.6];

  const suffix = sourceLabel ? ` — ${sourceLabel}` : "";
  const titleUnit = spec.kind === "days" ? "" : ` (${unit})`;
  const titleLabel = spec.label.charAt(0).toLowerCase() + spec.label.slice(1);
  return {
    title: `Annual ${titleLabel}${titleUnit}${suffix}`,
    data: traces,
    layout: {
      height: 275,
      margin: { l: 8, r: 8, t: showShiftMarker ? 28 : 16, b: 42 },
      legend: { orientation: "h", y: -0.22, x: 0 },
      yaxis,
      xaxis,
      shapes,
      annotations,
      hovermode: "closest",
    },
  };
}

// ---------------------------------------------------------------------------
// Record-breaking index charts (Trends)
// ---------------------------------------------------------------------------

function pickRefLabelPos(seriesArrays) {
  const candidates = [
    [0.01, "left", "bottom", 4],
    [0.99, "right", "top", -4],
    [0.99, "right", "bottom", 4],
    [0.01, "left", "top", -4],
  ];
  const nonEmpty = seriesArrays.map((arr) => finiteArr(arr)).filter((a) => a.length > 0);
  if (!nonEmpty.length) return candidates[0];
  let best = candidates[0];
  let bestDist = -1;
  for (const cand of candidates) {
    const [, xanc, yanc] = cand;
    const targetY = yanc === "bottom" ? 1.25 : 0.75;
    let minD = Infinity;
    for (const arr of nonEmpty) {
      const span = Math.max(1, Math.min(arr.length, 8));
      const slice = xanc === "left" ? arr.slice(0, span) : arr.slice(-span);
      for (const v of slice) {
        const d = Math.abs(v - targetY);
        if (d < minD) minD = d;
      }
    }
    if (minD > bestDist) {
      bestDist = minD;
      best = cand;
    }
  }
  return best;
}

export function buildRecordIndexChart(
  title,
  primaryRolling,
  seriesSpecs,
  { mode = "Local records", overlayRolling = null, showShiftMarker = false, shiftYear = 2004.5 } = {}
) {
  const traces = [];
  const allY = [1.0];
  const refCheck = [];
  const validYears = [];

  if (primaryRolling && primaryRolling.year.length) {
    for (const [key, label, colour] of seriesSpecs) {
      const x = [];
      const y = [];
      for (let i = 0; i < primaryRolling.year.length; i += 1) {
        const v = primaryRolling[key][i];
        if (v !== null && Number.isFinite(v)) {
          x.push(primaryRolling.year[i]);
          y.push(v);
        }
      }
      if (!x.length) continue;
      validYears.push(...x);
      allY.push(...y);
      refCheck.push(y);
      traces.push({
        type: "scatter",
        x,
        y,
        mode: "lines",
        name: label,
        line: { color: colour, width: 2.5 },
        hovertemplate: `%{x}<br>${label}: %{y:.2f}×<extra></extra>`,
      });
    }
  }

  if (mode === "Overlay" && overlayRolling && overlayRolling.year.length) {
    for (const [key, label, colour] of seriesSpecs) {
      const x = [];
      const y = [];
      for (let i = 0; i < overlayRolling.year.length; i += 1) {
        const v = overlayRolling[key][i];
        if (v !== null && Number.isFinite(v)) {
          x.push(overlayRolling.year[i]);
          y.push(v);
        }
      }
      if (!x.length) continue;
      const omLabel = `${label.replace(" records", "")} (Open-Meteo)`;
      validYears.push(...x);
      allY.push(...y);
      refCheck.push(y);
      traces.push({
        type: "scatter",
        x,
        y,
        mode: "lines",
        name: omLabel,
        line: { color: colour, width: 1.8, dash: "dot" },
        hovertemplate: `%{x}<br>${omLabel}: %{y:.2f}×<extra></extra>`,
      });
    }
  }

  const shapes = [
    {
      type: "line",
      x0: 0,
      x1: 1,
      y0: 1.0,
      y1: 1.0,
      xref: "paper",
      yref: "y",
      line: { width: 1.4, dash: "dash", color: "#64748b" },
    },
  ];
  const [rx, rxAnc, ryAnc, rySh] = pickRefLabelPos(refCheck);
  const annotations = [
    {
      x: rx,
      y: 1.0,
      xref: "paper",
      yref: "y",
      text: "Expected if unchanging: 1.0×",
      showarrow: false,
      xanchor: rxAnc,
      yanchor: ryAnc,
      yshift: rySh,
      bgcolor: "rgba(255,255,255,0.85)",
      borderpad: 2,
      font: { size: 9.5, color: "#475569" },
    },
  ];

  if (showShiftMarker && validYears.length) {
    const lo = Math.min(...validYears);
    const hi = Math.max(...validYears);
    if (lo <= shiftYear && shiftYear <= hi) {
      const s = shiftShapesAndAnn(shiftYear, "2004–2005 shift", "center");
      shapes.push(s.shape);
      annotations.push(s.ann);
    }
  }

  const rawMax = allY.length ? Math.max(...allY) : 2.0;
  const yUpper = Math.max(2.0, Math.ceil(rawMax * 1.12 * 2) / 2);
  const dtick = yUpper >= 2.5 ? 1.0 : 0.5;
  const xaxis = { gridcolor: "rgba(148,163,184,0.12)", automargin: true };
  if (validYears.length) {
    const lo = Math.min(...validYears);
    const hi = Math.max(...validYears);
    if (hi > lo) xaxis.range = [lo - 0.5, hi + 0.5];
  }

  return {
    title,
    data: traces,
    layout: {
      height: 280,
      margin: { l: 8, r: 8, t: showShiftMarker ? 28 : 16, b: 12 },
      legend: { orientation: "h", x: 0, y: -0.22, yanchor: "top", font: { size: 10.5 } },
      yaxis: {
        title: null,
        range: [0, yUpper],
        dtick,
        ticksuffix: "×",
        gridcolor: "rgba(148,163,184,0.22)",
        automargin: true,
      },
      xaxis,
      shapes,
      annotations,
      hovermode: "closest",
    },
  };
}

// ---------------------------------------------------------------------------
// Year view charts
// ---------------------------------------------------------------------------

export function buildYearTempRibbon(yearRecs, year, normalDoy, awaySpans, { imperial = false } = {}) {
  const unit = tempUnit(imperial);
  const dates = yearRecs.map((r) => r.date);
  const tmax = yearRecs.map((r) => convertVal(r.tx, "temp", imperial));
  const tmin = yearRecs.map((r) => convertVal(r.tn, "temp", imperial));
  const traces = [];

  if (normalDoy && normalDoy.tx) {
    const nHi = yearRecs.map((r) => convertVal(normalDoy.tx[dayOfYear(r.date) - 1], "temp", imperial));
    const nLo = yearRecs.map((r) => convertVal(normalDoy.tn[dayOfYear(r.date) - 1], "temp", imperial));
    traces.push({ type: "scatter", x: dates, y: nHi, mode: "lines", line: { width: 0 }, showlegend: false, hoverinfo: "skip" });
    traces.push({
      type: "scatter",
      x: dates,
      y: nLo,
      mode: "lines",
      line: { width: 0 },
      fill: "tonexty",
      fillcolor: "rgba(148, 163, 184, 0.22)",
      name: "1991–2020 typical range",
      hoverinfo: "skip",
    });
  }

  traces.push({
    type: "scatter",
    x: dates,
    y: tmax,
    mode: "lines",
    line: { color: "#dc2626", width: 1.4 },
    name: `Max (${unit})`,
    hovertemplate: `%{x|%d %b %Y}<br>Max: %{y:.1f} ${unit}<extra></extra>`,
  });
  traces.push({
    type: "scatter",
    x: dates,
    y: tmin,
    mode: "lines",
    line: { color: "#2563eb", width: 1.4 },
    fill: "tonexty",
    fillcolor: "rgba(251, 191, 36, 0.16)",
    name: `Min (${unit})`,
    hovertemplate: `%{x|%d %b %Y}<br>Min: %{y:.1f} ${unit}<extra></extra>`,
  });

  const minDate = dates.length ? dates[0] : null;
  const maxDate = dates.length ? dates[dates.length - 1] : null;
  const shapes = awaySpans
    .map((sp) => {
      const start = minDate && sp.start_date < minDate ? minDate : sp.start_date;
      const end = maxDate && sp.end_date > maxDate ? maxDate : sp.end_date;
      if (start > end) return null;
      return {
        type: "rect",
        x0: `${start}T00:00:00`,
        x1: `${addDaysIso(end, 1)}T00:00:00`,
        y0: 0,
        y1: 1,
        xref: "x",
        yref: "paper",
        fillcolor: "rgba(148, 163, 184, 0.24)",
        line: { width: 0 },
      };
    })
    .filter(Boolean);
  if (awaySpans.length) {
    traces.push({
      type: "scatter",
      x: [null],
      y: [null],
      mode: "markers",
      marker: { symbol: "square", size: 10, color: "rgba(148, 163, 184, 0.45)" },
      name: "Away / missing",
      hoverinfo: "skip",
    });
  }

  return {
    title: `${year} daily temperatures (${unit})`,
    data: traces,
    layout: {
      height: 290,
      margin: { l: 8, r: 8, t: 16, b: 42 },
      legend: { orientation: "h", y: -0.22, x: 0 },
      yaxis: { title: null, gridcolor: "rgba(148,163,184,0.22)", automargin: true },
      xaxis: { tickformat: "%-d %b", gridcolor: "rgba(148,163,184,0.12)", automargin: true },
      shapes,
      hovermode: "closest",
    },
  };
}

export function buildCumulativeRainChart(yearRecs, omRainYear, rainCumNorm, year, { imperial = false } = {}) {
  const unit = rainUnit(imperial);
  const dec = imperial ? 2 : 0;
  const dates = yearRecs.map((r) => r.date);
  let sumG = 0;
  const cumG = yearRecs.map((r) => {
    sumG += r.p !== null && Number.isFinite(r.p) ? r.p : 0;
    return convertVal(sumG, "rain", imperial);
  });
  const traces = [];

  if (rainCumNorm && rainCumNorm.length) {
    const normDates = [];
    const normVals = [];
    for (let i = 0; i < Math.min(dates.length, 366); i += 1) {
      const doy = dayOfYear(dates[i]);
      const v = rainCumNorm[doy - 1];
      if (v !== null && v !== undefined) {
        normDates.push(dates[i]);
        normVals.push(convertVal(v, "rain", imperial));
      }
    }
    if (normDates.length) {
      traces.push({
        type: "scatter",
        x: normDates,
        y: normVals,
        mode: "lines",
        line: { color: "#94a3b8", width: 1.6, dash: "dot" },
        name: "1991–2020 normal",
        hovertemplate: `%{x|%d %b}<br>Normal: %{y:.${dec}f} ${unit}<extra></extra>`,
      });
    }
  }

  if (omRainYear && omRainYear.some((v) => v !== null)) {
    let sumOm = 0;
    const cumOm = omRainYear.map((v) => {
      sumOm += v !== null && Number.isFinite(v) ? v : 0;
      return convertVal(sumOm, "rain", imperial);
    });
    traces.push({
      type: "scatter",
      x: dates,
      y: cumOm,
      mode: "lines",
      line: { color: "#64748b", width: 1.4, dash: "dash" },
      name: "Open-Meteo Yatton",
      hovertemplate: `%{x|%d %b}<br>Open-Meteo: %{y:.${dec}f} ${unit}<extra></extra>`,
    });
  }

  traces.push({
    type: "scatter",
    x: dates,
    y: cumG,
    mode: "lines",
    line: { color: "#2563eb", width: 2.4 },
    name: `${year} local records`,
    hovertemplate: `%{x|%d %b %Y}<br>Cumulative: %{y:.${dec}f} ${unit}<extra></extra>`,
  });

  return {
    title: `${year} cumulative rainfall (${unit})`,
    data: traces,
    layout: {
      height: 275,
      margin: { l: 8, r: 8, t: 16, b: 38 },
      legend: { orientation: "h", y: -0.22, x: 0 },
      yaxis: { title: null, gridcolor: "rgba(148,163,184,0.22)", automargin: true },
      xaxis: { tickformat: "%-d %b", gridcolor: "rgba(148,163,184,0.12)", automargin: true },
      hovermode: "closest",
    },
  };
}

export function buildCalendarHeatmap(
  yearRecs,
  year,
  metric,
  meta,
  { imperial = false, fixedScale = false, scaleBounds = null, selectedDate = null } = {}
) {
  const spec = meta.local_metrics[metric];
  const unit = displayUnit(spec, imperial);
  const dec = displayDecimals(spec, imperial);
  const jan1 = new Date(Date.UTC(year, 0, 1));
  const jan1Mon = (jan1.getUTCDay() + 6) % 7;
  const firstMonday = new Date(Date.UTC(year, 0, 1 - jan1Mon));

  const recByDate = new Map(yearRecs.map((r) => [r.date, r]));
  const calDates = [];
  const weekCols = [];
  const dayRows = [];
  let cur = new Date(Date.UTC(year, 0, 1));
  while (cur.getUTCFullYear() === year) {
    const iso = `${year}-${String(cur.getUTCMonth() + 1).padStart(2, "0")}-${String(cur.getUTCDate()).padStart(2, "0")}`;
    const col = Math.floor((cur - firstMonday) / (7 * 86400000));
    const row = (cur.getUTCDay() + 6) % 7;
    calDates.push({ iso, month: cur.getUTCMonth() + 1, day: cur.getUTCDate(), weekday: row, col });
    weekCols.push(col);
    dayRows.push(row);
    cur = new Date(Date.UTC(year, cur.getUTCMonth(), cur.getUTCDate() + 1));
  }
  const nWeeks = Math.max(...weekCols) + 1;
  const z = Array.from({ length: 7 }, () => Array(nWeeks).fill(null));
  const text = Array.from({ length: 7 }, () => Array(nWeeks).fill(""));
  let selectedCoords = null;

  const colField = metric === "precip_mm" ? "p" : metric === "temp_max_c" ? "tx" : metric === "temp_min_c" ? "tn" : "tm";

  for (const cd of calDates) {
    const r = recByDate.get(cd.iso);
    if (!r) continue;
    if (selectedDate === cd.iso) selectedCoords = [cd.col, cd.weekday];
    const dateStr = `${WEEKDAY_NAMES[cd.weekday]} ${formatUkDateShort(cd.iso)}`;
    if (metric === "precip_mm" && r.isNotRec) {
      text[cd.weekday][cd.col] = `<b>${dateStr}</b><br>Rain gauge not yet recording`;
    } else if (metric === "precip_mm" && r.isTrace) {
      z[cd.weekday][cd.col] = 0;
      text[cd.weekday][cd.col] = `<b>${dateStr}</b><br>Rainfall: Trace`;
    } else if (r[colField] !== null && r[colField] !== undefined) {
      const v = convertVal(r[colField], spec.kind, imperial);
      if (v !== null) {
        z[cd.weekday][cd.col] = v;
        const extra = r.isRepeat ? "<br>Holiday repeat span" : "";
        text[cd.weekday][cd.col] = `<b>${dateStr}</b><br>${spec.label}: ${v.toFixed(dec)} ${unit}${extra}`;
      } else {
        text[cd.weekday][cd.col] = `<b>${dateStr}</b><br>No data`;
      }
    } else {
      text[cd.weekday][cd.col] = `<b>${dateStr}</b><br>No data`;
    }
  }

  const zMissing = Array.from({ length: 7 }, () => Array(nWeeks).fill(null));
  for (const cd of calDates) {
    if (z[cd.weekday][cd.col] === null) zMissing[cd.weekday][cd.col] = 1;
  }

  const monthPos = [];
  for (let m = 1; m <= 12; m += 1) {
    const cols = calDates.filter((c) => c.month === m).map((c) => c.col);
    monthPos.push(cols.reduce((a, b) => a + b, 0) / cols.length);
  }

  let zmin = null;
  let zmax = null;
  let colorbarTitle = unit;
  if (metric === "precip_mm") {
    zmin = 0;
    const rawCap = scaleBounds && scaleBounds[1] !== null ? scaleBounds[1] : 15;
    const cap = Math.max(convertVal(15, "rain", imperial), convertVal(rawCap, "rain", imperial));
    zmax = imperial ? Number(cap.toFixed(2)) : Math.round(cap);
    colorbarTitle = `${unit} (cap ${imperial ? zmax.toFixed(2) : zmax.toFixed(0)})`;
  } else if (fixedScale && scaleBounds && scaleBounds[0] !== null && scaleBounds[1] !== null) {
    zmin = convertVal(scaleBounds[0], spec.kind, imperial);
    zmax = convertVal(scaleBounds[1], spec.kind, imperial);
  }

  const xVals = Array.from({ length: nWeeks }, (_, i) => i);
  const traces = [];
  if (hasAnyFinite(zMissing)) {
    traces.push(missingHeatmapTrace(zMissing, xVals, WEEKDAY_NAMES, 1, 2, text));
  }
  const hmTrace = {
    type: "heatmap",
    z,
    x: xVals,
    y: WEEKDAY_NAMES,
    colorscale: metric === "precip_mm" ? meta.ui_rain_colorscale : spec.colorscale,
    text,
    hoverinfo: "text",
    hoverongaps: false,
    xgap: 1,
    ygap: 2,
    colorbar: {
      orientation: "h",
      x: 0.5,
      xanchor: "center",
      y: -0.14,
      yanchor: "top",
      len: 0.92,
      thickness: 12,
      title: { text: colorbarTitle, side: "top", font: { size: 11 } },
    },
  };
  if (zmin !== null) hmTrace.zmin = zmin;
  if (zmax !== null) hmTrace.zmax = zmax;
  traces.push(hmTrace);

  const shapes = [];
  if (selectedCoords) {
    const [cx, cy] = selectedCoords;
    shapes.push({
      type: "rect",
      x0: cx - 0.5,
      x1: cx + 0.5,
      y0: cy - 0.5,
      y1: cy + 0.5,
      line: { color: "#0f172a", width: 2 },
    });
  }

  return {
    title: `${year} daily calendar — ${spec.label} (${unit}) · Local records`,
    data: traces,
    layout: {
      height: 295,
      margin: { l: 8, r: 8, t: 24, b: 74 },
      shapes,
      xaxis: {
        tickmode: "array",
        tickvals: monthPos,
        ticktext: MONTH_SHORT,
        side: "top",
        showgrid: false,
        zeroline: false,
        automargin: true,
        range: [-0.55, nWeeks - 0.45],
      },
      yaxis: {
        type: "category",
        autorange: false,
        range: [6.55, -0.55],
        showticklabels: false,
        showgrid: false,
        zeroline: false,
        automargin: true,
      },
    },
  };
}

// ---------------------------------------------------------------------------
// Month & Day view charts
// ---------------------------------------------------------------------------

export function buildMonthTempChart(recs, awaySpans, { imperial = false } = {}) {
  const unit = tempUnit(imperial);
  const dates = recs.map((r) => r.date);
  const hiHover = recs.map((r) =>
    r.isTmaxMod
      ? `%{x|%-d %b}: %{y:.1f} ${unit} (modelled away span)<extra></extra>`
      : `%{x|%-d %b}: %{y:.1f} ${unit}<extra></extra>`
  );
  const loHover = recs.map((r) =>
    r.isTminMod
      ? `%{x|%-d %b}: %{y:.1f} ${unit} (modelled away span)<extra></extra>`
      : `%{x|%-d %b}: %{y:.1f} ${unit}<extra></extra>`
  );
  const traces = [
    {
      type: "scatter",
      x: dates,
      y: recs.map((r) => convertVal(r.tx, "temp", imperial)),
      mode: "lines+markers",
      name: `Max (${unit})`,
      line: { color: "#dc2626" },
      hovertemplate: hiHover,
    },
    {
      type: "scatter",
      x: dates,
      y: recs.map((r) => convertVal(r.tn, "temp", imperial)),
      mode: "lines+markers",
      name: `Min (${unit})`,
      line: { color: "#2563eb" },
      hovertemplate: loHover,
    },
  ];
  const minDate = dates.length ? dates[0] : null;
  const maxDate = dates.length ? dates[dates.length - 1] : null;
  const shapes = awaySpans
    .map((sp) => {
      const start = minDate && sp.start_date < minDate ? minDate : sp.start_date;
      const end = maxDate && sp.end_date > maxDate ? maxDate : sp.end_date;
      if (start > end) return null;
      return {
        type: "rect",
        x0: `${start}T00:00:00`,
        x1: `${addDaysIso(end, 1)}T00:00:00`,
        y0: 0,
        y1: 1,
        xref: "x",
        yref: "paper",
        fillcolor: "rgba(148, 163, 184, 0.22)",
        line: { width: 0 },
      };
    })
    .filter(Boolean);
  if (awaySpans.length) {
    traces.push({
      type: "scatter",
      x: [null],
      y: [null],
      mode: "markers",
      marker: { symbol: "square", size: 10, color: "rgba(148, 163, 184, 0.45)" },
      name: "Away / missing",
      hoverinfo: "skip",
    });
  }
  return {
    title: `Daily temperatures (${unit})`,
    data: traces,
    layout: {
      height: 265,
      margin: { l: 8, r: 8, t: 16, b: 34 },
      legend: { orientation: "h", y: -0.25, x: 0 },
      yaxis: { title: null, automargin: true },
      xaxis: { tickformat: "%-d %b", automargin: true },
      shapes,
      hovermode: "closest",
    },
  };
}

export function buildMonthRainChart(recs, { imperial = false } = {}) {
  const unit = rainUnit(imperial);
  const rVals = recs.map((r) => (r.p !== null && Number.isFinite(r.p) ? convertVal(r.p, "rain", imperial) : 0));
  const colors = recs.map((r) => (r.isTrace ? "#94a3b8" : "#2563eb"));
  const hover = recs.map((r) =>
    r.isPrecipMod
      ? `%{x|%-d %b}: %{y:.2f} ${unit} (modelled away span)<extra></extra>`
      : `%{x|%-d %b}: %{y:.2f} ${unit}<extra></extra>`
  );
  const traces = [
    {
      type: "bar",
      x: recs.map((r) => r.date),
      y: rVals,
      marker: { color: colors },
      name: `Rainfall (${unit})`,
      hovertemplate: hover,
    },
  ];
  const traceRows = recs.filter((r) => r.isTrace && !r.isNotRec);
  if (traceRows.length) {
    traces.push({
      type: "scatter",
      x: traceRows.map((r) => r.date),
      y: traceRows.map(() => 0),
      mode: "markers",
      marker: { symbol: "triangle-up", size: 7, color: "#64748b" },
      name: "Trace",
      hovertemplate: "%{x|%d %b %Y}: Trace rainfall<extra></extra>",
    });
  }
  return {
    title: `Daily rainfall (${unit})`,
    data: traces,
    layout: {
      height: 235,
      margin: { l: 8, r: 8, t: 16, b: 34 },
      legend: { orientation: "h", y: -0.28, x: 0 },
      yaxis: { title: null, range: dailyRainYRange(rVals, imperial), automargin: true },
      xaxis: { tickformat: "%-d %b", automargin: true },
      hovermode: "closest",
    },
  };
}

export function buildDayWindowChart(recs, selDate, { imperial = false } = {}) {
  const unit = tempUnit(imperial);
  return {
    title: `Surrounding ±14 days (${unit})`,
    data: [
      {
        type: "scatter",
        x: recs.map((r) => r.date),
        y: recs.map((r) => convertVal(r.tx, "temp", imperial)),
        mode: "lines+markers",
        name: `Max (${unit})`,
        line: { color: "#dc2626" },
        hovertemplate: `%{x|%d %b %Y}<br>Max: %{y:.1f} ${unit}<extra></extra>`,
      },
      {
        type: "scatter",
        x: recs.map((r) => r.date),
        y: recs.map((r) => convertVal(r.tn, "temp", imperial)),
        mode: "lines+markers",
        name: `Min (${unit})`,
        line: { color: "#2563eb" },
        hovertemplate: `%{x|%d %b %Y}<br>Min: %{y:.1f} ${unit}<extra></extra>`,
      },
    ],
    layout: {
      height: 250,
      margin: { l: 8, r: 8, t: 16, b: 34 },
      legend: { orientation: "h", y: -0.25, x: 0 },
      yaxis: { title: null, automargin: true },
      xaxis: { tickformat: "%-d %b", automargin: true },
      shapes: [
        {
          type: "line",
          x0: selDate,
          x1: selDate,
          y0: 0,
          y1: 1,
          xref: "x",
          yref: "paper",
          line: { width: 1.5, dash: "dash", color: "#0f172a" },
        },
      ],
      hovermode: "closest",
    },
  };
}

export function buildOtdTempChart(cohort, month, day, { imperial = false } = {}) {
  const unit = tempUnit(imperial);
  return {
    title: `${formatDayMonth(month, day)} across all years (${unit})`,
    data: [
      {
        type: "bar",
        x: cohort.map((c) => c.year),
        y: cohort.map((c) => convertVal(c.rec.tx, "temp", imperial)),
        name: `Max (${unit})`,
        marker: { color: "#ef4444" },
        hovertemplate: `%{x}<br>Max: %{y:.1f} ${unit}<extra></extra>`,
      },
      {
        type: "scatter",
        x: cohort.map((c) => c.year),
        y: cohort.map((c) => convertVal(c.rec.tn, "temp", imperial)),
        mode: "lines+markers",
        name: `Min (${unit})`,
        line: { color: "#2563eb" },
        hovertemplate: `%{x}<br>Min: %{y:.1f} ${unit}<extra></extra>`,
      },
    ],
    layout: {
      height: 295,
      margin: { l: 8, r: 8, t: 16, b: 34 },
      legend: { orientation: "h", y: -0.22, x: 0 },
      yaxis: { title: null, automargin: true },
      xaxis: { automargin: true },
      hovermode: "closest",
    },
  };
}

export function buildOtdRainChart(cohort, month, day, years, { imperial = false } = {}) {
  const unit = rainUnit(imperial);
  const dec = imperial ? 2 : 1;
  const byYr = new Map(cohort.map((c) => [c.year, c.rec]));
  const barX = [];
  const barY = [];
  const traceX = [];
  const missingX = [];
  for (const yr of years) {
    const r = byYr.get(yr);
    if (!r || r.isNotRec) {
      missingX.push(yr);
    } else if (r.isTrace) {
      traceX.push(yr);
    } else if (r.p !== null && Number.isFinite(r.p)) {
      barX.push(yr);
      barY.push(convertVal(r.p, "rain", imperial));
    } else {
      missingX.push(yr);
    }
  }
  const shapes = missingX.map((yr) => ({
    type: "rect",
    x0: yr - 0.4,
    x1: yr + 0.4,
    y0: 0,
    y1: 1,
    xref: "x",
    yref: "paper",
    fillcolor: "rgba(148, 163, 184, 0.24)",
    line: { width: 0 },
  }));
  const traces = [];
  if (barX.length) {
    traces.push({
      type: "bar",
      x: barX,
      y: barY,
      marker: { color: "#2563eb" },
      name: `Rainfall (${unit})`,
      hovertemplate: `%{x}: %{y:.${dec}f} ${unit}<extra></extra>`,
    });
  }
  if (traceX.length) {
    traces.push({
      type: "scatter",
      x: traceX,
      y: traceX.map(() => 0),
      mode: "markers",
      marker: { symbol: "triangle-up", size: 7, color: "#64748b" },
      name: "Trace",
      hovertemplate: "%{x}: Trace rainfall<extra></extra>",
    });
  }
  if (missingX.length) {
    traces.push({
      type: "scatter",
      x: [null],
      y: [null],
      mode: "markers",
      marker: { symbol: "square", size: 10, color: "rgba(148, 163, 184, 0.45)" },
      name: "Away / missing",
      hoverinfo: "skip",
    });
  }
  const xaxis = { automargin: true };
  if (years.length) xaxis.range = [Math.min(...years) - 0.6, Math.max(...years) + 0.6];

  return {
    title: `${formatDayMonth(month, day)} rainfall across all years (${unit})`,
    data: traces,
    layout: {
      height: 245,
      margin: { l: 8, r: 8, t: 16, b: 38 },
      legend: { orientation: "h", y: -0.25, x: 0 },
      yaxis: { title: null, range: dailyRainYRange(barY, imperial), automargin: true },
      xaxis,
      shapes,
      hovermode: "closest",
    },
  };
}

// ---------------------------------------------------------------------------
// Year x Month Heatmap (Heatmaps view)
// ---------------------------------------------------------------------------

export function buildMonthByYearHeatmap(years, rawZ, title, unit, colorscale, decimals, kind, imperial) {
  const z = rawZ.map((row) => row.map((v) => convertVal(v, kind, imperial)));
  const hover = years.map((y, yi) =>
    MONTH_LONG.map((mName, mi) => {
      const v = z[yi][mi];
      if (v !== null && Number.isFinite(v)) {
        return `<b>${escapeText(mName)} ${y}</b><br>${v.toFixed(decimals)} ${escapeText(unit)}`;
      }
      return `<b>${escapeText(mName)} ${y}</b><br>Incomplete or unavailable`;
    })
  );
  const yYears = years.map(String);
  const zMissing = z.map((row) => row.map((v) => (v !== null && Number.isFinite(v) ? null : 1)));
  const traces = [];
  if (hasAnyFinite(zMissing)) {
    traces.push(missingHeatmapTrace(zMissing, MONTH_SHORT, yYears, 1, 1, hover));
  }
  traces.push({
    type: "heatmap",
    z,
    x: MONTH_SHORT,
    y: yYears,
    colorscale,
    text: hover,
    hoverinfo: "text",
    hoverongaps: false,
    xgap: 1,
    ygap: 1,
    colorbar: {
      orientation: "h",
      x: 0.5,
      xanchor: "center",
      y: -0.05,
      yanchor: "top",
      len: 0.92,
      thickness: 12,
      title: { text: unit, side: "top", font: { size: 11 } },
    },
  });
  const height = Math.max(360, Math.min(920, 128 + years.length * 16));
  return {
    title,
    data: traces,
    layout: {
      height,
      margin: { l: 8, r: 8, t: 24, b: 74 },
      xaxis: { type: "category", side: "top", automargin: true, range: [-0.5, MONTH_SHORT.length - 0.5] },
      yaxis: { type: "category", autorange: false, range: [yYears.length - 0.5, -0.5], automargin: true },
    },
  };
}
