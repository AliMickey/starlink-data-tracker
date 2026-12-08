CREATE TABLE prices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date_added TEXT NOT NULL,
  price_date TEXT NOT NULL,
  plan TEXT NOT NULL,
  monthly_price DECIMAL NOT NULL,
  price_kind TEXT NOT NULL,
  upfront_fee DECIMAL,
  country TEXT NOT NULL,
  region TEXT,
  cell TEXT NOT NULL,
  location_method TEXT,
  on_starlink_ip BOOLEAN,
  user_id INTEGER,
  status TEXT NOT NULL DEFAULT 'visible',
  FOREIGN KEY (user_id) REFERENCES users (id)
);

CREATE INDEX prices_cell ON prices (cell);
CREATE INDEX prices_price_date ON prices (price_date);
