# AGENTS.md

Project rules for every coding agent working in this repo (Claude Code reads them through `CLAUDE.md`). These are hard requirements, not preferences.

## What this is
A local tool, shipped as a downloadable desktop app (macOS on Apple silicon, Windows) and as Docker containers, that reads a Gmail Takeout `.mbox` export and lists the companies that hold the user's personal data, for GDPR deletion/access triage. Gmail only in v1. Architecture and plan: `docs/plans/gmail-company-audit-architecture.md`. The `docs/` folder is kept local and is not tracked in git, so this file is only on your machine.

## Privacy requirements (non-negotiable)
- Everything runs locally. No network calls, telemetry, analytics, CDNs, or external fonts. Bundle all assets.
- The app binds `127.0.0.1` by default. It binds `0.0.0.0` only when `FORGETME_IN_CONTAINER=1`, and then only on the internal Docker network. Host exposure is the loopback-only published port on the proxy.
- The app container runs on an `internal` Docker network with no route out.
- Every entry point except `proxy.py` installs the network guard (`netguard.install()`) before anything else. It refuses any socket connect, datagram send or name lookup that is not loopback. Never remove it, weaken it, or add an allowed outside address. It is the only network barrier in the desktop app.
- The desktop app (`desktop.py`) binds `127.0.0.1` on a free port, never prints (a windowed app has no console), and keeps data only in this account's app data folder.
- Read message headers only. Never parse or store message bodies.
- Never write the mbox, or any copy of it, anywhere. Uploads stream through memory.
- Raw subject lines are not kept unless the user opts in with `--keep-subjects`.
- `*.mbox`, `*.zip`, `*.csv`, `data/`, `takeout*/`, and results/state files are gitignored and dockerignored. So are the desktop builds (`build/`, `dist/`).
- Tests use synthetic fixtures only, with fake names and `example.com` or `.test` domains. Never use real mail in tests, fixtures, or examples.
- Do not commit personal data. Real exports or triage data may sit in the working folder. Do not read, copy, or publish them without the user asking.

## Engineering rules
- Python 3.9+, standard library only. No pip dependencies without an explicit decision from the user.
- The one approved exception is PyInstaller, a build-time tool for the desktop app. It is installed only on GitHub Actions runners by `release.yml`, pinned to an exact version in `packaging/build-requirements.txt`. Never install it on a user's or developer's machine, and never import it from app code.
- Frontend is vanilla JS (ES modules, no npm, no build step).
- The per-run token and Host/Origin checks belong in the app, not the proxy.
- The proxy has no file-writing code.
- `find_companies.py` is the reference for header parsing. Keep its behavior unless a change is an approved item in the plan.
- Keyword word-boundary changes go in a separate commit, after the parity check against the old script.

## Drafts
- The Drafts tab builds one request letter per company decided Delete, with a Gmail compose link. The server builds it (`backend/forgetme/drafts.py`, `letters.py`); the page only shows it.
- `letters.py` must match `frontend/letters.js` word for word. `backend/tests/test_letters.py` runs Node on `letters.js` and fails on any difference. Change both or neither.
- The recipient is typed by the user, never built from a pattern. Opening a Gmail link is the user's own browser action; the app sends nothing.
- Recipients can also be imported from the AI's file (the Export for AI with `privacy_email` filled in; `backend/forgetme/imports.py`). The file is untrusted: the import only builds a preview, and nothing is saved until the user ticks rows and confirms. An address already saved is replaced only if the user ticks it. The import's columns must stay the same as `AI_FIELDS` in `export.py`.

## Commands
Run these from the repo root unless noted.
- Run the app locally (no containers; the network guard is still on): `cd backend && python3 -m forgetme`. Options include `--port`, `--data-dir` and `--keep-subjects`.
- Run the app the way the desktop app does (free port, browser opens, per-account data folder, Quit button): `cd backend && python3 -m forgetme.desktop`.
- Smoke-test the desktop entry point, from source or a build: `cd backend && python3 ../packaging/smoke_test.py python3 -m forgetme.desktop`.
- Run the command-line version: `cd backend && python3 find_companies.py <export>.mbox --out companies.csv`.
- Start both containers: `docker compose up --build`. Stop them with `docker compose down`.
- Delete triage data as well: `docker compose down -v`.
- Check the Compose file: `docker compose config --quiet`.
- Check the front-end scripts for syntax as ES modules, the way the browser loads them: `for f in frontend/*.js; do node --input-type=module --check < "$f"; done` (Node is needed only for this check, not to run the app). Plain `node --check frontend/app.js` is not enough: it reads the file as a script, so a name declared twice passes there but stops the whole page from loading in the browser.

## Testing
- Run the full suite: `cd backend && python3 -m unittest discover -s tests`. Run it before every commit.
- Tests are in `backend/tests/`. `synth.py` builds synthetic mbox files for the tests. Never add a fixture built from real mail.
- CI runs the suite on Python 3.9 and 3.12, on `ubuntu-24.04`, and on Python 3.12 on macOS and Windows, where the desktop app runs.
- `release.yml` builds the desktop app with PyInstaller on macOS and Windows and smoke-tests each build. It runs on pull requests that touch `packaging/` or the desktop code. A `vX.Y.Z` tag that matches `forgetme.__version__` also makes a draft pre-release. Publishing it is the user's decision.
- CI also builds both images, checks that the app has no route out and that only the loopback proxy port is published, and fails if any `.mbox`, `.zip`, `.csv`, `data/` or triage file is tracked by git.

## Working agreement
If you branch out using the worktrees, the developer can not check out the branch to test the application. Thus, when development is done in the worktree, merge the changes to a normal branch.