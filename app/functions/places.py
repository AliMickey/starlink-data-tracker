import bisect, csv, gzip, math, os, re, sys, unicodedata
from array import array
from functools import lru_cache

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
KM_PER_DEGREE = 111.32
ABBREVIATIONS = {'saint': 'st', 'mount': 'mt', 'fort': 'ft'}
ABBREVIATION_PATTERN = re.compile(r'\b(saint|mount|fort)\b')
DROPPED = str.maketrans('', '', ".'")


def rows(name):
    with gzip.open(os.path.join(DATA_DIR, name), 'rt', encoding='utf-8', newline='') as f:
        reader = csv.reader(f)
        next(reader)
        yield from reader


def normalize(text):
    text = text.lower()
    if not text.isascii():
        text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    text = text.translate(DROPPED)
    if 'saint' in text or 'mount' in text or 'fort' in text:
        text = ABBREVIATION_PATTERN.sub(lambda match: ABBREVIATIONS[match.group(1)], text)
    return ' '.join(text.split())


@lru_cache(maxsize=1)
def countries():
    return {code: {'name': name, 'currency': currency} for code, name, currency in rows('countries.csv.gz')}


def countryName(code):
    return countries().get(code, {}).get('name', code)


@lru_cache(maxsize=1)
def places():
    data = {'name': [], 'country': [], 'region': [], 'lat': array('d'), 'lng': array('d'), 'radius': array('f'), 'importance': array('f'), 'alias': {}}
    keyed = []

    def add(name, country, region, lat, lng, radius, importance, alias):
        index = len(data['name'])
        data['name'].append(name)
        data['country'].append(sys.intern(country))
        data['region'].append(sys.intern(region))
        data['lat'].append(lat)
        data['lng'].append(lng)
        data['radius'].append(radius)
        data['importance'].append(importance)
        key = normalize(name)
        keyed.append((key, index * 2))
        aliasKey = normalize(alias) if alias else ''
        if aliasKey and aliasKey != key:
            data['alias'][index] = aliasKey
            keyed.append((aliasKey, index * 2 + 1))

    for name, ascii, country, region, lat, lng, population in rows('places.csv.gz'):
        population = float(population)
        add(name, country, region, float(lat), float(lng), math.sqrt(population / 1500 / math.pi), population, ascii)

    keyed.sort()
    data['order'] = array('i', (code for _, code in keyed))
    data['largestRadius'] = max(data['radius'])
    return data


def searchKey(code):
    data = places()
    index, isAlias = divmod(code, 2)
    return data['alias'][index] if isAlias else normalize(data['name'][index])


def bucketLng(lng):
    return (lng + 180) % 360 - 180


def lngGap(a, b):
    gap = abs(a - b) % 360
    return min(gap, 360 - gap)


@lru_cache(maxsize=1)
def grid():
    data = places()
    buckets = {}
    for index in range(len(data['name'])):
        buckets.setdefault((math.floor(data['lat'][index]), bucketLng(math.floor(data['lng'][index]))), array('i')).append(index)
    return buckets


@lru_cache(maxsize=1)
def usStates():
    data = places()
    return {data['region'][i] for i in range(len(data['name'])) if data['country'][i] == 'US'}


@lru_cache(maxsize=1)
def countryBounds():
    data = places()
    coordinates = {}
    for index in range(len(data['name'])):
        lats, lngs = coordinates.setdefault(data['country'][index], (array('d'), array('d')))
        lats.append(data['lat'][index])
        lngs.append(data['lng'][index])
    bounds = {}
    for country, (lats, lngs) in coordinates.items():
        lats, lngs = sorted(lats), sorted(lngs)
        low, high = int(len(lats) * 0.03), max(int(len(lats) * 0.97) - 1, 0)
        bounds[country] = [[lngs[low], lats[low]], [lngs[high], lats[high]]]
    return bounds


def describe(index):
    data = places()
    region = data['region'][index]
    name = data['name'][index]
    return {'name': name, 'country': data['country'][index], 'region': region, 'label': f"{name}, {region}" if region else name}


def fullLabel(place):
    return place['label'] if place['country'] == 'US' else f"{place['label']}, {countryName(place['country'])}"


def search(query, country=None, limit=8):
    query = ' '.join(query.split())
    countryFilter, regionFilter = None, None
    match = re.fullmatch(r'(.+?),\s*(.+)', query)
    spaced = re.fullmatch(r'(.+?)\s+([A-Za-z]{2})', query)
    if match or spaced:
        name, suffix = (match or spaced).group(1), (match or spaced).group(2).strip()
        if len(suffix) == 2 and suffix.upper() in usStates():
            query, countryFilter, regionFilter = name, 'US', suffix.upper()
        elif len(suffix) == 2 and suffix.upper() in countries():
            query, countryFilter = name, suffix.upper()
        elif match:
            named = [code for code, info in countries().items() if normalize(info['name']).startswith(normalize(suffix))]
            if named:
                query, countryFilter = name, named[0]

    key = normalize(query.strip(' ,'))
    if len(key) < 3:
        return []
    data = places()
    order = data['order']
    found = set()
    for position in range(bisect.bisect_left(order, key, key=searchKey), len(order)):
        if not searchKey(order[position]).startswith(key):
            break
        index = order[position] // 2
        if (countryFilter is None or data['country'][index] == countryFilter) and (regionFilter is None or data['region'][index] == regionFilter):
            found.add(index)
    ranked = sorted(found, key=lambda i: (normalize(data['name'][i]) != key, data['country'][i] != country, -data['importance'][i]))
    return [{'label': fullLabel(describe(i)), 'lat': data['lat'][i], 'lng': data['lng'][i], 'method': 'city', 'country': data['country'][i]} for i in ranked[:limit]]


def nearest(lat, lng, country=None, weighted=True):
    data = places()
    buckets = grid()
    kmLng = KM_PER_DEGREE * max(math.cos(math.radians(lat)), 0.05)
    baseLat, baseLng = math.floor(lat), math.floor(lng)
    largest = data['largestRadius'] if weighted else 0.0
    best, bestScore = None, float('inf')

    def consider(indexes):
        nonlocal best, bestScore
        for index in indexes:
            if country is not None and data['country'][index] != country:
                continue
            score = math.hypot((data['lat'][index] - lat) * KM_PER_DEGREE, lngGap(data['lng'][index], lng) * kmLng)
            if weighted:
                score -= data['radius'][index]
            if score < bestScore:
                best, bestScore = index, score

    for radius in range(12):
        for dLat in range(-radius, radius + 1):
            for dLng in range(-radius, radius + 1):
                if max(abs(dLat), abs(dLng)) == radius:
                    consider(buckets.get((baseLat + dLat, bucketLng(baseLng + dLng)), ()))
        if best is not None and bestScore <= radius * min(KM_PER_DEGREE, kmLng) - largest:
            break
    else:
        consider(range(len(data['name'])))
    if best is None:
        return None, float('inf')
    return describe(best), max(bestScore, 0.0)
