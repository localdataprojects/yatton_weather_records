// Data loader, unit/date formatting, rank lookups, and overlay helpers.

const _cache = new Map();
let _modMapCache = null;

export async function loadJson(name) {
  if (!_cache.has(name)) {
    const p = fetch(`./data/${name}.json`)
      .then((res) => {
        if (!res.ok) {
          throw new Error(`Could not load ./data/${name}.json (HTTP ${res.status})`);
        }
        return res.json();
      })
      .catch((err) => {
        _cache.delete(name);
        throw err;
      });
    _cache.set(name, p);
  }
  return _cache.get(name);
}

export async function ensureDatasets(names) {
  const entries = await Promise.all(names.map(async (n) => [n, await loadJson(n)]));
  return Object.fromEntries(entries);
}

// Date utilities (UTC-safe to avoid DST off-by-one bugs).
export function parseIsoDate(iso) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

export function dateToIso(dt) {
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const d = String(dt.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function isoToIdx(iso, d0Iso) {
  return Math.round((parseIsoDate(iso) - parseIsoDate(d0Iso)) / 86400000);
}

export function idxToIso(idx, d0Iso) {
  const dt = parseIsoDate(d0Iso);
  dt.setUTCDate(dt.getUTCDate() + idx);
  return dateToIso(dt);
}

export function addDaysIso(iso, deltaDays) {
  const dt = parseIsoDate(iso);
  dt.setUTCDate(dt.getUTCDate() + deltaDays);
  return dateToIso(dt);
}

export function isLeapYear(year) {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

export function daysInMonth(year, month) {
  if (month === 2) return isLeapYear(year) ? 29 : 28;
  return [4, 6, 9, 11].includes(month) ? 30 : 31;
}

export function dayOfYear(iso) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const start = Date.UTC(y, 0, 1);
  return Math.round((Date.UTC(y, m - 1, d) - start) / 86400000) + 1;
}

export function dateParts(iso) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return { y, m, d };
}

export const MONTH_LONG = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
export const MONTH_SHORT = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];
export const WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function formatCount(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const n = Math.round(Number(value));
  return Math.abs(n) >= 10000 ? n.toLocaleString("en-GB") : String(n);
}

export function formatUkDate(iso) {
  const { y, m, d } = dateParts(iso);
  return `${d} ${MONTH_LONG[m - 1]} ${y}`;
}

export function formatUkDateShort(iso) {
  const { y, m, d } = dateParts(iso);
  return `${d} ${MONTH_SHORT[m - 1]} ${y}`;
}

export function formatDayMonth(month, day, shortMonth = false) {
  return `${day} ${(shortMonth ? MONTH_SHORT : MONTH_LONG)[month - 1]}`;
}

export function ordinal(n) {
  const v = Math.abs(Math.trunc(n));
  const mod100 = v % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${n}th`;
  const last = v % 10;
  if (last === 1) return `${n}st`;
  if (last === 2) return `${n}nd`;
  if (last === 3) return `${n}rd`;
  return `${n}th`;
}

// Unit conversion and formatting.
export function cToF(c) {
  return (c * 9) / 5 + 32;
}

export function deltaCToF(dc) {
  return (dc * 9) / 5;
}

export function mmToIn(mm) {
  return mm / 25.4;
}

export function convertVal(val, kind, imperial) {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return null;
  const v = Number(val);
  if (!imperial) return v;
  if (kind === "temp") return cToF(v);
  if (kind === "rain") return mmToIn(v);
  return v;
}

export function tempUnit(imperial) {
  return imperial ? "°F" : "°C";
}

export function rainUnit(imperial) {
  return imperial ? "in" : "mm";
}

export function formatTemp(valC, imperial, { signed = false, decimals = 1 } = {}) {
  if (valC === null || valC === undefined || !Number.isFinite(Number(valC))) return "—";
  let v = Number(valC);
  if (imperial) v = signed ? deltaCToF(v) : cToF(v);
  const fixed = v.toFixed(decimals);
  const sign = signed && v > 0 ? "+" : "";
  return `${sign}${fixed} ${tempUnit(imperial)}`;
}

export function formatRain(valMm, imperial, { signed = false, decimals = null } = {}) {
  if (valMm === null || valMm === undefined || !Number.isFinite(Number(valMm))) return "—";
  let v = Number(valMm);
  if (imperial) v = mmToIn(v);
  const dec = decimals !== null ? decimals : imperial ? 2 : 1;
  const fixed = v.toFixed(dec);
  const sign = signed && v > 0 ? "+" : "";
  return `${sign}${fixed} ${rainUnit(imperial)}`;
}

export function displayUnit(spec, imperial) {
  if (spec.kind === "temp") return tempUnit(imperial);
  if (spec.kind === "rain") return rainUnit(imperial);
  return String(spec.unit);
}

export function displayDecimals(spec, imperial) {
  if (spec.kind === "rain" && imperial) return 2;
  return Number(spec.decimals);
}

// Homogenisation window overlap check.
export function overlapsHomogWindow(startIso, endIso, meta) {
  if (!meta.has_homog_data || !meta.homog_window) return false;
  const [hStart, hEnd] = meta.homog_window;
  return startIso <= hEnd && endIso >= hStart;
}

// Leap-year safe On this day navigation.
export function stepOtdDay(month, day, deltaDays) {
  const maxD = month === 2 ? 29 : [4, 6, 9, 11].includes(month) ? 30 : 31;
  const safeD = Math.min(Math.max(1, day), maxD);
  const anchor = Date.UTC(2000, month - 1, safeD);
  const start = Date.UTC(2000, 0, 1);
  const idx = Math.round((anchor - start) / 86400000);
  const wrapped = ((idx + deltaDays) % 366 + 366) % 366;
  const dt = new Date(start + wrapped * 86400000);
  return { month: dt.getUTCMonth() + 1, day: dt.getUTCDate() };
}

export function resolveOtdTarget(todayDate, minIso, maxIso) {
  const maxP = dateParts(maxIso);
  let y = maxP.y;
  let m = todayDate.getMonth() + 1;
  let d = todayDate.getDate();
  if (m === 2 && d === 29 && !isLeapYear(y)) {
    m = 3;
    d = 1;
  }
  let cand = `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  if (cand > maxIso) {
    y -= 1;
    if (m === 2 && d === 29 && !isLeapYear(y)) {
      m = 3;
      d = 1;
    }
    cand = `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }
  if (cand < minIso) return minIso;
  if (cand > maxIso) return maxIso;
  return cand;
}

export function comparisonMonthDay(iso) {
  const { m, d } = dateParts(iso);
  if (m === 2 && d === 29) return { cm: 3, cd: 1, isLeapFallback: true };
  return { cm: m, cd: d, isLeapFallback: false };
}

// Away span lookup.
export function getAwaySpanForDate(iso, meta) {
  const spans = meta.away_spans || [];
  for (const [start, end, days] of spans) {
    if (iso >= start && iso <= end) {
      return { start_date: start, end_date: end, days };
    }
  }
  return null;
}

export function getAwaySpansInRange(startIso, endIso, meta) {
  return (meta.away_spans || [])
    .filter(([s, e]) => s <= endIso && e >= startIso)
    .map(([start_date, end_date, days]) => ({ start_date, end_date, days }));
}

// Daily record overlay (observed + optional modelled away spans + optional homogenised lows).
function getModMap(dailyMod) {
  if (!dailyMod) return null;
  if (_modMapCache && _modMapCache._src === dailyMod) return _modMapCache.map;
  const map = new Map();
  for (const row of dailyMod.rows || []) {
    map.set(row[0], row);
  }
  _modMapCache = { _src: dailyMod, map };
  return map;
}

export function getDayRecord(idx, core, dailyMod, { useMod = false, useHomog = false } = {}) {
  if (!core || idx < 0 || idx >= core.n) return null;
  const f = core.f[idx];
  const rec = {
    idx,
    date: idxToIso(idx, core.d0),
    tx: core.tx[idx],
    tn: core.tn[idx],
    tm: core.tm[idx],
    p: core.p[idx],
    isTrace: (f & 1) !== 0,
    isRepeat: (f & 2) !== 0,
    isNotRec: (f & 4) !== 0,
    isSwapped: (f & 8) !== 0,
    isOmitted: (f & 16) !== 0,
    isOverride: (f & 32) !== 0,
    isModelled: false,
    isTmaxMod: false,
    isTminMod: false,
    isPrecipMod: false,
    tmaxMethod: "",
    tminMethod: "",
    precipMethod: "",
  };
  if (useHomog && core.tn_h) {
    if (core.tn_h[idx] !== null && core.tn_h[idx] !== undefined) rec.tn = core.tn_h[idx];
    if (core.tm_h && core.tm_h[idx] !== null && core.tm_h[idx] !== undefined) rec.tm = core.tm_h[idx];
  }
  if (useMod && dailyMod) {
    const mRow = getModMap(dailyMod).get(idx);
    if (mRow) {
      const [, mtx, mtn, mtm, mp, mf, mtnH, mtmH, methods] = mRow;
      rec.tx = mtx;
      rec.tn = useHomog && mtnH !== null && mtnH !== undefined ? mtnH : mtn;
      rec.tm = useHomog && mtmH !== null && mtmH !== undefined ? mtmH : mtm;
      rec.p = mp;
      rec.isTrace = (mf & 1) !== 0;
      rec.isModelled = (mf & 2) !== 0;
      rec.isTmaxMod = (mf & 4) !== 0;
      rec.isTminMod = (mf & 8) !== 0;
      rec.isPrecipMod = (mf & 16) !== 0;
      const vocab = dailyMod.method_vocab || [];
      rec.tmaxMethod = vocab[methods[0]] || "";
      rec.tminMethod = vocab[methods[1]] || "";
      rec.precipMethod = vocab[methods[2]] || "";
    }
  }
  return rec;
}

// Quirk notices matching record_context.get_day_quirk_notices.
export function getDayQuirkNotices(rec, awaySpan, useMod) {
  const notices = [];
  if (awaySpan) {
    const spanTxt = `${formatUkDateShort(awaySpan.start_date)} to ${formatUkDateShort(awaySpan.end_date)} (${awaySpan.days} days)`;
    if (useMod && awaySpan.days > 1) {
      const parts = [];
      if (rec.isTmaxMod) parts.push(`Max temp: ${rec.tmaxMethod}.`);
      if (rec.isTminMod) parts.push(`Min temp: ${rec.tminMethod}.`);
      if (rec.isPrecipMod) parts.push(`Rainfall: ${rec.precipMethod}.`);
      if (!parts.length) parts.push("No temperature placed on this non-peak day (left blank).");
      notices.push({
        title: "Modelled away span",
        body: `This day falls inside an away span: ${spanTxt}. ${parts.join(" ")} Placed temperatures are included in daily views and extremes, but excluded from monthly and annual averages. Modelled rainfall is included in wettest-day rankings and biggest storms.`,
      });
    } else {
      notices.push({
        title: "Away span",
        body: `This day falls inside a holiday repeat span: ${spanTxt}. The combined max/min reading covers the whole span and is excluded from single-day temperature averages and top-10 records.`,
      });
    }
  }
  if (rec.isOverride) {
    notices.push({
      title: "Approved source typo correction",
      body: "This date uses an approved pipeline override for its processed metric value or trace flag; the original spreadsheet entry is preserved verbatim in the raw audit columns.",
    });
  }
  if (rec.isSwapped) {
    notices.push({
      title: "Swapped max/min entry",
      body: "The original spreadsheet entry recorded a maximum lower than the minimum. It is kept verbatim here and excluded from single-day temperature record rankings.",
    });
  }
  if (rec.isOmitted) {
    notices.push({
      title: "Missing garden record",
      body: "No source workbook row exists for this date. Open-Meteo Yatton readings are shown below for context.",
    });
  }
  if (rec.isNotRec) {
    notices.push({
      title: "Rain gauge not yet recording",
      body: "The copper rain gauge began recording in October 1981. July to September 1981 are excluded from rainfall totals, records, and dry spells.",
    });
  }
  if (rec.isTrace && !rec.isNotRec) {
    notices.push({
      title: "Trace rainfall",
      body: "Recorded as Trace (too small to measure numerically, not zero).",
    });
  }
  return notices;
}

// Rank calculations over Python-exported sorted [values, counts] histograms.
export function histRankValue(val, hist, extraVal = null) {
  const [vals, counts] = hist || [[], []];
  let n = 0;
  let less = 0;
  let greater = 0;
  for (let i = 0; i < vals.length; i += 1) {
    const v = vals[i];
    const c = counts[i];
    n += c;
    if (val !== null && val !== undefined && Number.isFinite(val)) {
      if (v < val - 1e-9) less += c;
      else if (v > val + 1e-9) greater += c;
    }
  }
  if (extraVal !== null && extraVal !== undefined && Number.isFinite(extraVal)) {
    n += 1;
    if (val !== null && val !== undefined && Number.isFinite(val)) {
      if (extraVal < val - 1e-9) less += 1;
      else if (extraVal > val + 1e-9) greater += 1;
    }
  }
  if (val === null || val === undefined || !Number.isFinite(val) || n === 0) {
    return { n, rank_high: null, rank_low: null };
  }
  return { n, rank_high: 1 + greater, rank_low: 1 + less };
}

export function pickCloserExtreme(rHi, rLo, highAdj, lowAdj) {
  if (rLo < rHi) return [lowAdj, rLo];
  return [highAdj, rHi];
}

export function formatRankPercent(rank, total) {
  if (total <= 0 || rank <= 0) return "";
  const pct = (rank / total) * 100;
  if (pct < 1.0) return "< 1%";
  return `${Math.min(100, Math.round(pct))}%`;
}

export function computeDayRanks(rec, dayStats, useMod) {
  const modeKey = useMod ? "mod" : "obs";
  const pools = dayStats.rank_pools[modeKey];
  const { m } = dateParts(rec.date);
  const { cm, cd, isLeapFallback } = comparisonMonthDay(rec.date);
  const dateKey = `${String(cm).padStart(2, "0")}-${String(cd).padStart(2, "0")}`;
  const out = {};

  for (const [col, val, modFlag] of [
    ["temp_max_c", rec.tx, rec.isTmaxMod],
    ["temp_min_c", rec.tn, rec.isTminMod],
  ]) {
    const ok = !rec.isSwapped && (!rec.isRepeat || (useMod && modFlag)) && val !== null;
    const v = ok ? val : null;
    out[col] = {
      date: histRankValue(v, pools[col][dateKey], isLeapFallback ? v : null),
      month: histRankValue(v, pools[col][`m${m}`]),
      all_time: histRankValue(v, pools[col].all),
    };
  }
  const pOk = !rec.isNotRec && (!rec.isRepeat || (useMod && rec.isPrecipMod)) && (useMod || !rec.isPrecipMod) && rec.p !== null;
  const pv = pOk ? rec.p : null;
  out.precip_mm = {
    date: histRankValue(pv, pools.precip_mm[dateKey], isLeapFallback ? pv : null),
    month: histRankValue(pv, pools.precip_mm[`m${m}`]),
    all_time: histRankValue(pv, pools.precip_mm.all),
  };
  return out;
}

export function homogChartNote(imperial, { kind = "temps", useMod = false, overlay = false } = {}) {
  const avgShift = imperial ? "−3.0 °F" : "−1.7 °C";
  const tail = overlay ? "; Open-Meteo is unchanged." : ".";
  if (kind === "frost") {
    const thresh = imperial ? "32 °F" : "0 °C";
    return `Frost days count nights at or below ${thresh} after adjusting minimum temperatures from 10 December 1983 to 31 December 2004 (by around ${avgShift} on average) to match the cooler spot used since 2005; earlier readings (1981–1983) are left unchanged${tail}`;
  }
  if (kind === "frost_heatmap") {
    const thresh = imperial ? "32 °F" : "0 °C";
    return `Monthly frost-day totals count nights at or below ${thresh} after adjusting minimum temperatures from 10 December 1983 to 31 December 2004 (by around ${avgShift} on average) to match the cooler spot used since 2005; earlier readings (1981–1983) are left unchanged${tail}`;
  }
  if (kind === "midrange_heatmap") {
    return `Monthly midrange averages use minimum temperatures adjusted from 10 December 1983 to 31 December 2004 (by around ${avgShift} on average) to match the cooler spot used since 2005; earlier readings (1981–1983) are left unchanged${tail}`;
  }
  if (kind === "records") {
    return `Warm and Cold record counts are based on minimum temperatures adjusted from 10 December 1983 to 31 December 2004 (by around ${avgShift} on average) to match the cooler spot used since 2005; earlier readings (1981–1983) are left unchanged${tail}`;
  }
  if (kind === "heatmap") {
    const prefix = useMod
      ? "Single-day monthly lows include placed away-span peaks and adjust minimum temperatures"
      : "Single-day monthly lows exclude holiday spans and adjust minimum temperatures";
    return `${prefix} from 10 December 1983 to 31 December 2004 (by around ${avgShift} on average) to match the cooler spot used since 2005; earlier readings (1981–1983) are left unchanged${tail}`;
  }
  return `Minimum temperatures from 10 December 1983 to 31 December 2004 are adjusted (by around ${avgShift} on average) to match the cooler spot used since 2005; earlier readings (1981–1983) are left unchanged${tail}`;
}
