import csv, gzip, io, json, os, re, sys, urllib.request, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "app", "data")
GEONAMES_URL = "https://download.geonames.org/export/{path}"
NATURAL_EARTH_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_admin_0_countries.geojson"
AIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
PLACE_FEATURES = {"PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLA5", "PPLC", "PPLF", "PPLG", "PPLL", "PPLR", "PPLS", "PPLX"}
SHAPE_TOLERANCE = 0.03
SHAPE_MIN_AREA = 0.02
AIRPORT_PREFERENCE = ["large_airport", "medium_airport", "small_airport", "seaplane_base", "heliport", "balloonport", "closed"]


def download(url):
    return urllib.request.urlopen(url, timeout=300).read()


def writeCsv(name, header, records):
    with gzip.GzipFile(os.path.join(DATA, name), "wb", mtime=0) as raw, io.TextIOWrapper(raw, encoding="utf-8", newline="") as text:
        writer = csv.writer(text)
        writer.writerow(header)
        writer.writerows(records)


def places():
    countries = {}
    for line in download(GEONAMES_URL.format(path="dump/countryInfo.txt")).decode("utf-8").splitlines():
        fields = line.split("\t")
        if line.startswith("#") or len(fields) < 11 or not fields[10]:
            continue
        countries[fields[0]] = (fields[4], fields[10])
    writeCsv("countries.csv.gz", ["code", "name", "currency"], sorted((code, name, currency) for code, (name, currency) in countries.items()))

    regions = {}
    for line in download(GEONAMES_URL.format(path="dump/admin1CodesASCII.txt")).decode("utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 2:
            regions[fields[0]] = fields[1]

    found = set()
    with zipfile.ZipFile(io.BytesIO(download(GEONAMES_URL.format(path="dump/cities1000.zip")))) as archive:
        lines = archive.read("cities1000.txt").decode("utf-8").splitlines()
    for line in lines:
        fields = line.split("\t")
        if fields[7] not in PLACE_FEATURES or fields[8] not in countries:
            continue
        ascii = fields[2] if fields[2] != fields[1] else ""
        region = fields[10] if fields[8] == "US" else regions.get(f"{fields[8]}.{fields[10]}", "")
        found.add((fields[1], ascii, fields[8], region, round(float(fields[4]), 4), round(float(fields[5]), 4), int(fields[14] or 0)))
    writeCsv("places.csv.gz", ["name", "ascii", "country", "region", "lat", "lng", "population"], sorted(found))
    print(f"places: {len(countries)} countries, {len(found)} places")


def simplify(points, tolerance):
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (ax, ay), (bx, by) = points[first], points[last]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** 0.5
        furthest, index = 0.0, None
        for i in range(first + 1, last):
            px, py = points[i]
            distance = abs(dy * (px - ax) - dx * (py - ay)) / length if length else ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
            if distance > furthest:
                furthest, index = distance, i
        if index is not None and furthest > tolerance:
            keep[index] = True
            stack += [(first, index), (index, last)]
    return [point for point, kept in zip(points, keep) if kept]


def area(ring):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:]))) / 2


def rounded(ring, decimals):
    result = []
    for x, y in ring:
        point = [round(x, decimals), round(y, decimals)]
        if not result or result[-1] != point:
            result.append(point)
    return result if len(result) >= 4 else None


def shapes():
    source = json.loads(download(NATURAL_EARTH_URL))
    features = []
    for feature in source["features"]:
        code = feature["properties"]["ISO_A2_EH"]
        if not re.fullmatch(r"[A-Z]{2}", code):
            continue
        geometry = feature["geometry"]
        parts = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        largest = max(parts, key=lambda polygon: area(polygon[0]))
        polygons = []
        for polygon in parts:
            if polygon is not largest and area(polygon[0]) < SHAPE_MIN_AREA:
                continue
            outer = rounded(simplify(polygon[0], SHAPE_TOLERANCE), 2)
            if outer is None and polygon is largest:
                outer = rounded(polygon[0], 4)
            if outer is None:
                continue
            holes = [rounded(simplify(hole, SHAPE_TOLERANCE), 2) for hole in polygon[1:] if area(hole) >= SHAPE_MIN_AREA]
            polygons.append([outer] + [hole for hole in holes if hole])
        features.append({"type": "Feature", "properties": {"code": code, "name": feature["properties"]["NAME"]}, "geometry": {"type": "MultiPolygon", "coordinates": polygons}})
    out = os.path.join(ROOT, "app", "static", "other", "countries.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, separators=(",", ":"), ensure_ascii=False)
    print(f"shapes: {len(features)} countries, {os.path.getsize(out) // 1024} KB")


def airports():
    best = {}
    for row in csv.DictReader(io.StringIO(download(AIRPORTS_URL).decode("utf-8"))):
        code, city = row["iata_code"].strip().lower(), re.sub(r"\s*\(.*?\)", "", row["municipality"]).strip()
        if not re.fullmatch(r"[a-z]{3}", code) or not city or not row["iso_country"]:
            continue
        rank = AIRPORT_PREFERENCE.index(row["type"]) if row["type"] in AIRPORT_PREFERENCE else len(AIRPORT_PREFERENCE)
        if code not in best or rank < best[code][0]:
            best[code] = (rank, city, row["iso_country"])
    writeCsv("airports.csv.gz", ["iata", "city", "country"], sorted((code, city, country) for code, (rank, city, country) in best.items()))
    print(f"airports: {len(best)} airports")


BUILDERS = {"places": places, "shapes": shapes, "airports": airports}

if __name__ == "__main__":
    chosen = sys.argv[1:] or list(BUILDERS)
    unknown = [name for name in chosen if name not in BUILDERS]
    if unknown:
        raise SystemExit(f"unknown: {', '.join(unknown)}. Choose from {', '.join(BUILDERS)}")
    os.makedirs(DATA, exist_ok=True)
    for name in chosen:
        BUILDERS[name]()
