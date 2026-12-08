from functools import lru_cache
from importlib import resources
from zoneinfo import ZoneInfo, available_timezones


@lru_cache(maxsize=1)
def countryZones():
    zones = {}
    table = resources.files('tzdata').joinpath('zoneinfo', 'zone.tab').read_text(encoding='utf-8')
    for line in table.splitlines():
        if line and not line.startswith('#'):
            fields = line.split('\t')
            zones.setdefault(fields[0], []).append(fields[2])
    return zones


@lru_cache(maxsize=1)
def commonZones():
    return sorted({zone for zones in countryZones().values() for zone in zones} | {'UTC'})


@lru_cache(maxsize=1)
def allZones():
    return frozenset(available_timezones()) | {'UTC'}


def zonesFor(country):
    return countryZones().get(country.upper(), [])


def zone(name):
    return ZoneInfo(name if name in allZones() else 'UTC')
