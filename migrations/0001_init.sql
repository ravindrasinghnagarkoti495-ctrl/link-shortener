-- Schema for links and their clicks. Used as a D1 migration on Cloudflare and run
-- directly against SQLite when the app runs with Docker or uvicorn.

CREATE TABLE IF NOT EXISTS links (
    code        TEXT PRIMARY KEY,
    url         TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    expires_at  TEXT,
    token_hash  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clicks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL REFERENCES links(code) ON DELETE CASCADE,
    clicked_at  TEXT NOT NULL,
    referrer    TEXT
);

CREATE INDEX IF NOT EXISTS clicks_by_code ON clicks (code, clicked_at);
