# Agent and Repository Rules

Follow these rules whenever working in `yattonweather`. See `dev/README.md` (local-only) for the full folder tree and workflow reference.

Terminal outputs to the use should include a plain English summary when discussing complex technical matters. Items in Docs/ should include Plain English summaries where necessary.

## Directory Boundaries

- **Deliverables (tracked in Git):**
  - `scripts/` — reusable production and pipeline scripts.
  - `docs/` — finished documentation.
  - `assets/` — static assets (images, diagrams, templates).
  - `config/` — reusable configuration templates and tracked non-secret defaults.
  - `tests/` — automated `pytest` checks verifying reusable code in `scripts/`.
- **Final data (`data/`):** `data/` is reserved for final local data products and is ignored by Git; keep scratch files, prototype outputs, logs, and caches out of `data/`, and do not commit files here unless `.gitignore` is updated.
- **Local-only (gitignored; never audit as repo code, stage, or commit):**
  - `raw_data/` and `example_data/` — strictly read-only inputs when referenced by a task specification; never modify, move, or delete files here.
  - `dev/` — working area: specifications and prompts in `dev/specs/`, exploratory probes and one-off scripts in `dev/dev_scripts/`, logs and interim reports in `dev/logs/`, temporary API/intermediate caches in `dev/cache/`, prototype exports under `dev/`, and superseded drafts in `dev/archive/`.
  - `dev/package.sh`, `dev/backup_project.sh`, `dev/dist/`, `dev/backups/` — local packaging and backup helpers/outputs; do not edit, execute, or write working files into `dev/dist/` or `dev/backups/` unless explicitly asked.

## Working and Promotion Rules

- **Prototype before promoting:** Keep exploratory scripts, intermediate reports, and prototype exports inside `dev/`. Promote code into `scripts/` only once it is reusable and verified, with matching tests in `tests/`.
- **Protected root files:** Do not modify `AGENTS.md`, `.gitignore`, `.editorconfig`, `.gitattributes`, `.githooks/*`, or `LICENSE` unless explicitly requested.
- **Secrets:** Never read, print, log, or commit `.env` or `.env.*` files; use `.env.example` for safe templates.

## Environment and Verification

- **Python environment:** Use `.venv/bin/python` (and `.venv/bin/pip`) when `.venv/` exists, otherwise `python3`. Never run `sudo` or alter system Python. Report missing packages rather than installing them unprompted; record runtime packages in `requirements.txt` and dev tools in `pyproject.toml`.
- **Verification commands:** Run `make check` (`make lint` and `make test`) after editing `scripts/` or `tests/`, and `make clean-tmp` to remove temporary artefacts.

## Git and Output Hygiene

- **Git discipline:** Do not run `git commit`, `git push`, `git reset --hard`, or `--no-verify` unless explicitly instructed. Respect `.githooks/pre-commit` (blocks `.env*`, `*.part`/`*.tmp`, force-added local folders, and files over 10 MB).
- **Output format:** Use UTF-8 encoding, LF line endings, and atomic writes (write to `<target>.part`, then rename on success).
- **Style:** Write comments, docstrings, CLI help, and documentation in British English, using metric units, with no emoji.
- **Bash scripts:** Place a short comment on line 2 explaining what the script does.
