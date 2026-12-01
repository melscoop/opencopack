CREATE TABLE IF NOT EXISTS claims (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  plant_slug TEXT NOT NULL,
  plant_name TEXT,
  name TEXT NOT NULL,
  role TEXT,
  email TEXT NOT NULL,
  phone TEXT,
  change_type TEXT NOT NULL,
  details TEXT,
  status TEXT NOT NULL,
  verification TEXT NOT NULL,
  verify_reason TEXT,
  email_domain TEXT,
  site_domain TEXT,
  verify_nonce TEXT,
  verify_expires TEXT,
  verified_at TEXT,
  assigned_to TEXT
);
CREATE INDEX IF NOT EXISTS claims_status ON claims(status);
CREATE INDEX IF NOT EXISTS claims_plant ON claims(plant_slug);
CREATE INDEX IF NOT EXISTS claims_created ON claims(created_at);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  claim_id TEXT NOT NULL,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_claim ON notes(claim_id);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  claim_id TEXT,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS audit_claim ON audit(claim_id);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
CREATE TABLE IF NOT EXISTS rl (
  k TEXT NOT NULL,
  win INTEGER NOT NULL,
  n INTEGER NOT NULL,
  PRIMARY KEY (k, win)
);
-- Correspondence snapshot for /admin/correspondence (pushed by the ops-box sync script; one row).
CREATE TABLE IF NOT EXISTS corr_snapshot (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  data TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  rows INTEGER NOT NULL
);
