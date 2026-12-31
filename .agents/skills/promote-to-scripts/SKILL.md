---
name: promote-to-scripts
description: Promote a working prototype from dev/dev_scripts/ into a clean, reusable script in scripts/ with verification, atomic writes, and archiving of the old draft.
---
# Promote Prototype to Scripts

Follow these steps when turning exploratory code in `dev/dev_scripts/` into a reusable deliverable in `scripts/`:

1. Inspect the prototype in `dev/dev_scripts/` and confirm that any reads from `raw_data/` or `example_data/` remain strictly read-only.
2. Create the clean, parameterised script in `scripts/` with clear CLI options (for example `argparse` in Python or `--help` in bash), UTF-8/LF output, and atomic writes (`<target>.part` then rename).
3. Keep scratch outputs, logs, and interim reports in `dev/logs/` (never write temporary artefacts into `data/`).
4. Add or update unit tests in `tests/` covering edge cases, boundary conditions, and failure paths.
5. Run `make check` (`make lint` and `make test`) and `make clean-tmp`; fix every lint or test failure.
6. Move the superseded prototype from `dev/dev_scripts/` into `dev/archive/` rather than leaving duplicate logic behind.
7. Record any new runtime packages in `requirements.txt` and development tools in `pyproject.toml`.

## Guardrails

- Do not stage or commit changes unless explicitly asked.
- Do not modify protected files (`AGENTS.md`, `.agents/*`, `.gitignore`, `.githooks/*`, `LICENSE`).
- Follow project conventions: British English, metric units, no emoji, UTF-8/LF, and a line-2 description comment in any bash script.
