# Observer notes and original data-entry guide

A faithful combined Markdown edition of the two original documentation files stored alongside the raw monthly spreadsheets:

1. **`0 - Weather Recording Notes.odt`** — your father's description of his instruments, observation method, and personal findings from his companion trend workbooks.
2. **`0 - ENTERING WEATHER DETAILS.doc`** — the original step-by-step Excel instructions written for entering paper notebook records into the monthly spreadsheets (referencing `weather entry v2` and using April 1994 as a worked example).

> **Context from Phase 1:** these two original notes independently explain several quirks discovered during the Phase 1 archive audit — in particular, why footer row 34 column E (`E34`) contains a stray `TRUE` value (it was the template cell copied to set `Trace=TRUE` and `Repeat=TRUE`), why `1998-07-31` and `1998-08-01` share identical temperatures and `Repeat=TRUE` (the documented cross-month holiday-split rule), and why the observer's own 12-year running temperature average rose from 1982 to 2005 before falling (matching the `2004->2005` `temp_min_c` step shift described in `docs/general_user_guide.md` and `docs/homogenisation_2004_shift.md`).
>
> Text below preserves the original wording verbatim; obvious typing slips are noted inline with `[sic]`.

---

## Part 1: Weather recording notes (`0 - Weather Recording Notes.odt`)

### Method

I record daily maximum and minimum temperature and rainfall. I take the measures in the evening, average about 8pm but no fixed time.

If I'm away overnight I record a measure for the period away.

I use a max/min thermometer in stevenson screen and copper rain gauge.

Units are Fahrenheit and inches, though the spreadsheets convert to metric. All stats are in Fahrenheit/inches.

Measures have been taken since June 1981. Screen and rain gauge have occasionally been moved to different locations in the back garden. Location is [exact coordinates redacted to ~1 km village-level precision: 51.39° N, 2.82° W], elevation is 9 metres.

Records are recorded – highest, lowest, absolute, average, monthly, annual or forever.

### Findings

The system of measurement is not of a scientific standard, but has the strength of being done consistently over a 40 year period.

The spreadsheet 'weather trend' attempts to show if extreme weather events are becoming more common. The number of records broken in a month is recorded and totalled per year. Because the length of time covered since 1981 is getting longer it becomes harder to break a record. To compensate for this each annual total is multiplied by the number of years since 1981.

A 10 year running average of the compensated annual total tends to show an increase over the years, which perhaps indicates that extreme weather has been becoming more common.

The spreadsheet 'historic temperature trends' takes the average annual temperature and produces a 30 year running average. This is achieved for the earler [sic] years by using average annual temperatures from another local records source.

The 30 year average is mixed before 1980, but from 1980 to 2009 shows a continuous rise. From 2010 it is more mixed, though more up than down, with only one drop over consecutive years.

The indication therefore is steady warming over the 1980 to 2010 period.

The warming is as much due to warmer winters as warmer summers.

The spreadsheet 'av temp trends' records my average monthly and annual temperature averages. It shows that over the period of recording July is the warmest month, followed by August and June. January is the coldest month followed by February and December. No real surprise!

There is a 12 year running average of the annual average. This shows steady rise from 1982 to 2005, with a fairly consistent fall since.

The spreadsheet 'rainfall totals' records my monthly and annual rainfall totals year by year. It maintains an average rainfall for each month and year plus a cumulative rainfall for each month.

This shows the four wettest months are clearly October through to January, with the wettest month tending to switch between these as the years pass. Currently it is December.

The dryest [sic] month is currently April, and that's probably fairly consistent.

The spreadsheet also shows 12 year trend for monthly and annual averages, and a 30 year trend for annual average.

Difficult to discern any patterns with the 12 year averages, but the 30 year annual average definitely shows an upward trend during the last 30 years.

So the big picture finding from what I've recorded is that its getting warmer and wetter.

---

## Part 2: Entering weather details (`0 - ENTERING WEATHER DETAILS.doc`)

Repeat the following from start to finish for each month –

1. Go into My Documents and double click on the file `weather entry v2` to open it in Excel.
2. Do a File Save As to save the file to a different file name according to the month you are doing, in the form `yyyy-mm-weather entry v2` where `yyyy` equals the year and `mm` equals the month with a leading zero for months before October. So if you were doing April 1994 the file name would be `1994-04-weather entry v2`.
3. In the date column alter the first date to the first day of the month you are doing, eg. `1/4/1994`. All the other dates will set themselves and you don't have to enter any more dates.
4. For each date enter the Min., Max. and Rainfall from the book.
5. Where the rainfall is shown as Trace, the rainfall entry should be left as `0.00`, but the Trace column should be set to `TRUE`. Do this by copying the cell lower down (`E34`) containing `TRUE`. Don't do it by typing the word `TRUE`.
6. Where the entry in the book covers a period of several days, do the following –
   - For each day in the period, set the Repeat column as `TRUE` (in the same way as under 5. above).
   - Enter the Min and Max for the period against the first day and leave the other days as `0.00`.
   - Divide the total rainfall between the number of days and enter the amount on each day. If it doesn't divide exactly enter amounts which add up to the total for the period, eg. `0.07` over 3 days, enter `0.03`, `0.02`, `0.02` for the 3 days. If there is not enough to divide over the number of days, leave one or more days as `0.00`, eg. `0.02` over 3 days, enter `0.01`, `01.01` [sic — meant `0.01`] and `0.00`.
   - If the rainfall for the whole period is shown as Trace, set the Trace column of the first day as `TRUE`, as under 5. above.
7. Where the entry in the book covers a period of several days which extends over a month boundary, then enter as two periods, one up to end of month and the other from start of next month. Use the Min. and Max. figures for both and divide the rainfall proportionately by number of days in each period. Then treat each period as under 6. above.
8. Having entered all data for the month do a File Save.
9. Look at the analysis figures at the bottom of the spreadsheet and compare them with the YEAR page in the book. If they agree tick the month line in the YEAR page. If they don't agree put an X.
10. Exit the spreadsheet.

### Original notes

- Once you've done the Save As under 1. above you can Save at any time to save what you've entered so far.
- You can Save and Exit the spreadsheet part way through and carry on later by opening the month file in My Documents.
- Ignore the other columns to the right in the spreadsheet. The graph shows the average temperature.
- The example spreadsheet and page for April 1994 may help and covers just about every situation.
- If you actually alter the `weather entry v2` file I have a spare, but don't do any more work.

---

## Brief reconciliation notes against the Phase 1 archive audit

- **Version progression:** these instructions refer to `weather entry v2`; the definitive archive later moved to `v3` (`YYYY-MM-weather entry v3.xls`), which added a `Metric` sheet (display-rounded to whole integers, with exact underlying floats) alongside the original `Imperial` sheet. Adjacent `v2` and `v3` files checked in Phase 1 had zero data differences.
- **Archive start date:** the notes state measures began in June 1981, though no spreadsheet for `1981-06` exists in the archive; the earliest workbook is `1981-07`, and rainfall recording begins on `1981-10-05`.
- **Boolean copy cell (`E34`):** confirmed present in every monthly workbook. From mid-2019 onward (around the transition to LibreOffice Calc), `Trace` and `Repeat` cells occasionally contain numeric `1`/`0` rather than boolean `TRUE`/`FALSE`; the Phase 1 pipeline accepts both while keeping the raw representation verbatim.
