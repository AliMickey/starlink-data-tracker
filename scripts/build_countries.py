import json, os, re, urllib.request

SOURCE_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_admin_0_countries.geojson"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "static", "other", "countries.json")
TOLERANCE = 0.03
MIN_AREA = 0.02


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


def polygons(geometry):
    return geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]


def main():
    source = json.load(urllib.request.urlopen(SOURCE_URL, timeout=300))
    features = []
    for feature in source["features"]:
        code = feature["properties"]["ISO_A2_EH"]
        if not re.fullmatch(r"[A-Z]{2}", code):
            continue
        parts = polygons(feature["geometry"])
        largest = max(parts, key=lambda polygon: area(polygon[0]))
        shapes = []
        for polygon in parts:
            if polygon is not largest and area(polygon[0]) < MIN_AREA:
                continue
            outer = rounded(simplify(polygon[0], TOLERANCE), 2)
            if outer is None and polygon is largest:
                outer = rounded(polygon[0], 4)
            if outer is None:
                continue
            holes = [rounded(simplify(hole, TOLERANCE), 2) for hole in polygon[1:] if area(hole) >= MIN_AREA]
            shapes.append([outer] + [hole for hole in holes if hole])
        features.append({"type": "Feature", "properties": {"code": code, "name": feature["properties"]["NAME"]}, "geometry": {"type": "MultiPolygon", "coordinates": shapes}})
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, separators=(",", ":"), ensure_ascii=False)
    print(f"{len(features)} countries, {os.path.getsize(OUT) // 1024} KB")


if __name__ == "__main__":
    main()
