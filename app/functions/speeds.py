import bisect, collections, datetime, itertools, math, statistics

from app.functions.db import get_db

WINDOW_MONTHS = 12
MIN_PEOPLE = 3
METRICS = ('download', 'upload', 'latency')
QUANTILES = (0.25, 0.5, 0.75)
DEFAULT_SCALES = {'download': [50, 100, 150, 200], 'upload': [10, 15, 20, 25], 'latency': [30, 40, 50, 60]}

cache = {'key': None, 'data': None}


def quantiles(pairs, points=QUANTILES):
    pairs.sort()
    values = [value for value, _ in pairs]
    cumulative = list(itertools.accumulate(weight for _, weight in pairs))
    total = cumulative[-1]
    positions = [(running - weight / 2) / total for running, (_, weight) in zip(cumulative, pairs)]
    results = []
    for point in points:
        index = bisect.bisect_left(positions, point)
        if index == 0:
            results.append(values[0])
        elif index == len(values):
            results.append(values[-1])
        else:
            low, high = positions[index - 1], positions[index]
            results.append(values[index - 1] + (point - low) / (high - low) * (values[index] - values[index - 1]))
    return results


def personKey(testId, userId, source, discordOwners):
    if userId is None or (source == 'discord-starlink' and userId in discordOwners):
        return ('test', testId)
    return ('user', userId)


def summarise(monthIndex, tests):
    perPerson = collections.Counter(test[0] for test in tests)
    entry = [monthIndex, len(tests), len(perPerson)]
    if len(perPerson) >= MIN_PEOPLE:
        weights = [1 / perPerson[test[0]] for test in tests]
        for column in (1, 2, 3):
            entry += [round(value) for value in quantiles([(test[column], weight) for test, weight in zip(tests, weights)])]
    return entry


def niceEdges(values, fallback):
    if len(values) < 5:
        return fallback
    cuts = statistics.quantiles(values, n=20)
    low, high = cuts[0], cuts[-1]
    width = (high - low) / 5
    if width <= 0:
        return fallback
    magnitude = 10 ** math.floor(math.log10(width))
    steps = [int(m * magnitude) for m in (1, 2, 2.5, 3, 4, 5, 10) if m * magnitude >= 1 and float(m * magnitude).is_integer()] or [1]
    step = min(steps, key=lambda candidate: abs(candidate - width))
    first = max(step, round(((low + high) / 2 - 1.5 * step) / step) * step)
    return [first + step * index for index in range(4)]


def build(db, now):
    discordOwners = {row[0] for row in db.execute("SELECT user_id FROM users_api_keys WHERE source = 'discord-starlink'")}
    last = now.year * 12 + now.month - 1
    tests = []
    for testId, month, country, userId, source, latency, download, upload in db.execute(
            'SELECT id, substr(date_run, 1, 7), country, user_id, source, latency, download, upload FROM speedtests'):
        monthIndex = int(month[:4]) * 12 + int(month[5:7]) - 1
        if monthIndex <= last and country:
            tests.append((monthIndex, country, personKey(testId, userId, source, discordOwners), download / 1000, upload / 1000, latency))

    if not tests:
        return {'months': [], 'areas': {'all': []}, 'scales': DEFAULT_SCALES, 'windowMonths': WINDOW_MONTHS, 'minPeople': MIN_PEOPLE}

    first = min(test[0] for test in tests)
    byMonth = [[] for _ in range(last - first + 1)]
    for monthIndex, country, person, download, upload, latency in tests:
        byMonth[monthIndex - first].append((country, (person, download, upload, latency)))

    areas = {'all': []}
    for end in range(len(byMonth)):
        window = [test for month in byMonth[max(0, end - WINDOW_MONTHS + 1):end + 1] for test in month]
        if not window:
            continue
        areas['all'].append(summarise(end, [test for _, test in window]))
        byCountry = collections.defaultdict(list)
        for country, test in window:
            byCountry[country].append(test)
        for country, countryTests in byCountry.items():
            areas.setdefault(country, []).append(summarise(end, countryTests))

    scales = {}
    for index, metric in enumerate(METRICS):
        medians = [entry[4 + index * 3] for code, entries in areas.items() if code != 'all' for entry in entries if len(entry) > 3]
        scales[metric] = niceEdges(medians, DEFAULT_SCALES[metric])

    months = [f'{(first + offset) // 12}-{(first + offset) % 12 + 1:02d}' for offset in range(len(byMonth))]
    return {'months': months, 'areas': areas, 'scales': scales, 'windowMonths': WINDOW_MONTHS, 'minPeople': MIN_PEOPLE}


def mapData():
    db = get_db()
    now = datetime.datetime.now(datetime.UTC)
    key = (tuple(db.execute('SELECT count(*), max(id) FROM speedtests').fetchone()), now.year, now.month)
    if cache['key'] != key:
        cache['data'] = build(db, now)
        cache['key'] = key
    return cache['data']


def personalStats(userId):
    rows = get_db().execute('SELECT latency, download, upload FROM speedtests WHERE user_id = ?', (userId,)).fetchall()
    stats = {'count': len(rows)}
    for metric, scale in (('latency', 1), ('download', 1000), ('upload', 1000)):
        values = [row[metric] / scale for row in rows]
        if values:
            low, median, high = quantiles([(value, 1) for value in values])
            stats[metric] = {'min': round(min(values)), 'max': round(max(values)), 'median': round(median), 'low': round(low), 'high': round(high)}
        else:
            stats[metric] = None
    return stats
