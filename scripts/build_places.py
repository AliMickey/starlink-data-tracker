import csv, gzip, io, os, urllib.request, zipfile

GEONAMES_URL = "https://download.geonames.org/export/{path}"
PLACE_FEATURES = {"PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLA5", "PPLC", "PPLF", "PPLG", "PPLL", "PPLR", "PPLS", "PPLX"}
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "data")


def download(path):
    return urllib.request.urlopen(GEONAMES_URL.format(path=path), timeout=300).read()


def zipText(data, name):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name).decode("utf-8")


def write(name, header, records):
    with gzip.GzipFile(os.path.join(OUT, name), "wb", mtime=0) as raw, io.TextIOWrapper(raw, encoding="utf-8", newline="") as text:
        writer = csv.writer(text)
        writer.writerow(header)
        writer.writerows(records)


def main():
    os.makedirs(OUT, exist_ok=True)

    countries = {}
    for line in download("dump/countryInfo.txt").decode("utf-8").splitlines():
        fields = line.split("\t")
        if line.startswith("#") or len(fields) < 11 or not fields[10]:
            continue
        countries[fields[0]] = (fields[4], fields[10])
    write("countries.csv.gz", ["code", "name", "currency"], sorted((code, name, currency) for code, (name, currency) in countries.items()))

    regions = {}
    for line in download("dump/admin1CodesASCII.txt").decode("utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 2:
            regions[fields[0]] = fields[1]

    places = set()
    for line in zipText(download("dump/cities1000.zip"), "cities1000.txt").splitlines():
        fields = line.split("\t")
        if fields[7] not in PLACE_FEATURES or fields[8] not in countries:
            continue
        ascii = fields[2] if fields[2] != fields[1] else ""
        region = fields[10] if fields[8] == "US" else regions.get(f"{fields[8]}.{fields[10]}", "")
        places.add((fields[1], ascii, fields[8], region, round(float(fields[4]), 4), round(float(fields[5]), 4), int(fields[14] or 0)))
    write("places.csv.gz", ["name", "ascii", "country", "region", "lat", "lng", "population"], sorted(places))
    print(f"{len(countries)} countries, {len(places)} places")


if __name__ == "__main__":
    main()
