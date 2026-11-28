# Snip: link shortener + QR codes

[![CI](https://github.com/ravindrasinghnagarkoti495-ctrl/link-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/ravindrasinghnagarkoti495-ctrl/link-shortener/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)

A small link shortener with click stats and a QR code generator. The backend is FastAPI and
SQLite, and the front end is plain HTML, CSS and JS served by the same app, with no build step.

- paste a long link and get a short one like `snip.app/DgnXijj`, or pick your own name (`snip.app/my-cv`)
- every short link comes with a QR code you can download as PNG or SVG
- see how many times each link was clicked, a 7-day chart and where the clicks came from
- set links to stop working after 1, 7, 30 or 90 days
- a separate QR tool for any link or text, with colour presets and size

## Running it

With Docker:

```bash
docker compose up --build
```

Or with Python:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Then open http://localhost:8000. The API docs are at http://localhost:8000/api/docs.

Settings come from environment variables:

| Variable | Default | What it does |
|---|---|---|
| `DATABASE_PATH` | `data/links.db` | where the SQLite file is stored |
| `PUBLIC_BASE_URL` | the address you opened | domain used in short links, e.g. `https://snip.app` |
| `CREATE_LIMIT_PER_MINUTE` | `30` | how many links one IP can create per minute |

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
app/
  main.py        routes, error pages, wiring
  links.py       creating links, validation, click stats (all the SQL is here)
  qr.py          QR codes with segno
  ratelimit.py   token bucket per IP
  db.py          SQLite connection and schema
  config.py      settings from environment variables
  static/        the front end (index.html, app.js, style.css)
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
- **SQLite.** One file, nothing to set up, and plenty fast for this. WAL mode lets the
  redirect read while a click is being written. Moving to Postgres would only change `db.py`
  and the SQL in `links.py`.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

39 tests cover creating and following links, custom names, validation, expiry, deleting
with and without the token, click stats and referrers, QR codes in both formats, the rate
limiter and code collisions. CI also builds the Docker image and checks a real redirect.

## Ideas for later

- [ ] Redis cache in front of the redirect lookup
- [ ] accounts, so links follow you across devices
- [ ] country / device breakdown for clicks
- [ ] bulk shortening from a CSV
- [ ] logo in the middle of the QR code
