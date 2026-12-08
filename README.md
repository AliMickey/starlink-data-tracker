# Starlink Data Tracker
Community maintained database for Starlink data.

https://starlinktrack.com

![image](https://user-images.githubusercontent.com/60691199/206889964-3fc4651e-7e67-41b7-b845-299589c6a2e3.png)

## Features
- **Firmware:** firmware, software and hardware versions, kept for history.
- **Speedtests:** Speedtest.net results submitted through the website, the [Discord](https://discord.gg/Rr2u4ystEe) and the API.
- **Prices:** monthly residential bills reported by users, mapped by area in each country's currency and worldwide in US dollars.
- **Network:** your IP address, Point of Presence and location, plus a community map of where Starlink IPv4 and IPv6 have been seen.

## Motivation
The existing [spreadsheet](https://docs.google.com/spreadsheets/d/1nsdLZ34VVX1qNVlDlAErzLov-fb_ZWgpYAQJWp_W8ic) solution was cumbersome and very messy.

## Deploying
The code is built into the image, and only `instance/` (config, database, backups) and the Discord bot's `.env` are mounted. Deploy by pulling and rebuilding, for example from cron:

```
*/15 * * * * cd /home/user1/apps/starlink-data-tracker && git pull -q && docker compose up -d --build && docker image prune -f
```

The container applies database migrations when it starts and backs up the database to `instance/backups/` every night, keeping 14 days.

## Development
- **Database changes:** add the next numbered SQL file to `app/migrations/`, and never edit one that has been applied. `flask --app app db-status` shows what's applied.
- **Plans and prices:** `app/functions/catalog.py`.
- **Bundled data:** `scripts/build_places.py` (towns), `build_countries.py` (country shapes) and `build_airports.py` (PoP names) rebuild the files in `app/data/` and `app/static/other/`.

## Credits
[Flask](https://flask.palletsprojects.com), [Bootstrap](https://getbootstrap.com), [MapLibre](https://maplibre.org), [OpenFreeMap](https://openfreemap.org) and [OpenStreetMap](https://www.openstreetmap.org/copyright), [GeoNames](https://www.geonames.org) (CC BY 4.0), [Natural Earth](https://www.naturalearthdata.com), [OurAirports](https://ourairports.com/data/), [Exchange Rate API](https://www.exchangerate-api.com), and Starlink's published [GeoIP](https://geoip.starlinkisp.net/feed.csv) and [PoP](https://geoip.starlinkisp.net/pops.csv) feeds.
