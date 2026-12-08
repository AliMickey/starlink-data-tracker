import csv, gzip, os
from functools import lru_cache

from app.functions import starlink
from app.functions.places import DATA_DIR, countryName

CORRECTIONS = {
    'ebb': ('Kampala', 'UG'),
    'iad': ('Ashburn', 'US'),
    'jkt': ('Jakarta', 'ID'),
    'kul': ('Kuala Lumpur', 'MY'),
    'mct': ('Muscat', 'OM'),
    'mxp': ('Milan', 'IT'),
    'nrt': ('Tokyo', 'JP'),
    'pvu': ('Salt Lake City', 'US'),
}


@lru_cache(maxsize=1)
def airports():
    with gzip.open(os.path.join(DATA_DIR, 'airports.csv.gz'), 'rt', encoding='utf-8', newline='') as f:
        reader = csv.reader(f)
        next(reader)
        return {code: (city, country) for code, city, country in reader}


def popLocation(code):
    airport = starlink.popAirport(code) if code else ''
    return CORRECTIONS.get(airport) or airports().get(airport)


def popCity(code):
    found = popLocation(code)
    return found[0] if found else code


def popPlace(code):
    found = popLocation(code)
    if not found:
        return code
    city, country = found[0], countryName(found[1])
    return city if city == country else f'{city}, {country}'
