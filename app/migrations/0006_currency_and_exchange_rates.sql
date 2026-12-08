ALTER TABLE prices ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD';

CREATE TABLE exchange_rates (
  date TEXT NOT NULL,
  currency TEXT NOT NULL,
  per_usd DECIMAL NOT NULL,
  PRIMARY KEY (date, currency)
);
