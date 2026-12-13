import bisect, csv, io, ipaddress, re, threading, time, urllib.request

LOCATIONS_URL = 'https://geoip.starlinkisp.net/feed.csv'
POPS_URL = 'https://geoip.starlinkisp.net/pops.csv'
REFRESH_SECONDS = 12 * 60 * 60
RETRY_SECONDS = 5 * 60

cache = {}
locks = {LOCATIONS_URL: threading.Lock(), POPS_URL: threading.Lock()}


class Ranges:
    def __init__(self, entries):
        self.tables = {4: ([], [], []), 6: ([], [], [])}
        for network, value in sorted(entries, key=lambda entry: (entry[0].version, int(entry[0].network_address))):
            starts, ends, values = self.tables[network.version]
            starts.append(int(network.network_address))
            ends.append(int(network.broadcast_address))
            values.append(value)

    def find(self, ip):
        try:
            address = ipaddress.ip_address(ip)
        except (TypeError, ValueError):
            return None
        starts, ends, values = self.tables[address.version]
        index = bisect.bisect_right(starts, int(address)) - 1
        if index >= 0 and int(address) <= ends[index]:
            return values[index]
        return None


def rows(text):
    for row in csv.reader(io.StringIO(text)):
        if row and not row[0].startswith('#'):
            try:
                yield ipaddress.ip_network(row[0].strip(), strict=False), [field.strip() for field in row[1:]]
            except ValueError:
                continue


def parseLocations(text):
    return Ranges((network, {'country': (fields + [''])[0], 'region': (fields + ['', ''])[1], 'city': (fields + ['', '', ''])[2]}) for network, fields in rows(text))


def parsePops(text):
    entries = [(network, (fields[0], fields[1] if len(fields) > 1 else '')) for network, fields in rows(text) if fields and fields[0]]
    return {'ranges': Ranges(entries), 'airports': {code: airport for _, (code, airport) in entries}}


def fetch(url, parse):
    now = time.time()
    previous = cache.get(url)
    try:
        text = urllib.request.urlopen(url, timeout=10).read().decode('utf-8')
        entry = {'data': parse(text), 'refresh': now + REFRESH_SECONDS, 'ok': True}
    except Exception:
        entry = {'data': previous['data'] if previous else parse(''), 'refresh': now + RETRY_SECONDS, 'ok': bool(previous and previous['ok'])}
    cache[url] = entry
    return entry


def refresh(url, parse):
    try:
        fetch(url, parse)
    finally:
        locks[url].release()


def load(url, parse):
    entry = cache.get(url)
    if entry is None:
        with locks[url]:
            entry = cache.get(url) or fetch(url, parse)
    elif time.time() >= entry['refresh'] and locks[url].acquire(blocking=False):
        threading.Thread(target=refresh, args=(url, parse), daemon=True).start()
    return entry


def warm():
    threading.Thread(target=lambda: (load(LOCATIONS_URL, parseLocations), load(POPS_URL, parsePops)), daemon=True).start()


def location(ip):
    return load(LOCATIONS_URL, parseLocations)['data'].find(ip)


def isStarlink(ip):
    entry = load(LOCATIONS_URL, parseLocations)
    if not entry['ok']:
        return None
    return entry['data'].find(ip) is not None


def popCode(ip):
    found = load(POPS_URL, parsePops)['data']['ranges'].find(ip)
    return found[0] if found else None


def popAirport(code):
    airport = load(POPS_URL, parsePops)['data']['airports'].get(code, '')
    return re.sub(r'\d+$', '', airport.lower())
