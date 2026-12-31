---
name: release-and-backup
description: Run verification checks, update CHANGELOG.md, dry-run and build a blank-slate distribution with dev/package.sh, and create a project snapshot with dev/backup_project.sh.
---
# Release Distribution and Project Backup

Follow these steps when asked to package a clean release or take a project backup:

1. Run `make check` (`make lint` and `make test`) and `make clean-tmp`; stop if any check fails.
2. Review `CHANGELOG.md` and `docs/` to confirm recent changes and data-licence attributions are up to date.
3. Dry-run the blank-slate packager first:
   ```bash
   ./dev/package.sh --dry-run
   ```
   Verify that `dev/`, `.git/`, `.githooks/`, `.agents/`, `AGENTS.md`, `raw_data/`, `example_data/`, `.venv/`, `.env*`, and all files inside `data/` are excluded (leaving `data/` empty).
4. Ask for or confirm the version label and archive format (`tar.gz` or `zip`), then run:
   ```bash
   ./dev/package.sh --label <tag>
   ```
5. Take a backup snapshot (confirming whether to pass `--output-dir`, `--full`, or `--format zip`):
   ```bash
   ./dev/backup_project.sh --label <tag>
   ```
6. Report the generated archive paths, entry counts, and metric sizes.

## Guardrails

- Never pass `--include-env` to `./dev/backup_project.sh` unless the user explicitly requests backing up local `.env` secret files.
- Never write scratch files into `dev/dist/` or `dev/backups/`.
- Follow project conventions: British English, metric units, no emoji, UTF-8/LF, and a line-2 description comment in any bash script.
