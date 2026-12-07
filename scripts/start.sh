#!/bin/bash
service cron start
# Back up the database and apply any new migrations before the site starts.
# A failed migration is rolled back, so the site still starts on the unchanged database.
python3 -m flask --app app migrate-db || echo "DATABASE MIGRATION FAILED (see the error above). The site is starting on the unchanged database."
nohup python3 discord-bot/bot.py &
gunicorn -w 2 -b 0.0.0.0:80 "app:create_app()"
