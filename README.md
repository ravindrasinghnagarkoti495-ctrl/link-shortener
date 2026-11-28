# Snip: link shortener + QR codes

[![CI](https://github.com/ravindrasinghnagarkoti495-ctrl/link-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/ravindrasinghnagarkoti495-ctrl/link-shortener/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Cloudflare Workers](https://img.shields.io/badge/Cloudflare%20Workers-F38020?logo=cloudflare&logoColor=white)

**Live:** https://snip.rsnsnip.workers.dev

<p align="center">
  <img src="docs/screenshot.png" alt="Snip link shortener page in night mode: paste a link, your saved links, and the three-step how it works section" width="720">
</p>

A small link shortener with click stats and a QR code generator. The backend is FastAPI, and
the front end is plain HTML, CSS and JS with no build step.

The same code runs in two places: as a normal server with SQLite (Docker / uvicorn), or as a
**Cloudflare Python Worker** with **D1** as the database.

- paste a long link and get a short one like `snip.app/DgnXijj`, or pick your own name (`snip.app/my-cv`)
- every short link comes with a QR code you can download as PNG or SVG
- see how many times each link was clicked, a 7-day chart and where the clicks came from
- set links to stop working after 1, 7, 30 or 90 days
- a separate QR tool for any link or text, with colour presets and a size slider that shows
  the real PNG size
- day / night switch; a circle of the new colour sweeps out from it (GPU-only animation), and the choice
  is remembered
- fluid motion: soft blobs drift behind the page and follow the pointer, the heading's words
  float away at different speeds as you scroll, and cards lean with scroll speed before
  settling back. It's plain canvas and spring physics (`public/static/fluid.js`), and it
  switches off for anyone who prefers reduced motion

## Running it locally

With Docker:

```bash
docker compose up --build
```

Or with Python:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements/server.txt
uvicorn snip.server:app --app-dir src --reload
```

Then open http://localhost:8000. The API docs are at http://localhost:8000/api/docs.

Settings come from environment variables:

| Variable | Default | What it does |
|---|---|---|
| `DATABASE_PATH` | `data/links.db` | where the SQLite file is stored |
| `PUBLIC_BASE_URL` | the address you opened | domain used in short links, e.g. `https://snip.app` |
| `CREATE_LIMIT_PER_MINUTE` | `30` | how many links one IP can create per minute |

## Deploying to Cloudflare

You need [uv](https://docs.astral.sh/uv/) and Node.js. `pywrangler` is Cloudflare's tool for
Python Workers; it accepts all the usual `wrangler` commands.

```bash
uv sync                                         # installs pywrangler
uv run pywrangler login                         # opens the browser once
uv run pywrangler d1 create snip                # prints a database_id
# paste that id into wrangler.jsonc ("database_id")
uv run pywrangler d1 migrations apply snip --remote
uv run pywrangler deploy
```

After the first setup, redeploying is one command (it uses Docker, so Node and uv don't
need to be installed, and asks for the API token if it isn't set):

```bash
./scripts/deploy.sh
```

It goes live at `https://snip.<your-subdomain>.workers.dev`. To try the Worker on your machine
first, with a local D1:

```bash
uv run pywrangler d1 migrations apply snip --local
uv run pywrangler dev
```

On Cloudflare:

- `public/` (the page, CSS and JS) is served by Cloudflare's static assets, so those requests
  never wake up Python. Only API calls and short codes reach the Worker.
- the database is D1 instead of a SQLite file. `db.py` has a small adapter for each, with
  the same three methods, so `links.py` doesn't know which one it's talking to.
- short links use whatever domain the request came in on, so no extra config is needed.

## API

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/links` | create a short link. Body: `{"url": "...", "alias": "optional", "expires_in_days": 30}` |
| `GET` | `/api/links/{code}` | link details plus clicks, last click, clicks per day and top referrers |
| `DELETE` | `/api/links/{code}` | delete a link. Needs the `X-Manage-Token` header |
| `GET` | `/api/links/{code}/qr` | QR code for the short link (`?format=svg&size=10&fg=13213f&bg=ffffff`) |
| `GET` | `/api/qr?data=...` | QR code for any text, same options |
| `GET` | `/{code}` | redirects to the original link and counts the click |

```bash
curl -X POST localhost:8000/api/links \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://github.com/ravindrasinghnagarkoti495-ctrl", "alias": "ravi-gh"}'
```

```json
{
  "code": "ravi-gh",
  "url": "https://github.com/ravindrasinghnagarkoti495-ctrl",
  "short_url": "http://localhost:8000/ravi-gh",
  "qr_url": "http://localhost:8000/api/links/ravi-gh/qr",
  "created_at": "2026-11-28T04:30:00+00:00",
  "expires_at": null,
  "manage_token": "Jn3r…"
}
```

## How it works

```
src/
  worker.py        entry point on Cloudflare
  snip/
    server.py      entry point for uvicorn / Docker
    main.py        routes, error pages, wiring
    links.py       creating links, validation, click stats (all the SQL is here)
    db.py          async adapters for SQLite and D1
    qr.py          QR codes with segno
    ratelimit.py   token bucket per IP
    config.py      settings from environment variables
public/            the front end (index.html, static/app.js, static/style.css)
migrations/        database schema (a D1 migration, also run on SQLite)
wrangler.jsonc     Cloudflare config
tests/
```

Some things I thought about while building it:

- **Short codes.** Codes are 7 random characters from `a-z A-Z 0-9`, which gives about 3.5
  trillion combinations. They come from `secrets`, not `random`, so nobody can guess the
  next one. If a code is already taken, it tries again.
- **302, not 301.** Browsers cache a 301 forever, so the second time someone clicks a link
  they'd skip the server and the click wouldn't be counted. A 302 with `Cache-Control: no-store`
  makes every click go through.
- **Deleting without accounts.** There are no logins. When you create a link you get a
  random `manage_token`, and only that token can delete the link. The database stores just a
  SHA-256 hash of it, and the check uses a constant-time compare. The front end keeps the
  token in your browser next to the link.
- **What can be shortened.** Only `http://` and `https://` links. `javascript:` or `data:`
  links could run code when someone clicks, so they're rejected. Links that point back to the
  shortener itself are rejected too, since they could redirect in a loop.
- **Spam.** Creating links is rate limited per IP with a token bucket: 30 per minute, and the
  bucket refills gradually rather than all at once.
- **Clicks.** Each click stores the time and just the referrer's domain (`linkedin.com`), not
  the full URL or any personal data. Stats are calculated with SQL `GROUP BY` when you ask
  for them.
- **SQLite locally, D1 on Cloudflare.** D1 speaks the same SQL as SQLite, so the queries are
  shared and only the adapter in `db.py` differs. Locally, WAL mode lets a redirect read while
  a click is being written.
- **Async all the way.** D1 calls are async, so the store and routes are async too. The
  SQLite adapter just wraps the normal blocking calls.

## Tests

```bash
pip install -r requirements/dev.txt
pytest
```

41 tests cover creating and following links, custom names, validation, expiry, deleting
with and without the token, click stats and referrers, QR codes in both formats, the rate
limiter, code collisions and the D1 adapter. CI also builds the Docker image and checks a real redirect.

## Ideas for later

- [ ] Redis cache in front of the redirect lookup
- [ ] accounts, so links follow you across devices
- [ ] country / device breakdown for clicks
- [ ] bulk shortening from a CSV
- [ ] logo in the middle of the QR code
