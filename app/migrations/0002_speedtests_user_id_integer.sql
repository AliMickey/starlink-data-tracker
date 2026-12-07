-- Make speedtests.user_id INTEGER, as the schema has always defined it.
-- On the live database the column was added by hand in 2022 as TEXT, so account ids
-- are stored as text ('12'). SQLite can't change a column's type in place, so this
-- rebuilds the table as SQLite documents: https://www.sqlite.org/lang_altertable.html#otheralter
-- Everything below runs in one transaction. If a check fails, nothing is changed.

-- Stop if anything depends on the table that the rebuild would silently drop.
CREATE TEMP TABLE check_dependents (
  n INTEGER CONSTRAINT "speedtests has indexes, triggers or views that this migration would drop" CHECK (n = 0)
);
INSERT INTO check_dependents SELECT count(*) FROM sqlite_master
  WHERE (type = 'index' AND tbl_name = 'speedtests')
     OR (type IN ('trigger', 'view') AND sql LIKE '%speedtests%');

-- Keep the AUTOINCREMENT counter, so ids of deleted results are never reused.
CREATE TEMP TABLE old_sequence AS SELECT seq FROM sqlite_sequence WHERE name = 'speedtests';

CREATE TABLE speedtests_new (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date_added TEXT NOT NULL,
  date_run TEXT NOT NULL,
  url TEXT NOT NULL,
  country TEXT,
  server TEXT,
  latency DECIMAL,
  download DECIMAL,
  upload DECIMAL,
  source TEXT,
  distance INTEGER,
  user_id INTEGER,
  FOREIGN KEY (user_id) REFERENCES users (id)
);

-- The INTEGER column turns '12' into 12 as rows are copied. A value that isn't a
-- whole number would stay text, which the check below refuses.
INSERT INTO speedtests_new (id, date_added, date_run, url, country, server, latency, download, upload, source, distance, user_id)
  SELECT id, date_added, date_run, url, country, server, latency, download, upload, source, distance, user_id FROM speedtests;

CREATE TEMP TABLE check_user_ids (
  n INTEGER CONSTRAINT "speedtests.user_id has values that are not whole numbers" CHECK (n = 0)
);
INSERT INTO check_user_ids SELECT count(*) FROM speedtests_new WHERE user_id IS NOT NULL AND typeof(user_id) != 'integer';

DROP TABLE speedtests;
ALTER TABLE speedtests_new RENAME TO speedtests;

UPDATE sqlite_sequence SET seq = max(seq, coalesce((SELECT seq FROM old_sequence), 0)) WHERE name = 'speedtests';
INSERT INTO sqlite_sequence (name, seq)
  SELECT 'speedtests', seq FROM old_sequence WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'speedtests');

DROP TABLE check_dependents;
DROP TABLE old_sequence;
DROP TABLE check_user_ids;
