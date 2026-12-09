-- SQLite schema for the production workflows (draft, used from step 3)
CREATE TABLE IF NOT EXISTS videos (
  id TEXT PRIMARY KEY,                -- e.g. 2026-12-15-silk-road-economics
  title TEXT,
  youtube_id TEXT,
  publish_at TEXT,
  status TEXT NOT NULL DEFAULT 'idea', -- topic_selected, script_final, assets_done, rendered, awaiting_gate3, video_approved, published, rejected, escalated, failed
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS clips (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id),
  start_s REAL NOT NULL, end_s REAL NOT NULL,
  hook TEXT, platform_status TEXT     -- JSON per platform
);
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id),
  gate INTEGER NOT NULL CHECK (gate = 3),        -- Jim's gate only
  decision TEXT NOT NULL CHECK (decision IN ('approved','rejected','changes')),
  note TEXT,
  decided_by TEXT NOT NULL DEFAULT 'jim', -- only the Telegram bot writes here
  decided_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS costs (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  video_id TEXT REFERENCES videos(id),
  service TEXT NOT NULL,              -- anthropic, elevenlabs, fal, hetzner, claude_pro
  units TEXT,                         -- e.g. '12000 in / 3000 out tokens'
  cost_eur_incl_vat REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_decisions (
  id INTEGER PRIMARY KEY,
  video_id TEXT REFERENCES videos(id),  -- NULL for niche/policy-level decisions
  gate TEXT NOT NULL,                   -- 'niche', '1', '2'
  options TEXT NOT NULL,                -- JSON: proposals
  critic TEXT, fact_check TEXT,         -- JSON: independent reviews
  scores TEXT,                          -- JSON: rubric per option
  decision TEXT NOT NULL,               -- chosen option or 'escalate'
  rationale TEXT NOT NULL,
  decided_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS events (            -- live activity feed (Telegram, later the dashboard)
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  agent TEXT NOT NULL,                          -- researcher, scriptwriter, critic, fact-checker, general-manager, asset-producer, render-engine, analyst
  video_id TEXT,
  message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topics (            -- backlog of topics chosen at Gate 1 but not started yet
  id INTEGER PRIMARY KEY,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  title TEXT NOT NULL,
  brief TEXT NOT NULL,                          -- JSON: angle, why, affiliate, risk
  used INTEGER NOT NULL DEFAULT 0
);
