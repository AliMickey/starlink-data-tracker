UPDATE users SET time_zone = 'UTC' WHERE time_zone IS NULL OR trim(time_zone) IN ('', 'None');
