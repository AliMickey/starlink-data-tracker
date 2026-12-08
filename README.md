# Starlink Data Tracker
## Description
Community maintained database for Starlink data.

https://starlinktrack.com

![image](https://user-images.githubusercontent.com/60691199/206889964-3fc4651e-7e67-41b7-b845-299589c6a2e3.png)


## Features
### Firmware
Firmware, software, and hardware versions are collected for historical purpose. This allows us to compare and curate notes for each revision.

### Speedtests
Tracking the performance of any ISP is important for accountability, we make use of Speedtest.net's services to store results from users. Data is captured via the website form, the official [Discord](https://discord.gg/Rr2u4ystEe) channel and via user submitted results via the API. (Note: Ookla has stopped providing the country code in speedtest results, so the country is looked up from the test server in Speedtest.net's public server list).

### Prices
Starlink sets residential prices by address and changes them every few months. Users report the monthly price on their bill for their plan, in their own currency, with the bill date. Each country has a map in its currency, and the worldwide map converts prices to US dollars at the exchange rate for each price's date (rates from [Exchange Rate API](https://www.exchangerate-api.com), refreshed daily by `flask update-rates`). Only the H3 hexagon around each report (about 17 km across) is stored.

Plans, standard prices, tax conventions and currency formats live in `app/functions/catalog.py`. To add a plan, add it to `PLANS`; to add a type of plan that isn't tied to an address (such as Roam), add a category with `fixedLocation: False`. Locations are searched offline using [GeoNames](https://www.geonames.org) (CC BY 4.0); `scripts/build_places.py` rebuilds them.

### Network
An easy way to check your IP address, Point of Presence and region. Visits from Starlink connections add the visitor's address block (a /24 for IPv4 or a /48 for IPv6, never the full address) to a community map of where IPv4 and IPv6 have been seen, with the Point of Presence each block uses, when it was first and last seen, and on how many days. PoPs are read from Starlink's reverse DNS (`customer.<code>.isp.starlink.com`), and `app/functions/pops.py` maps codes such as `sydyaus1` to place names; codes not listed there are shown as they are.

## Motivation
The existing [spreadsheet](https://docs.google.com/spreadsheets/d/1nsdLZ34VVX1qNVlDlAErzLov-fb_ZWgpYAQJWp_W8ic) solution was cumbersome and very messy.

## Database migrations
Schema changes live in `app/migrations/` as numbered SQL files. To change the schema, add the next file, for example `0002_add_prices.sql`, and never edit one that has already been applied.

- `flask --app app migrate-db` backs up the database to `instance/backups/`, then applies pending migrations. Each file runs in a single transaction, so a failed migration leaves the database unchanged. The container runs this on every start.
- `flask --app app db-status` lists applied and pending migrations and warns if the database differs from what they define. It never changes anything.

Migration files must not contain `BEGIN`, `COMMIT` or `ROLLBACK`. They can call `ip_block(ip)`, which returns the address block an IP belongs to. On a new machine, `migrate-db` creates the database from scratch.

## Deploying
The code is built into the image. Only `instance/` (config, database, backups) and the Discord bot's `.env` are mounted from the host. To deploy, pull and rebuild:

```
*/15 * * * * cd /home/user1/apps/starlink-data-tracker && git pull -q && docker compose up -d --build && docker image prune -f
```

When nothing has changed, the build is fully cached and the running container is left alone. The container backs up the database to `instance/backups/` every night, and deletes backups older than 14 days.

Migration 0008 converts the Network page's stored IP addresses into address blocks. While it runs, it looks up the PoP of each block seen in the last 90 days from the most recent address in it (at most two minutes of lookups, so a slow DNS server can't hold up the deploy). Older blocks are left without a PoP because Starlink may have moved them since; they get one the next time someone on them visits.

## Technologies Used
[Flask](https://flask.palletsprojects.com),
[Bootstrap](https://getbootstrap.com),
[Docker](https://www.docker.com),
[MapLibre](https://maplibre.org) with [OpenFreeMap](https://openfreemap.org) tiles

Country shapes on the maps come from [Natural Earth](https://www.naturalearthdata.com) (public domain); `scripts/build_countries.py` rebuilds them.
