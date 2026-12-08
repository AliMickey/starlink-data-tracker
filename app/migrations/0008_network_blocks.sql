CREATE TABLE network_blocks (
  block TEXT PRIMARY KEY,
  protocol_type TEXT NOT NULL,
  country TEXT,
  pop TEXT,
  days_seen INTEGER NOT NULL DEFAULT 1,
  first_seen TEXT,
  last_seen TEXT
);

INSERT INTO network_blocks (block, protocol_type, country, pop, days_seen, first_seen, last_seen)
WITH addresses AS (
  SELECT id, ip, ip_block(ip) AS block, protocol_type, country, datetime(date_seen) AS seen
  FROM network
  WHERE ip_block(ip) IS NOT NULL
),
newest AS (
  SELECT block, ip, protocol_type, country, row_number() OVER (PARTITION BY block ORDER BY seen DESC, id DESC) AS position
  FROM addresses
),
totals AS (
  SELECT block, count(DISTINCT date(seen)) AS days, min(seen) AS first_seen, max(seen) AS last_seen
  FROM addresses
  GROUP BY block
)
SELECT newest.block, newest.protocol_type, newest.country,
  CASE WHEN totals.last_seen >= datetime('now', '-90 days') THEN ip_pop(newest.ip) END,
  max(totals.days, 1), totals.first_seen, totals.last_seen
FROM newest JOIN totals USING (block)
WHERE newest.position = 1;

DROP TABLE network;
ALTER TABLE network_blocks RENAME TO network;
