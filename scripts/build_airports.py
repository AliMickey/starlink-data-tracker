import csv, gzip, io, os, re, urllib.request

SOURCE_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "data", "airports.csv.gz")
PREFERENCE = ["large_airport", "medium_airport", "small_airport", "seaplane_base", "heliport", "balloonport", "closed"]


def main():
    text = urllib.request.urlopen(SOURCE_URL, timeout=300).read().decode("utf-8")
    best = {}
    for row in csv.DictReader(io.StringIO(text)):
        code, city = row["iata_code"].strip().lower(), re.sub(r"\s*\(.*?\)", "", row["municipality"]).strip()
        if not re.fullmatch(r"[a-z]{3}", code) or not city or not row["iso_country"]:
            continue
        rank = PREFERENCE.index(row["type"]) if row["type"] in PREFERENCE else len(PREFERENCE)
        if code not in best or rank < best[code][0]:
            best[code] = (rank, city, row["iso_country"])
    with gzip.GzipFile(OUT, "wb", mtime=0) as raw, io.TextIOWrapper(raw, encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["iata", "city", "country"])
        writer.writerows(sorted((code, city, country) for code, (rank, city, country) in best.items()))
    print(f"{len(best)} airports, {os.path.getsize(OUT) // 1024} KB")


if __name__ == "__main__":
    main()
