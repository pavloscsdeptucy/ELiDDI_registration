CREATE TABLE IF NOT EXISTS participants (
  id            INTEGER PRIMARY KEY,
  reference     TEXT NOT NULL UNIQUE,          -- pseudonym sent to the ELiDDI backend
  respondent_id TEXT,                          -- backend's opaque id (joins exported diaries)
  first_name    TEXT NOT NULL,
  last_name     TEXT NOT NULL,
  email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
  status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','withdrawn')),
  email_sent_at TEXT,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consent_events (
  id              INTEGER PRIMARY KEY,
  participant_id  INTEGER NOT NULL REFERENCES participants(id),
  consent_version TEXT NOT NULL,
  language        TEXT NOT NULL,
  consent_given   INTEGER NOT NULL CHECK (consent_given IN (0,1)),
  consented_at    TEXT NOT NULL                -- UTC, set by the server
);

-- One row per participant: latest consent decision
CREATE VIEW IF NOT EXISTS consent_overview AS
SELECT p.reference, p.respondent_id, p.first_name, p.last_name, p.email,
       c.consent_given, c.consent_version, c.language, c.consented_at
FROM participants p
JOIN consent_events c ON c.id = (
  SELECT id FROM consent_events WHERE participant_id = p.id
  ORDER BY consented_at DESC, id DESC LIMIT 1);
