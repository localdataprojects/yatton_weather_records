# Yatton weather explorer: general user guide

Welcome to the Yatton weather explorer — an interactive way to browse more than 45 years of daily garden weather observations from Yatton, North Somerset, alongside nearby historical weather data from Open-Meteo.

This guide gives a straightforward overview of where the numbers come from, how reliable they are when checked against an independent weather record, why certain days or months appear blank, and what you are looking at across each tab of the explorer.

---

## Archive at a glance

*Figures below reflect the archive as of **18 December 2026**.*

| Measure | Figure |
|---|---|
| Local station record span | 1 July 1981 to 18 December 2026 (45.5 years) |
| Monthly input spreadsheets | 546 |
| Calendar months covered | 546 of 546 |
| Recorded days | 16,607 of 16,607 calendar days (100% coverage) |
| Trace rainfall days recorded | 3752 |
| Days marked as away / holiday spans | 2010 (including 647 multi-day start rows) |
| Valid single-day readings | 14,589 (plus 1862 away-span days modelled when *Model gaps* is on) |
| Months meeting temperature summary standards | 524 of 546 |
| Months meeting rainfall summary standards | 542 of 546 |
| Open-Meteo Yatton comparison span | 1 July 1981 to 22 December 2026 (16,611 daily rows) |

*Note: December 2026 is a partial month ending on 18 December 2026.*

---

## Where the data comes from

### Local garden weather station
The core record comes from a private garden weather station in Yatton, North Somerset. Readings were taken by the observer using a maximum/minimum thermometer housed in a Stevenson screen and a copper rain gauge, relocated occasionally within the back garden over the decades.

- **Observation time:** Readings are normally taken in the evening at around **8 pm** local time (GMT in winter, BST in summer), rather than at a fixed minute or midnight.
- **Units and conversion:** Original daily entries were recorded in Fahrenheit (whole degrees) and inches (to two decimal places). The explorer converts them faithfully to Celsius and millimetres using exact conversion factors without rounding away detail or altering the original values. If you switch the explorer to imperial units, single-day readings show the original entered values.
- **Daily average temperature:** Local daily averages are calculated as the **midrange** (halfway between the day's highest and lowest temperatures), rather than a 24-hour average of hourly readings.

### Open-Meteo reference data
For comparison, long-term context, and away-span timing guidance, the explorer also loads **Open-Meteo** historical reanalysis data for Yatton. Reanalysis blends real-world weather observations with computer weather models to reconstruct consistent past conditions across a broad grid — and provides extra context the garden station does not measure, such as wind, humidity, cloud cover, pressure, and sunshine.

Local observations and Open-Meteo data are always kept strictly separate, so you always know whether you are looking at a real garden measurement or a modelled estimate.

---

## Quality assurance: how the garden record compares to Open-Meteo

Every usable single-day reading from the garden station was compared against Open-Meteo's Yatton record on matching calendar days (excluding holiday spans and missing days).

### Overall verdict
**Very strong agreement.** Over 45.5 years, the garden station tracks Open-Meteo closely for daytime highs, night-time lows, and daily rainfall. Most day-to-day differences come down to three sensible, real-world factors rather than errors in the record:

1. **The 8 pm reading window:** Open-Meteo's standard daily figures run from midnight to midnight UTC. Checking against hourly Open-Meteo data rebuilt as an 8 pm-to-8 pm local window closed almost all of the remaining timing gap — showing that small discrepancies (especially on mild evenings or late-night rain) are simply because the thermometer and gauge are read in the evening.
2. **A sheltered garden microclimate:** In winter, garden temperatures match Open-Meteo almost exactly. In spring and summer, the sheltered back garden runs noticeably warmer in the afternoon than the surrounding model grid cell — entirely normal for a domestic garden site.
3. **Changes over time in both the garden and the model:** Two distinct long-term shifts are visible in the record and are worth keeping in mind when browsing multi-decade trends (summarised below).

### Quality comparison scorecard

| Aspect checked | Outcome | What it means for readers |
|---|---|---|
| Daytime maximum temperature | Very close match overall | Tracks regional warm and cool spells reliably across every decade. |
| Night-time minimum temperature | Strong match overall | Captures frosts and cold snaps well; slightly affected by evening reading times. |
| Daily rainfall | Strong match overall | Wet and dry days line up closely, with minor spillover across the 8 pm boundary. |
| Winter vs summer temperatures | Winter almost spot-on (within about 0.1 °C); summer afternoons about 2.0 °C warmer | Reflects a typical sheltered garden warming up more on sunny afternoons than open countryside. |
| 2004–2005 night-time shift | Minimums stepped down by about 2.0 °C, alongside a sharp rise in trace-rain days | Likely reflects a screen, thermometer, or rain-gauge move/replacement around late 2004 or early 2005. The readings are not corrupt, but interpret long-term night-time trends across 2005 with care (see [Annex 2](https://github.com/localdataprojects/yatton_weather_records/blob/main/docs/02_annex_homogenisation_2004_shift.md) for the standalone homogenisation analysis). |
| Open-Meteo 2017 upgrade | Noticeably tighter match from 2017 onward (summer warmth gap and rain differences both shrank) | Caused by Open-Meteo switching from a coarser ~25 km model grid (ERA5) to a sharper ~9 km grid (IFS), not by a change in the garden station. |

---

## Things you may notice in the data

Because the explorer puts honesty ahead of tidying away real-world gaps, a few quirks are left visible rather than quietly replaced or smoothed over:

- **Trace rainfall:** Light, unmeasurable rain (less than 0.01 in / about 0.25 mm) is logged as **Trace** rather than zero. Across the archive there are 3752 trace days. In dry-spell and wet-spell views you can choose whether to count trace days as dry.
- **Holiday and away spans:** When the observer was away, the return reading (taken around 8 pm on arrival back) was entered on the **first day** of the absence and captures the highest and lowest temperatures across the whole trip; the remaining away days have no temperatures recorded, and rainfall was normally divided across the span. Because that first-day entry represents several days at once, it is excluded from single-day monthly temperature averages and rankings so holidays do not skew the statistics.
- **July to September 1981 (no rainfall yet):** The rain gauge did not begin recording until **5 October 1981**. Earlier months from July to September 1981 show **Not recorded** and are excluded from rainfall totals, records, and dry spells.
- **Why some monthly summaries are blank:** To stop holiday-heavy or partial months from distorting averages and totals, the explorer applies completeness rules. A month needs enough recorded days (and no excessively long continuous gap) before its summary is shown. As of December 2026, **524 of 546** months qualify for temperature summaries and **542 of 546** qualify for rainfall (the four excluded rainfall months are July–September 1981 and partial December 2026).
- **The 1991–2020 baseline:** Comparisons against the 30-year climate normal require at least 24 valid years for each calendar month. Rainfall qualifies for all **12 of 12** months (30 years each). Temperature qualifies for **11 of 12** months — **August** falls just short at 23 of 30 years because of regular summer holiday spans.

---

## What you are seeing in the explorer

### Controls at the top
- **Model gaps toggle:** **Off by default (strictly observed).** Shows unmodified readings strictly from the local garden record until switched on. When turned on, a notification banner appears and Open-Meteo is used purely as a timing guide to place the observer's real recorded readings onto the most likely days within multi-day away spans. No Open-Meteo temperatures or rainfall totals are substituted into missing periods (such as the 8 standalone missing-temperature days).
  - **Temperatures:** The combined span maximum is placed on the warmest Open-Meteo day in the span, and the combined minimum on the coldest Open-Meteo day (if two or more days tie, the earliest day is used). Non-peak days remain blank. Placed temperatures appear in daily views, heatmaps, and extremes/rankings (marked **Modelled away span** on affected Top-10 cards), but are excluded from monthly and annual averages and completeness gates so peak-only dates cannot skew averages.
  - **Rainfall:** Each away span's numeric local rainfall total is redistributed across the span days in proportion to Open-Meteo daily rainfall (for example, if Open-Meteo shows 20% of the span's rain on day 2, day 2 receives 20% of the recorded local total). When Open-Meteo records `0.0 mm` across the whole span (25 spans), the local total is split evenly across the span days as a fallback. The exact span total is preserved. Modelled daily rainfall is used in daily views, heatmaps, wet/dry-day counts, wet/dry spells, wettest-day rankings, and **Biggest storms** (marked **Modelled away span** on affected cards and summary tiles).
  - **Record-breaking weather:** Counts on the **Trends** tab always use strictly observed local readings, even when **Model gaps** is on.
- **Unit toggle (*°C · mm* / *°F · in*):** Switches temperatures and rainfall across the explorer between metric and imperial units.
- **Source switches (*Local records* / *Open-Meteo* / *Overlay*):** Available on several tabs so you can view the garden record on its own, inspect Open-Meteo context, or compare the two side by side.

### The eight views

| Tab | What it shows |
|---|---|
| **Overview** | Snapshot of the latest recorded weather, a headline look at the archive against the 1991–2020 baseline, a **Top tens** section of notable extremes, and quick entry points to the rest of the explorer. |
| **Year** | A full-year summary with key cards (including highest minimum, lowest maximum, frost days, and wettest day), a daily calendar grid, a temperature ribbon, cumulative rainfall compared with typical years, and a month-by-month breakdown. Partial years (such as 1981 and the current year) are clearly flagged. Tied dates for highest minimum, lowest maximum, and wettest day show the earliest date plus a tie count (for example `+1 tie`). |
| **Month** | Detailed view for a single month, with summary tiles (including highest minimum, lowest maximum, and wettest day), a daily chart showing highs, lows, rainfall, and trace markers, and a clean **Day-by-day observations** table with notes for unusual or missing days. Dry or trace-only months show `—` for wettest day with a plain-English note. |
| **Day** | Drill down to any single date from 1 July 1981 onwards, showing the local reading alongside parallel Open-Meteo context. For holiday spans, an extra note and day-by-day Open-Meteo summary help show how the weather unfolded while the observer was away. |
| **Heatmaps** | Year-by-month colour grids making it easy to spot warm summers, cold winters, wet spells, frost-heavy months, and trace-day patterns across more than four decades. Available for both Local records and Open-Meteo. |
| **Trends** | Long-term annual temperature anomaly bars (against the 1991–2020 baseline), five-year trailing averages, annual rainfall or frost-day trends, and a **Record-breaking weather** section comparing warm, cold, wet, and dry record rates across decades. Includes an **Overlay** mode to compare Local records directly with Open-Meteo. |
| **Events** | Ranked notable runs across the archive, split into **Dry spells**, **Wet spells**, **Heatwaves**, **Cold snaps**, **Frost runs**, and **Biggest storms**. Includes the **Count trace days as dry** checkbox for spell views. |
| **About** | Latest available dates for both datasets, a plain-English summary of how *Model gaps* works, and a quick-reference table of known milestones and quirks. |

### Reading the record-breaking weather charts
At the bottom of the **Trends** tab, **Record-breaking weather** checks whether warm, cold, wet, and dry records are being broken more often than you would expect by chance in an unchanging climate (for the full formulas and quality gates, see [Annex 3](https://github.com/localdataprojects/yatton_weather_records/blob/main/docs/03_annex_record_breaking_weather.md)).

- **What `1.0×` means:** In a steady climate, beating an old record gets harder every year simply because there are more earlier years to beat. To compare early and late decades fairly, each new record is weighted by the number of qualifying years recorded so far (with ties ignored and the very first year left out because it sets the starting benchmark). **`1.0×`** is the expected rate if the climate were not changing; above `1.0×` means more records are falling than expected, and below `1.0×` means fewer.
- **Two compact charts:** One compares **Warm** against **Cold** records (each tracking four measures per month and full year: highest/lowest single-day extremes and warmest/coldest averages), and the other compares **Wet** against **Dry** records (monthly/annual rainfall totals plus the wettest single day, excluding multi-day holiday accumulations). In **Overlay** mode, solid lines show Local records and dotted lines show Open-Meteo over the same `1981–2026` span.
- **Decade summary table:** Shows both the raw count of strict new records and the weighted rate for each decade, for example `18 (2.3×)`. In **Overlay** mode, the table shows Local records.
- **Things to keep in mind:** Local record counts always use observed readings only (never gap-filled estimates) and exclude July to September 1981 from rainfall. The 2004–2005 night-time minimum shift (~−2.0 °C) temporarily boosts local **Cold** records between 2005 and 2016, and later decades naturally show wider swings because each individual new record carries more weight.

### Common table notes and labels
When browsing daily or monthly views, you may see these plain labels:

| Label | Meaning |
|---|---|
| **Trace** | Light rainfall detected, but too small to measure. |
| **Not recorded** | Rain gauge was not yet active (July to early October 1981). |
| **Away / holiday span** | Part of a multi-day absence; first-day temperature covers the whole trip. |
| **Away / missing** | No reading recorded on that day. |
| **Missing workbook** | No monthly source spreadsheet exists for that month. |
| **Swapped temps** | Original min and max appear reversed (if any unapproved inversion occurs). |
| **Modelled away span** | Shown when *Model gaps* is on; marks a day whose placed max/min temperature or redistributed rainfall comes from an away span guided by Open-Meteo timing. |

---

## Methodological annexes

This guide is the plain-English overview of the Yatton weather archive and explorer. More detailed reference and methodological notes are published as standalone annexes:

| Annex | What it covers |
|---|---|
| [Annex 1: Data dictionary](https://github.com/localdataprojects/yatton_weather_records/blob/main/docs/01_annex_data_dictionary.md) | Complete column-by-column guide to every published dataset, companion file, quality flag, and completeness rule. |
| [Annex 2: Homogenisation of the 2004–2005 shift](https://github.com/localdataprojects/yatton_weather_records/blob/main/docs/02_annex_homogenisation_2004_shift.md) | Statistical analysis, three-era findings, model comparison, and locked adjustment model for the late 2004 to early 2005 night-time minimum relocation shift. |
| [Annex 3: Record-breaking weather methodology](https://github.com/localdataprojects/yatton_weather_records/blob/main/docs/03_annex_record_breaking_weather.md) | Exact formulas, slot definitions, completeness gates, and caveats behind the record-breaking weather index on the **Trends** tab. |

---

## Attribution

Reference historical weather data: **[Weather data by Open-Meteo.com](https://open-meteo.com/)**, accessed via the free non-commercial Historical Weather API and licensed under **[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)**.

Open-Meteo's Historical Weather API archive incorporates **ERA5** reanalysis (through `2016-12-31`) and **ECMWF IFS** model data (from `2017-01-01` onwards). Contains modified Copernicus Climate Change Service information 1940–2026; neither the European Commission nor ECMWF is responsible for any use that may be made of the data. © 2017–2026 European Centre for Medium-Range Weather Forecasts (ECMWF), source: [www.ecmwf.int](https://www.ecmwf.int/), CC BY 4.0 (ECMWF accepts no liability for any use made of the data). In the explorer, Open-Meteo data is clipped to 1981–2026, aggregated into monthly and annual summaries and anomalies, converted to imperial units when selected, averaged as midrange for record-breaking trend comparisons, and used as a timing guide for modelled away spans and pre-2005 night-time low homogenisation; the downloaded daily archive normalises sunrise/sunset to GMT/UTC and durations to hours. Open-Meteo does not endorse this explorer.
