# Symphysio

[![CI](https://github.com/alecc08/symphysio/actions/workflows/ci.yml/badge.svg)](https://github.com/alecc08/symphysio/actions/workflows/ci.yml)
[![Image](https://github.com/alecc08/symphysio/actions/workflows/build.yml/badge.svg)](https://github.com/alecc08/symphysio/actions/workflows/build.yml)
[![Release](https://img.shields.io/github/v/release/alecc08/symphysio?sort=semver)](https://github.com/alecc08/symphysio/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React%2019-TypeScript-61DAFB?logo=react&logoColor=black)
[![GHCR](https://img.shields.io/badge/ghcr.io-alecc08%2Fsymphysio-2496ED?logo=docker&logoColor=white)](https://github.com/alecc08/symphysio/pkgs/container/symphysio)

**Click and log.** A mobile-first PWA for tracking physiotherapy exercises and
physical symptoms in one or two taps — with an analytics-ready SQLite database
behind it, so you can finally answer *"does this exercise actually make the next
24 hours better or worse?"*

![Logging a symptom in two taps, then History and Insights](docs/media/log-flow.gif)

*Two taps: the Symptoms tile, a severity, the preset. The Undo toast is already
up before the row reaches History, and Insights is the reason to keep logging:
which exercise this symptom tends to follow, and how long after.*

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, aiosqlite (raw parameterized SQL, no ORM), Argon2id, SQLite in WAL mode.
- **Frontend:** React 19 + TypeScript + Vite + Tailwind CSS 4, hand-drawn inline SVG icons, CSS-only animation, installable PWA (iOS/Android home screen, offline shell).
- **Deployment:** one container that serves both the JSON API and the compiled SPA.

## Why the "click and log" discipline

Pain tracking dies when logging takes effort, and lag analysis dies when the
timestamps are wrong. So every surface is one or two taps — and the things you
log every day live on a one-tap strip you configure once — every write is
immediately reversible with a 5-second Undo, and every quick-log drawer carries a
`Now / -15m / -1h / -3h / Custom` strip so a late entry still lands at the right
time. Nothing is ever soft-deleted silently; definitions are archived instead of
deleted so historical logs keep their meaning.

## Built for the postnatal window

The default catalogs assume the thing you are tracking is **pelvic floor recovery
after birth**: heaviness/dragging, urine leak, urgency, gas or bowel leak, perineal
or C-section scar pain, pelvic girdle pain, belly domining — alongside the physio
that rebuilds it (lifts *and* release, deep core, diaphragm breathing, gradual
loading) and the things that actually set symptoms off in that season of life
(heavy lifting, car-seat lifts, coughing, straining, carrying the baby, long
standing).

None of it is prescriptive and none of it is permanent:

- **Add your own** — type a name in the quick-log drawer or in Settings; the app
  makes a preset out of it immediately.
- **Remove what is irrelevant** — the ✕ on any preset archives it (Undo offered),
  and archived presets keep their history so your charts do not change retroactively.
- **Reorder** — the button you tap most should be first.
- **Suggestion pool** — ~45 more postnatal presets (bleeding, pressure/bulge,
  constipation, neck and wrist pain from feeding, return-to-exercise-too-soon…)
  are offered as one-tap adds and disappear once you have them.

## What it looks like

All of it from a seeded demo account — no real health data anywhere in this repo.

| The four tiles | A symptom: severity, then the preset |
| --- | --- |
| ![The Log grid: Physio, Symptoms, Relief/Meds, Triggers](docs/media/log-grid.png) | ![The symptom drawer with the severity scale and time chips](docs/media/symptom-sheet.png) |

| History, with Undo still up | What follows a session, in words |
| --- | --- |
| ![Unified history feed with edit and delete on each row](docs/media/history.png) | ![The association card: counts, a matched baseline and one verdict word](docs/media/associations.png) |

| Settings: your presets and your data | Dark theme, same layout |
| --- | --- |
| ![Catalog manager with reorder and remove, plus CSV and JSON export](docs/media/settings.png) | ![The Log grid in dark mode](docs/media/log-dark.png) |

## Quick start (development)

```bash
# 1. API (http://127.0.0.1:8000)
cd backend
uv sync
uv run uvicorn app.main:app --reload

# 2. App (http://localhost:5173, proxies /api to :8000)
cd ../frontend
npm ci
npm run dev
```

For plain-HTTP local development the browser still accepts the session cookie on
`localhost`, but if you serve over a LAN IP set `SYMPHYSIO_COOKIE_SECURE=0`.

Seed data: registration creates 10 exercise, 10 symptom and 16 relief/trigger
presets, all editable in the quick-log drawer and in **Settings → Quick-tap
buttons**. For three weeks of plausible history — the data in every screenshot
above — run `python3 scripts/demo_seed.py` against a throwaway instance.

## Run it for real (one container)

```bash
docker compose up -d --build          # serves on 127.0.0.1:8090
```

Or pull a published image instead of building — the package is public, so a
deploy host needs no credentials:

```bash
docker pull ghcr.io/alecc08/symphysio:latest   # or the exact version you want
```

Put a TLS reverse proxy in front of it (Caddy/Traefik/nginx) — `Secure` cookies
and the CSP assume HTTPS. The container runs as uid `10001` on a read-only root
filesystem; the only writable paths are `/data` (the SQLite file) and `/tmp`.
See [docs/DEPLOYING.md](docs/DEPLOYING.md) for the proxy snippet, environment
reference and backup cron.

## Versioning and releases

The version of record is [`VERSION`](VERSION) — one line, plain semver. Merging a
PR to `main` whose `VERSION` has no `v<VERSION>` tag yet publishes a GitHub
Release (notes come from that version's section of
[CHANGELOG.md](CHANGELOG.md)) and builds `ghcr.io/alecc08/symphysio:<version>`.
So the release *is* the merge: there is nothing to run by hand.

A feature PR bumps `VERSION` and adds its `CHANGELOG.md` section in the same
branch. Docs-only and test-only PRs do not bump. What the numbers mean, and what
to do about a tag that is already public, is in
[docs/RELEASES.md](docs/RELEASES.md).

```bash
curl -fsS https://<host>/api/v1/openapi.json | python3 -c 'import json,sys;print(json.load(sys.stdin)["info"]["version"])'
```

## Quality gates

```bash
cd backend  && uv run pytest && uv run ruff check app tests
cd backend  && uv export --frozen --no-emit-project --format requirements-txt \
              | uv run pip-audit --strict --requirement=/dev/stdin
cd frontend && npm run build && npm audit --audit-level=high
```

GitHub Actions runs all of the above on every push and pull request, plus:

- `uv lock --check` and `npm ci --dry-run`, so a lock file can never drift from
  its manifest (Dependabot PRs are checked by exactly these two);
- a container build and a hardened smoke test, which also asserts that the
  running app reports the version in `VERSION`;
- a secret scan of history (gitleaks) and a static audit of the workflows
  themselves (zizmor);
- a weekly re-run of both dependency audits, because CVEs appear after the code
  was written.

## What it does

| Area | Detail |
| --- | --- |
| **Log** | A one-tap strip above four tiles (Physio, Symptoms, Relief/Meds, Triggers). A strip button logs immediately with the severity and length configured on it — up to 12 of them, yours to choose. A tile is: tap tile → tap preset → saved, with optional dose/effort/pain/severity/duration and retroactive time. |
| **Symptom durations** | A symptom entry is a span, not a moment: logging at 14:00 means *"hurting now, probably for the next 4 hours"*. Each preset has its own usual length; anything the app assumed is stamped and labelled assumed, everywhere — History, Insights, the CSV. Overlapping entries are one flare, so the cards report flares and hours beside taps, and re-tapping a running symptom extends it instead of starting a new one. |
| **History** | Unified chronological feed with filters, inline edit (severity, note, time) and delete with Undo. Plan events (appointments, programme changes, medication) ride in the same feed. |
| **Insights** | Counts and streak, gap-filled daily bars, whole-week adherence, one symptom against its own first two weeks, hour-of-day distribution, top presets, and a "what follows a session?" card that compares each exercise against matched control windows and says one of four fixed words about it. Charts are hand-built from divs, no chart dependency. |
| **Settings** | Catalog manager (add / rename / reorder / remove / restore, plus a suggested-preset pool), CSV and JSON export, sign out one or all devices. |
| **Language** | English and Québec French (`fr-CA`), chosen at sign-up or in Settings and remembered on the account *and* the device. It reaches the parts an English-only app hides: the server's own error text, the emailed links, the CSV header row, and how numbers and clock labels read — `4,6` and `9 h 05` in French, `4.6` and `9:05 a.m.` in English. Preset names are seeded in the language you signed up in and are never re-translated afterwards: those rows are your diary, not the app's chrome. |
| **Time zone** | The account can name its IANA zone (or fall back to the device, or to the server's `SYMPHYSIO_DEFAULT_TIMEZONE`), which decides where the day starts. Entries keep the offset they were written with, so changing it never redraws history. |
| **Account** | Sign-up picks a starting set from six tracking profiles (after childbirth, bladder & bowel, low back & girdle, shoulder & neck, hip & knee, or start empty) — presets only, never a restriction. Optional email confirmation (Resend, or nothing at all): a single-use 24 h link, a reminder banner, and a gate that is the admin's choice — `off`, `optional` (default) or `required`. Password reset by email link, token in the URL fragment. Sign-up itself can be closed with `SYMPHYSIO_ALLOW_REGISTRATION=0`. |
| **API** | `/api/v1` JSON only: auth, catalog, logs, timeline, analytics, export. Contract in [docs/API.md](docs/API.md). |

## Documentation

| File | Contents |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Request path, module map, SPA/API split |
| [docs/DATABASE.md](docs/DATABASE.md) | Schema rationale, time model, the association maths, migrations |
| [docs/API.md](docs/API.md) | Every endpoint, auth/CSRF rules, status codes |
| [docs/SECURITY.md](docs/SECURITY.md) | Threat model, headers, session and password handling |
| [docs/DEPLOYING.md](docs/DEPLOYING.md) | Container, reverse proxy, environment variables |
| [docs/BACKUPS.md](docs/BACKUPS.md) | Backup and restore, data portability |
| [docs/UI_DESIGN_SYSTEM.md](docs/UI_DESIGN_SYSTEM.md) | Palette, tiles, icon rules, the brand mark, motion rules |
| [docs/CREDITS.md](docs/CREDITS.md) | Attribution for the Rod of Asclepius geometry in the logo |
| [docs/RELEASES.md](docs/RELEASES.md) | Versioning, how a merge becomes a release, image tags |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What is next, designed before it is built |
| [CHANGELOG.md](CHANGELOG.md) | What shipped in each version |

## Status

Phase 1, 2 and 3 are implemented and covered by tests. Phase 3 is the insights
panel rebuilt to say only what a small diary can support (charts are hand-built,
no chart dependency), the tracking profiles offered at sign-up, plan events, and
password reset. Email confirmation is built — a hashed single-use token and a
24 h link — and it is the operator's choice how much it matters:
`SYMPHYSIO_EMAIL_CONFIRMATION` is `off`, `optional` (default: link plus a reminder
banner, never a lockout) or `required`. With no mail transport configured the app
behaves as if it were off. Since 0.3.0 the whole app speaks English and Québec
French, and a day boundary is an account setting instead of a guess — which
renamed every environment variable, see
[docs/DEPLOYING.md](docs/DEPLOYING.md).

Next, in [docs/ROADMAP.md](docs/ROADMAP.md): **WebAuthn passkeys**.

## License

MIT — see [LICENSE](LICENSE). One piece of artwork has its own holder (the
Twemoji Rod of Asclepius geometry in the logo, CC-BY 4.0): [NOTICE](NOTICE) and
[docs/CREDITS.md](docs/CREDITS.md).
