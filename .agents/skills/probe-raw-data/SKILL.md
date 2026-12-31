---
name: probe-raw-data
description: Run a read-only audit of source files in raw_data/ (and reference files in example_data/), write a probe report into dev/logs/, and pause for confirmation before building pipelines.
---
# Probe Raw Data (Read-Only Audit)

Follow these steps whenever inspecting new or unfamiliar source files in `raw_data/`:

1. Treat `raw_data/` and `example_data/` strictly read-only; never edit, rename, move, or overwrite source files.
2. Check required packages using `.venv/bin/python` (when present) or `python3`; report missing packages instead of installing them unprompted.
3. Write an exploratory inspection script in `dev/dev_scripts/` that checks:
   - File inventory (count, extensions, metric sizes, encodings).
   - Structural layout (sheets/tables, header rows, footers/totals to exclude, merged cells, formulas, cell comments).
   - Data types, units (flagging any non-metric units), date formats (checking day-first DD/MM parsing), missing/sentinel tokens, and duplicates.
   - Schema parity against any reference dataset in `example_data/`.
4. Save the findings into `dev/logs/` (Markdown report plus optional JSON summary) without writing anything into `scripts/` or `data/`.
5. Present a concise summary and proposed extraction mapping, then **stop and wait for confirmation** before building ingestion code or writing outputs.
- Follow project conventions: British English, metric units, no emoji, UTF-8/LF, and a line-2 description comment in any bash script.
