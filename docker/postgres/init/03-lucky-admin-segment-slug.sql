-- Run once on `platform` if tables predate segment_slug (create_all does not add columns).
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS segment_slug VARCHAR(64);
ALTER TABLE invitations ADD COLUMN IF NOT EXISTS segment_slug VARCHAR(64);