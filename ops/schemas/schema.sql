-- SQLite schema for the production workflows (draft, used from step 3)
CREATE TABLE videos (
  id TEXT PRIMARY KEY,                -- e.g. 2026-12-15-silk-road-economics
  title TEXT,
  status TEXT NOT NULL DEFAULT 'idea', -- idea, topic_approved, script_draft, script_approved, assets_done, rendered, video_approved, published, failed
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE clips (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id),
  start_s REAL NOT NULL, end_s REAL NOT NULL,
  hook TEXT, platform_status TEXT     -- JSON per platform
);
CREATE TABLE approvals (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id),
  gate INTEGER NOT NULL CHECK (gate IN (1,2,3)),
  decision TEXT NOT NULL CHECK (decision IN ('approved','rejected','changes')),
  note TEXT,
  decided_by TEXT NOT NULL DEFAULT 'jim', -- only the Telegram bot writes here
  decided_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE costs (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  video_id TEXT REFERENCES videos(id),
  service TEXT NOT NULL,              -- anthropic, elevenlabs, fal, hetzner, claude_pro
  units TEXT,                         -- e.g. '12000 in / 3000 out tokens'
  cost_eur_incl_vat REAL NOT NULL
);
