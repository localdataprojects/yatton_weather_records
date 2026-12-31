# Annex 3: record-breaking weather trends methodology

*Overview: [General user guide](00_general_user_guide.md)*

Date documented: 2026-12-30 (30 December 2026)

## Plain English summary

This document explains how the **Record-breaking weather** section in the Yatton weather explorer Trends view measures whether warm, cold, wet, and dry records are being broken more often or less often than expected in an unchanging climate.

In a steady climate, breaking a long-standing weather record gets harder every year simply because there are more previous years to beat (a 1-in-2 chance in year 2, a 1-in-10 chance in year 10, and a 1-in-45 chance in year 45). To make early and late decades fairly comparable, each strict new record is multiplied by the number of qualifying years seen so far for that slot (`× n`). That puts everything onto a **Record-Breaking Index** where **`1.0×`** means the exact rate expected by chance in an unchanging climate: values above `1.0×` mean records are falling faster than expected, and values below `1.0×` mean they are falling more slowly.

The method is inspired by the record-counting idea in the legacy `weather trend.xls` workbook, but it is calculated strictly from the app's clean deliverable datasets in `data/local/` and `data/open_meteo/`, with full quality-control exclusions and apples-to-apples Open-Meteo comparisons.

---

## 1. Implementation and test references

- **Pure analytics module:** `scripts/record_trends.py` (no Streamlit or Plotly imports)
- **Trends view integration and chart builders:** `scripts/app.py` (`build_record_index_chart()`, `build_record_decade_table_html()`, and `_render_trends()`)
- **Automated tests:** `tests/test_record_trends.py`
- **Source datasets consumed at runtime (read-only):**
  - Local observed-only daily: `data/local/local_daily.csv`
  - Local monthly completeness gates and means: `data/local/local_monthly.csv`
  - Open-Meteo reference daily: `data/open_meteo/yatton.csv`

---

## 2. Blocks and record slots tracked

Each calendar year provides up to **13 qualifying blocks**:
- Blocks `1` to `12`: calendar months January to December
- Block `0`: the complete calendar year

Within each qualifying block, **11 individual record slots** are tracked (up to `13 × 11 = 143` slots in total):

| Category | Slots per block | Direction | Slot key | Definition |
| :--- | :---: | :---: | :--- | :--- |
| **Warm** | 4 | `>` (max) | `warm_day_max` | Highest single-day max temperature |
| **Warm** | | `>` (max) | `warm_day_min` | Highest single-day min temperature |
| **Warm** | | `>` (max) | `warm_block_max_mean` | Warmest block mean daily max |
| **Warm** | | `>` (max) | `warm_block_mid_mean` | Warmest block mean midrange `(max + min) / 2` |
| **Cold** | 4 | `<` (min) | `cold_day_min` | Lowest single-day min temperature |
| **Cold** | | `<` (min) | `cold_day_max` | Lowest single-day max temperature |
| **Cold** | | `<` (min) | `cold_block_min_mean` | Coldest block mean daily min |
| **Cold** | | `<` (min) | `cold_block_mid_mean` | Coldest block mean midrange `(max + min) / 2` |
| **Wet** | 2 | `>` (max) | `wet_block_total` | Highest block rainfall total |
| **Wet** | | `>` (max) | `wet_day_max` | Wettest single day (single-day QC-passed only) |
| **Dry** | 1 | `<` (min) | `dry_block_total` | Lowest block rainfall total |

Notice that Warm and Cold are exact mirrors of each other (4 slots each), while Wet has 2 slots and Dry has 1 slot (a single-day "driest day" slot is meaningless because dry days are `0.0 mm`).

---

## 3. Data-quality gates and apples-to-apples comparability

### 3.1 Local records (`compute_local_record_trends`)

- **Observed-only (`Fill gaps` isolation):** counts always come from Layer 1 observed readings (`data/local/local_daily.csv`), passed explicitly via `observed_daily=daily` from `main()` in `scripts/app.py`. As a second safeguard, `record_trends._ensure_observed_only_df()` drops any row where `is_imputed` is true. Bias-adjusted Open-Meteo gap-fill values can never manufacture a local garden record. When the global `Fill gaps` toggle is enabled, the UI displays a one-line caption confirming this.
- **Single-day temperature validity:** reuses `record_context.single_day_valid_temp_mask(df, use_gap_fill=False)`, which excludes `is_repeat` holiday-span rows and `temp_swapped` rows (`temp_max_c < temp_min_c`).
- **Single-day rainfall validity (`wet_day_max`):** excludes rows with `is_precip_not_recorded == True`, months in `precip_not_recorded_months` (`1981-07`, `1981-08`, `1981-09`), `is_repeat == True`, `qc_flag` containing `accumulated_precip_suspect`, and any `is_imputed == True` row.
- **Monthly completeness gates:** reuses `passes_temp_gate` (temperature slots) and `passes_precip_gate` (rainfall slots) from `data/local/local_monthly.csv`, with `1981-07` to `1981-09` explicitly excluded from rainfall because rain-gauge recording began on 5 October 1981. Monthly means (`temp_max_mean_c`, `temp_min_mean_c`, `temp_midrange_mean_c`) and totals (`precip_sum_mm`) are taken directly from passing rows of `local_monthly.csv` (with a fallback to qualifying daily rows if absent).
- **Annual completeness gates (block `0`):** mirrors `record_context.compute_annual_summary(..., use_gap_fill=False)`:
  - `expected_days = 366` for leap years, else `365`
  - `is_complete_year = len(year_rows) >= expected_days - 2`
  - Temperature annual block qualifies when `is_complete_year` and at least `10` months pass `passes_temp_gate`
  - Rainfall annual block qualifies when `is_complete_year` and all `12` months pass `passes_precip_gate`
  - Note: `1981` (started July; rain started October) and `2026` (ends 18 December, `352` days) do not qualify for block `0`, though their complete individual months still qualify.

### 3.2 Open-Meteo reference (`compute_open_meteo_record_trends`)

- **Archive-span clipping:** clipped strictly to `1981–2026` (never `1980`), matching the local archive span.
- **Midrange formula:** computed explicitly as `(temp_max_c + temp_min_c) / 2.0`. The reanalysis 24-hour mean (`temp_mean_c`) is deliberately **not** used so temperature comparisons against local midrange remain apples-to-apples.
- **Matching rainfall exclusion:** the same `1981-07` to `1981-09` exclusion is applied to Open-Meteo rainfall before checking completeness and computing block metrics.
- **Completeness gates:** a calendar month qualifies when all days in the month are present with finite `temp_max_c` and `temp_min_c` (for temperature) or finite `precip_mm` outside `1981-07` to `1981-09` (for rainfall). Block `0` uses the same `is_complete_year`, `>= 10` temperature months, and `== 12` rainfall months rules as Local records. (Open-Meteo ends 22 December 2026, so December 2026 and full-year 2026 are likewise excluded.)

---

## 4. Exact stationary-climate compensation (`× n_s`)

For each individual slot $s$ (for example, "July warmest single-day max" or "Annual wettest total"), iterate chronologically across years $y$:

1. **Count qualifying observations:** maintain $n_s(y)$ equal to the number of qualifying observations of slot $s$ up to and including year $y$. Missing or non-qualifying years do **not** increment $n_s$ and do not contribute to active slots.
2. **Exclude the first qualifying year ($n_s = 1$):** the first valid observation establishes the starting benchmark with probability `1.0` and carries no trend signal. It is excluded from both numerator and denominator.
3. **Strict new records only ($n_s \ge 2$):**
   - For `"max"` slots (Warm and Wet): a new record is awarded only if $v > b + \varepsilon$
   - For `"min"` slots (Cold and Dry): a new record is awarded only if $v < b - \varepsilon$
   - Ties (`==`) are **not** counted, because whole-degree °F rounding in the local archive creates artificial ties in later decades. A tiny float guard ($\varepsilon = 10^{-9}$) prevents IEEE 754 rounding noise without swallowing real differences.
   - Compensated score $= n_s(y)$ if a strict new record is set, else `0`. Under an independent, identically distributed (unchanging) climate, $P(\text{strict new record}) = 1 / n_s(y)$, so the expected score per active slot is exactly $n_s \times (1 / n_s) = 1.0$.
4. **Annual aggregation by category $c \in \{\text{warm}, \text{cold}, \text{wet}, \text{dry}\}$:**
   - `raw_records`: count of strict new records in category $c$ in year $y$
   - `active_slots`: count of qualifying slots in category $c$ with $n_s(y) \ge 2$
   - `compensated_score`: sum of $n_s(y)$ over strict new records in category $c$ in year $y$
   - `annual_index`: `compensated_score / active_slots` when `active_slots > 0`, else `NaN` (no division by zero)
5. **10-year trailing rolling index (slot-weighted pooling):**
   - For each year $y$ where **all 10 consecutive calendar years** $[y - 9, \dots, y]$ have `active_slots > 0`:
     $$\text{rolling\_10yr\_index}(y) = \frac{\sum_{t=y-9}^{y} \text{compensated\_score}(t)}{\sum_{t=y-9}^{y} \text{active\_slots}(t)}$$
   - Because `1981` has `active_slots = 0` ($n_s = 1$ only), the first active year is `1982` and the 10-year rolling index begins in **`1991`** (covering `1982–1991`).
   - Windows missing any year or containing a zero-active-slot year return `NaN`.
6. **Decade summary table (slot-weighted pooling):**
   - Years are grouped by decade (`1980s`, `1990s`, `2000s`, `2010s`, `2020s`) using the same slot-weighted pooling ratio:
     $$\text{decade\_index} = \frac{\sum_{y \in \text{decade}} \text{compensated\_score}(y)}{\sum_{y \in \text{decade}} \text{active\_slots}(y)}$$
   - Displayed concisely as `raw (index×)`, for example `17 (2.1×)`, or `—` when `active_slots == 0`.
   - In `Overlay` mode, the decade summary table shows Local records with a one-line caption stating this explicitly.

---

## 5. Visualisation conventions (mobile-first, ~390 px)

Both charts use the app's existing `show_plotly_chart()` static wrapper (`staticPlot: True`, `displayModeBar: False`, `scrollZoom: False`, `fixedrange=True` on both axes, `yaxis_title=None`, height `280` px, margins `l=8, r=8, t=36, b=8`, y-axis starting at `0` with `×` tick suffix, horizontal legend below the plot):

- **Temperature records — 10-year rolling index:**
  - `Warm records`: solid `#C0392B`, width `2.5`
  - `Cold records`: solid `#2980B9`, width `2.5`
  - In `Overlay` mode, Open-Meteo is plotted as thinner dotted lines (`dash="dot"`, width `1.8`) labelled `Warm (Open-Meteo)` and `Cold (Open-Meteo)`.
  - Reuses the existing `2004–2005 shift` vertical marker (`record_context.SHIFT_MARKER_YEAR = 2004.5`, amber dashed line) whenever Local records are plotted (`Local records` and `Overlay`).
- **Rainfall records — 10-year rolling index:**
  - `Wet records`: solid `#1F618D`, width `2.5`
  - `Dry records`: solid `#D68910`, width `2.5`
  - Same `Overlay` convention (`Wet (Open-Meteo)`, `Dry (Open-Meteo)`).
- Both charts draw a horizontal dashed neutral-grey reference line at `y = 1.0` (`Expected if unchanging: 1.0×`), placed dynamically in the corner whitespace with the largest vertical clearance from plotted lines.

---

## 6. Reference real-data results (30 December 2026)

Span: `1981–2026` (rolling 10-year index: `1991–2026`).

**Local records** (`143` slots, `6137` active slot-years):

| Decade | Warm | Cold | Wet | Dry |
| :--- | ---: | ---: | ---: | ---: |
| 1980s | 117 (1.3×) | 57 (0.6×) | 33 (0.7×) | 27 (1.2×) |
| 1990s | 29 (0.7×) | 15 (0.4×) | 20 (1.1×) | 9 (0.8×) |
| 2000s | 16 (0.7×) | 8 (0.4×) | 20 (1.8×) | 3 (0.5×) |
| 2010s | 13 (0.8×) | 26 (1.6×) | 19 (2.4×) | 5 (1.4×) |
| 2020s | 18 (2.3×) | 2 (0.2×) | 6 (1.5×) | 3 (1.5×) |

**Open-Meteo** (`143` slots, `6327` active slot-years):

| Decade | Warm | Cold | Wet | Dry |
| :--- | ---: | ---: | ---: | ---: |
| 1980s | 96 (1.1×) | 86 (0.9×) | 42 (1.1×) | 26 (1.2×) |
| 1990s | 43 (1.0×) | 20 (0.5×) | 20 (1.1×) | 10 (0.9×) |
| 2000s | 25 (1.2×) | 0 (0.0×) | 12 (1.0×) | 2 (0.3×) |
| 2010s | 21 (1.4×) | 14 (0.9×) | 13 (1.7×) | 4 (1.0×) |
| 2020s | 39 (4.7×) | 0 (0.0×) | 16 (3.8×) | 2 (1.0×) |

---

## 7. Known limitations and interpretation caveats

1. **2004–2005 local instrument/screen shift:** night-time minimum temperatures shifted by approximately `−2.0 °C` between 2004 and 2005 (likely linked to a Stevenson screen or thermometer relocation/change). This artificially inflates local **Cold** records during roughly `2005–2016` (most visible in the `2010s`: `1.6×` local vs `0.9×` Open-Meteo).
2. **Higher variance in later decades:** although the expected value remains `1.0×` in an unchanging climate, each single new record carries a larger `× n` weight in later decades (`n ≈ 35–45`), so decade and 10-year rolling indices naturally show wider random swings than the 1980s.
3. **Whole-degree °F quantisation in local data:** local temperatures were originally entered as whole-degree Fahrenheit integers. Excluding ties (`==`) prevents artificial tie inflation in later decades, though it slightly depresses strict local record rates compared with continuous floating-point Open-Meteo reanalysis values.
4. **Correlation across slots:** within the same month or year, the 4 Warm slots (and 4 Cold slots) are correlated, and calendar-month records correlate with the annual block record. That does not bias the expected `1.0×` index, but it does mean individual years move in clusters.
5. **Open-Meteo model transition (~2017):** Open-Meteo transitions from ERA5 (~25 km) to IFS (~9 km) around 2017, which can subtly affect local grid-cell extremes independently of climate trends.
6. **Partial boundary years:** `1981` (starts July; rain starts October) and `2026` (incomplete December) contribute only their qualifying calendar months and do not enter annual block `0`.
7. **2020s sample size:** the `2020s` decade currently covers `2020–2026` (incomplete decade), so its counts represent seven years rather than ten.

---

## 8. Verification summary

Verified offline with `tests/test_record_trends.py` and `make check`:
- Pure module import isolation (no Streamlit or Plotly imports).
- Stationary synthetic series (`45` years × `48` slots, fixed seed `42`): pooled mean index within `0.8–1.2`.
- Warming synthetic series: final-decade Warm index `> 1.0` and Cold index `< 1.0`.
- Strict inequality (`==` ties ignored) and `n_s = 1` exclusion.
- Missing/non-qualifying blocks do not increment `n_s`, produce `NaN` when `active_slots == 0`, and require 10 consecutive active years for the rolling index.
- Open-Meteo clipping excludes `1980`, enforces `1981-07` to `1981-09` rainfall exclusion, and uses `(max + min) / 2` midrange rather than `temp_mean_c`.
- `Fill gaps` isolation: injecting `is_imputed=True` extreme values produces identical annual and decade results.
- Chart formatting checks and headless Streamlit `AppTest` checks across `Local records`, `Open-Meteo`, `Overlay`, and `Fill gaps` toggled on.
