UPDATE users SET discord_id = NULL WHERE trim(discord_id) IN ('', 'None');
