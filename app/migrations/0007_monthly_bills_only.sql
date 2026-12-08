DELETE FROM prices WHERE price_kind != 'billed';
ALTER TABLE prices DROP COLUMN price_kind;
